"""Fetch legislation from Singapore Statutes Online into the git-ignored working cache.

Usage: python scripts/fetch_sso.py [--listings] [--refresh] [--wait-for-window] PATH_FILE
  PATH_FILE   text file with one SSO document path per line, e.g. "Act/FSA1993" or "SL/FSA1993-RG1"
  --listings  also fetch the subsidiary-legislation listing of every Act in the file
  --wait-for-window  sleep once until the permitted window opens, then start

SSO's Terms of Use allow extraction by automated means only from 03:00 to 07:00 Singapore time, and
its robots.txt asks for six seconds between requests. Both are enforced in stationreg/sources.py;
this script stops cleanly when the window closes. Nothing fetched here is committed.
"""
from __future__ import annotations

import datetime as dt
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from stationreg import sources, sso  # noqa: E402


def main() -> int:
    args = sys.argv[1:]
    refresh, listings = "--refresh" in args, "--listings" in args
    files = [a for a in args if not a.startswith("--")]
    paths = [ln.split("#")[0].strip() for ln in Path(files[0]).read_text(encoding="utf-8").splitlines()]
    paths = [p for p in paths if p]
    sys.stdout.reconfigure(encoding="utf-8")
    if "--wait-for-window" in args and not sources.sso_window_open():
        now = dt.datetime.now(sources.SGT)
        opens = now.replace(hour=sources.SSO_WINDOW[0], minute=0, second=30, microsecond=0)
        if opens <= now:
            opens += dt.timedelta(days=1)
        print(f"waiting until {opens.isoformat(timespec='seconds')}", flush=True)
        time.sleep((opens - now).total_seconds())
    log = (sso.STORE.parent / "sl_index.tsv")
    for path in paths:
        try:
            rec = sso.store_document(path, refresh=refresh)
            print(f"OK   {path}: {rec['title']!r}, {len(rec['provisions'])} provisions, status {rec['status']!r}", flush=True)
            if listings and path.startswith("Act/"):
                rows = sso.sl_listing(path, refresh=refresh)
                with log.open("a", encoding="utf-8") as fh:
                    for sl_path, title in rows:
                        fh.write(f"{path}\t{sl_path}\t{title}\n")
                print(f"     {len(rows)} subsidiary legislation links", flush=True)
        except sources.OutsideWindow as exc:
            print("STOP", exc, flush=True)
            return 2
        except Exception as exc:  # keep going: one unreadable document must not lose the rest
            print(f"FAIL {path}: {type(exc).__name__}: {exc}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
