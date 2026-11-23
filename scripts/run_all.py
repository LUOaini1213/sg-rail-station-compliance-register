"""Re-run every analysis offline from the committed tables, rebuild the workbook and record the comparison.

Usage: python scripts/run_all.py
No network is used. Source checking (scripts/verify_register.py) is a separate, online step.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from stationreg import pipeline, workbook  # noqa: E402


def main() -> int:
    out = pipeline.run_all()
    problems = out["register"]["validation_problems"]
    path = workbook.build()
    comparison = workbook.compare(path)
    comparison["n_formula_cells"] = workbook.formula_cell_count(path)
    pipeline.write_json("workbook.json", comparison)
    print(json.dumps({
        "obligations": out["register"]["n_obligations"], "by_status": out["register"]["by_status"],
        "validation_problems": len(problems), "dated_tasks": out["calendar"]["n_events"],
        "status_counts": out["calendar"]["status_counts"], "risks": out["risk"]["n_risks"],
        "p_at_least_one_miss": out["montecarlo"]["baseline"]["p_at_least_one"],
        "workbook_cells_compared": comparison["n_formula_cells_compared"], "workbook_mismatches": comparison["n_mismatches"],
    }, indent=1))
    for p in problems:
        print("PROBLEM", p)
    return 1 if problems or comparison["n_mismatches"] or comparison["n_missing"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
