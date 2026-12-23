"""Run every analysis offline from the committed tables and write results/*.json and results/*.csv."""
from __future__ import annotations

import csv
import datetime as dt
import json
import re
from collections import Counter
from pathlib import Path

import numpy as np

from . import dates, register, risk
from . import schedule as sc

ROOT = Path(__file__).resolve().parent.parent
DATA, RESULTS = ROOT / "data", ROOT / "results"
CONFIG = DATA / "config.json"


def config() -> dict:
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def write_json(name: str, obj) -> None:
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / name).write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def load_done(path: Path) -> set[str]:
    return {r["event_key"] for r in csv.DictReader(path.open(encoding="utf-8", newline=""))}


def max_fine(penalty: str) -> float:
    """Largest dollar figure in a register penalty field (0 when none is quoted)."""
    figures = [float(x.replace(",", "")) for x in re.findall(r"\$\s?([\d,]+(?:\.\d+)?)", penalty)]
    return max(figures) if figures else 0.0


def calendar_inputs() -> dict:
    cfg = config()
    rules = sc.load_rules(DATA / "calendar_rules.csv")
    assets = sc.load_assets(DATA / "assets_synthetic.csv")
    holidays = sc.load_holidays(DATA / "public_holidays.csv")
    start, end = sc.parse_date(cfg["horizon_start"]), sc.parse_date(cfg["horizon_end"])
    events = sc.build_events(rules, assets, holidays, start, end)
    return {"cfg": cfg, "rules": rules, "assets": assets, "holidays": holidays, "start": start, "end": end,
            "events": events}


