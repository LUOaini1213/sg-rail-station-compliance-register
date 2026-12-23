"""Calendar engine and alert logic on small hand-worked fixtures (no repository data needed)."""
import datetime as dt

import pytest
from hypothesis import given
from hypothesis import strategies as st

from stationreg import schedule as sc

D = dt.date
HOL = {D(2027, 1, 1), D(2027, 2, 8), D(2027, 3, 10), D(2027, 3, 26), D(2027, 5, 17), D(2027, 5, 20), D(2027, 8, 9)}
START, END = D(2027, 1, 1), D(2027, 12, 31)


def rule(**kw):
    base = dict(rule_id="R1", obligation_id="OB-001", asset_type="lift", task="t", rule_type="PERIODIC")
    base.update(kw)
    return sc.Rule(**base)


def test_periodic_rule_counts_from_the_asset_anchor():
    r = rule(interval_months=12, alert_days=60, effort_hours=4)
    assets = [sc.Asset("L1", "lift", "", D(2026, 5, 16)), sc.Asset("E1", "escalator", "", D(2026, 5, 16))]
    ev = sc.build_events([r], assets, HOL, START, END)
    assert [(e.asset_id, e.statutory_date, e.target_date, e.alert_date) for e in ev] == [
        ("L1", D(2027, 5, 16), D(2027, 5, 14), D(2027, 3, 15))]       # 16 May 2027 is a Sunday
    assert ev[0].effort_hours == 4 and ev[0].expiry_date is None
    assert ev[0].key == "R1|L1|2027-05-16"


def test_target_never_later_than_statutory_and_skips_holidays():
    r = rule(rule_type="FIXED_ANNUAL", month=5, day=17, asset_type="site")
    ev = sc.build_events([r], [sc.Asset("S", "site", "", D(2026, 1, 1))], HOL, START, END)
    assert ev[0].statutory_date == D(2027, 5, 17) and ev[0].target_date == D(2027, 5, 14)   # Monday holiday
    r2 = rule(rule_type="FIXED_ANNUAL", month=2, day=8, asset_type="site")
    ev2 = sc.build_events([r2], [sc.Asset("S", "site", "", D(2026, 1, 1))], HOL, START, END)
    assert ev2[0].target_date == D(2027, 2, 5)


def test_renewal_rule_dates_the_application_not_the_expiry():
    r = rule(rule_type="RENEWAL", validity_months=12, lead_n=2, lead_unit="months", alert_days=45)
    ev = sc.build_events([r], [sc.Asset("L1", "lift", "", D(2026, 4, 1))], HOL, START, END)
    assert [(e.statutory_date, e.expiry_date) for e in ev] == [(D(2027, 1, 31), D(2027, 3, 31))]
    assert ev[0].target_date == D(2027, 1, 29) and ev[0].alert_date == D(2026, 12, 15)
    # an application due inside the window for an expiry after the window is still found
    r36 = rule(rule_type="RENEWAL", validity_months=36, lead_n=2, lead_unit="months")
    ev36 = sc.build_events([r36], [sc.Asset("L1", "lift", "", D(2025, 2, 1))], HOL, START, END)
    assert [(e.statutory_date, e.expiry_date) for e in ev36] == [(D(2027, 11, 30), D(2028, 1, 31))]
    # lead time in days
    r14 = rule(rule_type="RENEWAL", validity_months=12, lead_n=14, lead_unit="days")
    ev14 = sc.build_events([r14], [sc.Asset("L1", "lift", "", D(2026, 4, 1))], HOL, START, END)
    assert ev14[0].statutory_date == D(2027, 3, 17)


def test_monthly_and_after_anchor_rules():
    m = rule(rule_type="MONTHLY_DAY", day=14, asset_type="tower")
    ev = sc.build_events([m], [sc.Asset("CT1", "tower", "", D(2026, 1, 1))], HOL, START, END)
    assert len(ev) == 12 and ev[1].statutory_date == D(2027, 2, 14) and ev[1].target_date == D(2027, 2, 12)
    a = rule(rule_type="AFTER_ANCHOR", lead_n=90, lead_unit="days", asset_type="site")
    ev = sc.build_events([a], [sc.Asset("S", "site", "", D(2026, 12, 1))], HOL, START, END)
    assert [e.statutory_date for e in ev] == [D(2027, 3, 1)]
    assert sc.build_events([a], [sc.Asset("S", "site", "", D(2026, 1, 1))], HOL, START, END) == []
    with pytest.raises(ValueError):
        sc.statutory_dates(rule(rule_type="NOPE"), D(2026, 1, 1), START, END)


