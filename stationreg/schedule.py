"""Compliance calendar: turn calendar rules and an asset list into dated tasks, alerts and workload views.

A rule says how one obligation in the register produces dates for one type of asset. Rule types:
  PERIODIC      every `interval_months`, counted from the asset's anchor date
  RENEWAL       a permit valid for `validity_months` from the asset's anchor date, renewed back to back;
                the task is the renewal application, due `lead_n` `lead_unit` before each expiry
  FIXED_ANNUAL  a fixed calendar date every year (`month`, `day`)
  MONTHLY_DAY   a fixed day of every month (`day`)
  AFTER_ANCHOR  once, `lead_n` `lead_unit` after the asset's anchor date ("within N months of ...")
Event-driven duties (incident reports and the like) have no date until something happens; they are
handled by `incident_deadline`.
"""
from __future__ import annotations

import csv
import datetime as dt
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

from . import dates

Date = dt.date
RULE_TYPES = ("PERIODIC", "RENEWAL", "FIXED_ANNUAL", "MONTHLY_DAY", "AFTER_ANCHOR")
STATUSES = ("DONE", "OVERDUE", "ESCALATE", "DUE SOON", "UPCOMING")


@dataclass(frozen=True)
class Rule:
    rule_id: str
    obligation_id: str
    asset_type: str
    task: str
    rule_type: str
    interval_months: int = 0
    validity_months: int = 0
    lead_n: int = 0
    lead_unit: str = "days"
    month: int = 0
    day: int = 0
    alert_days: int = 30
    effort_hours: float = 1.0
    out_of_service: bool = False
    basis: str = ""


@dataclass(frozen=True)
class Asset:
    asset_id: str
    asset_type: str
    description: str
    anchor_date: Date
    zone: str = ""


@dataclass(frozen=True)
class Event:
    rule_id: str
    obligation_id: str
    asset_id: str
    asset_type: str
    task: str
    statutory_date: Date      # last day the law (or the quoted guidance) allows
    target_date: Date         # internal target: last working day on or before the statutory date
    alert_date: Date          # when the task should appear on the watch list
    effort_hours: float
    out_of_service: bool
    expiry_date: Date | None = None   # for renewals: the expiry the application relates to

    @property
    def key(self) -> str:
        return f"{self.rule_id}|{self.asset_id}|{self.statutory_date.isoformat()}"


def parse_date(s: str) -> Date:
    return dt.date.fromisoformat(s.strip())


def _int(s: str) -> int:
    return int(s) if str(s).strip() else 0


def load_rules(path: Path) -> list[Rule]:
    out = []
    for r in csv.DictReader(path.open(encoding="utf-8", newline="")):
        rule = Rule(rule_id=r["rule_id"], obligation_id=r["obligation_id"], asset_type=r["asset_type"], task=r["task"],
                    rule_type=r["rule_type"], interval_months=_int(r["interval_months"]),
                    validity_months=_int(r["validity_months"]), lead_n=_int(r["lead_n"]),
                    lead_unit=r["lead_unit"] or "days", month=_int(r["month"]), day=_int(r["day"]),
                    alert_days=_int(r["alert_days"]), effort_hours=float(r["effort_hours"] or 0),
                    out_of_service=r["out_of_service"].strip().upper() == "Y", basis=r["basis"])
        if rule.rule_type not in RULE_TYPES:
            raise ValueError(f"{rule.rule_id}: unknown rule type {rule.rule_type!r}")
        out.append(rule)
    return out


def load_assets(path: Path) -> list[Asset]:
    return [Asset(r["asset_id"], r["asset_type"], r["description"], parse_date(r["anchor_date"]), r.get("zone", ""))
            for r in csv.DictReader(path.open(encoding="utf-8", newline=""))]


def load_holidays(path: Path) -> set[Date]:
    return {parse_date(r["date"]) for r in csv.DictReader(path.open(encoding="utf-8", newline=""))}


def statutory_dates(rule: Rule, anchor: Date, start: Date, end: Date) -> list[tuple[Date, Date | None]]:
    """(statutory date, related expiry or None) for one rule and one anchor date, within [start, end]."""
    if rule.rule_type == "PERIODIC":
        return [(d, None) for d in dates.recurrences(anchor, rule.interval_months, start, end)]
    if rule.rule_type == "RENEWAL":
        out = []
        # look one validity period past the window so that an application due inside it is not missed
        horizon = dates.add_months(end, rule.validity_months)
        for _, expiry in dates.renewal_chain(anchor, rule.validity_months, start, horizon):
            due = dates.deadline_before(expiry, rule.lead_n, rule.lead_unit)
            if start <= due <= end:
                out.append((due, expiry))
        return out
    if rule.rule_type == "FIXED_ANNUAL":
        return [(d, None) for d in dates.fixed_annual(rule.month, rule.day, start, end)]
    if rule.rule_type == "MONTHLY_DAY":
        return [(d, None) for d in dates.monthly_on_day(rule.day, start, end)]
    if rule.rule_type == "AFTER_ANCHOR":
        d = dates.deadline_after(anchor, rule.lead_n, rule.lead_unit)
        return [(d, None)] if start <= d <= end else []
    raise ValueError(f"unknown rule type {rule.rule_type!r}")


