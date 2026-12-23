"""Repository hygiene: disclaimers, provenance, privacy, generated documents and recorded checks."""
import csv
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from stationreg import register

ROOT = Path(__file__).resolve().parent.parent
TEXT_SUFFIXES = {".md", ".py", ".csv", ".json", ".txt", ".yml", ".yaml", ".html", ".ini", ".cfg", ""}


def tracked() -> list[Path]:
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split("\n")
    return [ROOT / f for f in out if f]


def test_readme_opens_with_the_required_note():
    head = (ROOT / "README.md").read_text(encoding="utf-8")[:1600]
    assert head.startswith("# sg-rail-station-compliance-register")
    for phrase in ("Read this first", "Personal portfolio project", "AI assistance", "not affiliated with", "endorsed by",
                   "no non-public information", "not legal advice", "Wenjie Luo (GitHub LUOaini1213)"):
        assert phrase in head, phrase
    assert "Copyright (c) 2026 Wenjie Luo (LUOaini1213)" in (ROOT / "LICENSE").read_text(encoding="utf-8")


def test_statute_site_conditions_are_stated_wherever_legislation_is_quoted():
    for name in ("README.md", "docs/register.md", "docs/DATA_SOURCES.md", "docs/briefing_note.md"):
        text = re.sub(r"\s+", " ", (ROOT / name).read_text(encoding="utf-8"))
        assert "copyright of the Singapore Government" in text, name
        assert "permission of the Attorney-General's Chambers" in text, name
        assert "latest version" in text, name
    note = (ROOT / "docs" / "briefing_note.md").read_text(encoding="utf-8")
    assert "not legal advice" in note and "not the register of any real station" in note


def test_no_personal_or_local_details_in_tracked_files():
    patterns = {
        "email address": r"[A-Za-z0-9._%+-]+@(?!v\d)[A-Za-z0-9-]+\.[A-Za-z]{2,}",
        "local path": r"(?i)\b[a-z]:[\\/]{1,2}users\b|(?<![\w./-])/(?:(?:mnt/)?[a-z]/users|users|home)/[a-z]",
        "phone number": r"(?<![\d.])(?:\+65[ -]?)?[689]\d{3}[ -]\d{4}(?![\d.])",
        "token": r"gh[pous]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}",
    }
    allowed_email = {"noreply@anthropic.com"}
    for path in tracked():
        if path.suffix not in TEXT_SUFFIXES | {".xlsx"} or not path.exists():
            continue
        if path.suffix == ".xlsx":
            with zipfile.ZipFile(path) as z:
                text = "\n".join(z.read(n).decode("utf-8", errors="replace") for n in z.namelist())
        else:
            text = path.read_text(encoding="utf-8", errors="replace")
        for label, pat in patterns.items():
            for m in re.finditer(pat, text):
                if label == "email address" and (m.group(0) in allowed_email or path.name == "test_repo.py"):
                    continue
                if path.name == "test_repo.py":
                    continue
                raise AssertionError(f"{label} in {path.relative_to(ROOT)}: {m.group(0)}")


def test_no_employer_or_internship_is_mentioned():
    for path in tracked():
        if path.suffix in {".md", ".html"}:
            text = path.read_text(encoding="utf-8", errors="replace").lower()
            assert "internship" not in text and "my employer" not in text, path.name


def test_repository_is_small():
    total = sum(p.stat().st_size for p in tracked() if p.exists())
    assert total < 30 * 1024 * 1024


def test_every_data_file_is_in_the_provenance_table():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = readme.split("## Provenance", 1)[1].split("\n## ", 1)[0]
    for path in tracked():
        rel = path.relative_to(ROOT).as_posix()
        if rel.startswith("data/"):
            assert f"`{rel}`" in section, f"{rel} is not in the provenance table"
    labels = set(re.findall(r"\b(REAL|DERIVED|ASSUMPTION|ILLUSTRATIVE|SYNTHETIC)\b", section))
    assert {"REAL", "DERIVED", "ASSUMPTION", "SYNTHETIC"} <= labels


def test_synthetic_inputs_are_labelled_in_their_file_names_or_fields():
    names = [p.name for p in (ROOT / "data").glob("*synthetic*")]
    assert "assets_synthetic.csv" in names and "completion_log_synthetic.csv" in names
    assert "ASSUMPTION" in json.loads((ROOT / "data" / "config.json").read_text(encoding="utf-8"))["label"]
    assert "ASSUMPTION" in json.loads((ROOT / "data" / "risk_scales.json").read_text(encoding="utf-8"))["label"]


