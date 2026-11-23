"""Read legislation from Singapore Statutes Online (SSO) into a local, git-ignored working cache.

A document (an Act or a piece of subsidiary legislation) is read through a small number of ordinary
page requests: its whole-document page (which carries the table of contents and the first part of the
text) and, where later provisions are needed, one page that lists them in SSO's own "ProvIds" form.
The text is split into provisions keyed by SSO's anchor ids (for example "pr35-" for section 35), so
that a quotation can be checked against the exact provision it is attributed to. Every request goes
through stationreg.sources.fetch, which enforces SSO's permitted window for automated extraction
(03:00 to 07:00 Singapore time), a long gap between requests, and a hard stop on any bot challenge.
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


def whole_url(path: str) -> str:
    return f"{BASE}{path}?WholeDoc=1"


def provisions_url(path: str, ids: list[str]) -> str:
    return f"{BASE}{path}?ProvIds={','.join(ids)}"


def slug(path: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", path).strip("_")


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


def toc(page: str) -> list[list[str]]:
    """Table of contents as [anchor id, label] pairs, parts and provisions in page order."""
    out, seen = [], set()
    for pid, label in re.findall(r'<input[^>]*?name="item" value="([^"]+)"[^>]*>\s*<label[^>]*>(.*?)</label>', page, flags=re.S):
        if pid not in seen and not pid.endswith("."):          # "root-." and "toc-." are page controls, not provisions
            seen.add(pid)
            out.append([pid, sources.norm(sources.html_text(label))])
    return out


def split_provisions(doc_html: str) -> dict[str, dict]:
    """Split page HTML into provisions: {anchor id: {'heading': ..., 'text': ...}}.

    A provision starts at a heading cell whose id looks like "pr35-" and runs to the next such start.
    """
    marks = [(m.start(), m.group(1)) for m in re.finditer(r'<td class="prov1Hdr" id="(pr[0-9A-Za-z]+-)"', doc_html)]
    out: dict[str, dict] = {}
    for k, (pos, pid) in enumerate(marks):
        end = marks[k + 1][0] if k + 1 < len(marks) else len(doc_html)
        chunk = doc_html[pos:end]
        text = sources.norm(sources.html_text(chunk))
        text = text.split(" Singapore Statutes Online FAQs Feedback", 1)[0]     # page footer after the last provision
        heading = sources.norm(sources.html_text(chunk.split("</td>", 1)[0] + "</td>"))
        if pid not in out:                      # the first copy wins if a provision was requested twice
            out[pid] = {"heading": heading, "text": text}
    return out


def _pages_file(path: str) -> Path:
    return STORE / (slug(path) + ".pages.json")


def _pages(path: str) -> list[str]:
    f = _pages_file(path)
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []


def request(path: str, ids: list[str] | None = None, refresh: bool = False) -> dict:
    """Fetch one page of a document (the whole-document page, or the listed provisions) and rebuild its record."""
    STORE.mkdir(parents=True, exist_ok=True)
    url = provisions_url(path, ids) if ids else whole_url(path)
    sources.fetch(url, refresh=refresh)
    pages = _pages(path)
    if url not in pages:
        pages.append(url)
        _pages_file(path).write_text(json.dumps(pages, indent=1), encoding="utf-8")
    return rebuild(path)


def rebuild(path: str) -> dict:
    """Assemble the record of a document from every page of it in the cache and save it under .cache/sso/."""
    texts = []
    for url in _pages(path):
        raw = sources.cache_path(url)
        if raw.exists() and raw.stat().st_size > 0:
            texts.append(raw.read_text(encoding="utf-8", errors="replace"))
    first = texts[0] if texts else ""
    provisions: dict[str, dict] = {}
    for t in texts:
        for pid, p in split_provisions(t).items():
            provisions.setdefault(pid, p)
    record = {"path": path, "title": title_of(first), "status": status_line(first), "timeline": timeline(first),
              "toc": toc(first), "provisions": provisions}
    (STORE / (slug(path) + ".json")).write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    return record


def store_document(path: str, refresh: bool = False) -> dict:
    """Fetch the whole-document page (if not cached) and return the record."""
    return request(path, None, refresh=refresh)


def load_document(path: str) -> dict | None:
    f = STORE / (slug(path) + ".json")
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
