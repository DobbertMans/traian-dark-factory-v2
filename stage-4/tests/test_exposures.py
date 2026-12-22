import pytest
from conftest import assert_error


def test_publish_and_flag_advisory(api):
    body = {"advisory_id": "A1", "package": "libz",
            "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}],
            "severity": 75, "likelihood": 120, "day": 3}
    response = api.post("feed", "/advisories", body)
    expected = {"ecosystem": "plain", **body, "published_day": 3, "exploited_day": None,
                "amended_day": None, "withdrawn_day": None}
    del expected["day"]
    assert (response.status_code, response.json()) == (201, {"advisory": expected})
    assert_error(api.post("feed", "/advisories", body), 409, "already_exists")

    response = api.post("feed", "/advisories/A1/exploited", {"day": 9})
    expected["exploited_day"] = 9
    assert (response.status_code, response.json()) == (200, {"advisory": expected})
    assert api.get("ops", "/advisories/A1").json() == {"advisory": expected}
    assert_error(api.post("feed", "/advisories/A1/exploited", {"day": 9}), 409, "already_exploited")
    assert_error(api.post("feed", "/advisories/A2/exploited", {"day": 9}), 404, "not_found")
    assert_error(api.get("ops", "/advisories/A2"), 404, "not_found")


def test_release_twice(api):
    body = {"package": "libz", "version": "1.2.0", "day": 4}
    response = api.post("feed", "/releases", body)
    view = {"ecosystem": "plain", **body, "requires": []}
    assert (response.status_code, response.json()) == (201, {"release": view})
    assert_error(api.post("feed", "/releases", {**body, "day": 9}), 409, "already_released")
    assert api.summary()["day"] == 4


def test_deployment_record(fleet):
    fleet.release("alib", "1.0.0")
    expected = {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3],
                "packages": [{"ecosystem": "plain", "package": "alib", "version": "1.0.0"},
                             {"ecosystem": "plain", "package": "libz", "version": "1.2.0"}],
                "last_scan_day": 4}
    assert fleet.scan("d1", day=4, libz="1.2.0", alib="1.0.0") == expected
    assert fleet.get("t1", "/deployments/d1").json() == {"deployment": expected}
    assert fleet.get("ops", "/deployments/d10").json()["deployment"]["last_scan_day"] is None
    assert fleet.scan("d1", day=5)["packages"] == []


@pytest.mark.parametrize("severity,days", [
    (100, 7), (90, 7), (89, 30), (70, 30), (69, 90), (40, 90), (39, 180), (0, 180)])
def test_fix_by_and_overdue_boundary(fleet, severity, days):
    fleet.advisory("A1", severity=severity, day=2)
    assert fleet.exposures("t1")[0]["fix_by"] == 2 + days
    fleet.release("x", "1.0.0", day=2 + days)
    assert not fleet.exposures("t1")[0]["overdue"]
    fleet.release("x", "2.0.0", day=3 + days)
    assert fleet.exposures("t1")[0]["overdue"]


def test_range_boundaries(fleet):
    fleet.advisory("A1", introduced="1.2.0", fixed="1.10.0")
    fleet.advisory("A2", fixed="1.0.0")
    for version, exposed in [("1.0.0", []), ("1.2.0", ["A1"]), ("1.10.0", [])]:
        fleet.scan("d1", libz=version)
        assert [e["advisory_id"] for e in fleet.exposures("t1")] == exposed


def test_exposure_lifecycle(fleet):
    fleet.advisory("A1", fixed="1.10.0", day=1)
    assert fleet.exposures("t1") == [
        {"deployment_id": "d1", "advisory_id": "A1", "ecosystem": "plain", "package": "libz",
         "version": "1.0.0", "via": ["libz"], "opened_day": 1, "fix_by": 31, "exploited": False,
         "overdue": False, "accepted_until": None}]
    fleet.scan("d1", day=5, libz="1.2.0")  # still inside the range: the same exposure
    assert fleet.exposures("t1")[0]["version"] == "1.2.0"
    assert fleet.exposures("t1")[0]["opened_day"] == 1
    fleet.scan("d1", day=6, libz="1.10.0")
    assert fleet.exposures("t1") == []
    fleet.scan("d1", day=8, libz="1.2.0")
    assert (fleet.exposures("t1")[0]["opened_day"], fleet.exposures("t1")[0]["fix_by"]) == (8, 38)
    fleet.scan("d1", day=9)
    assert fleet.exposures("t1") == []


