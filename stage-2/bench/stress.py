"""Plan latency and rules 3-4 on snapshots at the data volume limit of spec §2.

    python stage-2/bench/stress.py

300 deployments x 30 packages, 100 packages over the four ecosystems, 3,000 releases (some
yanked), 600 advisories of 10 ranges, freezes. `spread` draws advisories evenly; `piled` puts
every advisory on packages everyone runs, `one` on a single shared package. A second pass
plans many small random fleets whose advisories have several ranges, with yanked releases and
freezes: shapes the harness's quarters do not produce.
"""
from __future__ import annotations

import json
import pathlib
import random
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.domain import (Advisory, Deployment, Exposure, FleetSnapshot, Freeze,  # noqa: E402
                        PackageId, Range)
from app.planner_lib.policy import plan as plan_day  # noqa: E402  (no fallback: errors show)
from app.versions import ECOSYSTEMS, parse_version  # noqa: E402

DAY = 179
TEXT = {"plain": "1.{}.0", "wren": "1.{}.0", "heron": "1.{}", "crane": "1.{}-1"}


def build(shape: str, seed: int = 1) -> FleetSnapshot:
    rng = random.Random(seed)
    keys = [PackageId(ECOSYSTEMS[i % 4], f"p{i:03}") for i in range(100)]
    releases = {k: [parse_version(k.ecosystem, TEXT[k.ecosystem].format(i)) for i in range(30)]
                for k in keys}
    installable = {k: [v for v in releases[k] if rng.random() > 0.05] for k in keys}
    running = keys[:30]                       # every deployment runs these 30
    one = next(k for k in running if k.ecosystem != "plain")
    advisories, by_package = {}, {k: {} for k in keys}
    for i in range(600):
        key = {"spread": keys[i % 100], "piled": running[i % 30], "one": one}[shape]
        cuts = sorted(rng.sample(range(1, 30), 20))
        ranges = tuple(Range(releases[key][cuts[k]], releases[key][cuts[k + 1]])
                       for k in range(0, 20, 2))
        advisory = Advisory(f"A{i:03}", key, ranges, rng.randint(0, 100), rng.randint(0, 1000),
                            rng.randrange(DAY), rng.choice([None, None, DAY - 1]))
        advisories[advisory.advisory_id] = advisory
        by_package[key][advisory.advisory_id] = advisory
    deployments = {}
    for i in range(300):
        deployment_id = f"d{i:03}"
        packages = {k: releases[k][rng.randrange(25)] for k in running}
        exposures = {a.advisory_id: Exposure(deployment_id, a.advisory_id, 0,
                                             a.fix_by(rng.randrange(DAY)))
                     for k in running for a in by_package[k].values()
                     if a.affects(packages[k])}
        freezes = [Freeze(deployment_id, DAY + 1, DAY + 3)] if i % 10 == 0 else []
        deployments[deployment_id] = Deployment(deployment_id, f"t{i % 20}", rng.randint(1, 5),
                                                tuple(range(7)), packages, 0, exposures, freezes)
    return FleetSnapshot(DAY, deployments, advisories, by_package, releases, installable, {})


def violation(snapshot: FleetSnapshot, day: int, slots: int, plan: list) -> str | None:
    """Rules 3 and 4 with stage 2's slots, yanks and freezes, checked from the definitions."""
    done, taken = set(), set()
    for u in plan:
        deployment = snapshot.deployments[u.deployment_id]
        if not deployment.can_upgrade_on(day):
            return "outside windows or frozen"
        if u.package not in deployment.packages:
            return "package not run"
        if u.version not in snapshot.installable[u.package] or \
                u.version <= deployment.packages[u.package]:
            return "not a newer release that may be installed"
        if (u.deployment_id, u.package) in done:
            return "twice"
        done.add((u.deployment_id, u.package))
        taken.add(u.slot)
    if len(taken) > slots:
        return "too many slots"
    if len(taken) == slots:
        return None
    closable: dict = {}
    for deployment in snapshot.deployments.values():
        if not deployment.can_upgrade_on(day):
            continue
        for advisory_id in deployment.exposures:
            advisory = snapshot.advisories[advisory_id]
            pair = (deployment.deployment_id, advisory.package)
            if pair in done:
                continue
            key = (advisory_id, deployment.packages[advisory.package])
            if key not in closable:
                closable[key] = any(v > key[1] and not advisory.affects(v)
                                    for v in snapshot.installable[advisory.package])
            if closable[key]:
                return f"slot left while {pair} closes {advisory_id}"
    return None


