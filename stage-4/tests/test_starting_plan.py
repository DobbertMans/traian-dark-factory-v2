"""The starting policy's own choices, tested directly so that `test_plans.py` fits any policy."""
import itertools
import random
import time
from dataclasses import replace

import pytest

from app.domain import (
    Acceptance,
    Advisory,
    Deployment,
    PackageId,
    Range,
    Release,
    Requirement,
    Scan,
    Settings,
)
from app.planner_lib.starting import starting_plan
from app.records import (
    acceptance_event,
    change_event,
    deployment_record,
    publication_event,
    release_record,
    scan_event,
)
from app.state import State
from app.versions import parse_version


def package(name):
    return PackageId("heron", name)


def version(text):
    return None if text is None else parse_version("heron", text)


def between(introduced, fixed):
    return Range(version(introduced), version(fixed))


def fleet(releases, deployments, advisories, accepted=()):
    """Releases as {(name, version): {required name: (introduced, fixed)}}, a None in place of the
    requirements meaning yanked; deployments as {id: (criticality, {name: version})}; advisories
    as {id: (name, introduced, fixed)}; accepted risks as (deployment id, advisory id)."""
    records = []
    for (name, text), requires in releases.items():
        needs = tuple(Requirement(package(n), between(*r)) for n, r in (requires or {}).items())
        yanked_day = 0 if requires is None else None
        records.append(release_record(Release(package(name), version(text), 0, yanked_day, needs)))
    advisories = [
        Advisory(advisory_id, package(name), (between(introduced, fixed),), 50, 0, 0)
        for advisory_id, (name, introduced, fixed) in advisories.items()
    ]
    records += [deployment_record(deployment_id, "t") for deployment_id in deployments]
    number = itertools.count(1)
    records += [publication_event(next(number), advisory) for advisory in advisories]
    for deployment_id, (criticality, running) in deployments.items():
        packages = {package(name): version(text) for name, text in running.items()}
        records.append(change_event(next(number), deployment_id, Settings(0, criticality, (0,))))
        records.append(scan_event(Deployment(deployment_id, "t"), Scan(0, next(number), 0, packages)))
    records += [acceptance_event(next(number), *named, Acceptance(0, 0)) for named in accepted]
    return State(records).snapshot()


def plan(snapshot, slots):
    return [(u.deployment_id, u.package.name, u.version.text) for u in starting_plan(snapshot, 0, slots)]


LIBZ = {("libz", v): {} for v in ("1.0", "1.1", "2.0", "3.0")}
TWO_FIXES = {"A": ("libz", None, "1.1"), "B": ("libz", None, "2.0")}
TWO_VERSIONS = {"d1": (1, {"libz": "1.0"}), "d2": (5, {"libz": "1.1"})}


def test_oldest_fix_of_the_heaviest_exposure_first():
    assert plan(fleet(LIBZ, TWO_VERSIONS, TWO_FIXES), 5) == [("d2", "libz", "2.0"), ("d1", "libz", "1.1")]


def test_accepted_exposures_are_left_off():
    snapshot = fleet(LIBZ, TWO_VERSIONS, TWO_FIXES, accepted=[("d2", "B")])
    assert plan(snapshot, 5) == [("d1", "libz", "1.1")]
    snapshot = fleet(LIBZ, TWO_VERSIONS, TWO_FIXES, accepted=[("d1", "A"), ("d1", "B"), ("d2", "B")])
    assert plan(snapshot, 5) == []


def test_yanked_releases_are_passed_over():
    releases = {**LIBZ, ("libz", "1.1"): None}
    snapshot = fleet(releases, {"d1": (1, {"libz": "1.0"})}, {"A": ("libz", None, "1.1")})
    assert plan(snapshot, 1) == [("d1", "libz", "2.0")]


def test_with_no_slot_left_a_newer_fix_joins_a_taken_slot():
    # d2 takes the only slot with 2.0. d1's oldest fix is 1.1, but 2.0 closes its exposure too.
    snapshot = fleet(LIBZ, TWO_VERSIONS, TWO_FIXES)
    assert plan(snapshot, 1) == [("d2", "libz", "2.0"), ("d1", "libz", "2.0")]
    assert plan(snapshot, 0) == []


def test_the_walk_goes_on_past_an_exposure_no_version_closes():
    deployments = {"d1": (1, {"libz": "1.0"}), "d2": (5, {"libz": "3.0"})}
    snapshot = fleet(LIBZ, deployments, {"A": ("libz", None, "1.1"), "B": ("libz", None, None)})
    assert plan(snapshot, 1) == [("d1", "libz", "1.1")]


def test_the_oldest_fix_its_clients_allow():
    releases = {**LIBZ, ("web", "1.0"): {"libz": ("2.0", None)}}
    snapshot = fleet(releases, {"d1": (1, {"libz": "1.0", "web": "1.0"})}, {"A": ("libz", None, "1.1")})
    assert plan(snapshot, 5) == [("d1", "libz", "2.0")]  # web's broken requirement holds afterwards


