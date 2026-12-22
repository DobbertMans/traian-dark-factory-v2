import copy

import pytest
from conftest import RESET, assert_error

ADVISORY = {
    "advisory_id": "A1", "package": "libz", "ranges": [{"introduced": None, "fixed": "1.2.0"}],
    "severity": 75, "likelihood": 120, "day": 3,
}
VERSIONS = ["1.2", "1.2.3.4", "01.2.3", "1.2.03", "1.2.1234567890", "1.2.3\n", " 1.2.3", "v1.2.3",
            "1.2.-3", "1.2.٣", "", None, 1]


def changed(body, **fields):
    return {**body, **fields}


def without(body, field):
    return {k: v for k, v in body.items() if k != field}


def test_health(api):
    assert api.http.get("/health").status_code == 200


@pytest.mark.parametrize("body", [
    {}, [], None, changed(RESET, extra=1), without(RESET, "ops_token"), changed(RESET, ops_token=""),
    changed(RESET, ops_token="tok-t1"), changed(RESET, feed_token="tok-scanner"),
    changed(RESET, teams=[*RESET["teams"], {"team_id": "t1", "token": "x"}]),
    changed(RESET, teams=[{"team_id": "t 1", "token": "x"}], deployments=[]),
    changed(RESET, teams=[{"team_id": "a" * 65, "token": "x"}], deployments=[]),
    changed(RESET, teams=[{"team_id": "t1\n", "token": "x"}], deployments=[]),
])
def test_invalid_reset_changes_nothing(fleet, body):
    before = fleet.http.get("/_test/export").content
    assert_error(fleet.http.post("/_test/reset", json=body), 422, "validation_failed")
    assert fleet.http.get("/_test/export").content == before


@pytest.mark.parametrize("field,value", [
    ("criticality", 0), ("criticality", 6), ("criticality", True), ("criticality", 3.0),
    ("criticality", "3"), ("windows", []), ("windows", [7]), ("windows", [-1]), ("windows", [1, 1]),
    ("windows", [1.0]), ("windows", None), ("team_id", "nobody"), ("deployment_id", "d2"),
])
def test_invalid_reset_deployment(api, field, value):
    body = copy.deepcopy(RESET)
    body["deployments"][0][field] = value
    assert_error(api.http.post("/_test/reset", json=body), 422, "validation_failed")


@pytest.mark.parametrize("raw", [b"", b"{", b"\xff", b'{"day":NaN}', b"[" * 100_000, b'"\\ud800"'])
def test_malformed_json(api, raw):
    headers = {"Authorization": "Bearer tok-feed", "Idempotency-Key": "k"}
    for path in ("/releases", "/_test/reset", "/_test/import"):
        assert_error(api.http.post(path, content=raw, headers=headers), 422, "validation_failed")


@pytest.mark.parametrize("version", VERSIONS)
def test_invalid_versions(api, version):
    body = {"package": "libz", "version": version, "day": 0}
    assert_error(api.post("feed", "/releases", body), 422, "validation_failed")


@pytest.mark.parametrize("package", ["", "-a", "A", "a_b", "a" * 65, "a\n", "é", None])
def test_invalid_package_names(api, package):
    body = {"package": package, "version": "1.0.0", "day": 0}
    assert_error(api.post("feed", "/releases", body), 422, "validation_failed")


@pytest.mark.parametrize("day", [-1, 1.0, True, "1", None])
def test_invalid_days(api, day):
    body = {"package": "libz", "version": "1.0.0", "day": day}
    assert_error(api.post("feed", "/releases", body), 422, "validation_failed")


@pytest.mark.parametrize("fields", [
    {"ranges": []}, {"ranges": [{"introduced": None, "fixed": None}] * 11},
    {"ranges": [{"introduced": "1.0.0"}]}, {"ranges": [{"introduced": "1.0.0", "fixed": "1.0.0"}]},
    {"ranges": [{"introduced": "1.10.0", "fixed": "1.9.0"}]},
    {"ranges": [{"introduced": None, "fixed": None, "x": 1}]},
    {"severity": -1}, {"severity": 101}, {"severity": 75.0}, {"likelihood": -1},
    {"likelihood": 1001}, {"advisory_id": "a/b"}, {"advisory_id": ""}, {"x": 1},
])
def test_invalid_advisories(api, fields):
    response = api.post("feed", "/advisories", changed(ADVISORY, **fields))
    assert_error(response, 422, "validation_failed")


