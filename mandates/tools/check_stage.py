#!/usr/bin/env python3
"""Safe wrapper around `python -m harness run` for the reviewer seat.

Runs the harness for stage N and hides detailed logs from the next-stage
overshoot probe (stage N+1), printing only its PASS/FAIL status line so seats
never read later-stage test details before that stage opens.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description="Run harness check with next-stage log isolation.")
    parser.add_argument("--harness-dir", required=True, help="Path to the kickoff repository containing harness/")
    parser.add_argument("--python", default=sys.executable, help="Python interpreter inside the harness venv")
    parser.add_argument("--track", required=True, help="Track name passed to harness run")
    parser.add_argument("--repo", required=True, help="Path to the result repository")
    parser.add_argument("--stage", required=True, choices=("1", "2", "3", "4"), help="Stage number to check")
    parser.add_argument("--mode", default="host", choices=("host", "isolated"), help="Execution mode")
    parser.add_argument("--out", required=True, help="Fresh output directory for this check run")
    args = parser.parse_args()

    harness_dir = pathlib.Path(args.harness_dir).resolve()
    out_dir = pathlib.Path(args.out).resolve()
    next_stage = str(int(args.stage) + 1)

    cmd = [
        args.python,
        "-m",
        "harness",
        "run",
        "--track",
        args.track,
        "--repo",
        str(pathlib.Path(args.repo).resolve()),
        "--stage",
        args.stage,
        "--mode",
        args.mode,
        "--out",
        str(out_dir),
    ]

    proc = subprocess.run(cmd, cwd=harness_dir, capture_output=True, text=True, check=False)

    # Remove detailed next-stage log so no seat can inspect later-stage test output.
    next_log = out_dir / f"stage-{next_stage}.log"
    if next_log.is_file():
        next_log.write_text(
            f"[REDACTED BY check_stage.py: stage {next_stage} overshoot log hidden until stage {next_stage} opens]\n",
            encoding="utf-8",
        )

    for line in (proc.stdout or "").splitlines():
        if f"stage {next_stage}:" in line and "(log:" in line:
            status_part = line.split("(log:", 1)[0].strip()
            print(f"  {status_part}  (log redacted)")
        else:
            print(line)

    if proc.stderr:
        print(proc.stderr, file=sys.stderr, end="")

    report_path = out_dir / "report.json"
    if report_path.is_file():
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
            probe = report.get("probe")
            if isinstance(probe, dict):
                print(f"next_stage_probe: suite={probe.get('suite')} status={probe.get('status')}")
        except (OSError, ValueError):
            pass

    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