def small(seed: int) -> tuple[FleetSnapshot, int, int]:
    """A tiny fleet with multi-range advisories, many yanks and freezes; a day and slots."""
    rng = random.Random(seed)
    keys = [PackageId(ECOSYSTEMS[i % 4], f"q{i}") for i in range(rng.randint(1, 5))]
    releases = {k: [parse_version(k.ecosystem, TEXT[k.ecosystem].format(i))
                    for i in range(rng.randint(2, 9))] for k in keys}
    installable = {k: [v for v in releases[k] if rng.random() > 0.4] for k in keys}
    advisories, by_package = {}, {k: {} for k in keys}
    for i in range(rng.randint(1, 8)):
        key = rng.choice(keys)
        ranges = []
        for _ in range(rng.randint(1, 3)):
            lo, hi = sorted(rng.sample(range(len(releases[key])), 2))
            ranges.append(Range(None if rng.random() < 0.2 else releases[key][lo],
                                None if rng.random() < 0.2 else releases[key][hi]))
        advisory = Advisory(f"A{i}", key, tuple(ranges), rng.randint(0, 100),
                            rng.randint(0, 1000), 0, rng.choice([None, 1]))
        advisories[advisory.advisory_id] = advisory
        by_package[key][advisory.advisory_id] = advisory
    day = rng.randint(1, 20)
    deployments = {}
    for i in range(rng.randint(1, 8)):
        deployment_id = f"d{i}"
        packages = {k: rng.choice(releases[k]) for k in keys if rng.random() < 0.8}
        exposures = {a.advisory_id: Exposure(deployment_id, a.advisory_id, 0, a.fix_by(0))
                     for a in advisories.values()
                     if a.package in packages and a.affects(packages[a.package])}
        freezes = [Freeze(deployment_id, day, day)] if rng.random() < 0.15 else []
        windows = tuple(sorted(rng.sample(range(7), rng.randint(1, 7))))
        deployments[deployment_id] = Deployment(deployment_id, "t1", rng.randint(1, 5), windows,
                                                packages, 0, exposures, freezes)
    snapshot = FleetSnapshot(day, deployments, advisories, by_package, releases, installable, {})
    return snapshot, day, rng.randint(0, 6)


def fuzz(cases: int = 20000) -> dict:
    broken = []
    for seed in range(cases):
        snapshot, day, slots = small(seed)
        try:
            found = violation(snapshot, day, slots, plan_day(snapshot, day, slots))
        except Exception as error:  # report it with its seed
            found = f"{type(error).__name__}: {error}"
        if found:
            broken.append((seed, found))
    return {"cases": cases, "failures": len(broken), "first": broken[:3]}


def main() -> None:
    out = {"random_multi_range": fuzz()}
    for shape in ("spread", "piled", "one"):
        snapshot = build(shape)
        exposures = sum(len(d.exposures) for d in snapshot.deployments.values())
        for slots in (18, 1000):
            seconds = []
            for _ in range(7):
                started = time.perf_counter()
                plan = plan_day(snapshot, DAY, slots)
                seconds.append(time.perf_counter() - started)
            out[f"{shape}_slots{slots}"] = {
                "exposures": exposures, "upgrades": len(plan),
                "slots_taken": len({u.slot for u in plan}),
                "median_ms": round(1000 * sorted(seconds)[3], 1),
                "max_ms": round(1000 * max(seconds), 1),
                "violation": violation(snapshot, DAY, slots, plan)}
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