def test_events_are_sorted_and_only_matching_asset_types_are_used():
    rules = [rule(rule_id="A", interval_months=6), rule(rule_id="B", rule_type="FIXED_ANNUAL", month=3, day=31)]
    assets = [sc.Asset("L2", "lift", "", D(2026, 9, 30)), sc.Asset("L1", "lift", "", D(2026, 9, 30)),
              sc.Asset("X", "other", "", D(2026, 9, 30))]
    ev = sc.build_events(rules, assets, HOL, START, END)
    assert [(e.rule_id, e.asset_id, e.target_date) for e in ev] == [
        ("A", "L1", D(2027, 3, 30)), ("A", "L2", D(2027, 3, 30)), ("B", "L1", D(2027, 3, 31)), ("B", "L2", D(2027, 3, 31)),
        ("A", "L1", D(2027, 9, 30)), ("A", "L2", D(2027, 9, 30))]


def make_event(statutory=D(2027, 6, 30), alert_days=30):
    target = statutory
    return sc.Event("R", "OB", "A1", "lift", "t", statutory, target, target - dt.timedelta(days=alert_days), 1.0, False)


def test_status_boundaries():
    e = make_event()                                  # alert 31 May, target and statutory 30 June
    assert sc.status(e, D(2027, 5, 30)) == "UPCOMING"
    assert sc.status(e, D(2027, 5, 31)) == "DUE SOON"
    assert sc.status(e, D(2027, 6, 19)) == "DUE SOON"         # 11 days left, a third of 30 is 10
    assert sc.status(e, D(2027, 6, 20)) == "ESCALATE"         # 10 days left
    assert sc.status(e, D(2027, 6, 30)) == "ESCALATE"
    assert sc.status(e, D(2027, 7, 1)) == "OVERDUE"
    assert sc.status(e, D(2027, 7, 1), done=True) == "DONE"
    assert sc.status(e, D(2027, 6, 19), escalate_share=0.5) == "ESCALATE"
    assert sc.days_overdue(e, D(2027, 7, 4)) == 4 and sc.days_overdue(e, D(2027, 6, 30)) == 0


def test_status_between_internal_target_and_statutory_date_is_escalate():
    e = sc.Event("R", "OB", "A1", "lift", "t", D(2027, 5, 16), D(2027, 5, 14), D(2027, 4, 14), 1.0, False)
    assert sc.status(e, D(2027, 5, 15)) == "ESCALATE" and sc.status(e, D(2027, 5, 16)) == "ESCALATE"
    assert sc.status(e, D(2027, 5, 17)) == "OVERDUE"


@given(st.dates(D(2026, 1, 1), D(2029, 12, 31)), st.integers(0, 400), st.integers(0, 4), st.dates(D(2025, 1, 1), D(2030, 12, 31)))
def test_status_is_monotone_in_time(statutory, alert_days, gap, today):
    target = statutory - dt.timedelta(days=gap)
    e = sc.Event("R", "OB", "A1", "lift", "t", statutory, target, target - dt.timedelta(days=alert_days), 1.0, False)
    rank = {"UPCOMING": 0, "DUE SOON": 1, "ESCALATE": 2, "OVERDUE": 3}
    s0, s1 = sc.status(e, today), sc.status(e, today + dt.timedelta(days=1))
    assert rank[s1] >= rank[s0]
    assert (s0 == "OVERDUE") == (today > statutory)
    assert (s0 == "UPCOMING") == (today < e.alert_date)
    assert sc.status(e, today, done=True) == "DONE"


def test_workload_peak_and_clashes():
    ev = [make_event(D(2027, 3, 1)), make_event(D(2027, 3, 2)), make_event(D(2027, 3, 31)), make_event(D(2027, 6, 30))]
    ev = [sc.Event(**{**e.__dict__, "effort_hours": h}) for e, h in zip(ev, (2.0, 3.0, 5.0, 2.0))]
    wl = sc.monthly_workload(ev)
    assert wl == {"2027-03": {"tasks": 3, "hours": 10.0}, "2027-06": {"tasks": 1, "hours": 2.0}}
    months = [f"2027-{m:02d}" for m in range(1, 13)]
    assert sc.peak_stats(wl, months) == {"peak_month": "2027-03", "peak_hours": 10.0, "mean_hours": 1.0, "peak_to_mean": 10.0}
    assert sc.peak_stats({}, months)["peak_to_mean"] == 0.0
    assert sc.iso_week(D(2027, 1, 1)) == "2026-W53" and sc.iso_week(D(2027, 3, 1)) == "2027-W09"
    assert sc.weekly_clashes(ev, 4.9) == [{"week": "2027-W09", "tasks": 2, "hours": 5.0}, {"week": "2027-W13", "tasks": 1, "hours": 5.0}]
    assert sc.weekly_clashes(ev, 5.0) == []


