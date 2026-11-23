"""The committed tables run through the engine: hand-worked dates for named assets, and cross-checks."""
import datetime as dt
import json

import numpy as np
import pytest

from stationreg import pipeline, register, risk
from stationreg import schedule as sc

D = dt.date


@pytest.fixture(scope="module")
def ci():
    return pipeline.calendar_inputs()


def events_of(ci, rule_id, asset_id):
    return [e for e in ci["events"] if e.rule_id == rule_id and e.asset_id == asset_id]


def test_helpers_hand_worked():
    assert pipeline.max_fine("Fine not exceeding $20,000 or imprisonment not exceeding 12 months or both") == 20000.0
    assert pipeline.max_fine("Fine of up to $500,000 on first conviction and $1,000,000 for a repeat offender") == 1000000.0
    assert pipeline.max_fine("Not verified") == 0.0
    assert pipeline.month_list(D(2026, 11, 15), D(2027, 2, 1)) == ["2026-11", "2026-12", "2027-01", "2027-02"]
    assets = [sc.Asset("L1", "lift", "", D(2026, 9, 14)), sc.Asset("E1", "escalator", "", D(2026, 9, 14)),
              sc.Asset("L2", "lift", "", D(2026, 9, 14)), sc.Asset("L3", "lift", "", D(2026, 9, 21))]
    moved = pipeline.stagger(assets, 14)
    assert [a.anchor_date for a in moved] == [D(2026, 9, 14), D(2026, 9, 14), D(2026, 8, 31), D(2026, 8, 24)]
    assert [a.asset_id for a in moved] == ["L1", "E1", "L2", "L3"]


def test_every_rule_points_at_a_register_row_and_an_asset_type(ci):
    ids = {r["id"] for r in register.read(register.OBLIGATIONS)}
    types = {a.asset_type for a in ci["assets"]}
    assert len({r.rule_id for r in ci["rules"]}) == len(ci["rules"])
    for r in ci["rules"]:
        assert r.obligation_id in ids and r.asset_type in types, r.rule_id
        assert r.basis.startswith(("REAL", "UNVERIFIED", "ASSUMPTION")), r.rule_id
    status = {r["id"]: r["status"] for r in register.read(register.OBLIGATIONS)}
    for r in ci["rules"]:
        if r.basis.startswith("REAL"):
            assert status[r.obligation_id] == "VERIFIED", f"{r.rule_id} claims a REAL basis on an unverified row"


def test_lift_dates_hand_worked(ci):
    # L01: permit from 14 September 2026, valid 12 months, so it expires on 13 September 2027
    (renewal,) = events_of(ci, "C01", "L01")
    assert renewal.expiry_date == D(2027, 9, 13)
    assert renewal.statutory_date == D(2027, 8, 14) and renewal.target_date == D(2027, 8, 13)     # the 14th is a Saturday
    assert renewal.alert_date == D(2027, 5, 15)
    (test,) = events_of(ci, "C03", "L01")
    assert test.statutory_date == D(2027, 7, 15) == test.target_date and test.out_of_service
    monthly = events_of(ci, "C05", "L01")
    assert len(monthly) == 12 and monthly[0].statutory_date == D(2027, 1, 14) and monthly[1].target_date == D(2027, 2, 12)
    # L05 was commissioned a week later
    assert events_of(ci, "C01", "L05")[0].expiry_date == D(2027, 9, 20)


def test_fire_water_and_fixed_date_tasks_hand_worked(ci):
    (yearly,) = events_of(ci, "C08", "FC-01")
    assert yearly.statutory_date == D(2027, 10, 1) == yearly.target_date
    assert events_of(ci, "C07", "FC-01") == []                # the three-year certificate is not due for renewal in 2027
    (drill,) = events_of(ci, "C09", "SITE-01")
    assert drill.statutory_date == D(2027, 9, 1)
    (plan,) = events_of(ci, "C16", "SITE-01")
    assert plan.statutory_date == D(2027, 6, 30) == plan.target_date and plan.alert_date == D(2027, 5, 1)
    towers = events_of(ci, "C11", "CT-01")
    assert len(towers) == 12 and towers[1].statutory_date == D(2027, 2, 14) and towers[1].target_date == D(2027, 2, 12)
    assert towers[2].target_date == D(2027, 3, 12)            # 14 March 2027 is a Sunday
    (hoist,) = events_of(ci, "C13", "LE-02")
    assert hoist.statutory_date == D(2027, 7, 30) and hoist.alert_date == D(2027, 6, 30)


def test_calendar_totals_and_long_cycle_items(ci):
    out = json.loads((pipeline.RESULTS / "calendar.json").read_text(encoding="utf-8"))
    assert out["n_events"] == len(ci["events"]) == sum(out["events_by_rule"].values())
    assert out["events_by_rule"]["C05"] == 8 * 12 and out["events_by_rule"]["C06"] == 16 * 12 and out["events_by_rule"]["C11"] == 3 * 12
    assert sum(v["tasks"] for v in out["monthly_workload"].values()) == out["n_events"]
    assert sum(out["status_counts"].values()) == out["n_events"]
    long = {(r["rule_id"], r["asset_id"]): r["first_date_after_horizon"] for r in out["long_cycle"]}
    assert long[("C07", "FC-01")] == "2029-07-30"             # two months before the certificate expires on 30 September 2029
    assert long[("C17", "BLD-01")] == "2031-09-01" and long[("C18", "BLD-01")] == "2046-09-01"
    assert long[("C14", "PV-01")] == "2028-07-01"
    assert all(e.target_date <= e.statutory_date and e.alert_date <= e.target_date for e in ci["events"])
    assert all(sc.dates.is_working_day(e.target_date, ci["holidays"]) for e in ci["events"])


