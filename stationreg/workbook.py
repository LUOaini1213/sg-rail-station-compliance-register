"""Excel workbook with live formulas, and the Python values those formulas must reproduce.

Sheets: ReadMe, Summary (inputs and counts), Register, Calendar (status formulas driven by the status
date on Summary), Workload (monthly counts and hours), Risk (scores, bands, escalation) and Matrix
(5 x 5 heat map with conditional formatting). tests/test_workbook.py evaluates every formula with the
`formulas` package and compares it with `expected()`.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import pipeline, register, risk
from . import schedule as sc

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "results" / "station_compliance_register.xlsx"
EPOCH = dt.date(1899, 12, 30)
FILL = {"Low": "C6E0B4", "Medium": "FFE699", "High": "F4B183", "Extreme": "FF7C80"}
STATUS_FILL = {"OVERDUE": "FF7C80", "ESCALATE": "F4B183", "DUE SOON": "FFE699", "DONE": "C6E0B4"}
README = [
    "Station compliance register: study workbook",
    "Personal portfolio project on public information, built with AI assistance. Independent: not affiliated with or",
    "endorsed by the Land Transport Authority, any operator or any regulator. Not legal advice and not the register of",
    "any real station. The asset list, completion log, effort hours and alert windows are SYNTHETIC or ASSUMED;",
    "risk ratings are the author's judgement. Legislation quoted in the Register sheet is subject to the copyright of",
    "the Singapore Government and is reproduced with the permission of the Attorney-General's Chambers under the",
    "Singapore Statutes Online Terms of Use; check Singapore Statutes Online for the latest version.",
    "Change the status date on the Summary sheet and every status, count and chart input recalculates.",
]


def serial(d: dt.date) -> int:
    """Excel serial number of a date (1900 date system)."""
    return (d - EPOCH).days


def _header(ws, cols: list[str]) -> None:
    for j, name in enumerate(cols, 1):
        c = ws.cell(row=1, column=j, value=name)
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", start_color="D9E1F2")
        c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"


def inputs() -> dict:
    ci = pipeline.calendar_inputs()
    cfg = ci["cfg"]
    obligations, evidence, watch = register.load()
    done = pipeline.load_done(pipeline.DATA / "completion_log_synthetic.csv")
    risks = risk.load_risks(pipeline.DATA / "risks.csv")
    months = pipeline.month_list(ci["start"], ci["end"])
    return {"cfg": cfg, "events": ci["events"], "obligations": obligations, "watch": watch, "done": done,
            "risks": risks, "months": months, "status_date": sc.parse_date(cfg["status_date"])}


REG_COLS = ["id", "domain", "instrument", "provision", "regulator", "obligation_type", "obligation", "duty_holder",
            "frequency", "lead_time", "penalty", "applicability", "applicability_note", "status", "source_url",
            "accessed", "quote"]
CAL_COLS = ["rule_id", "obligation_id", "asset_id", "task", "statutory_date", "target_date", "alert_date",
            "effort_hours", "done", "days_to_statutory", "status", "month_key"]
RISK_COLS = ["id", "category", "title", "owner_role", "inherent_l", "inherent_c", "inherent_score", "inherent_band",
             "residual_l", "residual_c", "residual_score", "residual_band", "escalation", "controls", "kri"]


def band_formula(score_cell: str, cuts: tuple[int, int, int]) -> str:
    return (f'=IF({score_cell}<={cuts[0]},"Low",IF({score_cell}<={cuts[1]},"Medium",'
            f'IF({score_cell}<={cuts[2]},"High","Extreme")))')


def build(path: Path = PATH) -> Path:
    x = inputs()
    cfg, events, cuts = x["cfg"], x["events"], tuple(x["cfg"]["band_cuts"])
    wb = Workbook()
    ws = wb.active
    ws.title = "ReadMe"
    for i, line in enumerate(README, 1):
        ws.cell(row=i, column=1, value=line).font = Font(bold=(i == 1))
    ws.column_dimensions["A"].width = 120

    # Summary: inputs first, formulas below
    sm = wb.create_sheet("Summary")
    n_ob, n_ev, n_rk = len(x["obligations"]), len(events), len(x["risks"])
    sm["A1"], sm["B1"] = "Status date (input)", serial(x["status_date"])
    sm["B1"].number_format = "yyyy-mm-dd"
    sm["A2"], sm["B2"] = "Escalate when this share of the alert window is left (input)", cfg["escalate_share"]
    sm["A4"] = "Register"
    reg_rng = f"Register!$N$2:$N${n_ob + 1}"
    app_rng = f"Register!$L$2:$L${n_ob + 1}"
    rows = [("Obligations", f"=COUNTA(Register!$A$2:$A${n_ob + 1})"),
            ("VERIFIED", f'=COUNTIF({reg_rng},"VERIFIED")'), ("UNVERIFIED", f'=COUNTIF({reg_rng},"UNVERIFIED")'),
            ("APPLIES", f'=COUNTIF({app_rng},"APPLIES")'), ("LIKELY", f'=COUNTIF({app_rng},"LIKELY")'),
            ("DEPENDS ON FACTS", f'=COUNTIF({app_rng},"DEPENDS ON FACTS")')]
    for i, (label, f) in enumerate(rows, 5):
        sm.cell(row=i, column=1, value=label)
        sm.cell(row=i, column=2, value=f)
    sm["A12"] = "Calendar (SYNTHETIC assets) on the status date"
    st_rng = f"Calendar!$K$2:$K${n_ev + 1}"
    for i, s in enumerate(sc.STATUSES, 13):
        sm.cell(row=i, column=1, value=s)
        sm.cell(row=i, column=2, value=f'=COUNTIF({st_rng},"{s}")')
    sm["A18"], sm["B18"] = "Dated tasks", f"=COUNTA(Calendar!$A$2:$A${n_ev + 1})"
    sm["A20"] = "Risk register (author's judgement)"
    rb_rng = f"Risk!$L$2:$L${n_rk + 1}"
    for i, b in enumerate(risk.BANDS, 21):
        sm.cell(row=i, column=1, value=f"Residual {b}")
        sm.cell(row=i, column=2, value=f'=COUNTIF({rb_rng},"{b}")')
    sm["A25"], sm["B25"] = "Highest residual score", f"=MAX(Risk!$K$2:$K${n_rk + 1})"
    sm["A26"], sm["B26"] = "Highest inherent score", f"=MAX(Risk!$G$2:$G${n_rk + 1})"
    sm.column_dimensions["A"].width = 62
    sm.column_dimensions["B"].width = 14

    # Register: values only
    rg = wb.create_sheet("Register")
    _header(rg, REG_COLS)
    for i, r in enumerate(x["obligations"], 2):
        for j, k in enumerate(REG_COLS, 1):
            rg.cell(row=i, column=j, value=r[k])
    for j, width in enumerate((9, 18, 34, 12, 10, 14, 50, 24, 22, 22, 28, 16, 36, 12, 40, 11, 70), 1):
        rg.column_dimensions[get_column_letter(j)].width = width

    # Calendar: dates as serial numbers, status by formula
    cal = wb.create_sheet("Calendar")
    _header(cal, CAL_COLS)
    for i, e in enumerate(events, 2):
        vals = [e.rule_id, e.obligation_id, e.asset_id, e.task, serial(e.statutory_date), serial(e.target_date),
                serial(e.alert_date), e.effort_hours, "Y" if e.key in x["done"] else "N"]
        for j, v in enumerate(vals, 1):
            cal.cell(row=i, column=j, value=v)
        for col in "EFG":
            cal[f"{col}{i}"].number_format = "yyyy-mm-dd"
        cal[f"J{i}"] = f"=E{i}-Summary!$B$1"
        cal[f"K{i}"] = (f'=IF(I{i}="Y","DONE",IF(Summary!$B$1>E{i},"OVERDUE",IF(Summary!$B$1<G{i},"UPCOMING",'
                        f'IF(F{i}-Summary!$B$1<=(F{i}-G{i})*Summary!$B$2,"ESCALATE","DUE SOON"))))')
        cal[f"L{i}"] = f"=YEAR(F{i})*100+MONTH(F{i})"
    for label, colour in STATUS_FILL.items():
        cal.conditional_formatting.add(f"K2:K{n_ev + 1}", CellIsRule(operator="equal", formula=[f'"{label}"'],
                                                                     fill=PatternFill("solid", start_color=colour, end_color=colour)))
    for j, width in enumerate((8, 9, 9, 48, 12, 12, 12, 8, 6, 10, 11, 9), 1):
        cal.column_dimensions[get_column_letter(j)].width = width

    # Workload by month of the internal target date
    wl = wb.create_sheet("Workload")
    _header(wl, ["month_key", "tasks", "hours"])
    for i, m in enumerate(x["months"], 2):
        wl.cell(row=i, column=1, value=int(m.replace("-", "")))
        wl.cell(row=i, column=2, value=f"=COUNTIF(Calendar!$L$2:$L${n_ev + 1},A{i})")
        wl.cell(row=i, column=3, value=f"=SUMIF(Calendar!$L$2:$L${n_ev + 1},A{i},Calendar!$H$2:$H${n_ev + 1})")
    last = len(x["months"]) + 1
    wl[f"A{last + 2}"], wl[f"C{last + 2}"] = "Peak hours", f"=MAX(C2:C{last})"
    wl[f"A{last + 3}"], wl[f"C{last + 3}"] = "Mean hours", f"=AVERAGE(C2:C{last})"
    wl[f"A{last + 4}"], wl[f"C{last + 4}"] = "Peak to mean", f"=C{last + 2}/C{last + 3}"

    # Risk: ratings are inputs, scores and bands are formulas
    rk = wb.create_sheet("Risk")
    _header(rk, RISK_COLS)
    for i, r in enumerate(x["risks"], 2):
        vals = {"A": r["id"], "B": r["category"], "C": r["title"], "D": r["owner_role"], "E": r["inherent_l"],
                "F": r["inherent_c"], "I": r["residual_l"], "J": r["residual_c"], "N": r["controls"], "O": r["kri"]}
        for col, v in vals.items():
            rk[f"{col}{i}"] = v
        rk[f"G{i}"], rk[f"K{i}"] = f"=E{i}*F{i}", f"=I{i}*J{i}"
        rk[f"H{i}"], rk[f"L{i}"] = band_formula(f"G{i}", cuts), band_formula(f"K{i}", cuts)
        rk[f"M{i}"] = (f'=IF(OR(L{i}="Extreme",J{i}=5),"Senior management, at once",IF(L{i}="High",'
                       f'"Head of division, within the month",IF(L{i}="Medium","Risk owner, quarterly review",'
                       f'"Risk owner, annual review")))')
    for col in ("H", "L"):
        for label, colour in FILL.items():
            rk.conditional_formatting.add(f"{col}2:{col}{n_rk + 1}", CellIsRule(
                operator="equal", formula=[f'"{label}"'], fill=PatternFill("solid", start_color=colour, end_color=colour)))
    for j, width in enumerate((7, 16, 52, 26, 6, 6, 7, 10, 6, 6, 7, 10, 34, 60, 50), 1):
        rk.column_dimensions[get_column_letter(j)].width = width

    # Matrix: residual ratings, likelihood down the side (5 at the top), consequence across
    mx = wb.create_sheet("Matrix")
    mx["A1"] = "Residual risks by likelihood (rows) and consequence (columns)"
    for c in range(1, 6):
        mx.cell(row=2, column=c + 1, value=c).font = Font(bold=True)
    for k, l in enumerate(range(5, 0, -1), 3):
        mx.cell(row=k, column=1, value=l).font = Font(bold=True)
        for c in range(1, 6):
            col = get_column_letter(c + 1)
            mx.cell(row=k, column=c + 1, value=f"=COUNTIFS(Risk!$I$2:$I${n_rk + 1},$A{k},Risk!$J$2:$J${n_rk + 1},{col}$2)")
    rules = (("Extreme", f"$A3*B$2>{cuts[2]}"), ("High", f"AND($A3*B$2>{cuts[1]},$A3*B$2<={cuts[2]})"),
             ("Medium", f"AND($A3*B$2>{cuts[0]},$A3*B$2<={cuts[1]})"), ("Low", f"$A3*B$2<={cuts[0]}"))
    for label, f in rules:
        mx.conditional_formatting.add("B3:F7", FormulaRule(formula=[f], fill=PatternFill(
            "solid", start_color=FILL[label], end_color=FILL[label])))
    path.parent.mkdir(exist_ok=True)
    wb.save(path)
    return path


def expected() -> dict:
    """The value every formula cell must show, computed by the Python engine: {(SHEET, cell): value}."""
    x = inputs()
    cfg, events, cuts, today = x["cfg"], x["events"], tuple(x["cfg"]["band_cuts"]), x["status_date"]
    out: dict = {}
    count = {s: 0 for s in sc.STATUSES}
    for i, e in enumerate(events, 2):
        s = sc.status(e, today, e.key in x["done"], cfg["escalate_share"])
        count[s] += 1
        out[("CALENDAR", f"J{i}")] = (e.statutory_date - today).days
        out[("CALENDAR", f"K{i}")] = s
        out[("CALENDAR", f"L{i}")] = e.target_date.year * 100 + e.target_date.month
    workload = sc.monthly_workload(events)
    hours = []
    for i, m in enumerate(x["months"], 2):
        w = workload.get(m, {"tasks": 0, "hours": 0.0})
        out[("WORKLOAD", f"B{i}")], out[("WORKLOAD", f"C{i}")] = w["tasks"], w["hours"]
        hours.append(w["hours"])
    last = len(x["months"]) + 1
    out[("WORKLOAD", f"C{last + 2}")] = max(hours)
    out[("WORKLOAD", f"C{last + 3}")] = sum(hours) / len(hours)
    out[("WORKLOAD", f"C{last + 4}")] = max(hours) / (sum(hours) / len(hours))
    grid = {(l, c): 0 for l in range(1, 6) for c in range(1, 6)}
    bands = {b: 0 for b in risk.BANDS}
    for i, r in enumerate(x["risks"], 2):
        out[("RISK", f"G{i}")] = r["inherent_l"] * r["inherent_c"]
        out[("RISK", f"K{i}")] = r["residual_l"] * r["residual_c"]
        out[("RISK", f"H{i}")] = risk.band(r["inherent_l"], r["inherent_c"], cuts)
        out[("RISK", f"L{i}")] = risk.band(r["residual_l"], r["residual_c"], cuts)
        out[("RISK", f"M{i}")] = risk.escalation(r["residual_l"], r["residual_c"], cuts)
        grid[(r["residual_l"], r["residual_c"])] += 1
        bands[risk.band(r["residual_l"], r["residual_c"], cuts)] += 1
    for k, l in enumerate(range(5, 0, -1), 3):
        for c in range(1, 6):
            out[("MATRIX", f"{get_column_letter(c + 1)}{k}")] = grid[(l, c)]
    ob = x["obligations"]
    for i, (key, val) in enumerate((("n", len(ob)), ("status", "VERIFIED"), ("status", "UNVERIFIED"),
                                    ("applicability", "APPLIES"), ("applicability", "LIKELY"),
                                    ("applicability", "DEPENDS ON FACTS")), 5):
        out[("SUMMARY", f"B{i}")] = val if key == "n" else sum(r[key] == val for r in ob)
    for i, s in enumerate(sc.STATUSES, 13):
        out[("SUMMARY", f"B{i}")] = count[s]
    out[("SUMMARY", "B18")] = len(events)
    for i, b in enumerate(risk.BANDS, 21):
        out[("SUMMARY", f"B{i}")] = bands[b]
    out[("SUMMARY", "B25")] = max(r["residual_l"] * r["residual_c"] for r in x["risks"])
    out[("SUMMARY", "B26")] = max(r["inherent_l"] * r["inherent_c"] for r in x["risks"])
    return out


def evaluate(path: Path = PATH) -> dict:
    """Evaluate every formula with the `formulas` package. Returns {(SHEET, cell): value}."""
    import formulas

    model = formulas.ExcelModel().loads(str(path)).finish()
    sol = model.calculate()
    out = {}
    for key, rng in sol.items():
        try:
            sheet, cell = str(key).rsplit("!", 1)
        except ValueError:
            continue
        if ":" in cell:
            continue
        sheet = sheet.strip("'").split("]")[-1].upper()
        val = rng.value[0, 0] if hasattr(rng, "value") else rng
        out[(sheet, cell.replace("$", ""))] = val
    return out


def compare(path: Path = PATH, tol: float = 1e-9) -> dict:
    """Compare every expected value with the evaluated workbook; returns counts and the mismatches."""
    want, got = expected(), evaluate(path)
    wrong, missing = [], []
    for key, w in want.items():
        if key not in got:
            missing.append(f"{key[0]}!{key[1]}")
            continue
        g = got[key]
        if isinstance(w, (int, float)):
            try:
                same = abs(float(g) - float(w)) <= tol * max(1.0, abs(float(w)))
            except (TypeError, ValueError):          # an empty or text cell where a number is expected
                same = False
        else:
            same = str(g) == str(w)
        if not same:
            wrong.append({"cell": f"{key[0]}!{key[1]}", "workbook": str(g), "python": str(w)})
    return {"n_formula_cells_compared": len(want), "n_mismatches": len(wrong), "n_missing": len(missing),
            "mismatches": wrong[:20], "missing": missing[:20]}


def formula_cell_count(path: Path = PATH) -> int:
    from openpyxl import load_workbook
    wb = load_workbook(path)
    return sum(1 for ws in wb for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("="))
