"""Register checks on fixture rows, then on the committed tables."""
import copy

from stationreg import register, sso

URL = sso.provision_url("Act/FSA1993", "pr35-")


def ob(**kw):
    row = {"id": "OB-001", "domain": "Fire safety", "instrument": "Fire Safety Act 1993", "provision": "s 35",
           "regulator": "SCDF", "obligation_type": "CERTIFICATE", "obligation": "Hold a fire certificate",
           "duty_holder": "A person", "frequency": "Every 12 months", "lead_time": "2 months before expiry",
           "penalty": "Fine not exceeding $10,000", "source_kind": "SSO", "sso_path": "Act/FSA1993",
           "sso_provision": "pr35-", "source_url": URL, "accessed": "2026-11-24",
           "quote": "valid for 12 months; apply 2 months before; fine not exceeding $10,000", "status": "VERIFIED",
           "applicability": "LIKELY", "applicability_note": "Depends on the occupant load", "watch_ref": "", "note": ""}
    row.update(kw)
    return row


def ev(**kw):
    row = {"id": "EV-001", "obligation_id": "OB-001", "supports": "penalty", "source_kind": "AGENCY", "sso_path": "",
           "sso_provision": "", "source_url": "https://www.scdf.gov.sg/x", "accessed": "2026-11-24",
           "quote": "liable to a fine not exceeding $5,000", "status": "VERIFIED", "note": ""}
    row.update(kw)
    return row


def rw(**kw):
    row = {"id": "RW-01", "instrument": "Fire Safety Act 1993", "change": "c", "effective_date": "2026-04-01",
           "kind": "IN FORCE", "affects": "OB-001", "source_kind": "AGENCY", "sso_path": "", "sso_provision": "",
           "source_url": "https://www.scdf.gov.sg/x", "accessed": "2026-11-24", "quote": "from 1 April 2026",
           "status": "VERIFIED", "note": ""}
    row.update(kw)
    return row


def test_clean_fixture_has_no_problems():
    assert register.validate([ob(watch_ref="RW-01")], [ev()], [rw()]) == []


def test_numbers_and_traceability():
    assert register.numbers("Fine not exceeding $10,000 or 6 months; twice a year") == {"10000", "6", "2"}
    assert register.numbers("within 72 hours, at 1.5 m") == {"72", "1.5"}
    assert register.numbers("annual return; half-yearly test") == {"1", "6"}
    row = ob(penalty="Fine not exceeding $20,000")
    assert register.untraceable_numbers(row, []) == {"penalty": {"20000"}}
    assert register.untraceable_numbers(row, [ev(quote="a fine not exceeding $20,000")]) == {}
    assert register.untraceable_numbers(row, [ev(quote="a fine not exceeding $20,000", obligation_id="OB-002")]) != {}
    problems = register.validate([row], [], [])
    assert any("penalty contains ['20000']" in p for p in problems)
    assert register.untraceable_numbers(ob(frequency="Every 5 years"), []) == {"frequency": {"5"}}
    assert register.without_citations("Offence under s 35(4); see reg 8 and ss 107, Schedule 2").split() == ["Offence", "under", ";", "see", "and", ","]
    assert register.untraceable_numbers(ob(penalty="Offence under s 35(4): fine not exceeding $10,000 (s 107)"), []) == {}
    assert register.untraceable_numbers(ob(penalty="Offence under s 35(4): fine not exceeding $30,000"), []) == {"penalty": {"30000"}}
    assert register.untraceable_numbers(ob(lead_time=register.NOT_STATED, penalty=register.NOT_STATED), []) == {}


def expect(problem_part, obligations=None, evidence=None, watch=None):
    problems = register.validate(obligations if obligations is not None else [ob()], evidence or [], watch or [])
    assert any(problem_part in p for p in problems), problems


