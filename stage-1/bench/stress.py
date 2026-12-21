"""Plan latency and rules 3-4 on snapshots at the data volume limit of spec §2.

    python stage-1/bench/stress.py

300 deployments x 30 packages, 100 packages, 3,000 releases, 600 advisories of 10 ranges.
`spread` draws advisories evenly; `piled` puts every advisory on packages everyone runs.
"""
from __future__ import annotations

import json
import pathlib
import random
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.domain import Advisory, Deployment, Exposure, FleetSnapshot, Range  # noqa: E402
from app.planner import plan_day  # noqa: E402

DAY = 179


def build(shape: str, seed: int = 1) -> FleetSnapshot:
    rng = random.Random(seed)
    names = [f"p{i:03}" for i in range(100)]
    releases = {n: [(1, 0, i) for i in range(30)] for n in names}
    running = names[:30]                      # every deployment runs these 30
    advisories, by_package = {}, {n: {} for n in names}
    for i in range(600):
        name = {"spread": names[i % 100], "piled": running[i % 30], "one": running[0]}[shape]
        cuts = sorted(rng.sample(range(1, 30), 20))
        ranges = tuple(Range((1, 0, cuts[k]), (1, 0, cuts[k + 1])) for k in range(0, 20, 2))
        advisory = Advisory(f"A{i:03}", name, ranges, rng.randint(0, 100),
                            rng.randint(0, 1000), rng.randrange(DAY),
                            rng.choice([None, None, DAY - 1]))
        advisories[advisory.advisory_id] = advisory
        by_package[name][advisory.advisory_id] = advisory
    deployments = {}
    for i in range(300):
        deployment_id = f"d{i:03}"
        packages = {n: (1, 0, rng.randrange(25)) for n in running}
        exposures = {a.advisory_id: Exposure(deployment_id, a.advisory_id, 0,
                                             a.fix_by(rng.randrange(DAY)))
                     for n in running for a in by_package[n].values()
                     if a.affects(packages[n])}
        deployments[deployment_id] = Deployment(deployment_id, f"t{i % 20}", rng.randint(1, 5),
                                                tuple(range(7)), packages, 0, exposures)
    return FleetSnapshot(DAY, deployments, advisories, by_package, releases, {}, {})


def violation(snapshot: FleetSnapshot, day: int, slots: int, plan: list) -> str | None:
    """Rules 3 and 4 of spec §1, checked from the definitions alone."""
    done = set()
    for u in plan:
        deployment = snapshot.deployments[u.deployment_id]
        if not deployment.in_window(day):
            return "outside windows"
        if u.package not in deployment.packages:
            return "package not run"
        if u.version not in snapshot.releases[u.package] or \
                u.version <= deployment.packages[u.package]:
            return "not a newer release"
        if (u.deployment_id, u.package) in done:
            return "twice"
        done.add((u.deployment_id, u.package))
    if len(plan) > slots:
        return "too many"
    if len(plan) == slots:
        return None
    closable: dict = {}
    for deployment in snapshot.deployments.values():
        if not deployment.in_window(day):
            continue
        for advisory_id in deployment.exposures:
            advisory = snapshot.advisories[advisory_id]
            pair = (deployment.deployment_id, advisory.package)
            if pair in done:
                continue
            key = (advisory_id, deployment.packages[advisory.package])
            if key not in closable:
                closable[key] = any(v > key[1] and not advisory.affects(v)
                                    for v in snapshot.releases[advisory.package])
            if closable[key]:
                return f"slot left while {pair} closes {advisory_id}"
    return None


def main() -> None:
    out = {}
    for shape in ("spread", "piled", "one"):
        snapshot = build(shape)
        exposures = sum(len(d.exposures) for d in snapshot.deployments.values())
        for slots in (36, 1000):
            seconds = []
            for _ in range(7):
                started = time.perf_counter()
                plan = plan_day(snapshot, DAY, slots)
                seconds.append(time.perf_counter() - started)
            out[f"{shape}_slots{slots}"] = {
                "exposures": exposures, "upgrades": len(plan),
                "median_ms": round(1000 * sorted(seconds)[3], 1),
                "max_ms": round(1000 * max(seconds), 1),
                "violation": violation(snapshot, DAY, slots, plan)}
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