def month_list(start: dt.date, end: dt.date) -> list[str]:
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append(f"{y}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def week_loads(events: list[sc.Event]) -> dict[str, float]:
    load: Counter = Counter()
    for e in events:
        load[sc.iso_week(e.target_date)] += e.effort_hours
    return dict(load)


def run_calendar() -> dict:
    ci = calendar_inputs()
    cfg, events = ci["cfg"], ci["events"]
    status_date = sc.parse_date(cfg["status_date"])
    done = load_done(DATA / "completion_log_synthetic.csv")
    months = month_list(ci["start"], ci["end"])
    workload = sc.monthly_workload(events)
    by_rule = Counter(e.rule_id for e in events)
    by_type = Counter(e.asset_type for e in events)
    moved = [e for e in events if e.target_date != e.statutory_date]
    statuses = Counter(sc.status(e, status_date, e.key in done, cfg["escalate_share"]) for e in events)
    view = sc.overdue_view(events, status_date, done, cfg["escalate_share"])
    weekly = sc.weekly_clashes(events, cfg["weekly_capacity_hours"])
    oos = sc.out_of_service_clashes(events, ci["assets"], cfg["max_out_of_service_share"])
    # the same calendar with renewal and inspection anchors spread out (what staggering would buy)
    staggered_assets = stagger(ci["assets"], cfg["stagger_step_days"])
    ev2 = sc.build_events(ci["rules"], staggered_assets, ci["holidays"], ci["start"], ci["end"])
    wl2 = sc.monthly_workload(ev2)
    with (RESULTS / "calendar_events.csv").open("w", encoding="utf-8", newline="") as fh:
        cols = ["rule_id", "obligation_id", "asset_id", "asset_type", "task", "statutory_date", "target_date",
                "alert_date", "expiry_date", "effort_hours", "out_of_service", "done", "status"]
        w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        for e in events:
            row = sc.event_row(e)
            row["done"] = "Y" if e.key in done else "N"
            row["out_of_service"] = "Y" if e.out_of_service else "N"
            row["status"] = sc.status(e, status_date, e.key in done, cfg["escalate_share"])
            w.writerow(row)
    out = {
        "horizon": [cfg["horizon_start"], cfg["horizon_end"]], "status_date": cfg["status_date"],
        "n_assets": len(ci["assets"]), "n_rules": len(ci["rules"]), "n_events": len(events),
        "events_by_rule": dict(sorted(by_rule.items())), "events_by_asset_type": dict(sorted(by_type.items())),
        "n_targets_moved_for_weekend_or_holiday": len(moved),
        "monthly_workload": {m: workload.get(m, {"tasks": 0, "hours": 0.0}) for m in months},
        "peak": sc.peak_stats(workload, months),
        "weekly_capacity_hours": cfg["weekly_capacity_hours"],
        "weeks_over_capacity": weekly,
        "out_of_service_clashes": oos,
        "max_out_of_service_share": cfg["max_out_of_service_share"],
        "status_counts": {s: statuses.get(s, 0) for s in sc.STATUSES},
        "open_items": view,
        "long_cycle": [r for r in long_cycle(ci["rules"], ci["assets"], ci["end"])
                       if not any(e.rule_id == r["rule_id"] and e.asset_id == r["asset_id"] for e in events)],
        "staggered": {"step_days": cfg["stagger_step_days"], "peak": sc.peak_stats(wl2, months),
                      "weeks_over_capacity": len(sc.weekly_clashes(ev2, cfg["weekly_capacity_hours"])),
                      "out_of_service_clashes": len(sc.out_of_service_clashes(ev2, staggered_assets, cfg["max_out_of_service_share"]))},
    }
    write_json("calendar.json", out)
    return out


def long_cycle(rules: list[sc.Rule], assets: list[sc.Asset], end: dt.date, years: int = 25) -> list[dict]:
    """First statutory date after the horizon for every rule and asset that has no task inside it."""
    out = []
    for rule in rules:
        for asset in assets:
            if asset.asset_type != rule.asset_type:
                continue
            later = sc.statutory_dates(rule, asset.anchor_date, end + dt.timedelta(days=1), dates.add_years(end, years))
            if later:
                out.append({"rule_id": rule.rule_id, "obligation_id": rule.obligation_id, "asset_id": asset.asset_id,
                            "task": rule.task, "first_date_after_horizon": later[0][0].isoformat()})
    return sorted(out, key=lambda r: (r["first_date_after_horizon"], r["rule_id"], r["asset_id"]))


def stagger(assets: list[sc.Asset], step_days: int) -> list[sc.Asset]:
    """Shift the anchor date of the k-th asset of each type k x step_days earlier (k = 0, 1, ...)."""
    seen: Counter = Counter()
    out = []
    for a in assets:
        k = seen[a.asset_type]
        seen[a.asset_type] += 1
        out.append(sc.Asset(a.asset_id, a.asset_type, a.description, a.anchor_date - dt.timedelta(days=k * step_days), a.zone))
    return out


def run_risk() -> dict:
    cfg = config()
    risks = risk.load_risks(DATA / "risks.csv")
    cuts = tuple(cfg["band_cuts"])
    rows = []
    for r in risks:
        rows.append({
            "id": r["id"], "title": r["title"], "category": r["category"], "owner_role": r["owner_role"],
            "inherent": [r["inherent_l"], r["inherent_c"]], "inherent_score": r["inherent_l"] * r["inherent_c"],
            "inherent_band": risk.band(r["inherent_l"], r["inherent_c"], cuts),
            "residual": [r["residual_l"], r["residual_c"]], "residual_score": r["residual_l"] * r["residual_c"],
            "residual_band": risk.band(r["residual_l"], r["residual_c"], cuts),
            "escalation": risk.escalation(r["residual_l"], r["residual_c"], cuts),
        })
    order = risk.ranking(risks)
    sens = risk.method_sensitivity(risks, cfg["top_n"])
    pert = risk.rating_perturbation(risks, cfg["perturbation_sims"], cfg["seed"], cfg["perturbation_p_shift"], cfg["top_n"])
    out = {
        "n_risks": len(risks), "band_cuts": list(cuts), "top_n": cfg["top_n"],
        "residual_band_counts": dict(Counter(r["residual_band"] for r in rows)),
        "inherent_band_counts": dict(Counter(r["inherent_band"] for r in rows)),
        "ranking_residual": order, "ranking_inherent": risk.ranking(risks, which="inherent"),
        "rows": rows, "method_sensitivity": sens, "rating_perturbation": pert,
        "escalated_to_senior_management": [r["id"] for r in rows if r["escalation"].startswith("Senior")],
    }
    write_json("risk.json", out)
    return out


def run_montecarlo() -> dict:
    ci = calendar_inputs()
    cfg, events = ci["cfg"], ci["events"]
    mc = cfg["montecarlo"]
    obligations = {r["id"]: r for r in register.read(register.OBLIGATIONS)}
    alert = {r.rule_id: r.alert_days for r in ci["rules"]}

    def scenario(evs: list[sc.Event], alert_factor: float) -> dict:
        loads = week_loads(evs)
        a = np.array([alert[e.rule_id] * alert_factor for e in evs])
        w = np.array([loads[sc.iso_week(e.target_date)] for e in evs])
        p = risk.miss_probability(mc["base_miss_probability"], a, w, cfg["weekly_capacity_hours"],
                                  mc["reference_alert_days"], mc["load_weight"])
        fines = np.array([max_fine(obligations[e.obligation_id]["penalty"]) for e in evs])
        sim = risk.simulate_misses(p, fines, mc["n_sims"], cfg["seed"])
        rate = sim.pop("miss_rate_by_task")
        by_ob: Counter = Counter()
        for e, r_ in zip(evs, rate):
            by_ob[e.obligation_id] += float(r_)
        sim["expected_misses_by_obligation"] = {k: round(v, 4) for k, v in sorted(by_ob.items(), key=lambda kv: -kv[1])[:8]}
        sim["n_tasks_with_fine_figure"] = int((fines > 0).sum())
        return sim

    staggered = sc.build_events(ci["rules"], stagger(ci["assets"], cfg["stagger_step_days"]), ci["holidays"], ci["start"], ci["end"])
    out = {"assumptions": mc, "weekly_capacity_hours": cfg["weekly_capacity_hours"],
           "baseline": scenario(events, 1.0),
           "longer_alerts": scenario(events, mc["longer_alert_factor"]),
           "staggered_anchors": scenario(staggered, 1.0)}
    write_json("montecarlo.json", out)
    return out


def run_register() -> dict:
    obligations, evidence, watch = register.load()
    problems = register.validate(obligations, evidence, watch)
    out = register.summary(obligations, evidence, watch)
    out["validation_problems"] = problems
    write_json("register.json", out)
    return out


def run_all() -> dict:
    return {"register": run_register(), "calendar": run_calendar(), "risk": run_risk(), "montecarlo": run_montecarlo()}
