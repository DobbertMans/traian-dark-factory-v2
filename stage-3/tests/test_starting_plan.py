"""The starting policy's own choices, tested directly so that `test_plans.py` fits any policy."""
from app.planner_lib.starting import starting_plan
from app.state import State
from app.storage import Record


def package(version):
    return {"ecosystem": "heron", "package": "libz", "version": version}


def fleet(*deployments, advisories, versions=("1.0", "1.1", "2.0", "3.0"), yanked=()):
    """Deployments as (id, criticality, running version); advisories as (id, fixed version)."""
    records = [
        Record("release", v, {**package(v), "day": 0, "yanked_day": 0 if v in yanked else None})
        for v in versions
    ]
    for advisory_id, fixed in advisories:
        records.append(Record("advisory", advisory_id, {
            "advisory_id": advisory_id, "ecosystem": "heron", "package": "libz", "severity": 50,
            "likelihood": 0, "ranges": [{"introduced": None, "fixed": fixed}], "published_day": 0,
            "exploited_day": None}))
    for deployment_id, criticality, running in deployments:
        records.append(Record("deployment", deployment_id, {
            "deployment_id": deployment_id, "team_id": "t", "criticality": criticality, "windows": [0],
            "packages": [package(running)], "last_scan_day": 0}))
    state = State(records)
    for deployment in state.deployments.values():
        state.apply(
            Record("exposure", f"{deployment.deployment_id}/{a.advisory_id}", {
                "deployment_id": deployment.deployment_id, "advisory_id": a.advisory_id,
                "opened_day": 0, "fix_by": 90})
            for a in state.advisories.values() if a.affects(deployment.packages[a.package]))
    return state.snapshot()


def plan(snapshot, slots):
    return [(u.deployment_id, u.version.text) for u in starting_plan(snapshot, 0, slots)]


def test_oldest_fix_of_the_heaviest_exposure_first():
    snapshot = fleet(("d1", 1, "1.0"), ("d2", 5, "1.1"), advisories=[("A", "1.1"), ("B", "2.0")])
    assert plan(snapshot, 5) == [("d2", "2.0"), ("d1", "1.1")]


def test_yanked_releases_are_passed_over():
    snapshot = fleet(("d1", 1, "1.0"), advisories=[("A", "1.1")], yanked=("1.1",))
    assert plan(snapshot, 1) == [("d1", "2.0")]


def test_with_no_slot_left_a_newer_fix_joins_a_taken_slot():
    # d2 takes the only slot with 2.0. d1's oldest fix is 1.1, but 2.0 closes its exposure too.
    snapshot = fleet(("d1", 1, "1.0"), ("d2", 5, "1.1"), advisories=[("A", "1.1"), ("B", "2.0")])
    assert plan(snapshot, 1) == [("d2", "2.0"), ("d1", "2.0")]
    assert plan(snapshot, 0) == []


def test_the_walk_goes_on_past_an_exposure_no_version_closes():
    snapshot = fleet(("d1", 1, "1.0"), ("d2", 5, "3.0"), advisories=[("A", "1.1"), ("B", None)])
    assert plan(snapshot, 1) == [("d1", "1.1")]
