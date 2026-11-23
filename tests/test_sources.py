"""Source access rules and statute-page parsing, on fixtures only (no network)."""
import datetime as dt

import pytest

from stationreg import sources, sso

SGT = sources.SGT


def test_statute_site_window_is_three_to_seven_singapore_time():
    def at(h, m=0, tz=SGT):
        return dt.datetime(2026, 11, 24, h, m, tzinfo=tz)
    assert not sources.sso_window_open(at(2, 59))
    assert sources.sso_window_open(at(3, 0))
    assert sources.sso_window_open(at(6, 59))
    assert not sources.sso_window_open(at(7, 0))
    assert not sources.sso_window_open(at(15, 0))
    assert sources.sso_window_open(dt.datetime(2026, 11, 23, 19, 30, tzinfo=dt.timezone.utc))      # 03:30 in Singapore
    assert not sources.sso_window_open(dt.datetime(2026, 11, 24, 4, 0, tzinfo=dt.timezone.utc))    # noon in Singapore


def test_fetch_refuses_uncached_statute_page_outside_the_window(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(sources, "sso_window_open", lambda now=None: False)
    monkeypatch.setattr(sources.subprocess, "run", lambda *a, **k: calls.append(a))
    with pytest.raises(sources.OutsideWindow):
        sources.fetch("https://sso.agc.gov.sg/Act/FSA1993", cache=tmp_path)
    assert calls == []
    cached = sources.cache_path("https://sso.agc.gov.sg/Act/FSA1993", tmp_path)
    cached.write_text("<p>cached</p>", encoding="utf-8")
    assert sources.fetch("https://sso.agc.gov.sg/Act/FSA1993", cache=tmp_path) == cached      # the cache is always readable
    assert calls == []


def test_fetch_never_requests_a_host_on_the_no_script_list(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(sources.subprocess, "run", lambda *a, **k: calls.append(a))
    with pytest.raises(sources.NotPermitted):
        sources.fetch("https://www.nea.gov.sg/our-services/anything", cache=tmp_path)
    assert calls == []


class Reply:
    def __init__(self, code):
        self.stdout = code


def test_fetch_spaces_requests_to_the_same_host(tmp_path, monkeypatch):
    slept, calls = [], []
    monkeypatch.setattr(sources, "sso_window_open", lambda now=None: True)
    monkeypatch.setattr(sources.time, "sleep", lambda s: slept.append(s))

    def fake_run(cmd, **kw):
        calls.append(cmd)
        open(cmd[cmd.index("-o") + 1], "w").write("x")
        return Reply("200")
    monkeypatch.setattr(sources.subprocess, "run", fake_run)
    sources.fetch("https://sso.agc.gov.sg/Act/A", cache=tmp_path)
    sources.fetch("https://sso.agc.gov.sg/Act/B", cache=tmp_path)
    sources.fetch("https://www.mom.gov.sg/a", cache=tmp_path)
    sources.fetch("https://www.mom.gov.sg/b", cache=tmp_path)
    assert len(calls) == 4 and len(slept) == 2
    assert sources.SSO_DELAY_S - 1 < slept[0] <= sources.SSO_DELAY_S + 0.05      # file times are coarse on some systems
    assert sources.OTHER_DELAY_S - 1 < slept[1] <= sources.OTHER_DELAY_S + 0.05
    assert sources.SSO_DELAY_S >= 6.0          # never faster than the crawl delay the site's robots.txt asks for
    assert sources.is_sso("https://sso.agc.gov.sg/x") and not sources.is_sso("https://www.mom.gov.sg/")


def test_fetch_stops_on_a_bot_challenge_and_keeps_nothing(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(sources, "sso_window_open", lambda now=None: True)
    monkeypatch.setattr(sources.time, "sleep", lambda s: None)

    def challenged(cmd, **kw):
        calls.append(cmd)
        open(cmd[cmd.index("-o") + 1], "w").close()        # HTTP 202 with an empty body
        return Reply("202")
    monkeypatch.setattr(sources.subprocess, "run", challenged)
    with pytest.raises(sources.Challenged):
        sources.fetch("https://sso.agc.gov.sg/Act/A", cache=tmp_path)
    assert len(calls) == 1 and not sources.cache_path("https://sso.agc.gov.sg/Act/A", tmp_path).exists()

    def challenge_page(cmd, **kw):
        open(cmd[cmd.index("-o") + 1], "w").write("<html>challenge</html>")
        return Reply("202")
    monkeypatch.setattr(sources.subprocess, "run", challenge_page)
    with pytest.raises(sources.Challenged):
        sources.fetch("https://sso.agc.gov.sg/Act/B", cache=tmp_path)
    assert not sources.cache_path("https://sso.agc.gov.sg/Act/B", tmp_path).exists()


def test_norm_handles_typography_and_spacing():
    assert sources.norm("A  “fire certificate” — non‑compliant ( a ) ;") == 'A "fire certificate" - non-compliant (a);'
    assert sources.norm("valid­ity – 12​ months .") == "validity - 12 months."


PAGE = """<html><div class="global-vars" data-json='{"tocSysId":"toc-1","legisTitle":"Test Act 2000"}'></div>
<div>Status: Current version as at 24 Nov 2026 Print</div>
<div>18 Dec 2023 Amended by Act 23 of 2023</div><div>31 Dec 2021 2020 RevEd</div><div>01 Oct 2025 Amended by S 601/2025</div>
<p><input type="checkbox" class="x" name="item" value="P11-" id="PartID_1" /> <label for="PartID_1"><b>Part 1 PRELIMINARY</b></label></p>
<div><input type="checkbox" name="item" value="pr1-" class="c" id="a" /> <label for="a">1 Short title</label></div>
<div><input type="checkbox" name="item" value="pr2-" class="c" id="b" /> <label for="b">2 Fire certificate</label></div>
<div><input type="checkbox" name="item" value="pr2A-" class="c" id="c" /> <label for="c">2A Penalty</label></div>
<div><input type="checkbox" name="item" value="Sc1-" class="c" id="d" /> <label for="d">FIRST SCHEDULE Fees</label></div>
<table><tr><td class="prov1Hdr" id="pr1-"><span>Short title</span></td></tr></table>
<table><tr><td><strong>1.</strong> This Act is the Test Act 2000.</td></tr></table>
Singapore Statutes Online FAQs Feedback Sitemap</html>"""
PART = """<table><tr><td class="prov1Hdr" id="pr2-"><span>Fire certificate</span></td></tr></table>
<table><tr><td><strong>2.</strong>&#8212;(1)&#xA0;&#xA0;A person must not occupy a building unless there is a fire certificate.
<table><tr><td>(<em>a</em>)</td><td>first limb; or</td></tr></table></td></tr></table>
<table><tr><td class="prov1Hdr" id="pr2A-"><span>Penalty</span></td></tr></table><table><tr><td><strong>2A.</strong> A fine not exceeding $10,000.</td></tr></table>"""


def test_statute_page_parsing():
    assert sso.title_of(PAGE) == "Test Act 2000"
    assert sso.status_line(PAGE) == "Current version as at 24 Nov 2026"
    assert sso.timeline(PAGE) == [{"date": "2021-12-31", "note": "2020 RevEd"},
                                  {"date": "2023-12-18", "note": "Amended by Act 23 of 2023"},
                                  {"date": "2025-10-01", "note": "Amended by S 601/2025"}]
    assert sso.toc(PAGE) == [["P11-", "Part 1 PRELIMINARY"], ["pr1-", "1 Short title"], ["pr2-", "2 Fire certificate"],
                             ["pr2A-", "2A Penalty"], ["Sc1-", "FIRST SCHEDULE Fees"]]
    provs = sso.split_provisions(PAGE + "\n" + PART)
    assert list(provs) == ["pr1-", "pr2-", "pr2A-"]
    assert provs["pr1-"]["heading"] == "Short title"
    assert provs["pr1-"]["text"] == "Short title 1. This Act is the Test Act 2000."      # the page footer is cut off
    assert provs["pr2-"]["text"] == ("Fire certificate 2.-(1) A person must not occupy a building unless there is a "
                                     "fire certificate. (a) first limb; or")
    assert "fine not exceeding $10,000" in provs["pr2A-"]["text"] and "Fire certificate" not in provs["pr2A-"]["text"]
    assert sso.provision_url("Act/FSA1993", "pr35-") == "https://sso.agc.gov.sg/Act/FSA1993?ProvIds=pr35-#pr35-"
    assert sso.provisions_url("Act/T", ["pr2-", "pr2A-"]) == "https://sso.agc.gov.sg/Act/T?ProvIds=pr2-,pr2A-"


def test_a_document_is_assembled_from_the_pages_requested(tmp_path, monkeypatch):
    pages = {sso.whole_url("Act/T"): PAGE, sso.provisions_url("Act/T", ["pr2-", "pr2A-"]): PART}
    asked = []

    def fake_fetch(url, refresh=False):
        asked.append(url)
        f = sources.cache_path(url, tmp_path)
        f.write_text(pages[url], encoding="utf-8")
        return f
    monkeypatch.setattr(sources, "fetch", fake_fetch)
    monkeypatch.setattr(sources, "cache_path", lambda url, cache=tmp_path, _orig=sources.cache_path: _orig(url, tmp_path))
    monkeypatch.setattr(sso, "STORE", tmp_path / "sso")
    first = sso.request("Act/T")
    assert list(first["provisions"]) == ["pr1-"] and first["title"] == "Test Act 2000" and len(first["toc"]) == 5
    second = sso.request("Act/T", ["pr2-", "pr2A-"])
    assert list(second["provisions"]) == ["pr1-", "pr2-", "pr2A-"] and second["status"] == "Current version as at 24 Nov 2026"
    assert asked == [sso.whole_url("Act/T"), sso.provisions_url("Act/T", ["pr2-", "pr2A-"])]      # one request per page
    assert sso.load_document("Act/T")["provisions"]["pr2A-"]["heading"] == "Penalty"
    assert sso.load_document("Act/Missing") is None
