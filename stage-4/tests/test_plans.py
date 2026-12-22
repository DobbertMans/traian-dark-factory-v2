"""Plans are checked against the rules of §1 only, so any policy that keeps them passes."""
from conftest import assert_error

FIXES = {"1.10.0", "2.0.0"}  # the releases outside the range that `fleet` tests use


def assert_only_fixes(planned, deployment_ids):
    assert sorted(u["deployment_id"] for u in planned) == sorted(deployment_ids)
    assert all(u["package"] == "libz" and u["version"] in FIXES for u in planned)


def test_plan_closes_exposures_in_window(fleet):
    fleet.advisory("A1", fixed="1.10.0")
    before = fleet.get("ops", "/deployments/d1").json()
    assert_only_fixes(fleet.plan(0, 1), ["d1"])
    assert_only_fixes(fleet.plan(1, 1), ["d2"])
    assert fleet.get("ops", "/deployments/d1").json() == before


def test_plan_fills_its_slots_and_no_more(fleet):
    fleet.advisory("A1", fixed="1.10.0")
    fleet.scan("d10", libz="1.0.0")
    assert fleet.plan(0, 0) == []
    assert len(fleet.plan(7, 1)) == 1
    assert_only_fixes(fleet.plan(14, 2), ["d1", "d10"])


def test_one_plan_per_day(fleet):
    fleet.plan(3, 1)
    assert_error(fleet.post("ops", "/plans", {"day": 3, "slots": 1}), 409, "already_planned")
    assert_error(fleet.post("ops", "/plans", {"day": 2, "slots": 1}), 409, "stale_time")


def test_deployments_on_one_version_share_a_slot(api):
    api.release("libz", "2.0", ecosystem="heron")
    api.release("libz", "1.0", ecosystem="heron")
    api.advisory("A1", fixed="2.0", ecosystem="heron")
    for deployment_id in ("d1", "d10"):
        entry = {"ecosystem": "heron", "package": "libz", "version": "1.0"}
        api.scan_list(deployment_id, [entry])
    assert api.plan(7, 0) == []
    planned = {(u["deployment_id"], u["ecosystem"], u["package"], u["version"]) for u in api.plan(14, 1)}
    assert ("d1", "heron", "libz", "2.0") in planned or ("d10", "heron", "libz", "2.0") in planned
    assert len(api.plan(21, 2)) == 2  # a free slot may not be left while an exposure can be closed


def test_slots_are_per_package_and_ecosystem(api):
    listed = []
    for ecosystem in ("heron", "crane"):
        api.release("libz", "1.0", ecosystem=ecosystem)
        api.release("libz", "2.0", ecosystem=ecosystem)
        api.advisory(f"A-{ecosystem}", fixed="2.0", ecosystem=ecosystem)
        listed.append({"ecosystem": ecosystem, "package": "libz", "version": "1.0"})
    api.scan_list("d1", listed)
    assert len(api.plan(0, 1)) == 1
    assert len(api.plan(7, 2)) == 2


def test_plan_never_uses_a_yanked_release(fleet):
    fleet.advisory("A1", fixed="1.10.0")
    fleet.post("feed", "/yanks", {"package": "libz", "version": "1.10.0", "day": 0})
    assert [u["version"] for u in fleet.plan(0, 5)] == ["2.0.0"]
    fleet.post("feed", "/yanks", {"package": "libz", "version": "2.0.0", "day": 0})
    assert fleet.plan(7, 5) == []


def test_plan_skips_frozen_deployments(fleet):
    fleet.advisory("A1", fixed="1.10.0")
    for first, last in ((7, 10), (17, 21)):
        body = {"deployment_id": "d1", "from": first, "until": last, "day": 0}
        assert fleet.post("t1", "/freezes", body).status_code == 201
    planned = {day: len(fleet.plan(day, 5)) for day in (0, 3, 7, 10, 14, 17, 21, 24)}
    assert planned == {0: 1, 3: 1, 7: 0, 10: 0, 14: 1, 17: 0, 21: 0, 24: 1}


def clients_of_libz(api):
    """The example of stage 3: both clients must move together with the library they share."""
    for name in ("api", "worker"):
        api.release(name, "1.0.0", requires={"libz": (None, "1.1.0")})
    api.release("api", "2.0.0", requires={"libz": ("1.1.0", None)})
    api.release("worker", "2.0.0", requires={"libz": ("1.1.0", "2.0.0")})
    for version in ("1.0.0", "1.1.0", "2.0.0"):
        api.release("libz", version)
    api.advisory("A1", fixed="1.1.0")
    api.scan("d1", api="1.0.0", worker="1.0.0", libz="1.0.0")


def test_upgrades_that_need_each_other_are_planned_together(api):
    clients_of_libz(api)
    assert api.plan(0, 1) == []
    assert api.plan(3, 2) == []
    planned = {(u["package"], u["version"]) for u in api.plan(7, 3)}
    assert planned == {("libz", "1.1.0"), ("api", "2.0.0"), ("worker", "2.0.0")}


def test_a_client_that_cannot_move_holds_its_library_back(api):
    clients_of_libz(api)
    api.post("feed", "/yanks", {"package": "worker", "version": "2.0.0", "day": 0})
    assert api.plan(0, 9) == []
