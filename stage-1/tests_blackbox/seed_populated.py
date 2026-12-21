#!/usr/bin/env python3
"""Helper script to populate realistic, non-trivial Stage 1 state via HTTP API."""
from __future__ import annotations

import argparse
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from client import ExposureClient, new_key


def seed_populated_state(base_url: str) -> None:
    client = ExposureClient(base_url, timeout=15.0)

    teams = [{"team_id": f"team-{i:02d}", "token": f"tok-team-{i:02d}"} for i in range(20)]
    deployments = [
        {
            "deployment_id": f"d-{i:03d}",
            "team_id": f"team-{i % 20:02d}",
            "criticality": (i % 5) + 1,
            "windows": [i % 7, (i + 3) % 7],
        }
        for i in range(60)
    ]
    res = client.reset(
        {
            "teams": teams,
            "deployments": deployments,
            "feed_token": "tok-feed",
            "scanner_token": "tok-scanner",
            "ops_token": "tok-ops",
        }
    )
    if res.status != 204:
        raise RuntimeError(f"reset failed: {res.status} {res.text}")

    # Publish 20 packages with 5 versions each (100 releases) on day 0
    for p in range(20):
        pkg = f"pkg-{p:02d}"
        for minor in range(5):
            r = client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key("seed-rel"),
                json_body={"package": pkg, "version": f"1.{minor}.0", "day": 0},
            )
            if r.status != 201:
                raise RuntimeError(f"release failed: {r.status} {r.text}")

    # Publish 60 advisories across packages on day 1
    for a in range(60):
        pkg = f"pkg-{a % 20:02d}"
        r = client.request(
            "POST",
            "/advisories",
            token="tok-feed",
            idempotency_key=new_key("seed-adv"),
            json_body={
                "advisory_id": f"ADV-{a:03d}",
                "package": pkg,
                "ranges": [{"introduced": "1.0.0", "fixed": "1.3.0"}],
                "severity": 25 + ((a * 17) % 76),
                "likelihood": (a * 31) % 1001,
                "day": 1,
            },
        )
        if r.status != 201:
            raise RuntimeError(f"advisory failed: {r.status} {r.text}")

    # Flag a subset exploited on day 2
    for a in range(0, 60, 5):
        r = client.request(
            "POST",
            f"/advisories/ADV-{a:03d}/exploited",
            token="tok-feed",
            idempotency_key=new_key("seed-exp"),
            json_body={"day": 2},
        )
        if r.status != 200:
            raise RuntimeError(f"exploited failed: {r.status} {r.text}")

    # Scan all 60 deployments with 10 packages each on day 3
    for i in range(60):
        pkgs = [
            {"package": f"pkg-{(i + j) % 20:02d}", "version": f"1.{(i + j) % 4}.0"}
            for j in range(10)
        ]
        r = client.request(
            "POST",
            f"/deployments/d-{i:03d}/scans",
            token="tok-scanner",
            idempotency_key=new_key("seed-scan"),
            json_body={"day": 3, "packages": pkgs},
        )
        if r.status != 200:
            raise RuntimeError(f"scan failed: {r.status} {r.text}")

    # Advance to day 15 with a plan so some exposures may be overdue / planned
    r_plan = client.request(
        "POST",
        "/plans",
        token="tok-ops",
        idempotency_key=new_key("seed-plan"),
        json_body={"day": 15, "slots": 10},
    )
    if r_plan.status != 201:
        raise RuntimeError(f"plan failed: {r_plan.status} {r_plan.text}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed populated Stage 1 state.")
    parser.add_argument("--base-url", required=True)
    args = parser.parse_args()
    seed_populated_state(args.base_url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
