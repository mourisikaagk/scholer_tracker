"""
Live check — run this on YOUR computer (with internet) before the demo / checkpoint.

    python scripts/check_live.py

For each official page it shows: robots.txt decision, HTTP result and what the parser
understood. Nothing is written to the database. If a website changed its layout you will
see a clear message here instead of a blank dashboard.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
from adapters.official_pages import CheveningAdapter, CscUkAdapter  # noqa: E402

config.SAFE_DEMO_MODE = False


def show(n: dict) -> None:
    print(f"    title    : {n['title']}")
    print(f"    deadline : {n['due_at'] or 'UNKNOWN (not printed on the page)'}  [{n['timezone']}]")
    print(f"    status   : {n['notice_status']}")
    print(f"    region   : {n['region']}")
    print(f"    benefits : {n['benefit_text'][:110]}")
    print(f"    note     : {n['notes'][:200]}")


def main() -> int:
    problems = 0
    for adapter in (CheveningAdapter(), CscUkAdapter()):
        print(f"\n== {adapter.meta['name']}")
        try:
            for n in adapter.fetch():
                print(f"  OK  {n['url']}")
                show(n)
            for w in adapter.warnings:
                print(f"  WARNING: {w}")
                problems += 1
        except Exception as exc:                       # noqa: BLE001 - we want to print any failure
            problems += 1
            print(f"  FAILED: {exc}")
    print("\nAll sources read correctly." if not problems else f"\n{problems} problem(s) found - see above.")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
