"""Place a page saved by hand from a browser into the working cache, so that the verifier can read it.

Usage: python scripts/import_saved_page.py URL FILE [SSO_PATH]
  URL       the address the page was saved from, exactly as cited in the register or as formed by
            stationreg.sso.whole_url / provisions_url for Singapore Statutes Online
  FILE      the saved HTML (or PDF) file
  SSO_PATH  for a Singapore Statutes Online page, the document path (for example Act/RTSA1995): the page is
            then added to that document's record and split into provisions

Opening a page in a browser and saving it is ordinary reading; nothing is requested by this script.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from stationreg import sources, sso  # noqa: E402


def main() -> int:
    url, file = sys.argv[1], Path(sys.argv[2])
    sources.CACHE.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(file, sources.cache_path(url))
    if len(sys.argv) > 3:
        path = sys.argv[3]
        sso.STORE.mkdir(parents=True, exist_ok=True)
        pages = sso._pages(path)
        if url not in pages:
            pages.append(url)
            sso._pages_file(path).write_text(json.dumps(pages, indent=1), encoding="utf-8")
        record = sso.rebuild(path)
        print(f"{path}: {record['title']!r}, {len(record['provisions'])} provisions available")
    else:
        print(f"cached {url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