def test_source_check_agrees_with_the_tables():
    from scripts.verify_register import quote_hash
    check = json.loads((ROOT / "results" / "source_check.json").read_text(encoding="utf-8"))
    obligations, evidence, watch = register.load()
    rows = {(t, r["id"]): r for t, table in (("obligations", obligations), ("evidence", evidence), ("watch", watch)) for r in table}
    extra = {("checklist", r["id"]): r for r in register.read(ROOT / "data" / "checklist_fire_certificate.csv")}
    rows.update(extra)
    assert {(x["table"], x["id"]) for x in check["rows"]} == set(rows)
    for x in check["rows"]:
        r = rows[(x["table"], x["id"])]
        assert x["status"] == r["status"], x["id"]
        if r["status"] == "VERIFIED":
            assert x["quote_found"] is True, f"{x['id']} is marked VERIFIED but its quotation was not found at the last check"
            assert x["quote_sha256"] == quote_hash(r["quote"]), f"{x['id']}: the quotation was edited after it was last checked"
    assert check["verified_but_not_confirmed"] == [] and check["holidays_not_found"] == []
    manifest = {m["url"] for m in csv.DictReader((ROOT / "data" / "sources_manifest.csv").open(encoding="utf-8"))}
    for r in rows.values():
        if r["status"] == "VERIFIED":
            url = f"https://sso.agc.gov.sg/{r['sso_path']}" if r["source_kind"] == "SSO" else r["source_url"]
            assert url in manifest, f"{r['id']}: source is not in the manifest"


def test_source_check_without_its_sources_does_not_touch_the_record(tmp_path, monkeypatch):
    from scripts import verify_register as vr
    out, manifest = tmp_path / "check.json", tmp_path / "manifest.csv"
    for name, path, src in (("OUT", out, vr.OUT), ("MANIFEST", manifest, vr.MANIFEST)):
        path.write_bytes(src.read_bytes())
        monkeypatch.setattr(vr, name, path)
    before = out.read_bytes(), manifest.read_bytes()
    monkeypatch.setattr(vr.sso, "load_document", lambda path: None)
    monkeypatch.setattr(vr.sources, "cache_path", lambda url: tmp_path / "empty")
    for args in (["--offline"], ["--offline", "--agency"]):
        monkeypatch.setattr(vr.sys, "argv", ["verify_register.py", *args])
        assert vr.main() == 1
        assert (out.read_bytes(), manifest.read_bytes()) == before


def test_dashboard_shows_the_base_miss_chance():
    mc = json.loads((ROOT / "results" / "montecarlo.json").read_text(encoding="utf-8"))
    shown = re.search(r"base chance of ([\d.]+)%", (ROOT / "docs" / "dashboard.html").read_text(encoding="utf-8"))
    assert float(shown.group(1)) == pytest.approx(100 * mc["assumptions"]["base_miss_probability"])


def test_generated_documents_are_up_to_date():
    done = subprocess.run([sys.executable, "scripts/build_docs.py", "--check"], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr


def test_mutation_record_is_complete():
    data = json.loads((ROOT / "results" / "mutation.json").read_text(encoding="utf-8"))
    from scripts import mutate
    assert data["n_mutants"] == len(mutate.MUTANTS) >= 60
    assert {"first", "final"} <= set(data)
    equivalent = {e["id"] for e in data["equivalent"]}
    assert all(e["reason"].strip() for e in data["equivalent"])
    survivors = {s["id"] for s in data["final"]["survivors"]}
    assert survivors <= equivalent, f"unexplained surviving mutants: {sorted(survivors - equivalent)}"
    assert data["final"]["total"] == len(mutate.MUTANTS)
    assert data["first"]["killed"] <= data["final"]["killed"]
    assert data["tests_collected"] == mutate.count_tests()          # the README quotes this count


@pytest.mark.golden
def test_committed_results_match_a_fresh_run(tmp_path, monkeypatch):
    from stationreg import pipeline
    committed = {n: json.loads((ROOT / "results" / n).read_text(encoding="utf-8"))
                 for n in ("register.json", "calendar.json", "risk.json", "montecarlo.json")}
    events = (ROOT / "results" / "calendar_events.csv").read_text(encoding="utf-8")
    monkeypatch.setattr(pipeline, "RESULTS", tmp_path)
    pipeline.run_all()
    for name, old in committed.items():
        assert json.loads((tmp_path / name).read_text(encoding="utf-8")) == old, name
    assert (tmp_path / "calendar_events.csv").read_text(encoding="utf-8") == events