def test_out_of_service_clashes_by_zone():
    assets = [sc.Asset(f"L{i}", "lift", "", D(2026, 1, 1), "north" if i <= 2 else "south") for i in range(1, 5)]

    def ev(asset, day, oos=True):
        return sc.Event("R", "OB", asset, "lift", "t", day, day, day, 1.0, oos)
    events = [ev("L1", D(2027, 3, 1)), ev("L2", D(2027, 3, 1)), ev("L3", D(2027, 3, 1)), ev("L4", D(2027, 3, 2), oos=False),
              ev("L1", D(2027, 4, 1))]
    got = sc.out_of_service_clashes(events, assets, max_share=0.5)
    assert got == [{"date": "2027-03-01", "asset_type": "lift", "zone": "north", "out_of_service": 2, "of": 2, "assets": ["L1", "L2"]}]
    assert sc.out_of_service_clashes(events, assets, max_share=0.49)[-1]["date"] == "2027-04-01"
    assert len(sc.out_of_service_clashes(events, assets, max_share=0.49)) == 3


def test_overdue_view_orders_worst_first_and_drops_done_and_upcoming():
    a, b, c, d = (make_event(D(2027, 5, 31)), make_event(D(2027, 6, 30)), make_event(D(2027, 7, 15)), make_event(D(2027, 12, 31)))
    b = sc.Event(**{**b.__dict__, "asset_id": "A2"})
    c = sc.Event(**{**c.__dict__, "asset_id": "A3"})
    done = sc.Event(**{**a.__dict__, "asset_id": "A9"})
    view = sc.overdue_view([d, c, b, a, done], D(2027, 6, 25), {done.key})
    assert [(r["asset_id"], r["status"], r["days_overdue"], r["days_to_statutory"]) for r in view] == [
        ("A1", "OVERDUE", 25, -25), ("A2", "ESCALATE", 0, 5), ("A3", "DUE SOON", 0, 20)]
    assert view[0]["statutory_date"] == "2027-05-31" and view[0]["expiry_date"] == ""
    # the share from config.json must reach the view: with a zero share nothing before its target date escalates
    strict = sc.overdue_view([d, c, b, a, done], D(2027, 6, 25), {done.key}, escalate_share=0.0)
    assert [r["status"] for r in strict] == ["OVERDUE", "DUE SOON", "DUE SOON"]


def test_incident_deadline():
    t = dt.datetime(2027, 12, 31, 22, 30)
    assert sc.incident_deadline(t, 6, "hours") == dt.datetime(2028, 1, 1, 4, 30)
    assert sc.incident_deadline(t, 72, "hours") == dt.datetime(2028, 1, 3, 22, 30)
    assert sc.incident_deadline(t, 10, "days") == dt.datetime(2028, 1, 10, 23, 59, 59)
    assert sc.incident_deadline(t, 0, "days") == dt.datetime(2027, 12, 31, 23, 59, 59)
    with pytest.raises(ValueError):
        sc.incident_deadline(t, 1, "weeks")


def test_escalation_and_overdue_days_use_the_right_dates_when_target_and_statutory_differ():
    # added after mutation run 1 (mutants 34 and 35): statutory date Sunday 16 May, internal target Friday 14 May
    e = sc.Event("R", "OB", "A1", "lift", "t", D(2027, 5, 16), D(2027, 5, 14), D(2027, 4, 14), 1.0, False)
    assert sc.status(e, D(2027, 5, 3)) == "DUE SOON"          # 11 days to the target, a third of the 30-day window is 10
    assert sc.status(e, D(2027, 5, 4)) == "ESCALATE"          # 10 days to the target (12 to the statutory date)
    assert sc.days_overdue(e, D(2027, 5, 18)) == 2            # counted from the statutory date, not the target
    assert sc.days_overdue(e, D(2027, 5, 15)) == 0


def test_alert_window_and_weekly_load_follow_the_internal_target():
    # added in review (mutants 84 and 85): statutory date Sunday 16 May, target Friday 14 May, alert 14 April
    e = sc.Event("R", "OB", "A1", "lift", "t", D(2027, 5, 16), D(2027, 5, 14), D(2027, 4, 14), 5.0, False)
    assert sc.status(e, D(2027, 4, 28), escalate_share=0.5) == "DUE SOON"     # 16 days left; half the 30-day window is 15
    assert sc.status(e, D(2027, 4, 29), escalate_share=0.5) == "ESCALATE"
    # statutory date on a Monday holiday: the work lands in the week of the Friday before
    h = sc.Event("R", "OB", "A2", "lift", "t", D(2027, 2, 8), D(2027, 2, 5), D(2027, 1, 6), 5.0, False)
    assert sc.weekly_clashes([h], 4.0) == [{"week": "2027-W05", "tasks": 1, "hours": 5.0}]
