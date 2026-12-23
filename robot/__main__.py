"""python -m robot <goal id>     (python -m robot --list)"""

from __future__ import annotations

import argparse
import sys

from .goals import GOALS
from .human_check import describe
from .runner import run_goal
from .settings import load_settings


def main() -> int:
    p = argparse.ArgumentParser(prog="robot", description="Run one FoodGO test goal.")
    p.add_argument("goal", nargs="?", help="goal id")
    p.add_argument("--list", action="store_true", help="list goals")
    args = p.parse_args()

    if args.list or not args.goal:
        for g in GOALS.values():
            print(f"{g.id}: {g.title}")
        return 0
    if args.goal not in GOALS:
        print(f"unknown goal '{args.goal}'. Known: {', '.join(GOALS)}")
        return 2

    report = run_goal(GOALS[args.goal], load_settings())
    d = report.data
    print(f"\n{report.outcome}  {d['run_id']}")
    for r in report.reasons:
        print(f"  - {r}")
    if "verdict" in d:
        for c in d["verdict"]["checks"]:
            print(f"  [{'PASS' if c['passed'] else 'FAIL'}] {c['name']}: {c['detail']}")
    for line in describe(d):
        print(f"  {line}")
    print(f"  steps={d.get('steps')} time={d.get('duration_seconds')}s cost={d.get('cost_usd')}")
    print(f"  saved in {report.run_dir}")
    return {"PASS": 0, "FAIL": 1}.get(report.outcome, 2)


if __name__ == "__main__":
    sys.exit(main())
