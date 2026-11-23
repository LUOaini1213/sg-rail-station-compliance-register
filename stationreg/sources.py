"""Fetch, cache and normalise public source pages.

Source pages are copyrighted and are never committed: the cache directory is git-ignored and only the
URL, size and SHA-256 of each page go into data/sources_manifest.csv.

Singapore Statutes Online (SSO) has two access rules that this module enforces in code:
  * its Terms of Use allow extraction by automated means only between 3 a.m. and 7 a.m. Singapore time;
  * its robots.txt asks for a crawl delay of 6 seconds (this module waits longer, see SSO_DELAY_S).
Outside the window an SSO page can be read from the cache but is never requested. If the site answers
with a bot-detection challenge instead of a page, fetching stops at once: the challenge is not attempted
and the request is not retried.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import re
import subprocess
import time
import unicodedata
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache" / "raw"
UA = "legislation-lookup-script/1.0 (low volume; personal research, non-commercial)"   # says plainly that it is a script
SGT = dt.timezone(dt.timedelta(hours=8))
SSO_HOST = "sso.agc.gov.sg"
SSO_WINDOW = (3, 7)          # hours, Singapore time: [3, 7)
SSO_DELAY_S = 120.0          # robots.txt asks for 6 seconds; the site challenged this client at 6 and at 60, so wait two minutes
OTHER_DELAY_S = 2.0
# Hosts whose published terms rule out copying pages by an automatic device without written permission.
# They are never requested by this code; the obligations they administer are sourced from the statutes.
NO_SCRIPT_HOSTS = {"www.nea.gov.sg": "NEA Terms of Use: no robot, spider or other automatic device to copy pages"}
INLINE = r"(?i)</?(b|strong|em|i|span|a|u|sup|sub|font|small|mark)(\s[^>]*)?>"


class OutsideWindow(RuntimeError):
    """Raised when an SSO page is not cached and the permitted extraction window is closed."""


class Challenged(RuntimeError):
    """Raised when a site answers with a bot-detection challenge or an empty body; never retried automatically."""


class NotPermitted(RuntimeError):
    """Raised for a host whose terms of use do not allow pages to be copied by script."""


def host(url: str) -> str:
    return re.sub(r"^https?://", "", url).split("/")[0].lower()


def is_sso(url: str) -> bool:
    return host(url) == SSO_HOST


def sso_window_open(now: dt.datetime | None = None) -> bool:
    """True when `now` (any timezone-aware time; default the present) is inside 03:00-07:00 Singapore time."""
    now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(SGT)
    return SSO_WINDOW[0] <= now.hour < SSO_WINDOW[1]


def norm(s: str) -> str:
    """Whitespace and typographic normalisation used on both the page text and the quote."""
    s = unicodedata.normalize("NFKC", s)
    for a, b in (("‘", "'"), ("’", "'"), ("“", '"'), ("”", '"'), ("–", "-"),
                 ("—", "-"), ("−", "-"), ("‑", "-"), ("‐", "-"), ("­", ""),
                 ("​", ""), ("﻿", "")):
        s = s.replace(a, b)
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"\s+([,.;:)])", r"\1", s)
    s = re.sub(r"\(\s+", "(", s)
    return s.strip()


def html_text(t: str) -> str:
    t = re.sub(r"(?is)<(script|style|noscript|svg).*?</\1>", "", t)
    t = re.sub(r"(?s)<!--.*?-->", "", t)
    t = re.sub(INLINE, "", t)
    return html.unescape(re.sub(r"<[^>]+>", "\n", t))


def page_text(raw: Path) -> str:
    data = raw.read_bytes()
    if data[:5] == b"%PDF-":
        from pypdf import PdfReader
        return "\n".join((p.extract_text() or "") for p in PdfReader(str(raw)).pages)
    return html_text(data.decode("utf-8", errors="replace"))


def cache_path(url: str, cache: Path = CACHE) -> Path:
    return cache / hashlib.sha256(url.encode()).hexdigest()[:20]


def _stamp(url: str, cache: Path) -> Path:
    return cache / (".last_" + re.sub(r"[^a-z0-9.]", "_", host(url)))


def _wait(url: str, cache: Path) -> None:
    """Keep at least the per-host delay after the end of the previous request to the same host, across processes."""
    stamp = _stamp(url, cache)
    delay = SSO_DELAY_S if is_sso(url) else OTHER_DELAY_S
    if stamp.exists():
        gap = time.time() - stamp.stat().st_mtime
        if gap < delay:
            time.sleep(delay - gap)


def fetch(url: str, cache: Path = CACHE, refresh: bool = False) -> Path:
    """Return the cached copy of `url`, requesting it first if needed and allowed."""
    if host(url) in NO_SCRIPT_HOSTS:
        raise NotPermitted(f"{url}: {NO_SCRIPT_HOSTS[host(url)]}")
    cache.mkdir(parents=True, exist_ok=True)
    raw = cache_path(url, cache)
    if not refresh and raw.exists() and raw.stat().st_size > 0:
        return raw
    if is_sso(url) and not sso_window_open():
        raise OutsideWindow(f"{url}: not cached, and SSO may only be extracted by script from 03:00 to 07:00 SGT")
    _wait(url, cache)
    wire = urllib.parse.quote(url, safe=":/?&=%#+,;@()~!*'$[]")   # percent-encode non-ASCII characters
    done = subprocess.run(["curl", "-sL", "-m", "90", "-A", UA, "-o", str(raw), "-w", "%{http_code}", wire],
                          check=False, capture_output=True, text=True)
    code = (getattr(done, "stdout", "") or "").strip()
    size = raw.stat().st_size if raw.exists() else 0
    _stamp(url, cache).write_text("", encoding="utf-8")
    (cache / ".log").open("a", encoding="utf-8").write(
        "\t".join((dt.datetime.now(SGT).isoformat(timespec="seconds"), url, str(size), code)) + "\n")
    if is_sso(url) and (size == 0 or code != "200"):
        raw.unlink(missing_ok=True)
        raise Challenged(f"{url}: HTTP {code or '?'} with {size} bytes; the site is challenging or blocking automated requests")
    return raw


def sha256(raw: Path) -> str:
    return hashlib.sha256(raw.read_bytes()).hexdigest()


def text_of(url: str, cache: Path = CACHE) -> str:
    """Normalised text of a cached page ('' when it is not cached)."""
    raw = cache_path(url, cache)
    if not raw.exists() or raw.stat().st_size == 0:
        return ""
    return norm(page_text(raw))
