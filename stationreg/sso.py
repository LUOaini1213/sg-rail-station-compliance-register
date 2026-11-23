"""Read legislation from Singapore Statutes Online (SSO) into a local, git-ignored working cache.

A document (an Act or a piece of subsidiary legislation) is requested as its whole-document page plus
the lazily loaded parts that page refers to, then split into provisions keyed by SSO's own anchor ids
(for example "pr35-" for section 35), so that a quotation can be checked against the exact provision
it is attributed to. Every request goes through stationreg.sources.fetch, which enforces SSO's
permitted window for automated extraction (03:00 to 07:00 Singapore time) and a six-second gap.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

from . import sources

BASE = "https://sso.agc.gov.sg/"
STORE = sources.ROOT / ".cache" / "sso"


def doc_url(path: str) -> str:
    return f"{BASE}{path}"


def provision_url(path: str, prov_id: str) -> str:
    """Public link to one provision, as SSO itself forms it."""
    return f"{BASE}{path}?ProvIds={prov_id}#{prov_id}"


def slug(path: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", path).strip("_")


def _global_vars(page: str) -> dict:
    out: dict = {}
    for blob in re.findall(r"global-vars\"\s+data-json='([^']*)'", page):
        try:
            out.update(json.loads(html.unescape(blob)))
        except json.JSONDecodeError:
            continue
    return out


def series_ids(page: str) -> list[str]:
    """Ids of the parts of the document that the whole-document page loads lazily, in page order."""
    ids = re.findall(r'class="dms"[^>]*data-field="seriesId"[^>]*data-term="([0-9a-f-]+)"', page)
    seen, out = set(), []
    for i in ids:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out


def fetch_document(path: str, refresh: bool = False) -> str:
    """Return the assembled HTML of a whole document, requesting what is not yet cached."""
    base_url = doc_url(path) + "?WholeDoc=1"
    page = sources.fetch(base_url, refresh=refresh).read_text(encoding="utf-8", errors="replace")
    toc = _global_vars(page).get("tocSysId", "")
    parts, done, queue = [page], set(), series_ids(page)
    while queue:                                 # a lazily loaded part may itself refer to further parts
        sid = queue.pop(0)
        if sid in done:
            continue
        done.add(sid)
        url = f"{BASE}Details/GetLazyLoadContent?TocSysId={toc}&SeriesId={sid}"
        part = sources.fetch(url, refresh=refresh).read_text(encoding="utf-8", errors="replace")
        parts.append(part)
        queue += [x for x in series_ids(part) if x not in done]
    return "\n".join(parts)


def title_of(page: str) -> str:
    m = re.search(r'"legisTitle":"([^"]*)"', html.unescape(page))
    return m.group(1) if m else ""


def status_line(page: str) -> str:
    """The status SSO prints under the title, for example "Current version as at 24 Nov 2026"."""
    text = sources.norm(sources.html_text(page))
    m = re.search(r"Status: (.{5,80}?) Print", text)
    return m.group(1) if m else ""


def timeline(page: str) -> list[dict]:
    """Version history shown on the document page: [{'date': 'YYYY-MM-DD', 'note': 'Amended by ...'}]."""
    months = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
    text = sources.norm(sources.html_text(page))
    out, seen = [], set()
    for d, mon, y, note in re.findall(
            r"(\d{2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) (\d{4}) "
            r"(Amended by (?:Act \d+ of \d{4}|S \d+/\d{4})|\d{4} RevEd|Act \d+ of \d{4}|S \d+/\d{4}|SL \d+/\d{4})", text):
        key = (f"{y}-{months[mon]:02d}-{d}", note)
        if key not in seen:
            seen.add(key)
            out.append({"date": key[0], "note": note})
    return sorted(out, key=lambda r: (r["date"], r["note"]))


def split_provisions(doc_html: str) -> dict[str, dict]:
    """Split assembled HTML into provisions: {anchor id: {'heading': ..., 'text': ...}}.

    A provision starts at an element whose id looks like "pr35-" (sections, regulations, paragraphs)
    or at a Schedule heading, and runs to the next such start.
    """
    marks = [(m.start(), m.group(1)) for m in re.finditer(r'<td class="prov1Hdr" id="(pr[0-9A-Za-z]+-)"', doc_html)]
    marks += [(m.start(), m.group(1)) for m in re.finditer(r'<td class="sHdr" id="(Sc[0-9A-Za-z]*-)"', doc_html)]
    marks.sort()
    out: dict[str, dict] = {}
    for k, (pos, pid) in enumerate(marks):
        end = marks[k + 1][0] if k + 1 < len(marks) else len(doc_html)
        chunk = doc_html[pos:end]
        text = sources.norm(sources.html_text(chunk))
        text = text.split(" Singapore Statutes Online FAQs Feedback", 1)[0]     # page footer after the last provision
        heading = sources.norm(sources.html_text(chunk.split("</td>", 1)[0] + "</td>"))
        if pid not in out:                      # the first copy wins if a part was loaded twice
            out[pid] = {"heading": heading, "text": text}
    return out


def store_document(path: str, refresh: bool = False) -> dict:
    """Fetch, split and save a document under .cache/sso/; return its summary record."""
    STORE.mkdir(parents=True, exist_ok=True)
    doc_html = fetch_document(path, refresh=refresh)
    base = doc_html.split("\n", 1)[0] if False else doc_html
    record = {
        "path": path,
        "title": title_of(doc_html),
        "status": status_line(doc_html),
        "timeline": timeline(doc_html),
        "provisions": split_provisions(doc_html),
    }
    (STORE / (slug(path) + ".json")).write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    return record


def load_document(path: str) -> dict | None:
    f = STORE / (slug(path) + ".json")
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def sl_listing(act_path: str, refresh: bool = False) -> list[tuple[str, str]]:
    """(path, title) of each piece of current subsidiary legislation listed under an Act."""
    page = sources.fetch(doc_url(act_path) + "?ViewType=Sl", refresh=refresh).read_text(encoding="utf-8", errors="replace")
    out, seen = [], set()
    for href, label in re.findall(r'href="/(SL/[^"?#]+)[^"]*"[^>]*>\s*([^<]{4,200})<', page):
        if href not in seen:
            seen.add(href)
            out.append((href, sources.norm(html.unescape(label))))
    return out
