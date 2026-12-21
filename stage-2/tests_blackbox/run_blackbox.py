#!/usr/bin/env python3
"""Standalone stdlib runner for Stage 1 Exposure black-box tests."""
from __future__ import annotations

import argparse
import os
import pathlib
import sys
import unittest


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Stage 1 Exposure black-box tests.")
    parser.add_argument(
        "--base-url",
        required=True,
        help="Base URL of the running Exposure service (e.g. http://127.0.0.1:8000)",
    )
    parser.add_argument(
        "--restart-cmd",
        default="",
        help="Optional shell command that abruptly restarts the service for restart persistence tests.",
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
