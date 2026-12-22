#!/usr/bin/env python3
"""Standalone stdlib runner for Stage 4 Exposure black-box tests."""
from __future__ import annotations

import argparse
import os
import pathlib
import sys
import unittest


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Stage 4 Exposure black-box tests.")
    parser.add_argument(
        "--base-url",
        required=True,
        help="Base URL of the running Stage 4 Exposure service (e.g. http://127.0.0.1:8000)",
    )
    parser.add_argument(
        "--restart-cmd",
        default="",
        help="Optional shell command that abruptly restarts the service for restart persistence tests.",
    )
    parser.add_argument(
        "--stage3-url",
        default="",
        help="Optional base URL of a running Stage 3 service to verify live Stage-3 -> Stage-4 import transfer.",
    )
    parser.add_argument(
        "--stage3-export-file",
        default="",
        help="Optional path to a Stage 3 export JSON file to verify Stage-3 -> Stage-4 import transfer.",
    )
    parser.add_argument(
        "--stage2-url",
        default="",
        help="Optional base URL of a running Stage 2 service to verify live Stage-2 -> Stage-3 import transfer.",
    )
    parser.add_argument(
        "--stage2-export-file",
        default="",
        help="Optional path to a Stage 2 export JSON file to verify Stage-2 -> Stage-3 import transfer.",
    )
    parser.add_argument(
        "--stage1-url",
        default="",
        help="Optional base URL of a running Stage 1 service to verify live Stage-1 -> Stage-3 import transfer.",
    )
    parser.add_argument(
        "--stage1-export-file",
        default="",
        help="Optional path to a Stage 1 export JSON file to verify Stage-1 -> Stage-3 import transfer.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose unittest output")
    parser.add_argument(
        "--pattern",
        default="test_*.py",
        help="Test file glob pattern (default: test_*.py)",
    )
    args = parser.parse_args()

    os.environ["BLACKBOX_BASE_URL"] = args.base_url.rstrip("/")
    if args.restart_cmd:
        os.environ["BLACKBOX_RESTART_CMD"] = args.restart_cmd
    if args.stage3_url:
        os.environ["BLACKBOX_STAGE3_URL"] = args.stage3_url.rstrip("/")
    if args.stage3_export_file:
        os.environ["BLACKBOX_STAGE3_EXPORT_FILE"] = args.stage3_export_file
    if args.stage2_url:
        os.environ["BLACKBOX_STAGE2_URL"] = args.stage2_url.rstrip("/")
    if args.stage2_export_file:
        os.environ["BLACKBOX_STAGE2_EXPORT_FILE"] = args.stage2_export_file
    if args.stage1_url:
        os.environ["BLACKBOX_STAGE1_URL"] = args.stage1_url.rstrip("/")
    if args.stage1_export_file:
        os.environ["BLACKBOX_STAGE1_EXPORT_FILE"] = args.stage1_export_file

    test_dir = pathlib.Path(__file__).resolve().parent
    if str(test_dir) not in sys.path:
        sys.path.insert(0, str(test_dir))

    loader = unittest.TestLoader()
    suite = loader.discover(start_dir=str(test_dir), pattern=args.pattern, top_level_dir=str(test_dir))
    runner = unittest.TextTestRunner(verbosity=2 if args.verbose else 1)
    result = runner.run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
