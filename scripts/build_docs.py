"""Generate README.md and the documents in docs/ from the committed tables and results/*.json.

Usage: python scripts/build_docs.py [--check]
Templates live in docs/templates/ and use {{name}} placeholders; every number in a generated document
comes from results/*.json or data/*.csv, never from the template. With --check nothing is written and
the exit status is 1 if a generated file differs from what is on disk (the drift test).
"""
from __future__ import annotations

import csv
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from stationreg import register  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DOCS, TEMPLATES, RESULTS, DATA = ROOT / "docs", ROOT / "docs" / "templates", ROOT / "results", ROOT / "data"
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def load(name: str):
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def read_csv(path: Path) -> list[dict]:
    return list(csv.DictReader(path.open(encoding="utf-8", newline="")))


def cell(text) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def table(header: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def money(x: float) -> str:
    return f"S${x:,.0f}"


def nice_date(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{int(d)} {MONTHS[int(m) - 1]} {y}"


def link(row: dict) -> str:
    label = "Singapore Statutes Online" if row["source_kind"] == "SSO" else "agency page"
    return f"[{label}]({row['source_url']})"


def register_doc(obligations, evidence, watch, intro: str) -> str:
    out = [intro, ""]
    domains = list(dict.fromkeys(r["domain"] for r in obligations))
    for d in domains:
        rows = [r for r in obligations if r["domain"] == d]
        out += [f"## {d}", ""]
        out.append(table(["ID", "Law and provision", "Regulator", "What must be done", "Duty-holder (as worded)",
                          "How often", "Lead time", "Penalty", "Applies?", "Checked"],
                         [[r["id"], f"{r['instrument']}, {r['provision']}", r["regulator"],
                           f"**{r['obligation_type'].capitalize()}.** {r['obligation']}", r["duty_holder"], r["frequency"],
                           r["lead_time"], r["penalty"],
                           r["applicability"] + (f": {r['applicability_note']}" if r["applicability_note"] else ""),
                           r["status"]] for r in rows]))
        out += ["", "Quotations:", ""]
        for r in rows:
            note = f" Note: {r['note']}" if r["note"] else ""
            watch_note = f" Watch log: {r['watch_ref']}." if r["watch_ref"] else ""
            out.append(f"- **{r['id']}** ({link(r)}, accessed {r['accessed']}): \"{r['quote']}\"{note}{watch_note}")
            for e in evidence:
                if e["obligation_id"] == r["id"]:
                    en = f" Note: {e['note']}" if e["note"] else ""
                    out.append(f"  - {e['id']}, supports the {e['supports'].replace('_', ' ')} ({link(e)}, "
                               f"{e['status']}): \"{e['quote']}\"{en}")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def watch_doc(watch, history, intro: str, history_intro: str) -> str:
    out = [intro, ""]
    out.append(table(["ID", "Law or guidance", "What changed", "From", "State", "Register rows", "Checked"],
                     [[w["id"], w["instrument"], w["change"], w["effective_date"], w["kind"], w["affects"].replace(";", ","),
                       w["status"]] for w in watch]))
    out += ["", "Quotations:", ""]
    for w in watch:
        note = f" Note: {w['note']}" if w["note"] else ""
        out.append(f"- **{w['id']}** ({link(w)}, accessed {w['accessed']}): \"{w['quote']}\"{note}")
    out += ["", "## Version history of the instruments in the register", "", history_intro, ""]
    out.append(table(["Instrument", "Version date", "Entry on Singapore Statutes Online"],
                     [[h["title"], h["date"], h["note"]] for h in history]))
    return "\n".join(out).rstrip() + "\n"


def risk_doc(risks, results, scales, intro: str) -> str:
    by_id = {r["id"]: r for r in results["rows"]}
    out = [intro, "", "## Scales", "", "Likelihood:", ""]
    out.append(table(["Score", "Name", "Meaning"], [[k, v["name"], v["meaning"]] for k, v in scales["likelihood"].items()]))
    out += ["", f"Consequence ({scales['consequence_rule'].lower()}):", ""]
    out.append(table(["Score", "Name", "Regulatory", "Safety", "Service"],
                     [[k, v["name"], v["regulatory"], v["safety"], v["service"]] for k, v in scales["consequence"].items()]))
    out += ["", "Score = likelihood x consequence. Bands and escalation:", ""]
    out.append(table(["Band", "Score", "Goes to"], [[b, scales["bands"][b], scales["escalation"][b]] for b in scales["bands"]]))
    out += ["", f"Override: {scales['escalation']['override'].lower()}.", "", "## Register", ""]
    order = results["ranking_residual"]
    rows = []
    for rid in order:
        r, s = next(x for x in risks if x["id"] == rid), by_id[rid]
        rows.append([rid, r["title"], r["cause"], r["consequence"],
                     f"{s['inherent'][0]} x {s['inherent'][1]} = {s['inherent_score']} ({s['inherent_band']})", r["controls"],
                     f"{s['residual'][0]} x {s['residual'][1]} = {s['residual_score']} ({s['residual_band']})",
                     r["owner_role"], s["escalation"],
                     f"{r['kri']} (amber: {r['kri_amber']}; red: {r['kri_red']})", r["linked_obligations"]])
    out.append(table(["ID", "Risk", "Cause", "Consequence", "Inherent (L x C)", "Controls", "Residual (L x C)", "Owner (role)",
                      "Escalation", "Key risk indicator", "Register domains"], rows))
    return "\n".join(out).rstrip() + "\n"


# ---------------------------------------------------------------------------------------------- dashboard
CSS = """
:root{--surface:#fcfcfb;--panel:#ffffff;--ink:#0b0b0b;--ink2:#52514e;--grid:#e4e3df;--series:#2a78d6;
--good:#0ca30c;--warning:#fab219;--serious:#ec835a;--critical:#d03b3b}
@media (prefers-color-scheme: dark){:root{--surface:#1a1a19;--panel:#232322;--ink:#f0efec;--ink2:#c3c2b7;--grid:#3a3a37;--series:#3987e5}}
*{box-sizing:border-box}body{margin:0;background:var(--surface);color:var(--ink);font:14px/1.45 system-ui,Segoe UI,Arial,sans-serif}
main{max-width:1120px;margin:0 auto;padding:16px}h1{font-size:20px;margin:0 0 4px}h2{font-size:15px;margin:0 0 8px}
p.note{color:var(--ink2);margin:0 0 12px}.grid{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(300px,1fr))}
.tiles{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));margin-bottom:12px}
.tile,.card{background:var(--panel);border:1px solid var(--grid);border-radius:8px;padding:12px}
.tile b{display:block;font-size:26px;line-height:1.1}.tile span{color:var(--ink2)}
table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:4px 6px;border-bottom:1px solid var(--grid);vertical-align:top}
th{color:var(--ink2);font-weight:600}svg text{fill:var(--ink);font:12px system-ui,Segoe UI,Arial,sans-serif}
svg .muted{fill:var(--ink2)}.bar{fill:var(--series)}.bar:hover{opacity:.75}.axis{stroke:var(--grid)}
.chip{display:inline-block;border-radius:10px;padding:0 8px;border:1px solid var(--grid);white-space:nowrap}
.dot{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:baseline}
footer{color:var(--ink2);margin-top:12px;font-size:12px}
"""
BAND_VAR = {"Low": "--good", "Medium": "--warning", "High": "--serious", "Extreme": "--critical"}
BAND_MARK = {"Low": "●", "Medium": "▲", "High": "◆", "Extreme": "■"}
STATUS_BAND = {"OVERDUE": "Extreme", "ESCALATE": "High", "DUE SOON": "Medium", "DONE": "Low"}


def bar_chart(months: dict, capacity_month: float | None = None) -> str:
    """Monthly effort hours as one bar series with a native tooltip on every bar and a data table below."""
    keys = list(months)
    hours = [months[k]["hours"] for k in keys]
    top = max(hours) if hours else 1.0
    w, h, left, bottom, bw = 560, 200, 34, 24, 34
    step = (w - left - 8) / max(1, len(keys))
    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Effort hours of dated compliance tasks by month">',
             f'<line class="axis" x1="{left}" y1="{h - bottom}" x2="{w - 4}" y2="{h - bottom}"/>']
    for frac in (0.5, 1.0):
        y = (h - bottom) - frac * (h - bottom - 16)
        parts.append(f'<line class="axis" x1="{left}" y1="{y:.1f}" x2="{w - 4}" y2="{y:.1f}" stroke-dasharray="2 4"/>')
        parts.append(f'<text class="muted" x="{left - 4}" y="{y + 4:.1f}" text-anchor="end">{top * frac:.0f}</text>')
    peak = hours.index(top) if hours else -1
    for i, (k, v) in enumerate(zip(keys, hours)):
        bh = (v / top) * (h - bottom - 16) if top else 0
        x, y = left + i * step + (step - bw) / 2, (h - bottom) - bh
        parts.append(f'<path class="bar" d="M{x:.1f},{h - bottom} V{y + 4:.1f} Q{x:.1f},{y:.1f} {x + 4:.1f},{y:.1f} H{x + bw - 4:.1f} '
                     f'Q{x + bw:.1f},{y:.1f} {x + bw:.1f},{y + 4:.1f} V{h - bottom} Z"><title>{MONTHS[int(k[5:]) - 1]} {k[:4]}: '
                     f'{v:.1f} hours, {months[k]["tasks"]} tasks</title></path>' if bh > 4 else
                     f'<rect class="bar" x="{x:.1f}" y="{y:.1f}" width="{bw}" height="{max(bh, 1):.1f}"><title>{MONTHS[int(k[5:]) - 1]} '
                     f'{k[:4]}: {v:.1f} hours, {months[k]["tasks"]} tasks</title></rect>')
        parts.append(f'<text class="muted" x="{x + bw / 2:.1f}" y="{h - 8}" text-anchor="middle">{MONTHS[int(k[5:]) - 1]}</text>')
        if i == peak:
            parts.append(f'<text x="{x + bw / 2:.1f}" y="{y - 4:.1f}" text-anchor="middle">{v:.0f} h</text>')
    parts.append("</svg>")
    return "".join(parts)


def matrix_svg(rows: list[dict], cuts: list[int]) -> str:
    """5 x 5 residual-risk matrix: each cell shows its band mark and the ids of the risks in it."""
    size, left, top = 96, 40, 8
    cells: dict = {}
    for r in rows:
        cells.setdefault(tuple(r["residual"]), []).append(r["id"])
    parts = [f'<svg viewBox="0 0 {left + 5 * size + 8} {top + 5 * size + 34}" role="img" '
             f'aria-label="Residual risks by likelihood and consequence">']
    for li, l in enumerate(range(5, 0, -1)):
        parts.append(f'<text class="muted" x="{left - 8}" y="{top + li * size + size / 2 + 4:.0f}" text-anchor="end">{l}</text>')
        for c in range(1, 6):
            s = l * c
            band = "Low" if s <= cuts[0] else "Medium" if s <= cuts[1] else "High" if s <= cuts[2] else "Extreme"
            x, y = left + (c - 1) * size, top + li * size
            ids = cells.get((l, c), [])
            parts.append(f'<g><title>Likelihood {l}, consequence {c}: score {s}, {band}. {", ".join(ids) or "No risk"}</title>'
                         f'<rect x="{x + 1}" y="{y + 1}" width="{size - 2}" height="{size - 2}" rx="4" fill="var({BAND_VAR[band]})" '
                         f'fill-opacity="0.28" stroke="var({BAND_VAR[band]})"/>'
                         f'<text class="muted" x="{x + 6}" y="{y + 15}">{BAND_MARK[band]} {band}</text>')
            for k in range(0, len(ids), 3):
                parts.append(f'<text x="{x + 6}" y="{y + 34 + 15 * (k // 3)}">{" ".join(ids[k:k + 3])}</text>')
            parts.append("</g>")
    for c in range(1, 6):
        parts.append(f'<text class="muted" x="{left + (c - 1) * size + size / 2:.0f}" y="{top + 5 * size + 14}" text-anchor="middle">{c}</text>')
    parts.append(f'<text class="muted" x="{left + 2.5 * size:.0f}" y="{top + 5 * size + 30}" text-anchor="middle">Consequence (likelihood on the vertical axis)</text>')
    parts.append("</svg>")
    return "".join(parts)


def chip(band: str, text: str) -> str:
    return f'<span class="chip"><span class="dot" style="background:var({BAND_VAR[band]})"></span>{BAND_MARK[band]} {html.escape(text)}</span>'


def dashboard(reg, cal, rk, mc, watch, obligations) -> str:
    e = html.escape
    tiles = [(reg["n_obligations"], "obligations in the register"),
             (reg["by_status"].get("VERIFIED", 0), "rows checked against their source"),
             (reg["by_status"].get("UNVERIFIED", 0), "rows not verified"),
             (reg["n_watch"], "changes in the watch log"),
             (cal["n_events"], f"dated tasks in {cal['horizon'][0][:4]} (SYNTHETIC assets)"),
             (cal["status_counts"]["OVERDUE"], f"overdue on {nice_date(cal['status_date'])} (SYNTHETIC log)")]
    open_rows = "".join(
        f"<tr><td>{chip(STATUS_BAND[r['status']], r['status'].capitalize())}</td><td>{e(r['task'])}</td><td>{e(r['asset_id'])}</td>"
        f"<td>{nice_date(r['statutory_date'])}</td><td>{e(r['obligation_id'])}</td></tr>" for r in cal["open_items"][:8])
    by_id = {r["id"]: r for r in rk["rows"]}
    risk_rows = "".join(
        f"<tr><td>{rid}</td><td>{e(by_id[rid]['title'])}</td><td>{chip(by_id[rid]['residual_band'], by_id[rid]['residual_band'] + ' ' + str(by_id[rid]['residual_score']))}</td>"
        f"<td>{e(by_id[rid]['owner_role'])}</td></tr>" for rid in rk["ranking_residual"][:rk["top_n"]])
    watch_rows = "".join(f"<tr><td>{w['id']}</td><td>{e(w['instrument'])}</td><td>{e(w['change'])}</td><td>{e(w['effective_date'])}</td></tr>"
                         for w in sorted(watch, key=lambda w: w["effective_date"], reverse=True)[:6])
    wl_table = "".join(f"<tr><td>{MONTHS[int(k[5:]) - 1]} {k[:4]}</td><td>{v['tasks']}</td><td>{v['hours']:.1f}</td></tr>"
                       for k, v in cal["monthly_workload"].items())
    b = mc["baseline"]
    return f"""<!doctype html>
<html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Station compliance dashboard (study)</title><style>{CSS}</style></head><body><main>
<h1>Station compliance dashboard</h1>
<p class="note">Study of public law for a stylised rail station. Personal portfolio project built with AI assistance; independent, not
affiliated with or endorsed by any authority, operator or regulator; not legal advice and not the register of any real station.
The asset list and completion log are SYNTHETIC; risk ratings are the author's judgement. Status date {nice_date(cal['status_date'])}.</p>
<div class="tiles">{''.join(f'<div class="tile"><b>{n:,}</b><span>{e(t)}</span></div>' for n, t in tiles)}</div>
<div class="grid">
<div class="card"><h2>Effort of dated tasks by month, hours</h2>{bar_chart(cal['monthly_workload'])}
<p class="note">Peak {cal['peak']['peak_hours']:.1f} hours in {MONTHS[int(cal['peak']['peak_month'][5:]) - 1]}, {cal['peak']['peak_to_mean']:.1f} times the
monthly average; {len(cal['weeks_over_capacity'])} weeks above the assumed {cal['weekly_capacity_hours']} hours.</p>
<details><summary>Table view</summary><table><tr><th>Month</th><th>Tasks</th><th>Hours</th></tr>{wl_table}</table></details></div>
<div class="card"><h2>Residual risk matrix</h2>{matrix_svg(rk['rows'], rk['band_cuts'])}
<p class="note">{', '.join(f"{BAND_MARK[k]} {k}: {rk['residual_band_counts'].get(k, 0)}" for k in BAND_VAR)}. Scores are likelihood x consequence.</p></div>
<div class="card"><h2>Open items on the status date</h2><table><tr><th>Status</th><th>Task</th><th>Asset</th><th>Statutory date</th><th>Row</th></tr>{open_rows}</table>
<p class="note">{cal['status_counts']['OVERDUE']} overdue, {cal['status_counts']['ESCALATE']} to escalate, {cal['status_counts']['DUE SOON']} due soon,
{cal['status_counts']['UPCOMING']} upcoming, {cal['status_counts']['DONE']} done.</p></div>
<div class="card"><h2>Top residual risks</h2><table><tr><th>ID</th><th>Risk</th><th>Residual</th><th>Owner (role)</th></tr>{risk_rows}</table></div>
<div class="card"><h2>Regulatory changes to watch</h2><table><tr><th>ID</th><th>Law or guidance</th><th>Change</th><th>From</th></tr>{watch_rows}</table></div>
<div class="card"><h2>Missed-deadline simulation (ASSUMPTIONS)</h2><table>
<tr><th>Scenario</th><th>Chance of at least one miss in the year</th><th>Mean misses</th></tr>
<tr><td>Baseline</td><td>{b['p_at_least_one']:.0%}</td><td>{b['mean_misses']:.2f}</td></tr>
<tr><td>Alert windows doubled</td><td>{mc['longer_alerts']['p_at_least_one']:.0%}</td><td>{mc['longer_alerts']['mean_misses']:.2f}</td></tr>
<tr><td>Anchor dates staggered</td><td>{mc['staggered_anchors']['p_at_least_one']:.0%}</td><td>{mc['staggered_anchors']['mean_misses']:.2f}</td></tr></table>
<p class="note">Each task is missed independently with an assumed base chance of {mc['assumptions']['base_miss_probability']:.1%}, raised for
short alert windows and overloaded weeks. A sketch of how exposure responds to controls, not a forecast.</p></div>
</div>
<footer>Generated by scripts/build_docs.py from results/*.json. Legislation is quoted from Singapore Statutes Online with the permission
of the Attorney-General's Chambers under its Terms of Use; check Singapore Statutes Online for the latest version.</footer>
</main></body></html>
"""


# ---------------------------------------------------------------------------------------------- assembly
def render(template: str, values: dict) -> str:
    def sub(m):
        key = m.group(1).strip()
        if key not in values:
            raise KeyError(f"template placeholder {key!r} has no value")
        return str(values[key])
    return re.sub(r"\{\{([^{}]+)\}\}", sub, template)


def outputs() -> dict[Path, str]:
    from scripts import doc_values                      # the flat dictionary of every templated number and table
    values, generated = doc_values.build()
    out = dict(generated)
    for name, target in (("README.md", ROOT / "README.md"), ("briefing_note.md", DOCS / "briefing_note.md"),
                         ("DATA_SOURCES.md", DOCS / "DATA_SOURCES.md"), ("compliance_calendar.md", DOCS / "compliance_calendar.md"),
                         ("checklist_fire_certificate.md", DOCS / "checklist_fire_certificate.md")):
        out[target] = render((TEMPLATES / name).read_text(encoding="utf-8"), values)
    return out


def main() -> int:
    check = "--check" in sys.argv
    stale = []
    for path, text in outputs().items():
        text = text.replace("\r\n", "\n")
        current = path.read_text(encoding="utf-8").replace("\r\n", "\n") if path.exists() else None
        if current != text:
            stale.append(path.relative_to(ROOT).as_posix())
            if not check:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8", newline="\n")
    if check and stale:
        print("out of date:", ", ".join(stale))
        return 1
    print("up to date" if not stale else "wrote " + ", ".join(stale))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
