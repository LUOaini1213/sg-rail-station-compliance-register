"""Every number and table that the document templates use, computed from data/ and results/."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from scripts import build_docs as bd
from stationreg import register

ROOT = Path(__file__).resolve().parent.parent
DATA, RESULTS, DOCS = ROOT / "data", ROOT / "results", ROOT / "docs"

SSO_NOTICE = ("Legislation quoted here is subject to the copyright of the Singapore Government and is reproduced with the "
              "permission of the Attorney-General's Chambers under the Terms of Use of Singapore Statutes Online (SSO). "
              "Check [SSO](https://sso.agc.gov.sg/) for the latest version; the text there is itself unofficial, and nothing "
              "here suggests that the Attorney-General's Chambers is associated with or endorses this project.")
NOTE = ("> Study of public law and guidance for a stylised rail station: a personal portfolio project built with AI assistance. "
        "It is independent, not affiliated with or endorsed by the Land Transport Authority (LTA), any operator or any regulator, "
        "uses no non-public information, is not legal advice and is not the register of any real station.")
PROVENANCE = [
    ("`data/obligations.csv`", "REAL where VERIFIED", "Obligations with a quotation from the cited source; the applicability label and note are the author's reading. UNVERIFIED rows are pointers with no quotation"),
    ("`data/evidence.csv`", "REAL", "Extra quotations supporting one field of an obligation (penalty, lead time, frequency, duty-holder, applicability)"),
    ("`data/regulatory_watch.csv`", "REAL", "Changes in the last two years, each with a quotation"),
    ("`data/sso_version_history.csv`", "REAL", "Version dates since 24 November 2024, transcribed from the timeline on each SSO page that was opened"),
    ("`data/checklist_fire_certificate.csv`", "REAL", "Checklist items, each tied to a quotation from SCDF's page or circular"),
    ("`data/public_holidays.csv`", "REAL", "Ministry of Manpower list for 2026 and 2027; Mondays after a Sunday holiday are added as non-working days"),
    ("`data/sources_manifest.csv`", "DERIVED", "URL, size and SHA-256 of each source as checked; sources themselves are not committed"),
    ("`data/terms_of_use.csv`", "REAL", "What each site's terms say about reuse, and how this repository handled it"),
    ("`data/assets_synthetic.csv`", "SYNTHETIC", "Invented asset list for a stylised station: 8 lifts, 16 escalators, cooling towers and so on, with invented dates"),
    ("`data/completion_log_synthetic.csv`", "SYNTHETIC", "Invented record of which tasks were done by the status date, with four left open on purpose"),
    ("`data/calendar_rules.csv`", "DERIVED and ASSUMPTION", "One rule per dated duty. The `basis` column says which numbers are quoted (REAL), which rest on an UNVERIFIED row and which are ASSUMPTIONS (alert windows, effort hours, lodging margins)"),
    ("`data/config.json`", "ASSUMPTION", "Horizon, status date, weekly capacity, escalation share, band cut-offs, simulation settings"),
    ("`data/risk_scales.json`", "ASSUMPTION", "Likelihood and consequence scales, bands and escalation rules written for this study"),
    ("`data/risks.csv`", "ILLUSTRATIVE", "Risk register: every rating, control, owner role and indicator is the author's judgement, not an assessment of a real station"),
]


def load(name: str, default=None):
    f = RESULTS / name
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else default


def month_name(key: str) -> str:
    return f"{bd.MONTHS[int(key[5:]) - 1]} {key[:4]}"


def build() -> tuple[dict, dict]:
    obligations, evidence, watch = register.load()
    reg, cal, rk, mc = load("register.json"), load("calendar.json"), load("risk.json"), load("montecarlo.json")
    src, wb = load("source_check.json"), load("workbook.json")
    mut = load("mutation.json", {})
    checklist = bd.read_csv(DATA / "checklist_fire_certificate.csv")
    history = bd.read_csv(DATA / "sso_version_history.csv")
    risks = bd.read_csv(DATA / "risks.csv")
    scales = json.loads((DATA / "risk_scales.json").read_text(encoding="utf-8"))
    cfg = json.loads((DATA / "config.json").read_text(encoding="utf-8"))
    rules = bd.read_csv(DATA / "calendar_rules.csv")
    terms = bd.read_csv(DATA / "terms_of_use.csv")
    manifest = bd.read_csv(DATA / "sources_manifest.csv")
    by_id = {r["id"]: r for r in obligations}
    rrow = {r["id"]: r for r in rk["rows"]}
    kinds = Counter(r["source_kind"] for r in obligations)
    appl = reg["by_applicability"]
    domains = list(dict.fromkeys(r["domain"] for r in obligations))
    dom_rows = []
    for d in domains:
        rows = [r for r in obligations if r["domain"] == d]
        dom_rows.append([d, len(rows), sum(r["status"] == "VERIFIED" for r in rows), sum(r["status"] == "UNVERIFIED" for r in rows),
                         ", ".join(sorted({r["regulator"] for r in rows}))])
    unverified = [[r["id"], r["domain"], r["instrument"], r["note"]] for r in obligations if r["status"] == "UNVERIFIED"]
    conflicts = [f"{x['id']}: {x['note']}" for x in list(obligations) + list(watch) + checklist if "CONFLICT" in x.get("note", "")]
    peak, stag = cal["peak"], cal["staggered"]
    lifts = [c for c in cal["out_of_service_clashes"] if c["asset_type"] == "lift"]
    worst = max(cal["out_of_service_clashes"], key=lambda c: (c["out_of_service"] / c["of"], c["out_of_service"]))
    def grouped(items: list[dict]) -> list[dict]:
        """One line per task, date and status, with the assets it covers."""
        out: dict = {}
        for r in items:
            out.setdefault((r["status"], r["task"], r["statutory_date"], r["obligation_id"], r["days_to_statutory"]), []).append(r["asset_id"])
        return [{"status": k[0], "task": k[1], "statutory_date": k[2], "obligation_id": k[3], "days": k[4],
                 "assets": (ids[0] if len(ids) == 1 else f"{len(ids)} units: {', '.join(ids)}")} for k, ids in out.items()]
    groups = grouped(cal["open_items"])
    upcoming = [g for g in groups if g["status"] != "OVERDUE"][:8]
    open_rows = [[g["status"], g["task"], g["assets"], bd.nice_date(g["statutory_date"]), g["obligation_id"]] for g in groups[:10]]
    sens = rk["method_sensitivity"]["methods"]
    pert = rk["rating_perturbation"]
    top = rk["ranking_residual"][:rk["top_n"]]
    cut = rrow[top[-1]]["residual"]                      # rating of the last risk above the cut, and who shares it
    tied = [i for i in rk["ranking_residual"] if rrow[i]["residual"] == cut]
    tied_in, tied_out = [i for i in tied if i in top], [i for i in tied if i not in top]
    tie_note = "" if not tied_out else (
        f"{', '.join(tied_out)} carry the same residual rating ({cut[0]} x {cut[1]}) as {' and '.join(tied_in)} and fall below the "
        f"cut only because the last tie-break is the ID, so the last {len(tied_in)} of these {len(top)} places are shared by {len(tied)} risks.")
    watch_sorted = sorted(watch, key=lambda w: w["effective_date"] or "9999", reverse=True)
    first, final = mut.get("first"), mut.get("final")
    bcal = [h for h in history if h["sso_path"] == "Act/BCA1989"]
    v = {
        "note": NOTE, "sso_notice": SSO_NOTICE,
        "n_ob": reg["n_obligations"], "n_verified": reg["by_status"].get("VERIFIED", 0), "n_unverified": reg["by_status"].get("UNVERIFIED", 0),
        "n_sso_rows": kinds.get("SSO", 0), "n_agency_rows": kinds.get("AGENCY", 0), "n_pointer_rows": kinds.get("POINTER", 0),
        "n_evidence": reg["n_evidence"], "n_watch": reg["n_watch"], "n_domains": len(domains), "n_instruments": reg["n_instruments"],
        "n_applies": appl.get("APPLIES", 0), "n_likely": appl.get("LIKELY", 0), "n_depends": appl.get("DEPENDS ON FACTS", 0),
        "n_conflicts": len(conflicts), "conflict_list": "\n".join(f"- {c}" for c in conflicts),
        "accessed": reg["accessed_range"][1], "checked_on": src["checked_on"], "agency_checked_on": src["agency_checked_on"],
        "n_agency_quotes": src["n_agency_quotes"], "n_sso_quotes": src["n_sso_quotes"],
        "n_quotes": src["n_marked_verified"], "n_quotes_found": src["n_verified_and_found"], "n_sources": src["n_sources"],
        "n_sso_docs": src["n_sso_documents"], "n_agency_pages": src["n_agency_pages"], "n_checklist": len(checklist),
        "n_penalty_not_stated": reg["n_penalty_not_stated"],
        "n_history": len(history), "n_history_bca": len(bcal), "history_bca_dates": ", ".join(bd.nice_date(h["date"]) for h in bcal),
        "domain_table": bd.table(["Domain", "Rows", "Verified", "Unverified", "Regulator"], dom_rows),
        "unverified_table": bd.table(["ID", "Domain", "Law", "Why it is unverified"], unverified),
        "watch_table": bd.table(["ID", "Law or guidance", "What changed", "From", "State"],
                                [[w["id"], w["instrument"], w["change"], w["effective_date"] or "not confirmed", w["kind"]] for w in watch_sorted]),
        "horizon_year": cal["horizon"][0][:4], "status_date": bd.nice_date(cal["status_date"]),
        "n_assets": cal["n_assets"], "n_rules": cal["n_rules"], "n_events": cal["n_events"], "n_moved": cal["n_targets_moved_for_weekend_or_holiday"],
        "n_rules_real": sum(r["basis"].startswith("REAL") for r in rules), "n_rules_unverified": sum(r["basis"].startswith("UNVERIFIED") for r in rules),
        "n_rules_assumption": sum(r["basis"].startswith("ASSUMPTION") for r in rules),
        "peak_month": month_name(peak["peak_month"]), "peak_hours": f"{peak['peak_hours']:.1f}", "mean_hours": f"{peak['mean_hours']:.1f}",
        "peak_ratio": f"{peak['peak_to_mean']:.1f}", "capacity": cal["weekly_capacity_hours"], "n_weeks_over": len(cal["weeks_over_capacity"]),
        "weeks_over": ", ".join(f"{w['week']} ({w['hours']:.0f} hours)" for w in cal["weeks_over_capacity"]),
        "n_clashes": len(cal["out_of_service_clashes"]), "n_lift_clashes": len(lifts),
        "worst_clash": f"{worst['out_of_service']} of {worst['of']} {worst['asset_type']}s in the '{worst['zone']}' group ({bd.nice_date(worst['date'])})",
        "stagger_max": stag["step_days"] * (sum(a["asset_type"] == "escalator" for a in bd.read_csv(DATA / "assets_synthetic.csv")) - 1),
        "max_share": f"{cal['max_out_of_service_share']:.0%}", "stagger_days": stag["step_days"],
        "stag_peak_ratio": f"{stag['peak']['peak_to_mean']:.1f}", "stag_peak_hours": f"{stag['peak']['peak_hours']:.1f}",
        "stag_weeks_over": stag["weeks_over_capacity"], "stag_clashes": stag["out_of_service_clashes"],
        "n_done": cal["status_counts"]["DONE"], "n_overdue": cal["status_counts"]["OVERDUE"], "n_escalate": cal["status_counts"]["ESCALATE"],
        "n_due_soon": cal["status_counts"]["DUE SOON"], "n_upcoming": cal["status_counts"]["UPCOMING"],
        "open_table": bd.table(["Status", "Task", "Assets", "Statutory date", "Register row"], open_rows),
        "upcoming_table": bd.table(["Task", "Assets", "Statutory date", "Days left", "Status", "Register row"],
                                   [[g["task"], g["assets"], bd.nice_date(g["statutory_date"]), g["days"], g["status"], g["obligation_id"]] for g in upcoming]),
        "workload_table": bd.table(["Month", "Tasks", "Hours"], [[month_name(k), x["tasks"], f"{x['hours']:.1f}"] for k, x in cal["monthly_workload"].items()]),
        "long_cycle_table": bd.table(["Task", "Asset", "First date after the horizon", "Register row"],
                                     [[r["task"], r["asset_id"], bd.nice_date(r["first_date_after_horizon"]), r["obligation_id"]] for r in cal["long_cycle"]]),
        "rules_table": bd.table(["Rule", "Register row", "Asset type", "Task", "Type", "Basis"],
                                [[r["rule_id"], r["obligation_id"], r["asset_type"], r["task"], r["rule_type"], r["basis"]] for r in rules]),
        "n_risks": rk["n_risks"], "top_n": rk["top_n"],
        "res_low": rk["residual_band_counts"].get("Low", 0), "res_medium": rk["residual_band_counts"].get("Medium", 0),
        "res_high": rk["residual_band_counts"].get("High", 0), "res_extreme": rk["residual_band_counts"].get("Extreme", 0),
        "inh_high": rk["inherent_band_counts"].get("High", 0), "inh_extreme": rk["inherent_band_counts"].get("Extreme", 0),
        "top_risks_table": bd.table(["ID", "Risk", "Residual", "Owner (role)", "Escalation"],
                                    [[i, rrow[i]["title"], f"{rrow[i]['residual_score']} ({rrow[i]['residual_band']})", rrow[i]["owner_role"], rrow[i]["escalation"]] for i in top]),
        "senior_list": ", ".join(f"{i} ({rrow[i]['title'].lower()})" for i in rk["escalated_to_senior_management"]),
        "n_senior": len(rk["escalated_to_senior_management"]),
        "stable_top": " and ".join(i for i in top if all(i in m["order"][:rk["top_n"]] for m in sens.values())),
        "sens_table": bd.table(["Scoring rule", "Rank agreement with L x C (Kendall tau of the listed orders)", "The same with tied scores left tied (tau-b)", "Enter the top " + str(rk["top_n"]), "Leave the top " + str(rk["top_n"]), "Top " + str(rk["top_n"])],
                               [[m.replace("_", " "), f"{s['kendall_tau']:.2f}", f"{s['tau_b_scores']:.2f}", ", ".join(s["top_n_entered"]) or "none", ", ".join(s["top_n_left"]) or "none", ", ".join(s["order"][:rk["top_n"]])] for m, s in sens.items()]),
        "tie_note": tie_note, "taub_cf": f"{sens['consequence_first']['tau_b_scores']:.2f}", "tau_cf": f"{sens['consequence_first']['kendall_tau']:.2f}", "cf_top3": ", ".join(sens["consequence_first"]["order"][:3]),
        "pert_sims": f"{pert['n_sims']:,}", "pert_shift": f"{pert['p_shift']:.0%}",
        "pert_table": bd.table(["Risk", "Share of runs in the top " + str(rk["top_n"]), "Rank range (5th to 95th percentile)"],
                               [[i, f"{pert['share_in_top_n'][i]:.0%}", f"{pert['rank_p05'][i]} to {pert['rank_p95'][i]}"]
                                for i in sorted(pert["share_in_top_n"], key=lambda k: -pert["share_in_top_n"][k])[:8]]),
        "pert_stable": sum(1 for x in pert["share_in_top_n"].values() if x >= 0.5),
        "mc_sims": f"{mc['assumptions']['n_sims']:,}", "mc_base": f"{mc['assumptions']['base_miss_probability']:.1%}",
        "mc_table": bd.table(["Scenario", "Expected misses a year", "Chance of at least one", "Chance of three or more", "95th percentile"],
                             [[name, f"{mc[k]['expected_misses']:.2f}", f"{mc[k]['p_at_least_one']:.0%}", f"{mc[k]['p_three_or_more']:.0%}", mc[k]["misses_p95"]]
                              for name, k in (("Baseline", "baseline"), ("Alert windows doubled", "longer_alerts"), ("Anchor dates staggered", "staggered_anchors"))]),
        "mc_p1": f"{mc['baseline']['p_at_least_one']:.0%}", "mc_exp": f"{mc['baseline']['expected_misses']:.1f}",
        "mc_exp_long": f"{mc['longer_alerts']['expected_misses']:.1f}",
        "mc_top_ob": next(iter(mc["baseline"]["expected_misses_by_obligation"])),
        "mc_top_share": f"{next(iter(mc['baseline']['expected_misses_by_obligation'].values())) / mc['baseline']['expected_misses']:.0%}",
        "mc_fine_tasks": mc["baseline"]["n_tasks_with_fine_figure"], "mc_fine_mean": bd.money(mc["baseline"]["fine_ceiling_mean"]),
        "wb_cells": f"{wb['n_formula_cells_compared']:,}", "wb_mismatch": wb["n_mismatches"],
        "mut_first": f"{first['killed']} of {first['total']}" if first else "not yet run",
        "mut_final": f"{final['killed']} of {final['total']}" if final else "not yet run",
        "mut_equivalent": len(mut.get("equivalent", [])),
        "mut_review_added": len(mut.get("review", {}).get("added_after_first_run", [])),
        "mut_review_survived": len(mut.get("review", {}).get("survived_when_first_run", [])), "n_tests": mut.get("tests_collected", "not yet counted"),
        "provenance_table": bd.table(["File", "Label", "What it is"], [list(p) for p in PROVENANCE]),
        "terms_table": bd.table(["Site", "Terms read?", "What they say", "What this repository does"],
                                [[t["host"], "Yes" if t["read"] == "READ" else "No: not readable by script", t["clause"] or "-", t["handling"]] for t in terms]),
        "sources_table": bd.table(["Source", "Kind", "Title and version shown", "Bytes", "SHA-256 (first 16)"],
                                  [[f"<{m['url']}>", m["kind"], (m["title"] + " | " + m["version"]) if m["title"] else "-", m["bytes"], m["sha256"][:16]] for m in manifest]),
        "checklist_table": bd.table(["No.", "Stage", "Item", "Done", "Evidence kept", "SCDF's words"],
                                    [[c["id"], c["stage"], c["item"] + (f" Note: {c['note']}" if c["note"] else ""), "[ ]", "", f"\"{c['quote']}\""] for c in checklist]),
        "checklist_sources": "\n".join(f"- <{u}>" for u in dict.fromkeys(c["source_url"] for c in checklist)),
        "escalate_share": f"{cfg['escalate_share']:.0%}",
        "n_fi": sum(a["asset_type"] in ("lift", "escalator") for a in bd.read_csv(DATA / "assets_synthetic.csv")),
        "n_lifts": sum(a["asset_type"] == "lift" for a in bd.read_csv(DATA / "assets_synthetic.csv")),
        "n_escalators": sum(a["asset_type"] == "escalator" for a in bd.read_csv(DATA / "assets_synthetic.csv")),
    }
    for r in risks:
        r["linked_obligations"] = r["linked_domains"]
    intro = (f"# Obligations register\n\n{NOTE}\n\n{SSO_NOTICE}\n\n"
             f"{v['n_ob']} rows in {v['n_domains']} domains; {v['n_verified']} VERIFIED (the quotation was found in the cited source: statutes on "
             f"{v['checked_on']}, agency pages on {v['agency_checked_on']}) and {v['n_unverified']} UNVERIFIED (pointers with no quotation; the note says why). "
             "\"Applies?\" is the author's reading for a generic rail station of this kind: APPLIES, LIKELY, or DEPENDS ON FACTS with the fact named. "
             "Abbreviations: BCA, Building and Construction Authority; SCDF, Singapore Civil Defence Force; MOM, Ministry of Manpower; "
             "MHA, Ministry of Home Affairs; LTA, Land Transport Authority; NEA, National Environment Agency; PUB, the national water agency; "
             "EMA, Energy Market Authority; IMDA, Infocomm Media Development Authority; PDPC, Personal Data Protection Commission; "
             "SPF, Singapore Police Force; s, section; reg, regulation.\n\n"
             "<!-- Generated by scripts/build_docs.py from data/obligations.csv and data/evidence.csv. Do not edit by hand. -->")
    w_intro = (f"# Regulatory watch log\n\n{NOTE}\n\n{SSO_NOTICE}\n\nChanges to the law or to published guidance found for the two years to "
               f"{v['checked_on']}, newest first where dated. IN FORCE means the source shows the change has taken effect.\n\n"
               "<!-- Generated by scripts/build_docs.py from data/regulatory_watch.csv and data/sso_version_history.csv. Do not edit by hand. -->")
    h_intro = ("Version dates since 24 November 2024 shown on the timeline of each Singapore Statutes Online page that was opened. "
               "Only five instruments could be opened, so this table is not a complete amendment history of the register.")
    r_intro = (f"# Risk register\n\n{NOTE}\n\nEvery rating, control, owner and indicator below is the author's judgement for a stylised station. "
               "Owners are roles, not people. Risks are listed from the highest residual score down.\n\n"
               "<!-- Generated by scripts/build_docs.py from data/risks.csv, data/risk_scales.json and results/risk.json. Do not edit by hand. -->")
    generated = {
        DOCS / "register.md": bd.register_doc(obligations, evidence, watch, intro),
        DOCS / "regulatory_watch.md": bd.watch_doc(watch_sorted, history, w_intro, h_intro),
        DOCS / "risk_register.md": bd.risk_doc(risks, rk, scales, r_intro),
        DOCS / "dashboard.html": bd.dashboard(reg, cal, rk, mc, watch, obligations),
    }
    _ = by_id
    return v, generated