def test_each_structural_rule_fires():
    expect("VERIFIED without a quotation", [ob(quote=" ", frequency="x", lead_time="x", penalty="x")])
    expect("source_url does not match", [ob(source_url=URL.replace("pr35", "pr36"))])
    expect("SSO row without path or provision", [ob(sso_provision="")])
    expect("agency row with SSO path", [ob(source_kind="AGENCY", source_url="https://www.scdf.gov.sg/x")])
    expect("quotation longer than 300", [ob(source_kind="AGENCY", sso_path="", sso_provision="",
                                           source_url="https://www.scdf.gov.sg/x", quote="12 2 $10,000 " + "x" * 300)])
    expect("quotation longer than 600", [ob(quote="12 2 $10,000 " + "x" * 600)])
    expect("without the fact it depends on", [ob(applicability="DEPENDS ON FACTS", applicability_note="")])
    expect("applicability 'MAYBE'", [ob(applicability="MAYBE")])
    expect("obligation_type 'TASK'", [ob(obligation_type="TASK")])
    expect("status 'CHECKED'", [ob(status="CHECKED")])
    expect("accessed date", [ob(accessed="24 Nov 2026")])
    expect("not an https link", [ob(source_kind="AGENCY", sso_path="", sso_provision="", source_url="http://x")])
    expect("empty duty_holder", [ob(duty_holder="")])
    expect("obligation ids are not", [ob(id="OB-002")])
    expect("unknown obligation 'OB-009'", evidence=[ev(obligation_id="OB-009")])
    expect("supports 'everything'", evidence=[ev(supports="everything")])
    expect("evidence ids are not", evidence=[ev(id="EV-002")])
    expect("kind 'RUMOUR'", watch=[rw(kind="RUMOUR")])
    expect("affects unknown obligation 'OB-777'", watch=[rw(affects="OB-001; OB-777")])
    expect("effective_date", watch=[rw(effective_date="April 2026")])
    expect("watch ids are not", watch=[rw(id="RW-02")])
    expect("watch_ref 'RW-09' is not in the watch log", [ob(watch_ref="RW-09")], watch=[rw()])
    assert register.validate([ob(applicability="APPLIES", applicability_note="")], [], []) == []


def test_summary_counts():
    rows = [ob(), ob(id="OB-002", status="UNVERIFIED", applicability="APPLIES", domain="Electrical",
                     penalty=register.NOT_STATED, note="CONFLICT: two figures")]
    s = register.summary(rows, [ev()], [rw(note="CONFLICT with the page")])
    assert s["n_obligations"] == 2 and s["by_status"] == {"UNVERIFIED": 1, "VERIFIED": 1}
    assert s["by_applicability"] == {"APPLIES": 1, "LIKELY": 1} and s["by_domain"] == {"Electrical": 1, "Fire safety": 1}
    assert s["n_penalty_not_stated"] == 1 and s["n_conflicts"] == 2 and s["n_evidence"] == 1 and s["n_watch"] == 1
    assert s["n_instruments"] == 1 and s["accessed_range"] == ["2026-11-24", "2026-11-24"]


def test_committed_register_is_clean_and_meets_the_brief():
    obligations, evidence, watch = register.load()
    assert register.validate(obligations, evidence, watch) == []
    assert len(obligations) >= 50
    domains = {r["domain"] for r in obligations}
    for needed in ("Fire safety", "Lifts and escalators", "Building structure and facade", "Electrical",
                   "Cooling and ventilation", "Environmental health", "Vector control", "Water and used water",
                   "Workplace safety and health", "Energy and sustainability", "Accessibility", "Security",
                   "Personal data", "Communications and signage", "Waste", "Rail regulation",
                   "Cross-border arrangements"):
        assert needed in domains, needed
    for r in obligations + evidence + watch:
        assert r["status"] == "VERIFIED" or r.get("note", "").strip(), f"{r['id']} is UNVERIFIED with no explanation"


def test_station_specific_claims_are_only_made_from_station_specific_sources():
    obligations, _, _ = register.load()
    for r in obligations:
        text = (r["obligation"] + " " + r["applicability_note"]).lower()
        if "woodlands north" in text:
            assert r["source_kind"] == "AGENCY" or "Cross-Border" in r["instrument"], r["id"]
            assert "woodlands north" in r["quote"].lower() or "public statement" in r["applicability_note"].lower(), r["id"]


def test_fixture_helper_does_not_leak_between_tests():
    a = ob()
    b = copy.deepcopy(a)
    a["quote"] = ""
    assert b["quote"]


def test_pointer_rows_must_be_unverified_and_explained():
    pointer = dict(source_kind="POINTER", sso_path="", sso_provision="", source_url="https://www.example.gov.sg/page", quote="",
                   frequency="Not verified", lead_time="Not verified", penalty="Not verified")
    assert register.validate([ob(status="UNVERIFIED", note="Source read but not quoted", **pointer)], [], []) == []
    expect("a pointer row must be UNVERIFIED", [ob(status="UNVERIFIED", note="", **pointer)])
    expect("a pointer row must be UNVERIFIED", [ob(status="VERIFIED", note="x", **{**pointer, "quote": ""})])
    expect("quotation longer than 0", [ob(status="UNVERIFIED", note="x", **{**pointer, "quote": "some text"})])
