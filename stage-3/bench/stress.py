"""Rules 3 and 4 and latency of the planner on snapshots the harness does not make.

    python stage-3/bench/stress.py fuzz [CASES]     # small fleets against brute force
    python stage-3/bench/stress.py volume           # spec §2 data volume

`volume`: 300 deployments x 30 packages, 100 packages over the four ecosystems, 3,000
releases (some yanked), 600 advisories, freezes. `mild` draws requirements as the harness
does, `dense` gives every release ten of them, `chain` makes each package require the next.
The planner is called directly, not through `plan_day`, so no fallback can hide an error.
"""
from __future__ import annotations

import itertools
import json
import multiprocessing
import pathlib
import random
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from app.domain import (Advisory, Deployment, Exposure, FleetSnapshot, Freeze,  # noqa: E402
                        PackageId, Range)
from app.versions import ECOSYSTEMS, parse_version  # noqa: E402
import proto  # noqa: E402

PLAN = proto.plan
TEXT = {"plain": "1.{}.0", "wren": "1.{}.0", "heron": "1.{}", "crane": "1.{}-1"}


def version(key: PackageId, i: int):
    return parse_version(key.ecosystem, TEXT[key.ecosystem].format(i))


# --- the rules, from their definitions --------------------------------------------------

def broken(deployment, moved: dict, requires) -> bool:
    """Whether carrying out `moved` ({package: version}) leaves a requirement on or of an
    upgraded package not holding."""
    running = {**deployment.packages, **moved}
    for key, v in running.items():
        for dep, wanted in requires(key, v):
            if (key in moved or dep in moved) and \
                    (dep not in running or not wanted.contains(running[dep])):
                return True
    return False


def newer(snapshot, deployment, key) -> list:
    return [v for v in snapshot.installable.get(key, ()) if v > deployment.packages[key]]


def slot(deployment_id: str, key, v) -> tuple:
    return (key, deployment_id) if key.ecosystem == "plain" else (key, v)


def violation(snapshot, day: int, slots: int, plan: list, requires,
              brute: bool = False) -> str | None:
    """Rule 3 in full; rule 4 by trying every assignment (`brute`, small fleets only)."""
    moved: dict = {}
    taken: set = set()
    for u in plan:
        deployment = snapshot.deployments[u.deployment_id]
        if not deployment.can_upgrade_on(day):
            return "outside windows or frozen"
        if u.package not in deployment.packages:
            return "package not run"
        if u.version not in newer(snapshot, deployment, u.package):
            return "not a newer release that may be installed"
        if u.package in moved.setdefault(u.deployment_id, {}):
            return "twice"
        moved[u.deployment_id][u.package] = u.version
        taken.add(u.slot)
    if len(taken) > slots:
        return "too many slots"
    for deployment_id, chosen in moved.items():
        if broken(snapshot.deployments[deployment_id], chosen, requires):
            return f"a requirement breaks on {deployment_id}"
    if len(taken) == slots or not brute:
        return None
    for deployment_id, deployment in snapshot.deployments.items():
        if not deployment.can_upgrade_on(day):
            continue
        done = moved.get(deployment_id, {})
        open_keys = [k for k in sorted(deployment.packages) if k not in done]
        options = [[None, *newer(snapshot, deployment, k)] for k in open_keys]
        exposed = [snapshot.advisories[a] for a in deployment.exposures]
        for chosen in itertools.product(*options):
            extra = {k: v for k, v in zip(open_keys, chosen) if v is not None}
            if not any(a.package in extra and not a.affects(extra[a.package])
                       for a in exposed):
                continue
            more = {slot(deployment_id, k, v) for k, v in extra.items()} - taken
            if len(taken) + len(more) <= slots and \
                    not broken(deployment, {**done, **extra}, requires):
                return f"{len(taken)} of {slots} slots while {extra} fits {deployment_id}"
    return None


# --- snapshots ------------------------------------------------------------------------

def snapshot_of(releases, installable, advisories, deployments, day) -> FleetSnapshot:
    by_package: dict = {k: {} for k in releases}
    for advisory in advisories:
        by_package[advisory.package][advisory.advisory_id] = advisory
    for deployment in deployments.values():
        for key, v in deployment.packages.items():
            for advisory in by_package[key].values():
                if advisory.affects(v):
                    deployment.exposures[advisory.advisory_id] = Exposure(
                        deployment.deployment_id, advisory.advisory_id, 0,
                        advisory.fix_by(0))
    return FleetSnapshot(day, deployments, {a.advisory_id: a for a in advisories},
                         by_package, releases, installable, {})