def test_bunching_and_what_staggering_changes(ci):
    out = json.loads((pipeline.RESULTS / "calendar.json").read_text(encoding="utf-8"))
    assert out["peak"]["peak_month"] == "2027-07" and out["peak"]["peak_to_mean"] > 3
    clash = [c for c in out["out_of_service_clashes"] if c["date"] == "2027-07-15" and c["asset_type"] == "lift"]
    assert {c["zone"]: (c["out_of_service"], c["of"]) for c in clash} == {"street to concourse": (2, 2), "concourse to platform (north)": (2, 3)}
    assert out["staggered"]["out_of_service_clashes"] == 0 and out["staggered"]["weeks_over_capacity"] == 0
    assert out["staggered"]["peak"]["peak_to_mean"] < out["peak"]["peak_to_mean"] / 2


def test_open_items_match_the_synthetic_log(ci):
    out = json.loads((pipeline.RESULTS / "calendar.json").read_text(encoding="utf-8"))
    overdue = [(r["rule_id"], r["asset_id"], r["days_overdue"]) for r in out["open_items"] if r["status"] == "OVERDUE"]
    assert overdue == [("C05", "L03", 16), ("C06", "E07", 16), ("C11", "CT-02", 16)]
    plan = next(r for r in out["open_items"] if r["rule_id"] == "C16")
    assert plan["status"] == "ESCALATE" and plan["days_to_statutory"] == 0
    done = pipeline.load_done(pipeline.DATA / "completion_log_synthetic.csv")
    assert done <= {e.key for e in ci["events"]} and len(done) == out["status_counts"]["DONE"]


def test_risk_register_is_consistent_with_its_scales():
    cfg = pipeline.config()
    risks = risk.load_risks(pipeline.DATA / "risks.csv")
    domains = {r["domain"] for r in register.read(register.OBLIGATIONS)}
    for r in risks:
        assert r["residual_l"] <= r["inherent_l"] and r["residual_c"] <= r["inherent_c"], r["id"]
        assert r["controls"].strip() and r["owner_role"].strip() and r["kri"].strip() and r["kri_amber"] and r["kri_red"]
        for d in r["linked_domains"].split(";"):
            assert d.strip() in domains, f"{r['id']} links to unknown domain {d!r}"
        assert not any(ch.isdigit() for ch in r["owner_role"])        # roles, not names or staff numbers
    out = json.loads((pipeline.RESULTS / "risk.json").read_text(encoding="utf-8"))
    by_id = {r["id"]: r for r in out["rows"]}
    assert out["ranking_residual"][:2] == ["R08", "R21"] and by_id["R08"]["residual_band"] == "High"
    senior = {r["id"] for r in risks if r["residual_c"] == 5 or r["residual_l"] * r["residual_c"] > cfg["band_cuts"][2]}
    assert set(out["escalated_to_senior_management"]) == senior == {"R02", "R04", "R13"}
    assert by_id["R02"]["residual_band"] == "Medium"          # the override, not the band, sends it upwards
    cf = out["method_sensitivity"]["methods"]["consequence_first"]
    assert cf["order"][:3] == ["R02", "R04", "R13"] and cf["kendall_tau"] < 0.6
    assert out["method_sensitivity"]["methods"]["consequence_squared"]["top_n_left"] == ["R05"]
    share = out["rating_perturbation"]["share_in_top_n"]
    assert share["R08"] > 0.7 and abs(sum(share.values()) - cfg["top_n"]) < 1e-3


def test_montecarlo_scenarios_are_ordered_and_reproducible(ci):
    out = json.loads((pipeline.RESULTS / "montecarlo.json").read_text(encoding="utf-8"))
    base, longer, stag = out["baseline"], out["longer_alerts"], out["staggered_anchors"]
    assert longer["expected_misses"] < stag["expected_misses"] < base["expected_misses"]
    assert abs(base["mean_misses"] - base["expected_misses"]) < 0.05
    assert base["n_tasks"] == len(ci["events"]) and base["n_tasks_with_fine_figure"] == 24      # the permit renewals
    # doubling every alert window divides each chance by the square root of two
    assert longer["expected_misses"] == pytest.approx(base["expected_misses"] / np.sqrt(2), rel=1e-3)
    top = next(iter(base["expected_misses_by_obligation"]))
    row = {r["id"]: r for r in register.read(register.OBLIGATIONS)}[top]
    assert row["domain"] == "Lifts and escalators"            # monthly checks on 24 units dominate the count


def test_long_cycle_starts_the_day_after_the_horizon():
    # added in review (mutant 86): a task due on the last day of the horizon belongs to the horizon
    rule = sc.Rule("X", "OB-001", "site", "year-end return", "FIXED_ANNUAL", month=12, day=31)
    assets = [sc.Asset("S", "site", "", D(2026, 1, 1)), sc.Asset("L", "lift", "", D(2026, 1, 1))]
    out = pipeline.long_cycle([rule], assets, D(2027, 12, 31))
    assert [(r["asset_id"], r["first_date_after_horizon"]) for r in out] == [("S", "2028-12-31")]