REQUIREMENT = {"package": "liba", "range": {"introduced": "1.0.0", "fixed": None}}


@pytest.mark.parametrize("requires", [
    None, {}, [None], [{}], [without(REQUIREMENT, "range")], [without(REQUIREMENT, "package")],
    [changed(REQUIREMENT, extra=1)], [changed(REQUIREMENT, ecosystem="plain")],
    [changed(REQUIREMENT, package="libz")], [changed(REQUIREMENT, package="A")], [REQUIREMENT] * 2,
    [changed(REQUIREMENT, range=None)], [changed(REQUIREMENT, range={"introduced": None})],
    [changed(REQUIREMENT, range={"introduced": "1.0", "fixed": None})],
    [changed(REQUIREMENT, range={"introduced": "1.0.0", "fixed": "1.0.0"})],
    [changed(REQUIREMENT, package=f"p{n}") for n in range(11)],
])
def test_invalid_requirements(api, requires):
    body = {"package": "libz", "version": "1.0.0", "requires": requires, "day": 0}
    assert_error(api.post("feed", "/releases", body), 422, "validation_failed")


@pytest.mark.parametrize("body", [
    {"day": 0}, {"day": 0, "criticality": None}, {"day": 0, "windows": None, "criticality": 2},
    {"criticality": 2}, {"day": 0, "criticality": 9}, {"day": 0, "windows": []},
])
def test_invalid_changes(api, body):
    assert_error(api.post("ops", "/deployments/d1/changes", body), 422, "validation_failed")


@pytest.mark.parametrize("packages", [
    None, [{"package": "libz"}], [{"package": "libz", "version": "1.0.0"}] * 2,
    [{"package": "libz", "version": "1.0.0", "x": 1}],
])
def test_invalid_scans(fleet, packages):
    body = {"day": 0, "packages": packages}
    assert_error(fleet.post("scanner", "/deployments/d1/scans", body), 422, "validation_failed")


@pytest.mark.parametrize("body", [
    {"token": "n", "day": 0}, {"token": "n", "day": 0, "role": "feed", "team_id": "t1"},
    {"token": "n", "day": 0, "role": "ops"}, {"token": "", "day": 0, "role": "feed"},
    {"token": "n", "day": 0, "role": None, "team_id": "t1"},
])
def test_invalid_tokens(api, body):
    assert_error(api.post("ops", "/tokens", body), 422, "validation_failed")


def test_token_must_be_valid_text(api):
    headers = {"Authorization": "Bearer tok-ops", "Idempotency-Key": "k"}
    raw = b'{"token": "\\ud800", "day": 0, "role": "feed"}'
    assert_error(api.http.post("/tokens", content=raw, headers=headers), 422, "validation_failed")


@pytest.mark.parametrize("slots", [-1, 1001, 1.0, None, True])
def test_invalid_slots(api, slots):
    assert_error(api.post("ops", "/plans", {"day": 0, "slots": slots}), 422, "validation_failed")


def test_idempotency_key_is_required_and_bounded(api):
    body = {"package": "libz", "version": "1.0.0", "day": 0}
    headers = {"Authorization": "Bearer tok-feed"}
    assert_error(api.http.post("/releases", json=body, headers=headers), 422, "validation_failed")
    assert_error(api.post("feed", "/releases", body, key="k" * 201), 422, "validation_failed")
    assert api.post("feed", "/releases", body, key="k" * 200).status_code == 201


def test_checks_run_in_the_specified_order(fleet):
    fleet.release("libz", "3.0.0", day=16)
    scan = "/deployments/nope/scans"
    assert_error(fleet.http.post(scan, content=b"{"), 401, "unauthenticated")
    assert_error(fleet.post("feed", scan, {}), 403, "forbidden")
    assert_error(fleet.post("scanner", scan, {}), 404, "not_found")
    bad = {"day": 1, "packages": 1}
    assert_error(fleet.post("scanner", "/deployments/d1/scans", bad), 422, "validation_failed")
    unknown = {"day": 1, "packages": [{"package": "libz", "version": "9.0.0"}]}
    assert_error(fleet.post("scanner", "/deployments/d1/scans", unknown), 409, "stale_time")
    unknown["day"] = 5
    assert_error(fleet.post("scanner", "/deployments/d1/scans", unknown), 409, "unknown_release")


def test_unrouted_requests_use_the_error_format(api):
    assert_error(api.http.get("/nowhere"), 404, "not_found")
    assert_error(api.http.get("/releases"), 405, "method_not_allowed")
