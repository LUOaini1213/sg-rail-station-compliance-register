"""Research helper for cached legislation.

Usage: python scripts/law.py PATH                     table of contents (anchor id and heading)
       python scripts/law.py PATH --prov ID [MAX]     text of one provision
       python scripts/law.py PATH REGEX [WIDTH]       provisions matching a regular expression, with context
       python scripts/law.py PATH --timeline          version history shown on the page
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from stationreg import sso  # noqa: E402


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    doc = sso.load_document(args[0])
    if doc is None:
        print("not cached:", args[0])
        return 1
    provs = doc["provisions"]
    if len(args) == 1:
        print(f"{doc['title']} | {doc['status']} | {len(provs)} provisions")
        print("; ".join(f"{k}{v['heading'][:60]}" for k, v in provs.items()))
    elif args[1] == "--timeline":
        print(doc["title"], "|", doc["status"])
        print("; ".join(f"{t['date']} {t['note']}" for t in doc["timeline"][-12:]))
    elif args[1] == "--prov":
        cap = int(args[3]) if len(args) > 3 else 3000
        for pid in args[2].split(","):
            p = provs.get(pid)
            print(f"[{pid}] {p['text'][:cap] if p else 'NO SUCH PROVISION'}\n")
    else:
        width = int(args[2]) if len(args) > 2 else 220
        for k, v in provs.items():
            for m in list(re.finditer(args[1], v["text"], flags=re.I))[:2]:
                a, b = max(0, m.start() - width), min(len(v["text"]), m.end() + width)
                print(f"[{k}] ...{v['text'][a:b]}...")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
