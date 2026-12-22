"""Fill a running service with the largest data volume of §2, for the latency and restart probes.

    python tests/populate.py http://localhost:8080

Prints how long the slowest request of each kind took. Exits non-zero on any refusal.
"""
from __future__ import annotations

import http.client
import json
import random
import sys
import time
from collections import defaultdict
from urllib.parse import urlsplit

TEAMS, DEPLOYMENTS, PACKAGES, RELEASES_EACH, ADVISORIES = 20, 300, 100, 30, 600
ECOSYSTEMS = ("plain", "wren", "heron", "crane")
PACKAGES_PER_DEPLOYMENT, DAYS, SCANS_PER_DAY, SLOTS = 30, 180, 60, 12
LATE_SCANS_PER_DAY, LATEST = 10, 14
MAX_REQUIREMENTS, CHANGED_PER_SCAN = 10, 4


class Client:
    def __init__(self, url: str) -> None:
        self._connection = http.client.HTTPConnection(urlsplit(url).netloc, timeout=30)
        self._requests = 0
        self.slowest: dict[str, float] = defaultdict(float)

    def call(self, method: str, path: str, who: str, body: object = None) -> bytes:
        self._requests += 1
        headers = {"Authorization": f"Bearer {who}", "Idempotency-Key": f"populate-{self._requests}"}
        started = time.monotonic()
        self._connection.request(method, path, None if body is None else json.dumps(body), headers)
        response = self._connection.getresponse()
        answer = response.read()
        route = urlsplit(path).path.split("/")
        kind = f"{method} /{route[1]}/{route[-1]}"
        self.slowest[kind] = max(self.slowest[kind], time.monotonic() - started)
        if response.status >= 300:
            sys.exit(f"{method} {path}: {response.status} {answer[:300]!r}")
        return answer


def package(number: int) -> dict[str, str]:
    """A quarter of the packages is in each ecosystem."""
    return {"ecosystem": ECOSYSTEMS[number % len(ECOSYSTEMS)], "package": f"p{number}"}


def version(number: int) -> str:
    return f"1.{number}.0"  # valid and in the same order in every ecosystem


def reset_body(rng: random.Random) -> dict[str, object]:
    return {
        "teams": [{"team_id": f"t{n}", "token": f"team-{n}"} for n in range(TEAMS)],
        "deployments": [
            {
                "deployment_id": f"d{n}",
                "team_id": f"t{n % TEAMS}",
                "criticality": rng.randint(1, 5),
                "windows": sorted(rng.sample(range(7), 2)),
            }
            for n in range(DEPLOYMENTS)
        ],
        "feed_token": "feed",
        "scanner_token": "scanner",
        "ops_token": "ops",
    }


def requirements(rng: random.Random, package_number: int, number: int) -> list[dict[str, object]]:
    """Packages of the same ecosystem at about the same age; most of them hold when scanned."""
    others = range(package_number % len(ECOSYSTEMS), PACKAGES, len(ECOSYSTEMS))
    needed = rng.sample([n for n in others if n != package_number], rng.randint(0, MAX_REQUIREMENTS))
    return [
        {
            "package": package(n)["package"],
            "range": {
                "introduced": version(max(0, number - rng.randint(5, 20))),
                "fixed": version(number + rng.randint(5, 20)),
            },
        }
        for n in needed
    ]


Fleet = dict[int, dict[int, int]]  # the version each deployment runs of its packages


