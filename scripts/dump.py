"""Research helper: fetch each URL given on stdin (or as arguments) and write its main text to .cache/text/."""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from stationreg import sources  # noqa: E402
from scripts.peek import main_text  # noqa: E402

OUT = sources.ROOT / ".cache" / "text"


def slug(url: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", re.sub(r"^https?://(www1?\.)?", "", url.lower())).strip("_")[-110:]


def main() -> int:
    urls = sys.argv[1:] or [u.strip() for u in sys.stdin if u.strip()]
    OUT.mkdir(parents=True, exist_ok=True)
    for url in urls:
        try:
            raw = sources.fetch(url)
            text = sources.norm(sources.page_text(raw))
        except Exception as exc:
            print("FAILED", url, type(exc).__name__, exc)
            continue
        body = text
        (OUT / (slug(url) + ".txt")).write_text(url + "\n" + body + "\n", encoding="utf-8")
        print(f"{len(text):>7} {len(body):>6} {slug(url)}.txt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
