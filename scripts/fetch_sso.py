"""Fetch pages of legislation from Singapore Statutes Online into the git-ignored working cache.

Usage: python scripts/fetch_sso.py [--wait-for-window] REQUEST_FILE
  REQUEST_FILE  one request per line: an SSO document path alone (whole-document page, which carries
                the table of contents and the first part of the text), or a path followed by a
                comma-separated list of SSO anchor ids, e.g. "Act/BCA1989 pr26-,pr27-,pr28-"

SSO's Terms of Use allow extraction by automated means only from 03:00 to 07:00 Singapore time. Both
that window and a long pause between requests are enforced in stationreg/sources.py. The script stops
at once if the window closes or the site answers with a bot challenge. Nothing fetched is committed.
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
    files = [a for a in args if not a.startswith("--")]
    sys.stdout.reconfigure(encoding="utf-8")
    if "--wait-for-window" in args and not sources.sso_window_open():
        now = dt.datetime.now(sources.SGT)
        opens = now.replace(hour=sources.SSO_WINDOW[0], minute=0, second=30, microsecond=0)
        if opens <= now:
            opens += dt.timedelta(days=1)
        print(f"waiting until {opens.isoformat(timespec='seconds')}", flush=True)
        time.sleep((opens - now).total_seconds())
    done: set[str] = set()
    while True:                      # the file is read again before each request, so lines can be appended while this runs
        lines = [ln.split("#")[0].split() for ln in Path(files[0]).read_text(encoding="utf-8").splitlines()]
        pending = [p for p in lines if p and " ".join(p) not in done]
        if not pending:
            break
        parts = pending[0]
        done.add(" ".join(parts))
        path, ids = parts[0], (parts[1].split(",") if len(parts) > 1 else None)
        try:
            rec = sso.request(path, ids)
            print(f"OK   {path} {','.join(ids) if ids else '(whole)'}: {rec['title']!r}, {len(rec['provisions'])} of "
                  f"{sum(1 for i, _ in rec['toc'] if i.startswith('pr'))} provisions cached, {rec['status']!r}", flush=True)
        except (sources.OutsideWindow, sources.Challenged) as exc:
            print("STOP", exc, flush=True)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
