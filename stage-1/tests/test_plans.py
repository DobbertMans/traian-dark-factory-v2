"""Plans are checked against the rules of §1 only, so any policy that keeps them passes."""
from conftest import assert_error

FIXES = {"1.10.0", "2.0.0"}  # the releases outside the range that `fleet` tests use


def upgrades(api, day, slots):
    response = api.post("ops", "/plans", {"day": day, "slots": slots})
    assert response.status_code == 201, response.text
    plan = response.json()["plan"]
    assert (plan["day"], plan["slots"]) == (day, slots)
    return plan["upgrades"]


def assert_only_fixes(planned, deployment_ids):
    assert sorted(u["deployment_id"] for u in planned) == sorted(deployment_ids)
    assert all(u["package"] == "libz" and u["version"] in FIXES for u in planned)


def test_plan_closes_exposures_in_window(fleet):
    fleet.advisory("A1", fixed="1.10.0")
    before = fleet.get("ops", "/deployments/d1").json()
    assert_only_fixes(upgrades(fleet, 0, 1), ["d1"])
    assert_only_fixes(upgrades(fleet, 1, 1), ["d2"])
    assert fleet.get("ops", "/deployments/d1").json() == before


def test_plan_fills_its_slots_and_no_more(fleet):
    fleet.advisory("A1", fixed="1.10.0")
    fleet.scan("d10", libz="1.0.0")
    assert upgrades(fleet, 0, 0) == []
    assert len(upgrades(fleet, 7, 1)) == 1
    assert_only_fixes(upgrades(fleet, 14, 2), ["d1", "d10"])


def test_one_plan_per_day(fleet):
    upgrades(fleet, 3, 1)
    assert_error(fleet.post("ops", "/plans", {"day": 3, "slots": 1}), 409, "already_planned")
    assert_error(fleet.post("ops", "/plans", {"day": 2, "slots": 1}), 409, "stale_time")