def test_a_single_upgrade_made_possible_by_an_earlier_one():
    # web 2.0 needs the libz that closes B, and B ranks after web's own exposure.
    releases = {**LIBZ, ("web", "1.0"): {}, ("web", "2.0"): {"libz": ("2.0", None)}}
    advisories = {"A": ("web", None, "2.0"), "B": ("libz", None, "2.0")}
    snapshot = fleet(releases, {"d1": (1, {"libz": "1.0", "web": "1.0"})}, advisories)
    assert plan(snapshot, 1) == [("d1", "libz", "2.0")]
    assert sorted(plan(snapshot, 2)) == [("d1", "libz", "2.0"), ("d1", "web", "2.0")]


# Random fleets, checked against every possible set of upgrades.

NAMES, TEXTS = ("a", "b", "c", "d"), ("1.0", "2.0", "3.0")


def random_fleet(rng):
    def bounds():
        low, high = sorted(rng.sample([None, *TEXTS, "4.0"], 2), key=lambda t: t or "")
        return (low, high) if rng.random() < 0.8 else (low, None)

    releases = {}
    for name, text in itertools.product(NAMES, TEXTS):
        others = [n for n in NAMES if n != name] + ["e"] * (rng.random() < 0.2)  # no one runs e
        needed = rng.sample(others, rng.choice((0, 1, 1, 2)))
        releases[name, text] = None if rng.random() < 0.1 else {n: bounds() for n in needed}
    deployments = {
        f"d{n}": (rng.randint(1, 5), {name: rng.choice(TEXTS[:2]) for name in rng.sample(NAMES, 4 - n % 2)})
        for n in range(3)
    }
    advisories = {f"A{n}": (rng.choice(NAMES), None, rng.choice(("2.0", "3.0"))) for n in range(4)}
    accepted = [
        (d, a) for (d, (_, running)), (a, (name, _, fixed)) in itertools.product(
            deployments.items(), advisories.items())
        if running.get(name, fixed) < fixed and rng.random() < 0.2]
    return fleet(releases, deployments, advisories, accepted)


def possible_sets(snapshot, deployment, planned):
    """All sets of upgrades of a deployment that rule 3 allows next to those planned, slots aside."""
    kept = {u.package: u.version for u in planned if u.deployment_id == deployment.deployment_id}
    free = [p for p in deployment.packages if p not in kept]
    newer = [[None, *(v for v in snapshot.installable[p] if v > deployment.packages[p])] for p in free]
    for chosen in itertools.product(*newer):
        added = {p: v for p, v in zip(free, chosen, strict=True) if v is not None}
        if requirements_hold(snapshot, deployment, {**kept, **added}):
            yield added


def requirements_hold(snapshot, deployment, upgrades):
    after = {**deployment.packages, **upgrades}
    return all(
        needed.package in after and needed.range.contains(after[needed.package])
        for p, v in after.items() for needed in snapshot.release_records[p, v].requires
        if p in upgrades or needed.package in upgrades)


def closes(snapshot, deployment, upgrades):
    """Whether they close an exposure whose risk is not accepted."""
    return any(
        a.package in upgrades and not a.affects(upgrades[a.package])
        for a in map(snapshot.advisories.get, deployment.exposures)
        if deployment.accepted_until(a.advisory_id, 0) is None)


@pytest.mark.parametrize("seed", range(150))
def test_plans_keep_the_rules(seed):
    rng = random.Random(seed)
    snapshot = random_fleet(rng)
    slots = rng.randint(0, 6)
    planned = starting_plan(snapshot, 0, slots)
    taken = {(u.package, u.version) for u in planned}
    assert len({(u.deployment_id, u.package) for u in planned}) == len(planned)
    assert len(taken) <= slots
    for deployment in snapshot.deployments.values():
        mine = {u.package: u.version for u in planned if u.deployment_id == deployment.deployment_id}
        assert all(v in snapshot.installable[p] and v > deployment.packages[p] for p, v in mine.items())
        assert requirements_hold(snapshot, deployment, mine)
        for added in possible_sets(snapshot, deployment, planned):
            if closes(snapshot, deployment, added):
                assert len(taken | set(added.items())) > slots, (deployment.deployment_id, added)


@pytest.mark.parametrize("seed", range(150))
def test_the_first_set_is_the_smallest(seed):
    snapshot = random_fleet(random.Random(1000 + seed))
    for deployment in snapshot.deployments.values():
        for exposure in deployment.exposures.values():
            only = Deployment(deployment.deployment_id, "t", deployment.settings, deployment.scans,
                              {exposure.advisory_id: exposure}, acceptances=deployment.acceptances)
            sizes = [len(s) for s in possible_sets(snapshot, only, []) if closes(snapshot, only, s)]
            planned = starting_plan(replace(snapshot, deployments={"d": only}), 0, 9)
            assert len(planned) == min(sizes, default=0)


def test_a_long_chain_is_solved_quickly():
    """Neighbours stay within one minor version of each other, so moving p15 by ten versions
    moves nine packages on either side of it as well."""
    names = [f"p{n:02}" for n in range(30)]
    releases = {
        (name, f"1.{minor}"): {names[n - 1]: (f"1.{max(minor - 1, 0)}", f"1.{minor + 2}")} if n else {}
        for n, name in enumerate(names) for minor in range(30)
    }
    snapshot = fleet(releases, {"d1": (1, dict.fromkeys(names, "1.0"))}, {"A": ("p15", None, "1.10")})
    started = time.perf_counter()
    assert starting_plan(snapshot, 0, 18) == []
    assert len(starting_plan(snapshot, 0, 19)) == 19
    assert time.perf_counter() - started < 1
