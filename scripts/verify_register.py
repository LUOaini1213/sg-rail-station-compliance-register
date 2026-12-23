"""Re-open every source cited in the register and check that each quotation is really there.

Usage: python scripts/verify_register.py [--offline] [--agency]

A statute quotation must appear in the exact provision it is attributed to (the provision is looked up
by Singapore Statutes Online's own anchor id). An agency quotation must appear in the text of the page.
Matching is done after whitespace and typographic normalisation and is otherwise exact.

Sources are copyrighted and are not committed. The script reads them from the git-ignored working
cache and requests only what is missing: Singapore Statutes Online pages only between 03:00 and 07:00
Singapore time (its Terms of Use), agency pages at any time. With --offline nothing is requested. With --agency only the agency pages are
checked: Singapore Statutes Online is not requested and its rows keep the result of the last full check,
unless the quotation has been edited since (the record holds a hash of each quotation checked).
Results go to results/source_check.json and data/sources_manifest.csv, but only when every source to be
checked was available: a run from an empty cache never replaces the committed record. Exit status 1 if a
row marked VERIFIED could not be confirmed.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from stationreg import register, sources, sso  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "source_check.json"
MANIFEST = ROOT / "data" / "sources_manifest.csv"
HOLIDAYS = ROOT / "data" / "public_holidays.csv"
CHECKLIST = ROOT / "data" / "checklist_fire_certificate.csv"


def provision_text(path: str, prov: str, offline: bool) -> tuple[str | None, dict | None]:
    doc = sso.load_document(path)
    if doc is None and not offline:
        try:
            doc = sso.store_document(path)
        except (sources.OutsideWindow, sources.Challenged):
            doc = None
    if doc is None:
        return None, None
    p = doc["provisions"].get(prov)
    return (p["text"] if p else ""), doc


def page_text(url: str, offline: bool) -> str | None:
    raw = sources.cache_path(url)
    if not raw.exists() and not offline:
        try:
            sources.fetch(url)
        except (sources.NotPermitted, sources.OutsideWindow, sources.Challenged):
            return None
    return sources.text_of(url) if raw.exists() else None


def quote_hash(quote: str) -> str:
    """Short hash kept with each result, so that a quotation edited after its check is noticed."""
    return hashlib.sha256(quote.encode()).hexdigest()[:16]


def main() -> int:
    offline, agency_only = "--offline" in sys.argv, "--agency" in sys.argv
    last = json.loads(OUT.read_text(encoding="utf-8")) if agency_only else {}
    kept = {(x["table"], x["id"], x["quote_sha256"]): x["quote_found"] for x in last.get("rows", []) if x["quote_found"] is not None}
    obligations, evidence, watch = register.load()
    holidays = register.read(HOLIDAYS) if HOLIDAYS.exists() else []
    rows = [("obligations", r) for r in obligations] + [("evidence", r) for r in evidence] + [("watch", r) for r in watch]
    if CHECKLIST.exists():
        rows += [("checklist", r) for r in register.read(CHECKLIST)]
    report, manifest = [], {}
    if agency_only:
        manifest = {m["url"]: m for m in register.read(MANIFEST) if m["kind"] == "SSO"}
    for table, r in rows:
        if r["source_kind"] == "POINTER":            # read but not quoted, or not opened: nothing to confirm
            report.append({"table": table, "id": r["id"], "status": r["status"], "quote_found": None})
            continue
        if r["source_kind"] == "SSO" and agency_only:
            report.append({"table": table, "id": r["id"], "status": r["status"],
                           "quote_found": kept.get((table, r["id"], quote_hash(r["quote"]))), "quote_sha256": quote_hash(r["quote"])})
            continue
        if r["source_kind"] == "SSO":
            text, doc = provision_text(r["sso_path"], r["sso_provision"], offline)
            if doc is not None:
                blob = json.dumps(doc["provisions"], ensure_ascii=False, sort_keys=True).encode()
                manifest[sso.doc_url(r["sso_path"])] = {
                    "url": sso.doc_url(r["sso_path"]), "kind": "SSO", "title": doc["title"], "version": doc["status"],
                    "bytes": len(blob), "sha256": hashlib.sha256(blob).hexdigest()}
        else:
            text = page_text(r["source_url"], offline)
            raw = sources.cache_path(r["source_url"])
            if raw.exists():
                manifest[r["source_url"]] = {"url": r["source_url"], "kind": "AGENCY", "title": "", "version": "",
                                             "bytes": raw.stat().st_size, "sha256": sources.sha256(raw)}
        found = None if text is None else bool(r["quote"].strip()) and sources.norm(r["quote"]) in text
        report.append({"table": table, "id": r["id"], "status": r["status"], "quote_found": found,
                       "quote_sha256": quote_hash(r["quote"])})
    hol_missing = []
    for h in holidays:
        text = page_text(h["source_url"], offline)
        d = dt.date.fromisoformat(h["date"])
        label = f"{d.day} {d.strftime('%B %Y')}"
        if text is None or label not in text:
            hol_missing.append(h["date"])
        raw = sources.cache_path(h["source_url"])
        if raw.exists():
            manifest[h["source_url"]] = {"url": h["source_url"], "kind": "AGENCY", "title": "", "version": "",
                                         "bytes": raw.stat().st_size, "sha256": sources.sha256(raw)}
    bad = [x["id"] for x in report if x["status"] == "VERIFIED" and x["quote_found"] is not True]
    pointers = {(t, r["id"]) for t, r in rows if r["source_kind"] == "POINTER"}
    unchecked = [x["id"] for x in report if x["quote_found"] is None and (x["table"], x["id"]) not in pointers]
    today = dt.datetime.now(sources.SGT).date().isoformat()
    summary = {
        "checked_on": last.get("checked_on", today),
        "agency_checked_on": today,
        "n_agency_quotes": sum(r["source_kind"] == "AGENCY" for _, r in rows),
        "n_sso_quotes": sum(r["source_kind"] == "SSO" for _, r in rows),
        "n_rows": len(report),
        "n_marked_verified": sum(x["status"] == "VERIFIED" for x in report),
        "n_verified_and_found": sum(x["status"] == "VERIFIED" and x["quote_found"] is True for x in report),
        "verified_but_not_confirmed": bad,
        "source_not_available": unchecked,
        "n_unverified_rows": sum(x["status"] == "UNVERIFIED" for x in report),
        "n_pointer_rows": len(pointers),
        "n_sources": len(manifest),
        "n_sso_documents": sum(m["kind"] == "SSO" for m in manifest.values()),
        "n_agency_pages": sum(m["kind"] == "AGENCY" for m in manifest.values()),
        "n_holidays": len(holidays), "holidays_not_found": hol_missing,
        "rows": report,
    }
    if unchecked or any(page_text(h["source_url"], True) is None for h in holidays):
        print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=1))
        print(f"NOT WRITTEN: {len(unchecked)} rows could not be checked (no source, or a quotation edited since its check); the committed record is unchanged")
        return 1
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8", newline="\n")
    with MANIFEST.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["url", "kind", "title", "version", "bytes", "sha256"], lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(manifest.values(), key=lambda m: m["url"]))
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=1))
    return 1 if bad or hol_missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