def scan(client: Client, rng: random.Random, fleet: Fleet, deployment: int, day: int) -> None:
    """A few packages moved since the last scan and one was replaced."""
    running = fleet.setdefault(deployment, {})
    for n in rng.sample(sorted(running), min(len(running), CHANGED_PER_SCAN)):
        running[n] = min(running[n] + rng.randint(0, 2), RELEASES_EACH - 1)
    if running:
        del running[rng.choice(sorted(running))]
    absent = [n for n in range(PACKAGES) if n not in running]
    for n in rng.sample(absent, PACKAGES_PER_DEPLOYMENT - len(running)):
        running[n] = rng.randrange(RELEASES_EACH // 2)
    packages = [{**package(n), "version": version(number)} for n, number in running.items()]
    client.call("POST", f"/deployments/d{deployment}/scans", "scanner", {"day": day, "packages": packages})


def publish_advisory(client: Client, rng: random.Random, number: int, day: int) -> None:
    body = {
        "advisory_id": f"A{number}",
        **package(number % PACKAGES),
        "ranges": [{"introduced": None, "fixed": version(rng.randrange(5, RELEASES_EACH))}],
        "severity": rng.randint(0, 100),
        "likelihood": rng.randint(0, 1000),
        "day": day,
    }
    client.call("POST", "/advisories", "feed", body)


def revise_advisory(client: Client, rng: random.Random, number: int, day: int) -> None:
    """New ranges or a new severity for an advisory of the last weeks; a few are withdrawn."""
    path = f"/advisories/A{max(number - rng.randrange(1, 60), 0) // 10 * 10 + 5}"
    if number % 50 == 25:
        client.call("POST", f"/advisories/A{number - 24}/withdrawal", "feed", {"day": day})
    elif number > 60:
        fixed = version(rng.randrange(5, RELEASES_EACH))
        ranges = [{"introduced": None, "fixed": fixed}]
        change = rng.choice(({"severity": rng.randint(0, 100)}, {"ranges": ranges}))
        client.call("POST", f"{path}/amendments", "feed", {**change, "day": day})


def accept_risks(client: Client, rng: random.Random, day: int) -> None:
    """Of two deployments, one open exposure each."""
    for deployment in rng.sample(range(DEPLOYMENTS), 2):
        listing = client.call("GET", f"/exposures?limit=1&deployment_id=d{deployment}", "ops")
        for exposure in json.loads(listing)["exposures"]:
            named = {key: exposure[key] for key in ("deployment_id", "advisory_id")}
            accepted = {**named, "until": day + rng.randint(0, 60), "day": day}
            client.call("POST", "/acceptances", "ops", accepted)


def main() -> None:
    client, rng = Client(sys.argv[1]), random.Random(1)
    client.call("POST", "/_test/reset", "", reset_body(rng))
    for package_number in range(PACKAGES):
        for number in range(RELEASES_EACH):
            requires = requirements(rng, package_number, number)
            body = {**package(package_number), "version": version(number), "day": 0, "requires": requires}
            client.call("POST", "/releases", "feed", body)
    fleet: Fleet = {}
    for deployment in range(DEPLOYMENTS):
        scan(client, rng, fleet, deployment, 0)
    for number in range(ADVISORIES):
        day = number * DAYS // ADVISORIES
        if number * DAYS % ADVISORIES < DAYS:  # the first advisory of a new day
            client.call("POST", "/plans", "ops", {"day": day, "slots": SLOTS})
            for deployment in rng.sample(range(DEPLOYMENTS), SCANS_PER_DAY):
                scan(client, rng, fleet, deployment, day)
            for deployment in rng.sample(range(DEPLOYMENTS), LATE_SCANS_PER_DAY):
                scan(client, rng, fleet, deployment, max(0, day - rng.randint(1, LATEST)))
            accept_risks(client, rng, day)
        publish_advisory(client, rng, number, day)
        if number % 5 == 0:
            revise_advisory(client, rng, number, day)
        if number % 10 == 0:
            if number >= 30:  # exploited since its publication about nine days ago
                since = (number - 30) * DAYS // ADVISORIES
                flag = {"day": day, "since": since}
                client.call("POST", f"/advisories/A{number - 30}/exploited", "feed", flag)
            yank = {**package(number % PACKAGES), "version": version(20 + number // PACKAGES), "day": day}
            client.call("POST", "/yanks", "feed", yank)
            freeze = {"deployment_id": f"d{number % DEPLOYMENTS}", "from": day, "until": day + 7, "day": day}
            client.call("POST", "/freezes", "ops", freeze)
            change = {"day": day, "criticality": rng.randint(1, 5)}
            client.call("POST", f"/deployments/d{number * 7 % DEPLOYMENTS}/changes", "ops", change)
    print(client.call("GET", "/summary", "ops").decode())
    export = client.call("GET", "/_test/export", "")
    client.call("POST", "/_test/import", "", json.loads(export))
    print(f"export: {len(export) / 1e6:.1f} MB")
    print({kind: f"{seconds * 1000:.0f} ms" for kind, seconds in sorted(client.slowest.items())})


if __name__ == "__main__":
    main()
