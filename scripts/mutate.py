"""Plant bugs in the core logic one at a time and check that the test suite notices each one.

Usage: python scripts/mutate.py --record first|final|ci [--require-all] [--only N,N,...]
The golden tests (committed results against a fresh run) are excluded, so a kill has to come from a
behavioural test with hand-worked expectations. Every file is restored after its mutant has run (and
restored again on exit). Results go to results/mutation.json under the given key. Mutants judged
equivalent (no input can tell them apart) are listed in EQUIVALENT with a reason.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "mutation.json"
PYTEST = [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "-m", "not golden",
          "--deselect", "tests/test_repo.py::test_mutation_record_is_complete"]
DAT, SCH, RSK = "stationreg/dates.py", "stationreg/schedule.py", "stationreg/risk.py"
SRC, REG, WBK, PIP = "stationreg/sources.py", "stationreg/register.py", "stationreg/workbook.py", "stationreg/pipeline.py"

MUTANTS = [
    # date engine
    (DAT, "    return Date(year, month, min(d.day, month_end(year, month)))", "    return Date(year, month, min(d.day, 28))"),
    (DAT, "index = d.year * 12 + (d.month - 1) + n", "index = d.year * 12 + d.month + n"),
    (DAT, "return add_months(start, months) - dt.timedelta(days=1)", "return add_months(start, months)"),
    (DAT, "return event + dt.timedelta(days=n)", "return event + dt.timedelta(days=n - 1)"),
    (DAT, '        return add_months(event, n)\n    if unit == "years":', '        return add_months(event, n + 1)\n    if unit == "years":'),
    (DAT, "return add_months(expiry, -n)", "return add_months(expiry, n)"),
    (DAT, "return expiry - dt.timedelta(days=n)", "return expiry + dt.timedelta(days=n)"),
    (DAT, "return event + dt.timedelta(hours=hours)", "return event + dt.timedelta(minutes=hours)"),
    (DAT, "return d.weekday() < 5 and d not in set(holidays)", "return d.weekday() < 6 and d not in set(holidays)"),
    (DAT, "    while not (d.weekday() < 5 and d not in hol):\n        d -= dt.timedelta(days=1)",
     "    while not (d.weekday() < 5):\n        d -= dt.timedelta(days=1)"),
    (DAT, "        d -= dt.timedelta(days=1)\n    return d", "        d += dt.timedelta(days=1)\n    return d"),
    (DAT, "    while d < b:", "    while d <= b:"),
    (DAT, "        if d.weekday() < 5 and d not in hol:\n            n += 1", "        if d.weekday() < 5:\n            n += 1"),
    (DAT, "    out, k = [], 1", "    out, k = [], 0"),
    (DAT, "        if d >= start:\n            out.append(d)\n        k += 1", "        if d > start:\n            out.append(d)\n        k += 1"),
    (DAT, "        if d > end:\n            return out\n        if d >= start:", "        if d >= end:\n            return out\n        if d >= start:"),
    (DAT, "    for year in range(start.year, end.year + 1):", "    for year in range(start.year, end.year):"),
    (DAT, "        d = Date(year, month, min(day, month_end(year, month)))\n        if start <= d <= end:\n            out.append(d)\n    return out",
     "        d = Date(year, month, min(day, month_end(year, month)))\n        if start < d <= end:\n            out.append(d)\n    return out"),
    (DAT, "year, month = (year + 1, 1) if month == 12 else (year, month + 1)", "year, month = (year + 1, 1) if month >= 11 else (year, month + 1)"),
    (DAT, "e = add_months(first_start, (k + 1) * validity_months) - dt.timedelta(days=1)", "e = add_months(first_start, (k + 1) * validity_months)"),
    (DAT, "        if e >= start:\n            out.append((s, e))", "        if e > start:\n            out.append((s, e))"),
    (DAT, "return Date(year, d.month, min(d.day, month_end(year, d.month)))", "return Date(year, d.month, min(d.day, 28))"),
    # calendar rules
    (SCH, "target = dates.previous_working_day(statutory, holidays)", "target = statutory"),
    (SCH, "statutory, target, target - dt.timedelta(days=rule.alert_days),", "statutory, target, statutory - dt.timedelta(days=rule.alert_days),"),
    (SCH, "due = dates.deadline_before(expiry, rule.lead_n, rule.lead_unit)", "due = expiry"),
    (SCH, "horizon = dates.add_months(end, rule.validity_months)", "horizon = end"),
    (SCH, "            if asset.asset_type != rule.asset_type:", "            if False:"),
    (SCH, "        d = dates.deadline_after(anchor, rule.lead_n, rule.lead_unit)", "        d = dates.deadline_before(anchor, rule.lead_n, rule.lead_unit)"),
    (SCH, "return sorted(events, key=lambda e: (e.target_date, e.rule_id, e.asset_id))", "return sorted(events, key=lambda e: (e.rule_id, e.target_date, e.asset_id))"),
    # alert logic
    (SCH, '    if done:\n        return "DONE"', '    if False:\n        return "DONE"'),
    (SCH, "    if today > event.statutory_date:", "    if today >= event.statutory_date:"),
    (SCH, "    if today < event.alert_date:", "    if today <= event.alert_date:"),
    (SCH, "    if left <= window * escalate_share:", "    if left < window * escalate_share:"),
    (SCH, "    left = (event.target_date - today).days", "    left = (event.statutory_date - today).days"),
    (SCH, "return max(0, (today - event.statutory_date).days)", "return max(0, (today - event.target_date).days)"),
    # workload, clashes, overdue view
    (SCH, 'm = e.target_date.strftime("%Y-%m")', 'm = e.statutory_date.strftime("%Y-%m")'),
    (SCH, "mean = sum(hours) / len(hours) if hours else 0.0", "mean = sum(hours) / max(1, sum(1 for h in hours if h)) if hours else 0.0"),
    (SCH, 'return f"{y}-W{w:02d}"', 'return f"{d.year}-W{w:02d}"'),
    (SCH, "for w, h in sorted(hours.items()) if h > capacity_hours]", "for w, h in sorted(hours.items()) if h >= capacity_hours]"),
    (SCH, "        if n and len(ids) / n > max_share:", "        if n and len(ids) / n >= max_share:"),
    (SCH, 'down[(e.target_date, e.asset_type, zone.get(e.asset_id, ""))].add(e.asset_id)', 'down[(e.target_date, e.asset_type, "")].add(e.asset_id)'),
    (SCH, "        if e.out_of_service:", "        if True:"),
    (SCH, 'order = {s: i for i, s in enumerate(("OVERDUE", "ESCALATE", "DUE SOON"))}', 'order = {s: i for i, s in enumerate(("ESCALATE", "OVERDUE", "DUE SOON"))}'),
    (SCH, "return dt.datetime.combine(last, dt.time(23, 59, 59), tzinfo=occurred.tzinfo)", "return dt.datetime.combine(last, dt.time(0, 0, 0), tzinfo=occurred.tzinfo)"),
    # risk scoring
    (RSK, "return float(likelihood * consequence)\n", "return float(likelihood + consequence)\n"),
    (RSK, "return float(consequence * 10 + likelihood)", "return float(consequence + likelihood * 10)"),
    (RSK, '    if s <= cuts[0]:\n        return "Low"', '    if s < cuts[0]:\n        return "Low"'),
    (RSK, '    if s <= cuts[1]:\n        return "Medium"', '    if s < cuts[1]:\n        return "Medium"'),
    (RSK, '    if b == "Extreme" or consequence == 5:', '    if b == "Extreme":'),
    (RSK, 'return (-score(l, c, method), -c, -l, r["id"])', 'return (-score(l, c, method), -l, -c, r["id"])'),
    (RSK, "return (concordant - discordant) / (n * (n - 1) / 2)", "return (concordant - discordant) / (n * n / 2)"),
    (RSK, '"top_n_entered": sorted(set(order[:top_n]) - set(base[:top_n])),', '"top_n_entered": sorted(set(base[:top_n]) - set(order[:top_n])),'),
    (RSK, "moved = {rid: base.index(rid) - order.index(rid) for rid in base}", "moved = {rid: order.index(rid) - base.index(rid) for rid in base}"),
    (RSK, "keyed = s * 10_000 + c * 100 - np.arange(len(ids))", "keyed = s * 10_000 - np.arange(len(ids))"),
    (RSK, "in_top = (ranks <= top_n).mean(axis=0)", "in_top = (ranks < top_n).mean(axis=0)"),
    (RSK, "overload = np.maximum(np.asarray(week_load, dtype=float) / capacity - 1.0, 0.0)", "overload = np.asarray(week_load, dtype=float) / capacity - 1.0"),
    (RSK, "np.sqrt(ref_alert_days / alert) * (1.0", "(ref_alert_days / alert) * (1.0"),
    (RSK, "(1.0 + load_weight * overload), 1.0)", "(1.0 + load_weight * overload), 2.0)"),
    (RSK, "ceiling = (missed * fines).sum(axis=1)", "ceiling = missed.sum(axis=1) * fines.max()"),
    (RSK, '"p_at_least_one": round(float((n >= 1).mean()), 4),', '"p_at_least_one": round(float((n > 1).mean()), 4),'),
    # source access rules
    (SRC, "return SSO_WINDOW[0] <= now.hour < SSO_WINDOW[1]", "return SSO_WINDOW[0] <= now.hour <= SSO_WINDOW[1]"),
    (SRC, "now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(SGT)", "now = (now or dt.datetime.now(dt.timezone.utc))"),
    (SRC, "    if is_sso(url) and not sso_window_open():", "    if False:"),
    (SRC, "delay = SSO_DELAY_S if is_sso(url) else OTHER_DELAY_S", "delay = OTHER_DELAY_S"),
    (SRC, "    if host(url) in NO_SCRIPT_HOSTS:", "    if False:"),
    # register checks
    (REG, "missing = numbers(without_citations(row[field])) - known", "missing = set()"),
    (REG, 'return re.sub(CITATION, " ", text)', "return text"),
    (REG, 't = text.lower().replace(",", "")', "t = text.lower()"),
    (REG, 'if row["status"] == "VERIFIED" and not row["quote"].strip():', "if False:"),
    (REG, 'elif row["source_url"] != sso.provision_url(row["sso_path"], row["sso_provision"]):', "elif False:"),
    (REG, 'if r["applicability"] != "APPLIES" and not r["applicability_note"].strip():', "if False:"),
    (REG, 'if len(row["quote"]) > MAX_QUOTE.get(row["source_kind"], 0):', "if False:"),
    # workbook and its comparison
    (WBK, "return (d - EPOCH).days", "return (d - EPOCH).days + 1"),
    (WBK, "IF(Summary!$B$1>E{i},", "IF(Summary!$B$1>=E{i},"),
    (WBK, "IF(Summary!$B$1<G{i},", "IF(Summary!$B$1<=G{i},"),
    (WBK, """f'=IF({score_cell}<={cuts[0]},"Low",""", """f'=IF({score_cell}<{cuts[0]},"Low","""),
    (WBK, 'f\'=IF(OR(L{i}="Extreme",J{i}=5),', 'f\'=IF(OR(L{i}="Extreme",J{i}=6),'),
    (WBK, 'out[("CALENDAR", f"K{i}")] = s', 'out[("CALENDAR", f"K{i}")] = "DONE"'),
    (WBK, "        if not same:\n            wrong.append(", "        if False:\n            wrong.append("),
    (WBK, "        if key not in got:\n            missing.append(f\"{key[0]}!{key[1]}\")", "        if key not in got:\n            pass"),
    # pipeline helpers
    (PIP, "return max(figures) if figures else 0.0", "return min(figures) if figures else 0.0"),
    (PIP, "a.anchor_date - dt.timedelta(days=k * step_days)", "a.anchor_date + dt.timedelta(days=k * step_days)"),
    (PIP, "    while (y, m) <= (end.year, end.month):", "    while (y, m) < (end.year, end.month):"),
    # added in review (2026-11-24) after the first run: independent mutants written without looking at the tests
    (SCH, "    window = (event.target_date - event.alert_date).days", "    window = (event.statutory_date - event.alert_date).days"),
    (SCH, "        hours[iso_week(e.target_date)] += e.effort_hours", "        hours[iso_week(e.statutory_date)] += e.effort_hours"),
    (PIP, "end + dt.timedelta(days=1), dates.add_years(end, years))", "end, dates.add_years(end, years))"),
    (SRC, '    if is_sso(url) and (size == 0 or code != "200"):', "    if is_sso(url) and size == 0:"),
    (REG, '(row["status"] != "UNVERIFIED" or not row.get("note", "").strip()):', '(row["status"] != "UNVERIFIED" and not row.get("note", "").strip()):'),
    (WBK, "=COUNTIFS(Risk!$I$2:$I${n_rk + 1},$A{k},Risk!$J$2:$J${n_rk + 1},{col}$2)", "=COUNTIFS(Risk!$J$2:$J${n_rk + 1},$A{k},Risk!$I$2:$I${n_rk + 1},{col}$2)"),
    (RSK, "    probs = [p_shift, 1 - 2 * p_shift, p_shift]", "    probs = [2 * p_shift, 1 - 2 * p_shift, 0.0]"),
]

# what happened to the mutants added in review when they were first run, before tests were written for them
REVIEW = {"added_after_first_run": [84, 85, 86, 87, 88, 89, 90], "survived_when_first_run": [84, 85, 86, 90]}

# (mutant id, reason) for mutants no test can kill because they do not change behaviour
EQUIVALENT: list[tuple[int, str]] = []


def run_tests() -> bool:
    env = dict(os.environ, STATIONREG_MUTATION="1")       # tests/conftest.py then skips Hypothesis shrinking
    return subprocess.run(PYTEST, cwd=ROOT, capture_output=True, env=env).returncode == 0


def count_tests() -> int:
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"],
                         cwd=ROOT, capture_output=True, text=True).stdout
    m = re.search(r"(\d+) tests? collected", out)
    return int(m.group(1)) if m else 0


def main(argv: list[str]) -> int:
    key = argv[argv.index("--record") + 1] if "--record" in argv else "final"
    only = {int(x) for x in argv[argv.index("--only") + 1].split(",")} if "--only" in argv else None
    originals = {}
    for rel, old, _ in MUTANTS:
        text = (ROOT / rel).read_bytes().decode("utf-8")
        if text.count(old) != 1:
            print(f"pattern found {text.count(old)} times in {rel}: {old[:70]!r}")
            return 2
        originals[rel] = (ROOT / rel).read_bytes()
    if not run_tests():
        print("suite fails on unmutated code; aborting")
        return 2
    survivors = []
    try:
        for i, (rel, old, new) in enumerate(MUTANTS, 1):
            if only and i not in only:
                continue
            path = ROOT / rel
            src = originals[rel]
            try:
                path.write_bytes(src.decode("utf-8").replace(old, new).encode("utf-8"))
                killed = not run_tests()
            finally:
                path.write_bytes(src)
            print(f"mutant {i:2d} {'killed ' if killed else 'SURVIVED'} {rel}: {new.strip()[:70]}", flush=True)
            if not killed:
                survivors.append({"id": i, "file": rel, "original": old.strip(), "mutation": new.strip()})
    finally:
        for rel, src in originals.items():
            (ROOT / rel).write_bytes(src)
    if not run_tests():
        print("suite fails after restoring files; check the working tree")
        return 2
    if only:
        print(f"partial run: {len(survivors)} survivors among {sorted(only)}")
        return 1 if survivors else 0
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    data["n_mutants"] = len(MUTANTS)
    data["tests_collected"] = count_tests()
    data["equivalent"] = [{"id": i, "reason": r} for i, r in EQUIVALENT]
    data["files"] = sorted({rel for rel, _, _ in MUTANTS})
    data["review"] = REVIEW
    data[key] = {"total": len(MUTANTS), "killed": len(MUTANTS) - len(survivors), "survivors": survivors}
    if key != "ci":
        OUT.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{key}: killed {len(MUTANTS) - len(survivors)} / {len(MUTANTS)}")
    equivalent_ids = {i for i, _ in EQUIVALENT}
    real = [s for s in survivors if s["id"] not in equivalent_ids]
    return 1 if "--require-all" in argv and real else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
