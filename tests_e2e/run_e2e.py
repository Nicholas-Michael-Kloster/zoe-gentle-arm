"""CLI runner for the opaque-box 4-tier E2E test suite.

Usage:
  /usr/bin/python3 -m tests_e2e.run_e2e --tier {1|2|3|4|all} [--project-root <dir>] [--json-report <path>] [--strict-publish]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Callable

from tests_e2e.common import E2EContext, default_project_root, set_context
from tests_e2e.test_tier1_features import TIER1_TESTS
from tests_e2e.test_tier2_boundaries import TIER2_TESTS
from tests_e2e.test_tier3_cross_feature import TIER3_TESTS
from tests_e2e.test_tier4_scenarios import TIER4_TESTS

TIER_MAP: dict[str, list[tuple[str, str, str, Callable[[E2EContext], None]]]] = {
    "1": TIER1_TESTS,
    "2": TIER2_TESTS,
    "3": TIER3_TESTS,
    "4": TIER4_TESTS,
}


def execute_suite(
    tier: str,
    project_root: Path,
    strict_publish: bool = False,
    quiet: bool = False,
) -> dict[str, Any]:
    ctx = E2EContext(project_root=project_root.resolve(), strict_publish=strict_publish)
    set_context(ctx)

    selected_tiers = ["1", "2", "3", "4"] if tier == "all" else [tier]
    results: list[dict[str, Any]] = []
    tier_summary: dict[str, dict[str, int]] = {}

    t_suite_start = time.monotonic()
    for t_key in selected_tiers:
        tests = TIER_MAP[t_key]
        passed_count = 0
        failed_count = 0
        if not quiet:
            print(f"\n=== Tier {t_key} ({len(tests)} tests) ===")
        for test_id, area, name, fn in tests:
            t0 = time.monotonic()
            err_msg = ""
            ok = False
            try:
                fn(ctx)
                ok = True
                passed_count += 1
            except Exception as exc:
                failed_count += 1
                err_msg = f"{type(exc).__name__}: {exc}"
                if not quiet:
                    tb_last = traceback.format_exc().strip().splitlines()[-1]
                    err_msg = f"{err_msg} ({tb_last})" if str(exc) not in tb_last else err_msg
            dur_ms = round((time.monotonic() - t0) * 1000.0, 2)
            results.append(
                {
                    "id": test_id,
                    "tier": int(t_key),
                    "area": area,
                    "name": name,
                    "passed": ok,
                    "duration_ms": dur_ms,
                    "error": err_msg,
                }
            )
            if not quiet:
                status_tag = "PASS" if ok else "FAIL"
                line = f"[{status_tag}] {test_id} ({area}) {name} [{dur_ms:.1f}ms]"
                if not ok:
                    line += f" -> {err_msg}"
                print(line)
        tier_summary[f"tier_{t_key}"] = {
            "total": len(tests),
            "passed": passed_count,
            "failed": failed_count,
        }

    total_tests = len(results)
    total_passed = sum(1 for r in results if r["passed"])
    total_failed = total_tests - total_passed
    total_ms = round((time.monotonic() - t_suite_start) * 1000.0, 2)

    report = {
        "project_root": str(ctx.project_root),
        "strict_publish": strict_publish,
        "tier": tier,
        "summary": {
            "total": total_tests,
            "passed": total_passed,
            "failed": total_failed,
            "duration_ms": total_ms,
        },
        "tiers": tier_summary,
        "tests": results,
    }
    if not quiet:
        print(
            f"\n=== E2E Summary: {total_passed}/{total_tests} passed, "
            f"{total_failed} failed ({total_ms:.1f}ms) ==="
        )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run zoe-gentle-arm opaque-box 4-tier E2E tests."
    )
    parser.add_argument(
        "--tier",
        required=True,
        choices=["1", "2", "3", "4", "all"],
        help="Tier to execute (1, 2, 3, 4, or all).",
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        default=default_project_root(),
        help="Target project root directory (defaults to parent of tests_e2e).",
    )
    parser.add_argument(
        "--json-report",
        type=Path,
        default=None,
        help="Optional path to write structured JSON test report.",
    )
    parser.add_argument(
        "--strict-publish",
        action="store_true",
        help="Require M6 publish artifacts (.nojekyll, .git commits, scripts/check_invariants.py).",
    )
    args = parser.parse_args(argv)

    report = execute_suite(
        tier=args.tier,
        project_root=args.project_root,
        strict_publish=args.strict_publish,
        quiet=False,
    )

    if args.json_report is not None:
        args.json_report.parent.mkdir(parents=True, exist_ok=True)
        args.json_report.write_text(json.dumps(report, indent=2), encoding="utf-8")

    return 0 if report["summary"]["failed"] == 0 and report["summary"]["total"] > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
