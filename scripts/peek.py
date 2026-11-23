"""Research helper: fetch a page into the cache and print its main text or the text around search terms.

Usage: python scripts/peek.py URL [term ...] [--width N] [--main] [--max N] [--hits N]
  --main   print the text between the first "Last updated" marker and the footer
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from stationreg import sources  # noqa: E402


def opt(args: list, name: str, default: int) -> int:
    if name in args:
        i = args.index(name)
        value = int(args[i + 1])
        del args[i:i + 2]
        return value
    return default


def main_text(text: str) -> str:
    starts = [m.start() for m in re.finditer(r"(?i)last updated( on)?:? \d|On this page", text)]
    a = starts[0] if starts else 0
    ends = [m.start() for m in re.finditer(r"Back to top|See all pages|Report Vulnerability", text) if m.start() > a + 200]
    b = ends[0] if ends else len(text)
    return text[a:b]


def main() -> int:
    args = sys.argv[1:]
    width, cap, hits = opt(args, "--width", 300), opt(args, "--max", 6000), opt(args, "--hits", 2)
    want_main = "--main" in args
    args = [a for a in args if a != "--main"]
    url, terms = args[0], args[1:]
    raw = sources.fetch(url)
    text = sources.norm(sources.page_text(raw))
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"[{raw.stat().st_size} bytes, {len(text)} chars] {url}")
    if want_main:
        print(main_text(text)[:cap])
    for term in terms:
        for m in list(re.finditer(term, text, flags=re.I))[:hits]:
            a, b = max(0, m.start() - width), min(len(text), m.end() + width)
            print(f"--- {term} @ {m.start()}\n{text[a:b]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
