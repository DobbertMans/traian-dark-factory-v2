"""Rules 3 and 4 and latency of the planner on snapshots the harness does not make.

    python stage-4/bench/stress.py fuzz [CASES]     # small fleets against brute force
    python stage-4/bench/stress.py volume           # spec §2 data volume

`volume` also times one ecosystem's chain of 25 and 30 packages that must all move together.
It draws: 300 deployments x 30 packages, 100 packages over the four ecosystems, 3,000
releases (some yanked), 600 advisories, freezes. `mild` draws requirements as the harness
does, `loose` as tests/populate.py does (up to ten, ranges 5 to 20 releases wide), `dense`
gives every release ten tight ones, `chain` makes each package require the next.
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

from app.domain import (Acceptance, Advisory, Deployment, Exposure,  # noqa: E402
                        FleetSnapshot, Freeze, PackageId, Plan, Range, Release, Requirement,
                        Revision, Scan, Settings, Upgrade)
from app.planner_lib.policy import plan  # noqa: E402
from app.versions import ECOSYSTEMS, parse_version  # noqa: E402

PLAN = plan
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
        exposed = [snapshot.advisories[a] for a in deployment.exposures     # not accepted
                   if deployment.accepted_until(a, day) is None]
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

def requirer(snapshot):
    """The snapshot's requirements as (package, version) -> [(required package, range)]."""
    def requires(key, v):
        return [(r.package, r.range) for r in snapshot.release_records[key, v].requires]
    return requires


def deployment_of(deployment_id, team, criticality, packages, freezes=()):
    return Deployment(deployment_id, team, [Settings(0, criticality, tuple(range(7)))],
                      [Scan(0, 0, 0, packages)], freezes=list(freezes))


def advisory_of(advisory_id, key, ranges, severity, likelihood, published, exploited):
    return Advisory(advisory_id, key, ranges, severity, likelihood, published, exploited,
                    revisions=[Revision(published, 0, ranges, severity)])


def history(rng: random.Random, snapshot_day: int, deployments: dict, releases: dict) -> dict:
    """A plan of the day before, some of it carried out: what team trust is judged by."""
    upgrades = [Upgrade(d.deployment_id, k, releases[k][rng.randrange(len(releases[k]))])
                for d in deployments.values() for k in d.packages if rng.random() < 0.3]
    return {snapshot_day - 1: Plan(snapshot_day - 1, len(upgrades), tuple(upgrades))}


def accept(rng: random.Random, day: int, deployments: dict, share: float) -> None:
    """Some of the exposures are accepted: for a while yet, or until before today."""
    for deployment in deployments.values():
        for advisory_id in deployment.exposures:
            if rng.random() < share:
                last = day + rng.randint(-3, 9)
                deployment.acceptances[advisory_id] = [Acceptance(min(last, day) - 2, last)]


def snapshot_of(releases, installable, advisories, deployments, day, needs,
                plans=None) -> FleetSnapshot:
    by_package: dict = {k: {} for k in releases}
    for advisory in advisories:
        by_package[advisory.package][advisory.advisory_id] = advisory
    for deployment in deployments.values():
        for key, v in deployment.packages.items():
            for advisory in by_package[key].values():
                if advisory.affects(v):
                    deployment.exposures[advisory.advisory_id] = Exposure(
                        deployment.deployment_id, advisory, 0, 0)
    records = {(k, v): Release(k, v, 0, None, tuple(
        Requirement(d, wanted) for d, wanted in needs.get((k, v), ())))
        for k, found in releases.items() for v in found}
    return FleetSnapshot(day, deployments, {a.advisory_id: a for a in advisories},
                         by_package, releases, installable, records, plans or {})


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
        advisories.append(advisory_of(f"A{i}", k, ranges, rng.randint(1, 100),
                                      rng.randint(0, 1000), 0, rng.choice((None, 1))))
    deployments = {}
    for i in range(rng.randint(1, 3)):
        run = rng.sample(keys, rng.randint(1, len(keys)))
        deployments[f"d{i}"] = deployment_of(
            f"d{i}", rng.choice(("t1", "t2")), rng.randint(1, 5),
            {k: rng.choice(releases[k]) for k in run})
    snapshot = snapshot_of(releases, installable, advisories, deployments, 10, needs,
                           history(rng, 10, deployments, releases))
    accept(rng, 10, deployments, rng.choice((0.0, 0.3, 0.8)))
    return snapshot, rng.randint(0, 4)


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
        elif shape == "loose":
            peers = [d for d in keys if d.ecosystem == k.ecosystem and d != k]
            chosen = []                       # drawn per release below
        elif shape == "dense":
            chosen = peers[:10] if len(peers) <= 10 else rng.sample(peers, 10)
        else:
            chosen = [d for d in peers if int(d.name[1:]) > n][:1]
        for i, v in enumerate(releases[k]):
            wanted = []
            if shape == "loose":
                chosen = rng.sample(peers, rng.randint(0, 10))
            for d in chosen:
                if shape == "loose":
                    low = max(0, i - rng.randint(5, 20))
                    high = i + rng.randint(5, 20)
                    high = None if high > 29 else high
                elif shape == "mild":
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
        advisories.append(advisory_of(f"A{i:03}", key, (Range(None, releases[key][cut]),),
                                      rng.randint(1, 100), rng.randint(0, 1000),
                                      rng.randrange(179), rng.choice((None, None, 100))))
    deployments = {}
    for i in range(300):
        deployment_id = f"d{i:03}"
        base = rng.randrange(25)
        packages = {k: releases[k][base if shape != "mild" else rng.randrange(25)]
                    for k in running}
        freezes = [Freeze(deployment_id, 180, 182)] if i % 10 == 0 else []
        deployments[deployment_id] = deployment_of(
            deployment_id, f"t{i % 20}", rng.randint(1, 5), packages, freezes)
    snapshot = snapshot_of(releases, installable, advisories, deployments, 179, needs,
                           history(rng, 179, deployments, releases))
    accept(rng, 179, deployments, 0.1)
    return snapshot


