"""Workbook formulas against the Python engine, including two tampering tests that must be detected."""
import datetime as dt

import pytest
from openpyxl import load_workbook

from stationreg import schedule as sc
from stationreg import workbook


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return workbook.build(tmp_path_factory.mktemp("wb") / "register.xlsx")


def test_serial_numbers():
    assert workbook.serial(dt.date(1900, 3, 1)) == 61
    assert workbook.serial(dt.date(2027, 6, 30)) == 46568
    assert workbook.serial(dt.date(2027, 7, 1)) - workbook.serial(dt.date(2027, 6, 30)) == 1


def test_every_formula_cell_matches_python(built):
    result = workbook.compare(built)
    assert result["n_mismatches"] == 0, result["mismatches"]
    assert result["n_missing"] == 0, result["missing"]
    assert result["n_formula_cells_compared"] == workbook.formula_cell_count(built)      # no formula is left unchecked
    assert result["n_formula_cells_compared"] > 500


def test_the_data_exercise_the_boundaries_the_formulas_depend_on():
    x = workbook.inputs()
    today, cuts = x["status_date"], x["cfg"]["band_cuts"]
    assert any(e.statutory_date == today for e in x["events"]), "no task due exactly on the status date"
    assert any(e.alert_date == today for e in x["events"]), "no task whose alert starts on the status date"
    assert any(e.target_date.month != (e.target_date + dt.timedelta(days=1)).month for e in x["events"]), "no month-end target"
    statuses = {sc.status(e, today, e.key in x["done"], x["cfg"]["escalate_share"]) for e in x["events"]}
    assert statuses == set(sc.STATUSES)
    scores = {r["residual_l"] * r["residual_c"] for r in x["risks"]} | {r["inherent_l"] * r["inherent_c"] for r in x["risks"]}
    assert cuts[0] in scores and cuts[1] in scores
    assert any(r["residual_c"] == 5 and r["residual_l"] * r["residual_c"] <= cuts[1] for r in x["risks"])


def test_a_changed_rating_in_the_workbook_is_detected(built, tmp_path):
    wb = load_workbook(built)
    wb["Risk"]["I2"] = wb["Risk"]["I2"].value + 2            # residual likelihood of the first risk
    path = tmp_path / "tampered.xlsx"
    wb.save(path)
    result = workbook.compare(path)
    cells = {m["cell"] for m in result["mismatches"]}
    assert "RISK!K2" in cells and result["n_mismatches"] >= 2


def test_a_changed_status_date_in_the_workbook_is_detected(built, tmp_path):
    wb = load_workbook(built)
    wb["Summary"]["B1"] = workbook.serial(workbook.inputs()["status_date"]) + 45
    path = tmp_path / "tampered.xlsx"
    wb.save(path)
    result = workbook.compare(path)
    n_tasks = len(workbook.inputs()["events"])
    assert result["n_mismatches"] > n_tasks               # every days-to-due cell, plus the statuses that flip
    assert all(m["cell"].startswith("CALENDAR!") for m in result["mismatches"])


def test_a_deleted_formula_is_reported_as_missing_or_wrong(built, tmp_path):
    wb = load_workbook(built)
    wb["Workload"]["C2"] = None
    path = tmp_path / "tampered.xlsx"
    wb.save(path)
    result = workbook.compare(path)
    assert result["n_missing"] + result["n_mismatches"] >= 1


@pytest.mark.golden
def test_committed_workbook_still_matches_python():
    result = workbook.compare(workbook.PATH)
    assert result["n_mismatches"] == 0 and result["n_missing"] == 0


def test_a_cell_absent_from_the_evaluation_is_reported_as_missing(monkeypatch):
    # added after mutation run 1 (mutant 80): the comparison must not skip a formula it cannot find
    want = workbook.expected()
    monkeypatch.setattr(workbook, "evaluate", lambda path=None: {k: v for k, v in want.items() if k != ("RISK", "G2")})
    result = workbook.compare()
    assert result["n_missing"] == 1 and result["missing"] == ["RISK!G2"] and result["n_mismatches"] == 0
