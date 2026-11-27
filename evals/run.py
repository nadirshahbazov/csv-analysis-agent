"""Run the independently specified acceptance catalogue."""

import argparse
import json
from pathlib import Path

from csv_analysis_agent.evaluation import run_suite


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", type=Path, default=Path(__file__).with_name("cases.json"))
    parser.add_argument("--output", type=Path, default=Path("artifacts/evaluation.json"))
    args = parser.parse_args()
    report = run_suite(args.suite)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    for category, totals in report["summary"].items():
        print(f"{category}: {totals['passed']}/{totals['total']} passed")
    for case in report["cases"]:
        if not case["passed"]:
            print(f"{case['id']} {case['title']}: {case['error']}")
    print(f"Report: {args.output}")
    return int(any(not case["passed"] for case in report["cases"]))


if __name__ == "__main__":
    raise SystemExit(main())
