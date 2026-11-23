"""The obligations register, its supporting evidence and the regulatory watch log: loading and checks.

Three tables share the same sourcing columns (source_kind, sso_path, sso_provision, source_url,
accessed, quote, status), so one verifier can re-open every source:
  data/obligations.csv        one row per obligation
  data/evidence.csv           extra quotations that support one field of an obligation (penalty, lead time ...)
  data/regulatory_watch.csv   changes to the law or to published guidance in the last two years
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

from . import sso

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OBLIGATIONS, EVIDENCE, WATCH = DATA / "obligations.csv", DATA / "evidence.csv", DATA / "regulatory_watch.csv"

OBLIGATION_TYPES = ("LICENCE", "PERMIT", "CERTIFICATE", "INSPECTION", "RETURN", "NOTIFICATION", "RECORD",
                    "APPOINTMENT", "PLAN", "CONTINUING DUTY", "PROHIBITION", "FRAMEWORK")
APPLICABILITY = ("APPLIES", "LIKELY", "DEPENDS ON FACTS")
STATUS = ("VERIFIED", "UNVERIFIED")
SOURCE_KINDS = ("SSO", "AGENCY", "POINTER")      # POINTER: a source read but not quoted, or not opened
SUPPORTS = ("obligation", "duty_holder", "frequency", "lead_time", "penalty", "applicability", "definition")
WATCH_KINDS = ("IN FORCE", "NOT YET IN FORCE", "GUIDANCE CHANGE", "ANNOUNCED")
MAX_QUOTE = {"SSO": 600, "AGENCY": 300, "POINTER": 0}
NOT_STATED = "Not stated in the text quoted"
WORD_NUMBERS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
                "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12", "once": "1", "twice": "2",
                "annual": "1", "annually": "1", "yearly": "1", "monthly": "1", "first": "1", "second": "2",
                "third": "3", "fourteenth": "14", "half-yearly": "6", "quarterly": "3", "24/7": "24"}


def read(path: Path) -> list[dict]:
    return list(csv.DictReader(path.open(encoding="utf-8", newline="")))


def load() -> tuple[list[dict], list[dict], list[dict]]:
    return read(OBLIGATIONS), read(EVIDENCE), read(WATCH)


def numbers(text: str) -> set[str]:
    """Number tokens in a text: digits with thousands separators removed, plus small number words."""
    t = text.lower().replace(",", "")
    out = set(re.findall(r"\d+(?:\.\d+)?", t))
    for w in re.findall(r"[a-z]+(?:-[a-z]+)?", t):
        if w in WORD_NUMBERS:
            out.add(WORD_NUMBERS[w])
    return out


CITATION = r"\b(?:ss?|regs?|regulations?|sections?|paragraphs?|para|Schedule|Part)\.?\s*\d+[A-Z]*(?:\(\w+\))*"


def without_citations(text: str) -> str:
    """Drop references such as "s 35(4)" or "reg 8" so that provision numbers are not read as quantities."""
    return re.sub(CITATION, " ", text)


def untraceable_numbers(row: dict, evidence: list[dict]) -> dict[str, set[str]]:
    """Numbers in the frequency, lead-time and penalty fields that appear in none of the row's quotations."""
    quotes = [row["quote"]] + [e["quote"] for e in evidence if e["obligation_id"] == row["id"]]
    known = set().union(*(numbers(q) for q in quotes)) if quotes else set()
    out = {}
    for field in ("frequency", "lead_time", "penalty"):
        missing = numbers(without_citations(row[field])) - known
        if missing:
            out[field] = missing
    return out


def source_problems(row: dict, label: str) -> list[str]:
    """Structural problems in the sourcing columns of one row of any of the three tables."""
    out = []
    if row["status"] not in STATUS:
        out.append(f"{label}: status {row['status']!r}")
    if row["source_kind"] not in SOURCE_KINDS:
        out.append(f"{label}: source_kind {row['source_kind']!r}")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["accessed"]):
        out.append(f"{label}: accessed date {row['accessed']!r}")
    if not row["source_url"].startswith("https://"):
        out.append(f"{label}: source_url is not an https link")
    if row["status"] == "VERIFIED" and not row["quote"].strip():
        out.append(f"{label}: VERIFIED without a quotation")
    if len(row["quote"]) > MAX_QUOTE.get(row["source_kind"], 0):
        out.append(f"{label}: quotation longer than {MAX_QUOTE.get(row['source_kind'], 0)} characters")
    if row["source_kind"] == "SSO":
        if not (row["sso_path"] and row["sso_provision"]):
            out.append(f"{label}: SSO row without path or provision")
        elif row["source_url"] != sso.provision_url(row["sso_path"], row["sso_provision"]):
            out.append(f"{label}: source_url does not match the SSO path and provision")
    elif row["sso_path"] or row["sso_provision"]:
        out.append(f"{label}: agency row with SSO path or provision")
    if row["source_kind"] == "POINTER" and (row["status"] != "UNVERIFIED" or not row.get("note", "").strip()):
        out.append(f"{label}: a pointer row must be UNVERIFIED and must say why in its note")
    return out


