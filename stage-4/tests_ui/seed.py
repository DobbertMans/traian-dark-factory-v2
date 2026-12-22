"""Seed a running service with a small fleet through its public API (spec §§4-8 and stage-2 ecosystems).

Usage: python seed.py http://127.0.0.1:8000
This calls POST /_test/reset, so it replaces all state: use it on a scratch instance.
"""
from __future__ import annotations

import json
import sys
import urllib.request
import uuid

OPS, FEED, SCANNER, TEAM = "ui-ops-token", "ui-feed-token", "ui-scanner-token", "ui-team-token"
PACKAGES = [("plain", "libz"), ("wren", "openssl"), ("heron", "libz"), ("crane", "web-server"),
            ("heron", "image-codec-with-a-very-long-package-name")]


def call(base: str, path: str, body: dict, token: str | None = None) -> None:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
        headers["Idempotency-Key"] = uuid.uuid4().hex  # required by spec §12
    request = urllib.request.Request(base + path, json.dumps(body).encode(), headers, method="POST")
    with urllib.request.urlopen(request, timeout=10) as response:
        response.read()


def seed(base: str) -> None:
    deployments = [
        {"deployment_id": f"svc-{i:02d}", "team_id": "t1" if i % 3 else "t2",
         "criticality": 1 + i % 5, "windows": [0, 3] if i % 2 else [1, 4, 6]}
        for i in range(1, 31)
    ]
    deployments.append({"deployment_id": "unscanned.deployment:with-a-long-identifier-0123456789",
                        "team_id": "t1", "criticality": 2, "windows": [2]})
    call(base, "/_test/reset", {
        "teams": [{"team_id": "t1", "token": TEAM}, {"team_id": "t2", "token": "ui-team2-token"}],
        "deployments": deployments, "feed_token": FEED, "scanner_token": SCANNER, "ops_token": OPS,
    })
    for ecosystem, package in PACKAGES:
        for version in ("1.0.0", "1.2.0", "2.0.0", "2.1.0"):
            call(base, "/releases", {"ecosystem": ecosystem, "package": package, "version": version, "day": 0}, FEED)
    for i in range(1, 31):
        chosen = [PACKAGES[(i + k) % len(PACKAGES)] for k in range(3)]
        packages = [{"ecosystem": e, "package": p, "version": "1.0.0"} for e, p in chosen]
        call(base, f"/deployments/svc-{i:02d}/scans", {"day": 1, "packages": packages}, SCANNER)
    for n, ((ecosystem, package), severity) in enumerate(zip(PACKAGES, (95, 75, 50, 20, 88)), start=1):
        call(base, "/advisories", {
            "advisory_id": f"ADV-{n}", "ecosystem": ecosystem, "package": package,
            "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}],
            "severity": severity, "likelihood": 100 * n, "day": 2,
        }, FEED)
    call(base, "/advisories/ADV-2/exploited", {"day": 12}, FEED)
    # Stage 3: `client` requires `libz`, so libz exposures of svc-01 arrive via it.
    call(base, "/releases", {"package": "client", "version": "1.0.0", "day": 12,
                             "requires": [{"package": "libz", "range": {"introduced": "1.0.0", "fixed": "1.2.0"}}]}, FEED)
    call(base, "/deployments/svc-01/scans", {"day": 12, "packages": [
        {"package": "client", "version": "1.0.0"}, {"package": "libz", "version": "1.0.0"},
        {"ecosystem": "wren", "package": "openssl", "version": "1.0.0"}]}, SCANNER)
    # Stage 4: the team accepts one of its exposures.
    call(base, "/acceptances", {"deployment_id": "svc-01", "advisory_id": "ADV-2", "until": 40, "day": 12}, OPS)


if __name__ == "__main__":
    seed(sys.argv[1].rstrip("/"))
    print(f"seeded; ops token {OPS}, team token {TEAM}")