def small(seed: int):
    """Up to 3 deployments, 5 packages, 4 releases, with requirements in any direction."""
    rng = random.Random(seed)
    keys = [PackageId(rng.choice(("plain", "wren")), f"p{i}") for i in range(rng.randint(2, 5))]
    count = {k: rng.randint(2, 4) for k in keys}
    releases = {k: [version(k, i) for i in range(count[k])] for k in keys}
    installable = {k: [v for v in releases[k] if rng.random() > 0.1] for k in keys}

    def bounds(k):
        lo, hi = rng.randrange(count[k] + 1), rng.randrange(count[k] + 1)
        lo, hi = min(lo, hi), max(lo, hi)
        return Range(None if rng.random() < 0.4 else version(k, lo),
                     None if rng.random() < 0.4 else version(k, hi))

    needs = {}
    for k in keys:
        for v in releases[k]:
            peers = [d for d in keys if d != k and d.ecosystem == k.ecosystem]
            chosen = rng.sample(peers, rng.randint(0, len(peers))) if rng.random() < 0.6 else []
            needs[(k, v)] = tuple((d, bounds(d)) for d in chosen)
    advisories = []
    for i in range(rng.randint(1, 6)):
        k = rng.choice(keys)
        ranges = tuple(bounds(k) for _ in range(rng.randint(1, 2)))
        advisories.append(Advisory(f"A{i}", k, ranges, rng.randint(1, 100),
                                   rng.randint(0, 1000), 0, rng.choice((None, 1))))
    deployments = {}
    for i in range(rng.randint(1, 3)):
        run = rng.sample(keys, rng.randint(1, len(keys)))
        deployments[f"d{i}"] = Deployment(
            f"d{i}", "t1", rng.randint(1, 5), tuple(range(7)),
            {k: rng.choice(releases[k]) for k in run}, 0, {}, [])
    snapshot = snapshot_of(releases, installable, advisories, deployments, 10)
    return snapshot, lambda k, v: needs.get((k, v), ()), rng.randint(0, 4)


def large(shape: str, seed: int = 1):
    rng = random.Random(seed)
    keys = [PackageId(ECOSYSTEMS[i % 4], f"p{i:03}") for i in range(100)]
    releases = {k: [version(k, i) for i in range(30)] for k in keys}
    installable = {k: [v for v in releases[k] if rng.random() > 0.05] for k in keys}
    running = keys[:30]                       # every deployment runs these 30
    needs = {}
    for n, k in enumerate(keys):
        peers = [d for d in running if d.ecosystem == k.ecosystem and d != k]
        if shape == "mild":
            peers = [d for d in peers if int(d.name[1:]) < n]
            chosen = [] if rng.random() < 0.5 or not peers else \
                rng.sample(peers, min(len(peers), rng.randint(1, 3)))
        elif shape == "dense":
            chosen = peers[:10] if len(peers) <= 10 else rng.sample(peers, 10)
        else:
            chosen = [d for d in peers if int(d.name[1:]) > n][:1]
        for i, v in enumerate(releases[k]):
            wanted = []
            for d in chosen:
                if shape == "mild":
                    low = 0 if rng.random() < 0.5 else None
                    high = None if rng.random() < 0.4 else min(29, i + rng.randint(1, 6))
                else:                          # move together, within a few releases
                    low, high = max(0, i - 3), min(29, i + 4)
                wanted.append((d, Range(None if low is None else releases[d][low],
                                        None if high is None else releases[d][high])))
            needs[(k, v)] = tuple(wanted)
    advisories = []
    for i in range(600):
        key = running[i % 30] if shape != "mild" else keys[i % 100]
        cut = rng.randint(5, 29)
        advisories.append(Advisory(f"A{i:03}", key, (Range(None, releases[key][cut]),),
                                   rng.randint(1, 100), rng.randint(0, 1000),
                                   rng.randrange(179), rng.choice((None, None, 100))))
    deployments = {}
    for i in range(300):
        deployment_id = f"d{i:03}"
        base = rng.randrange(25)
        packages = {k: releases[k][base if shape != "mild" else rng.randrange(25)]
                    for k in running}
        freezes = [Freeze(deployment_id, 180, 182)] if i % 10 == 0 else []
        deployments[deployment_id] = Deployment(
            deployment_id, f"t{i % 20}", rng.randint(1, 5), tuple(range(7)), packages, 0, {},
            freezes)
    snapshot = snapshot_of(releases, installable, advisories, deployments, 179)
    return snapshot, lambda k, v: needs.get((k, v), ())


# --- the two checks ---------------------------------------------------------------------

def _case(seed: int):
    snapshot, requires, slots = small(seed)
    try:
        plan = PLAN(snapshot, 10, slots, requires)
        found = violation(snapshot, 10, slots, plan, requires, brute=True)
    except Exception as error:  # pylint: disable=broad-exception-caught
        found = f"{type(error).__name__}: {error}"
    return (seed, found) if found else None


def fuzz(cases: int) -> dict:
    with multiprocessing.Pool() as pool:
        failures = [r for r in pool.map(_case, range(cases), chunksize=50) if r]
    return {"cases": cases, "failures": len(failures), "first": failures[:3]}


def volume() -> dict:
    out = {}
    for shape in ("mild", "dense", "chain"):
        snapshot, requires = large(shape)
        for slots in (18, 1000):
            started = time.perf_counter()
            plan = PLAN(snapshot, 179, slots, requires)
            seconds = time.perf_counter() - started
            out[f"{shape}_slots{slots}"] = {
                "ms": round(1000 * seconds, 1), "upgrades": len(plan),
                "slots_taken": len({u.slot for u in plan}),
                "violation": violation(snapshot, 179, slots, plan, requires)}
    return out


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "fuzz"
    print(json.dumps(fuzz(int(sys.argv[2]) if len(sys.argv) > 2 else 20000)
                     if mode == "fuzz" else volume(), indent=2))