def validate(obligations: list[dict], evidence: list[dict], watch: list[dict]) -> list[str]:
    """Every structural problem found in the three tables (an empty list means none)."""
    out = []
    ids = [r["id"] for r in obligations]
    if ids != [f"OB-{i:03d}" for i in range(1, len(ids) + 1)]:
        out.append("obligation ids are not OB-001, OB-002, ... in order")
    for r in obligations:
        lab = r["id"]
        out += source_problems(r, lab)
        if r["obligation_type"] not in OBLIGATION_TYPES:
            out.append(f"{lab}: obligation_type {r['obligation_type']!r}")
        if r["applicability"] not in APPLICABILITY:
            out.append(f"{lab}: applicability {r['applicability']!r}")
        if r["applicability"] != "APPLIES" and not r["applicability_note"].strip():
            out.append(f"{lab}: {r['applicability']} without the fact it depends on")
        for field in ("domain", "instrument", "provision", "regulator", "obligation", "duty_holder", "frequency",
                      "lead_time", "penalty"):
            if not r[field].strip():
                out.append(f"{lab}: empty {field}")
        for field, missing in untraceable_numbers(r, evidence).items():
            out.append(f"{lab}: {field} contains {sorted(missing)} found in none of its quotations")
    ev_ids = [e["id"] for e in evidence]
    if ev_ids != [f"EV-{i:03d}" for i in range(1, len(ev_ids) + 1)]:
        out.append("evidence ids are not EV-001, EV-002, ... in order")
    for e in evidence:
        out += source_problems(e, e["id"])
        if e["obligation_id"] not in ids:
            out.append(f"{e['id']}: unknown obligation {e['obligation_id']!r}")
        if e["supports"] not in SUPPORTS:
            out.append(f"{e['id']}: supports {e['supports']!r}")
    w_ids = [w["id"] for w in watch]
    if w_ids != [f"RW-{i:02d}" for i in range(1, len(w_ids) + 1)]:
        out.append("watch ids are not RW-01, RW-02, ... in order")
    for w in watch:
        out += source_problems(w, w["id"])
        if w["kind"] not in WATCH_KINDS:
            out.append(f"{w['id']}: kind {w['kind']!r}")
        for ref in filter(None, (x.strip() for x in w["affects"].split(";"))):
            if ref not in ids:
                out.append(f"{w['id']}: affects unknown obligation {ref!r}")
        if w["effective_date"] and not re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", w["effective_date"]):
            out.append(f"{w['id']}: effective_date {w['effective_date']!r}")
    for r in obligations:
        for ref in filter(None, (x.strip() for x in r["watch_ref"].split(";"))):
            if ref not in w_ids:
                out.append(f"{r['id']}: watch_ref {ref!r} is not in the watch log")
    return out


def summary(obligations: list[dict], evidence: list[dict], watch: list[dict]) -> dict:
    def count(rows, key):
        out: dict = {}
        for r in rows:
            out[r[key]] = out.get(r[key], 0) + 1
        return dict(sorted(out.items()))
    return {
        "n_obligations": len(obligations),
        "by_status": count(obligations, "status"),
        "by_applicability": count(obligations, "applicability"),
        "by_domain": count(obligations, "domain"),
        "by_type": count(obligations, "obligation_type"),
        "by_regulator": count(obligations, "regulator"),
        "by_source_kind": count(obligations, "source_kind"),
        "n_instruments": len({r["instrument"] for r in obligations}),
        "n_evidence": len(evidence),
        "evidence_by_status": count(evidence, "status"),
        "n_watch": len(watch),
        "watch_by_kind": count(watch, "kind"),
        "watch_by_status": count(watch, "status"),
        "n_penalty_not_stated": sum(r["penalty"] == NOT_STATED for r in obligations),
        "n_conflicts": sum("CONFLICT" in r["note"] for r in obligations) + sum("CONFLICT" in w["note"] for w in watch),
        "accessed_range": [min(r["accessed"] for r in obligations), max(r["accessed"] for r in obligations)] if obligations else [],
    }
