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


def test_fetch_waits_six_seconds_between_statute_requests(tmp_path, monkeypatch):
    slept, calls = [], []
    monkeypatch.setattr(sources, "sso_window_open", lambda now=None: True)
    monkeypatch.setattr(sources.time, "sleep", lambda s: slept.append(s))

    def fake_run(cmd, check=False):
        calls.append(cmd)
        open(cmd[cmd.index("-o") + 1], "w").write("x")
    monkeypatch.setattr(sources.subprocess, "run", fake_run)
    sources.fetch("https://sso.agc.gov.sg/Act/A", cache=tmp_path)
    sources.fetch("https://sso.agc.gov.sg/Act/B", cache=tmp_path)
    sources.fetch("https://www.mom.gov.sg/a", cache=tmp_path)
    sources.fetch("https://www.mom.gov.sg/b", cache=tmp_path)
    assert len(calls) == 4 and len(slept) == 2
    assert 5.0 < slept[0] <= 6.0 and 1.0 < slept[1] <= 2.0
    assert sources.SSO_DELAY_S == 6.0 and sources.is_sso("https://sso.agc.gov.sg/x") and not sources.is_sso("https://www.mom.gov.sg/")


def test_norm_handles_typography_and_spacing():
    assert sources.norm("A  “fire certificate” — non‑compliant ( a ) ;") == 'A "fire certificate" - non-compliant (a);'
    assert sources.norm("valid­ity – 12​ months .") == "validity - 12 months."


PAGE = """<html><div class="global-vars" data-json='{"tocSysId":"toc-1","legisTitle":"Test Act 2000"}'></div>
<div>Status: Current version as at 24 Nov 2026 Print</div>
<div>18 Dec 2023 Amended by Act 23 of 2023</div><div>31 Dec 2021 2020 RevEd</div><div>01 Oct 2025 Amended by S 601/2025</div>
<table><tr><td class="prov1Hdr" id="pr1-"><span>Short title</span></td></tr></table>
<table><tr><td><strong>1.</strong> This Act is the Test Act 2000.</td></tr></table>
<div class="dms" data-field="seriesId" data-term="aaaa-1111"></div>
<div class="dms" data-field="seriesId" data-term="bbbb-2222"></div>
<div class="dms" data-field="seriesId" data-term="aaaa-1111"></div>
Singapore Statutes Online FAQs Feedback Sitemap</html>"""
PART = """<table><tr><td class="prov1Hdr" id="pr2-"><span>Fire certificate</span></td></tr></table>
<table><tr><td><strong>2.</strong>&#8212;(1)&#xA0;&#xA0;A person must not occupy a building unless there is a fire certificate.
<table><tr><td>(<em>a</em>)</td><td>first limb; or</td></tr></table></td></tr></table>
<table><tr><td class="prov1Hdr" id="pr2A-"><span>Penalty</span></td></tr></table><table><tr><td><strong>2A.</strong> A fine not exceeding $10,000.</td></tr></table>"""


def test_statute_page_parsing():
    assert sso.series_ids(PAGE) == ["aaaa-1111", "bbbb-2222"]
    assert sso.title_of(PAGE) == "Test Act 2000"
    assert sso.status_line(PAGE) == "Current version as at 24 Nov 2026"
    assert sso.timeline(PAGE) == [{"date": "2021-12-31", "note": "2020 RevEd"},
                                  {"date": "2023-12-18", "note": "Amended by Act 23 of 2023"},
                                  {"date": "2025-10-01", "note": "Amended by S 601/2025"}]
    provs = sso.split_provisions(PAGE + "\n" + PART)
    assert list(provs) == ["pr1-", "pr2-", "pr2A-"]
    assert provs["pr1-"]["heading"] == "Short title"
    assert provs["pr1-"]["text"] == "Short title 1. This Act is the Test Act 2000."      # the page footer is cut off
    assert provs["pr2-"]["text"] == ("Fire certificate 2.-(1) A person must not occupy a building unless there is a "
                                     "fire certificate. (a) first limb; or")
    assert "fine not exceeding $10,000" in provs["pr2A-"]["text"] and "Fire certificate" not in provs["pr2A-"]["text"]
    assert sso.provision_url("Act/FSA1993", "pr35-") == "https://sso.agc.gov.sg/Act/FSA1993?ProvIds=pr35-#pr35-"


def test_fetch_document_follows_nested_lazy_parts(tmp_path, monkeypatch):
    pages = {"https://sso.agc.gov.sg/Act/T?WholeDoc=1": PAGE,
             "https://sso.agc.gov.sg/Details/GetLazyLoadContent?TocSysId=toc-1&SeriesId=aaaa-1111":
                 PART + '<div class="dms" data-field="seriesId" data-term="cccc-3333"></div>',
             "https://sso.agc.gov.sg/Details/GetLazyLoadContent?TocSysId=toc-1&SeriesId=bbbb-2222": "<p>b</p>",
             "https://sso.agc.gov.sg/Details/GetLazyLoadContent?TocSysId=toc-1&SeriesId=cccc-3333": "<p>nested</p>"}
    asked = []

    def fake_fetch(url, refresh=False):
        asked.append(url)
        f = tmp_path / str(len(asked))
        f.write_text(pages[url], encoding="utf-8")
        return f
    monkeypatch.setattr(sources, "fetch", fake_fetch)
    doc = sso.fetch_document("Act/T")
    assert len(asked) == 4 and len(set(asked)) == 4
    assert "nested" in doc and "<p>b</p>" in doc and list(sso.split_provisions(doc)) == ["pr1-", "pr2-", "pr2A-"]
