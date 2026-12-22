#!/usr/bin/env python3
"""Helper script to populate realistic, non-trivial Stage 4 multi-ecosystem state via HTTP API."""
from __future__ import annotations

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from client import ECOSYSTEMS, ExposureClient, new_key


_ECO_VERSIONS = {
    "plain": ("1.0.0", "1.1.0", "1.2.0", "1.3.0", "1.4.0"),
    "wren": ("1.0.0-alpha", "1.0.0-1", "1.0.0", "1.1.0+b1", "1.2.0"),
    "heron": ("1.0.dev0", "1.0a1", "1.0", "1.1", "1.2.post1"),
    "crane": ("1.0~rc1-1", "1.0-1", "1.1-1", "1.2-1", "1.3-1"),
}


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

    # Publish 20 (ecosystem, package) pairs across all 4 ecosystems with 5 versions each on day 0.
    # Packages p >= 4 require base package pkg-(p%4) in the same ecosystem so via and Rule 3/4 are populated.
    for p in range(20):
        eco = ECOSYSTEMS[p % 4]
        pkg = f"pkg-{p:02d}"
        vers = _ECO_VERSIONS[eco]
        base_pkg = f"pkg-{p % 4:02d}"
        for idx, ver in enumerate(vers):
            body: dict[str, object] = {
                "ecosystem": eco,
                "package": pkg,
                "version": ver,
                "day": 0,
            }
            if p >= 4:
                if idx < 4:
                    body["requires"] = [
                        {"package": base_pkg, "range": {"introduced": vers[0], "fixed": vers[4]}}
                    ]
                else:
                    body["requires"] = [
                        {"package": base_pkg, "range": {"introduced": vers[4], "fixed": None}}
                    ]
            r = client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key("seed-rel"),
                json_body=body,
            )
            if r.status != 201:
                raise RuntimeError(f"release failed: {r.status} {r.text}")

    # Yank one release per ecosystem on day 1 (still leaving higher non-yanked versions)
    for idx, eco in enumerate(ECOSYSTEMS):
        pkg = f"pkg-{idx:02d}"
        yank_ver = _ECO_VERSIONS[eco][3]
        ry = client.request(
            "POST",
            "/yanks",
            token="tok-feed",
            idempotency_key=new_key("seed-yank"),
            json_body={"ecosystem": eco, "package": pkg, "version": yank_ver, "day": 1},
        )
        if ry.status != 200:
            raise RuntimeError(f"yank failed: {ry.status} {ry.text}")

    # Publish 60 advisories across ecosystems on day 1
    for a in range(60):
        p = a % 20
        eco = ECOSYSTEMS[p % 4]
        pkg = f"pkg-{p:02d}"
        vers = _ECO_VERSIONS[eco]
        r = client.request(
            "POST",
            "/advisories",
            token="tok-feed",
            idempotency_key=new_key("seed-adv"),
            json_body={
                "advisory_id": f"ADV-{a:03d}",
                "ecosystem": eco,
                "package": pkg,
                "ranges": [{"introduced": vers[0], "fixed": vers[4]}],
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

    # Scan all 60 deployments with 10 packages each across ecosystems on day 3 (including base pkg-00..03)
    for i in range(60):
        pkgs_map: dict[tuple[str, str], str] = {}
        for base_idx in range(4):
            eco = ECOSYSTEMS[base_idx]
            pkgs_map[(eco, f"pkg-{base_idx:02d}")] = _ECO_VERSIONS[eco][i % 3]
        for j in range(4, 12):
            p = (i + j) % 16 + 4
            eco = ECOSYSTEMS[p % 4]
            ver = _ECO_VERSIONS[eco][(i + j) % 4]
            pkgs_map[(eco, f"pkg-{p:02d}")] = ver
        pkgs = [
            {"ecosystem": eco, "package": pkg, "version": ver}
            for (eco, pkg), ver in sorted(pkgs_map.items())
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

    # Freeze a few deployments covering day 15..20 on day 4
    for i in range(0, 10, 2):
        rf = client.request(
            "POST",
            "/freezes",
            token="tok-ops",
            idempotency_key=new_key("seed-freeze"),
            json_body={"deployment_id": f"d-{i:03d}", "from": 15, "until": 20, "day": 4},
        )
        if rf.status != 201:
            raise RuntimeError(f"freeze failed: {rf.status} {rf.text}")

    # Historical deployment change on day 6 & re-scan subset on day 10 for rich as_of history
    for i in range(0, 10):
        rc = client.request(
            "POST",
            f"/deployments/d-{i:03d}/changes",
            token="tok-ops",
            idempotency_key=new_key("seed-chg"),
            json_body={"day": 6, "criticality": 5},
        )
        if rc.status != 200:
            raise RuntimeError(f"change failed: {rc.status} {rc.text}")

    # Advance to day 15 with a plan
    r_plan = client.request(
        "POST",
        "/plans",
        token="tok-ops",
        idempotency_key=new_key("seed-plan"),
        json_body={"day": 15, "slots": 10},
    )
    if r_plan.status != 201:
        raise RuntimeError(f"plan failed: {r_plan.status} {r_plan.text}")

    # Stage 4 features on day 16-17: amendment, withdrawal, late since exploit, acceptance, and late scan
    r_amend = client.request(
        "POST",
        "/advisories/ADV-001/amendments",
        token="tok-feed",
        idempotency_key=new_key("seed-amend"),
        json_body={"day": 16, "severity": 95},
    )
    if r_amend.status != 200:
        raise RuntimeError(f"amend failed: {r_amend.status} {r_amend.text}")

    r_withdraw = client.request(
        "POST",
        "/advisories/ADV-002/withdrawal",
        token="tok-feed",
        idempotency_key=new_key("seed-withdraw"),
        json_body={"day": 16},
    )
    if r_withdraw.status != 200:
        raise RuntimeError(f"withdraw failed: {r_withdraw.status} {r_withdraw.text}")

    r_late_exp = client.request(
        "POST",
        "/advisories/ADV-003/exploited",
        token="tok-feed",
        idempotency_key=new_key("seed-late-exp"),
        json_body={"day": 17, "since": 10},
    )
    if r_late_exp.status != 200:
        raise RuntimeError(f"late exploited failed: {r_late_exp.status} {r_late_exp.text}")

    # Accept an open exposure on d-001 (query first exposure on d-001)
    exps_d1 = client.request("GET", "/exposures", token="tok-ops", query={"deployment_id": "d-001"}).json()["exposures"]
    if exps_d1:
        r_acc = client.request(
            "POST",
            "/acceptances",
            token="tok-ops",
            idempotency_key=new_key("seed-acc"),
            json_body={
                "deployment_id": "d-001",
                "advisory_id": exps_d1[0]["advisory_id"],
                "until": 40,
                "day": 17,
            },
        )
        if r_acc.status != 201:
            raise RuntimeError(f"acceptance failed: {r_acc.status} {r_acc.text}")

    # Late scan on d-010 dated day 8 (within 14 days of highest_accepted_day=17)
    r_late_scan = client.request(
        "POST",
        "/deployments/d-010/scans",
        token="tok-scanner",
        idempotency_key=new_key("seed-late-scan"),
        json_body={"day": 8, "packages": []},
    )
    if r_late_scan.status != 200:
        raise RuntimeError(f"late scan failed: {r_late_scan.status} {r_late_scan.text}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed populated Stage 4 state.")
    parser.add_argument("--base-url", required=True)
    args = parser.parse_args()
    seed_populated_state(args.base_url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