def test_listing_pages_in_order(fleet):
    fleet.scan("d10", libz="1.0.0")
    for advisory_id in ("B", "A", "a", "A:1"):
        fleet.advisory(advisory_id)
    everything = [(d, a) for d in ("d1", "d10", "d2") for a in ("A", "A:1", "B", "a")]
    seen, after = [], {}
    while True:
        response = fleet.get("ops", "/exposures", limit=5, **after).json()
        seen += [(e["deployment_id"], e["advisory_id"]) for e in response["exposures"]]
        if not response["has_more"]:
            break
        after = {"after": "/".join(seen[-1])}
    assert seen == everything
    assert not fleet.get("ops", "/exposures", limit=12).json()["has_more"]
    assert fleet.get("ops", "/exposures", limit=11).json()["has_more"]
    rest = fleet.exposures(after="d1/AA")  # need not name an exposure
    assert [(e["deployment_id"], e["advisory_id"]) for e in rest] == everything[2:]
    assert [e["advisory_id"] for e in fleet.exposures(deployment_id="d1", after="d1/B")] == ["a"]
    assert fleet.exposures(deployment_id="d1", after="d10/A") == []


@pytest.mark.parametrize("params", [
    {"limit": "0"}, {"limit": "501"}, {"limit": "x"}, {"limit": ""}, {"limit": "-1"},
    {"limit": "1.0"}, {"limit": "9" * 5000}, {"after": "d1"}, {"after": "d1/"}, {"after": "a/b/c"},
    {"after": ""}, {"after": "d1/A\n"}])
def test_invalid_listing_parameters(api, params):
    assert_error(api.get("ops", "/exposures", **params), 422, "validation_failed")


def test_default_limit_is_100(fleet):
    for number in range(101):
        fleet.advisory(f"A{number}")
    response = fleet.get("t1", "/exposures").json()
    assert (len(response["exposures"]), response["has_more"]) == (100, True)


def test_summary_weights(fleet):
    fleet.advisory("A1", severity=90, day=0)  # fix by day 7; d1 weighs 270, d2 450
    fleet.advisory("A2", severity=10, fixed="1.2.0", day=0)  # d1 30, d2 50
    assert fleet.summary() == {"day": 0, "open_exposures": 4, "overdue": 0, "exploited_open": 0, "risk": 800}
    fleet.post("feed", "/advisories/A2/exploited", {"day": 7})
    assert fleet.summary() == {"day": 7, "open_exposures": 4, "overdue": 0, "exploited_open": 2, "risk": 1520}
    changed = fleet.post("ops", "/deployments/d2/changes", {"day": 8, "criticality": 1})
    assert changed.json()["deployment"]["windows"] == [1]
    # A1 is overdue: d1 270 * 5, d2 90 * 5; A2 is exploited: d1 300, d2 100.
    assert fleet.summary() == {"day": 8, "open_exposures": 4, "overdue": 2, "exploited_open": 2, "risk": 2200}


def test_change_keeps_fix_by_and_moves_windows(fleet):
    fleet.advisory("A1", fixed="1.2.0")
    before = fleet.exposures("t1")
    response = fleet.post("ops", "/deployments/d1/changes", {"day": 0, "criticality": 5, "windows": [4, 1]})
    deployment = response.json()["deployment"]
    assert (deployment["criticality"], deployment["windows"]) == (5, [4, 1])
    assert fleet.exposures("t1") == before
    assert fleet.post("ops", "/plans", {"day": 3, "slots": 9}).json()["plan"]["upgrades"] == []
    assert len(fleet.post("ops", "/plans", {"day": 4, "slots": 9}).json()["plan"]["upgrades"]) == 1


def test_highest_day_rises_only_on_success(fleet):
    stale = {"day": 50, "packages": [{"package": "libz", "version": "9.9.9"}]}
    assert_error(fleet.post("scanner", "/deployments/d1/scans", stale), 409, "unknown_release")
    assert fleet.summary()["day"] == 0
    huge = 10**30
    fleet.release("libz", "3.0.0", day=huge)
    assert fleet.summary()["day"] == huge
    late = {"package": "libz", "version": "4.0.0", "day": huge - 1}
    assert_error(fleet.post("feed", "/releases", late), 409, "stale_time")