def build_events(rules: list[Rule], assets: list[Asset], holidays: set[Date], start: Date, end: Date) -> list[Event]:
    """Every dated task in [start, end], sorted by target date."""
    events = []
    for rule in rules:
        for asset in assets:
            if asset.asset_type != rule.asset_type:
                continue
            for statutory, expiry in statutory_dates(rule, asset.anchor_date, start, end):
                target = dates.previous_working_day(statutory, holidays)
                events.append(Event(rule.rule_id, rule.obligation_id, asset.asset_id, asset.asset_type, rule.task,
                                    statutory, target, target - dt.timedelta(days=rule.alert_days),
                                    rule.effort_hours, rule.out_of_service, expiry))
    return sorted(events, key=lambda e: (e.target_date, e.rule_id, e.asset_id))


def status(event: Event, today: Date, done: bool = False, escalate_share: float = 1 / 3) -> str:
    """Alert status of one task on a given day.

    DONE      completed
    OVERDUE   the statutory date has passed
    ESCALATE  inside the last `escalate_share` of the alert window (or past the internal target)
    DUE SOON  inside the alert window
    UPCOMING  the alert date has not been reached
    """
    if done:
        return "DONE"
    if today > event.statutory_date:
        return "OVERDUE"
    if today < event.alert_date:
        return "UPCOMING"
    window = (event.target_date - event.alert_date).days
    left = (event.target_date - today).days
    if left <= window * escalate_share:      # also true once the internal target has passed (left < 0)
        return "ESCALATE"
    return "DUE SOON"


def days_overdue(event: Event, today: Date) -> int:
    return max(0, (today - event.statutory_date).days)


def monthly_workload(events: list[Event]) -> dict[str, dict]:
    """Count and effort hours of tasks by the month of their internal target date."""
    out: dict[str, dict] = defaultdict(lambda: {"tasks": 0, "hours": 0.0})
    for e in events:
        m = e.target_date.strftime("%Y-%m")
        out[m]["tasks"] += 1
        out[m]["hours"] += e.effort_hours
    return {m: {"tasks": v["tasks"], "hours": round(v["hours"], 2)} for m, v in sorted(out.items())}


def peak_stats(workload: dict[str, dict], months: list[str]) -> dict:
    """Peak month against the mean over the listed months (months with no task count as zero)."""
    hours = [workload.get(m, {"hours": 0.0})["hours"] for m in months]
    mean = sum(hours) / len(hours) if hours else 0.0
    peak = max(hours) if hours else 0.0
    return {"peak_month": months[hours.index(peak)] if hours else "", "peak_hours": round(peak, 2),
            "mean_hours": round(mean, 2), "peak_to_mean": round(peak / mean, 2) if mean else 0.0}


def iso_week(d: Date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def weekly_clashes(events: list[Event], capacity_hours: float) -> list[dict]:
    """ISO weeks in which the effort of the tasks due exceeds the stated weekly capacity."""
    hours: Counter = Counter()
    tasks: Counter = Counter()
    for e in events:
        hours[iso_week(e.target_date)] += e.effort_hours
        tasks[iso_week(e.target_date)] += 1
    return [{"week": w, "tasks": tasks[w], "hours": round(h, 2)}
            for w, h in sorted(hours.items()) if h > capacity_hours]


def out_of_service_clashes(events: list[Event], assets: list[Asset], max_share: float) -> list[dict]:
    """Days on which more than `max_share` of the assets of one type in one zone have a task that takes them out of service."""
    size: Counter = Counter((a.asset_type, a.zone) for a in assets)
    zone = {a.asset_id: a.zone for a in assets}
    down: dict = defaultdict(set)
    for e in events:
        if e.out_of_service:
            down[(e.target_date, e.asset_type, zone.get(e.asset_id, ""))].add(e.asset_id)
    out = []
    for (day, asset_type, z), ids in sorted(down.items()):
        n = size[(asset_type, z)]
        if n and len(ids) / n > max_share:
            out.append({"date": day.isoformat(), "asset_type": asset_type, "zone": z,
                        "out_of_service": len(ids), "of": n, "assets": sorted(ids)})
    return out


def overdue_view(events: list[Event], today: Date, done_keys: set[str], escalate_share: float = 1 / 3) -> list[dict]:
    """Every task that is not UPCOMING and not DONE on `today`, worst first."""
    order = {s: i for i, s in enumerate(("OVERDUE", "ESCALATE", "DUE SOON"))}
    rows = []
    for e in events:
        s = status(e, today, e.key in done_keys, escalate_share)
        if s in order:
            rows.append({**event_row(e), "status": s, "days_overdue": days_overdue(e, today),
                         "days_to_statutory": (e.statutory_date - today).days})
    return sorted(rows, key=lambda r: (order[r["status"]], r["statutory_date"], r["rule_id"], r["asset_id"]))


def event_row(e: Event) -> dict:
    row = asdict(e)
    for k in ("statutory_date", "target_date", "alert_date", "expiry_date"):
        row[k] = row[k].isoformat() if row[k] else ""
    return row


def incident_deadline(occurred: dt.datetime, n: float, unit: str) -> dt.datetime:
    """Latest time for an event-driven report: "within n hours" or "within n days" of the event.

    Hours are counted on the clock. Days are counted as calendar days and the report is due by the end
    of the last day.
    """
    if unit == "hours":
        return dates.deadline_after_hours(occurred, n)
    if unit == "days":
        last = dates.deadline_after(occurred.date(), int(n), "days")
        return dt.datetime.combine(last, dt.time(23, 59, 59), tzinfo=occurred.tzinfo)
    raise ValueError(f"unknown unit {unit!r}")
