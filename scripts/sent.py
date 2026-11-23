"""Research helper: print the sentences of a page's main text that match a regular expression.

Usage: python scripts/sent.py URL REGEX [MAX_SENTENCES]
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.ctx import main_text  # noqa: E402


def main() -> int:
    url, pattern = sys.argv[1], sys.argv[2]
    cap = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        text = main_text(url)
    except Exception as exc:
        print(f"[FAILED {type(exc).__name__}] {url}")
        return 1
    sentences = re.split(r"(?<=[.!?:]) +(?=[A-Z0-9(])", text)
    hits = [s for s in sentences if re.search(pattern, s, flags=re.I) and len(s) < 520]
    print(f"[{len(text)} chars, {len(hits)} hits] {url}")
    for s in hits[:cap]:
        print("  -", s)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