def one_chain(packages: int, deployments: int, releases_each: int = 2):
    """One ecosystem, each package requiring the next, so that closing the one exposure of the
    first moves them all: with two releases each, and with more, releases that go in lockstep."""
    keys = [PackageId("wren", f"p{i:02}") for i in range(packages)]
    releases = {k: [parse_version("wren", f"{n + 1}.0.0") for n in range(releases_each)]
                for k in keys}
    needs = {}
    for k, after in zip(keys, keys[1:]):
        for n, v in enumerate(releases[k]):
            upper = releases[after][n + 1] if n + 1 < releases_each else None
            needs[(k, v)] = ((after, Range(releases[after][n], upper)),)
    advisory = advisory_of("A0", keys[0], (Range(None, releases[keys[0]][-1]),), 90, 500, 0,
                           None)
    fleet = {f"d{i:03}": deployment_of(f"d{i:03}", "t1", 3, {k: releases[k][0] for k in keys})
             for i in range(deployments)}
    return snapshot_of(releases, releases, [advisory], fleet, 10, needs)


# --- the two checks ---------------------------------------------------------------------

def _case(seed: int):
    snapshot, slots = small(seed)
    try:
        chosen = PLAN(snapshot, 10, slots)
        found = violation(snapshot, 10, slots, chosen, requirer(snapshot), brute=True)
    except Exception as error:  # pylint: disable=broad-exception-caught
        found = f"{type(error).__name__}: {error}"
    return (seed, found) if found else None


def fuzz(cases: int) -> dict:
    with multiprocessing.Pool() as pool:
        failures = [r for r in pool.map(_case, range(cases), chunksize=50) if r]
    return {"cases": cases, "failures": len(failures), "first": failures[:3]}


def timed(snapshot, day: int, slots: int) -> dict:
    seconds = []
    for _ in range(7):
        started = time.perf_counter()
        chosen = PLAN(snapshot, day, slots)
        seconds.append(time.perf_counter() - started)
    return {"median_ms": round(1000 * sorted(seconds)[3], 1),
            "max_ms": round(1000 * max(seconds), 1), "upgrades": len(chosen),
            "slots_taken": len({u.slot for u in chosen}),
            "violation": violation(snapshot, day, slots, chosen, requirer(snapshot))}


def volume() -> dict:
    out = {}
    for shape in ("mild", "loose", "dense", "chain"):
        snapshot = large(shape)
        for slots in (12, 18, 1000):
            out[f"{shape}_slots{slots}"] = timed(snapshot, 179, slots)
    for packages, deployments, releases_each in ((25, 1, 2), (30, 1, 2), (30, 300, 2),
                                                 (30, 1, 30), (30, 300, 30)):
        snapshot = one_chain(packages, deployments, releases_each)
        for slots in (12, 30, 1000):
            out[f"one_chain{packages}x{releases_each}_d{deployments}_slots{slots}"] = \
                timed(snapshot, 10, slots)
    return out


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "fuzz"
    print(json.dumps(fuzz(int(sys.argv[2]) if len(sys.argv) > 2 else 20000)
                     if mode == "fuzz" else volume(), indent=2))
