from conftest import assert_error


def upgrades(api, day, slots):
    response = api.post("ops", "/plans", {"day": day, "slots": slots})
    assert response.status_code == 201, response.text
    plan = response.json()["plan"]
    assert (plan["day"], plan["slots"]) == (day, slots)
    return [(u["deployment_id"], u["package"], u["version"]) for u in plan["upgrades"]]


def test_plan_closes_exposures_in_window(fleet):
    fleet.advisory("A1", fixed="1.10.0")
    assert upgrades(fleet, 0, 10) == [("d1", "libz", "1.10.0")]
    assert upgrades(fleet, 1, 10) == [("d2", "libz", "1.10.0")]
    assert upgrades(fleet, 2, 10) == []
    assert upgrades(fleet, 3, 0) == []
    assert fleet.get("ops", "/deployments/d1").json()["deployment"]["packages"][0]["version"] == "1.0.0"


def test_plan_skips_what_no_newer_release_fixes(fleet):
    fleet.advisory("A1", introduced="1.0.0")
    fleet.scan("d1", libz="1.2.0")
    fleet.advisory("A2", introduced="1.2.0")  # only older releases are outside
    assert upgrades(fleet, 0, 10) == []


def test_one_plan_per_day(fleet):
    assert upgrades(fleet, 3, 1) == []
    assert_error(fleet.post("ops", "/plans", {"day": 3, "slots": 1}), 409, "already_planned")
    assert_error(fleet.post("ops", "/plans", {"day": 2, "slots": 1}), 409, "stale_time")
