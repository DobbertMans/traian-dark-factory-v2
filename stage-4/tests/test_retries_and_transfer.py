import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from conftest import Api, RESET, assert_error
from fastapi.testclient import TestClient

from app.main import create_app

RELEASE = {"package": "libz", "version": "1.0.0", "day": 5}


def test_repeat_returns_the_first_response(api):
    first = api.post("feed", "/releases", RELEASE, key="k")
    api.release("libz", "2.0.0", day=9)
    reordered = dict(reversed(RELEASE.items()))
    again = api.post("feed", "/releases", reordered, key="k")
    assert (again.status_code, again.content) == (201, first.content)
    assert api.summary()["day"] == 9


def test_refusals_are_repeated(api):
    api.release("libz", "2.0.0", day=5)
    scan = {"day": 5, "packages": [{"package": "libz", "version": "1.0.0"}]}
    first = api.post("scanner", "/deployments/d1/scans", scan, key="k")
    assert_error(first, 409, "unknown_release")
    api.release("libz", "1.0.0", day=5)
    assert api.post("scanner", "/deployments/d1/scans", scan, key="k").content == first.content
    stale = {**RELEASE, "day": 1, "version": "3.0.0"}
    first = api.post("feed", "/releases", stale, key="s")
    assert_error(first, 409, "stale_time")
    assert api.post("feed", "/releases", stale, key="s").content == first.content


def test_unknown_target_is_repeated(api):
    path = "/advisories/A1/exploited"
    first = api.post("feed", path, {"day": 0}, key="k")
    assert_error(first, 404, "not_found")
    assert_error(api.post("feed", path, {}, key="k2"), 404, "not_found")
    api.advisory("A1")
    assert_error(api.post("feed", path, {"day": 0}, key="k"), 404, "not_found")
    assert api.post("feed", path, {"day": 0}, key="k2").status_code == 200
    # The path is checked before the key, so a used key does not hide an unknown id.
    assert_error(api.post("feed", "/advisories/A2/exploited", {"day": 0}, key="k2"), 404, "not_found")
    assert_error(api.post("feed", path, {"day": 1}, key="k"), 409, "idempotency_key_reuse")


def test_key_reuse(api):
    api.post("feed", "/releases", RELEASE, key="k")
    other = {**RELEASE, "version": "1.0.1"}
    assert_error(api.post("feed", "/releases", other, key="k"), 409, "idempotency_key_reuse")
    assert_error(api.post("feed", "/releases", {**other, "day": 1}, key="k"), 409, "idempotency_key_reuse")
    api.scan("d1", day=5)
    scan = {"day": 5, "packages": []}
    assert api.post("scanner", "/deployments/d1/scans", scan, key="k").status_code == 200
    assert_error(api.post("scanner", "/deployments/d2/scans", scan, key="k"), 409, "idempotency_key_reuse")


def test_requests_refused_before_the_key_check_do_not_use_it(api):
    assert_error(api.post("feed", "/releases", {}, key="k"), 422, "validation_failed")
    assert api.post("feed", "/releases", RELEASE, key="k").status_code == 201


def test_keys_follow_the_caller_to_a_new_token(api):
    first = api.post("feed", "/releases", RELEASE, key="k")
    assert api.post("ops", "/tokens", {"role": "feed", "token": "tok-f2", "day": 6}).status_code == 200
    assert api.post("f2", "/releases", RELEASE, key="k").content == first.content


def populated(api):
    api.release("libz", "1.0.0")
    api.release("libz", "1.2.0")
    api.scan("d1", libz="1.0.0")
    api.advisory("A1", fixed="1.2.0", day=2)
    api.post("feed", "/advisories/A1/exploited", {"day": 3})
    api.post("ops", "/deployments/d1/changes", {"day": 3, "criticality": 5})
    api.post("ops", "/plans", {"day": 3, "slots": 5}, key="plan")
    api.release("libz", "2.0", day=3, ecosystem="heron")
    api.post("feed", "/yanks", {"ecosystem": "heron", "package": "libz", "version": "2", "day": 3})
    api.post("ops", "/freezes", {"deployment_id": "d1", "from": 7, "until": 7, "day": 3})
    api.post("ops", "/tokens", {"team_id": "t1", "token": "tok-x", "day": 3})


def assert_same_service(api, export):
    assert api.http.get("/_test/export").json() == export
    assert api.get("t1", "/exposures").status_code == 401
    assert api.exposures("x")[0]["opened_day"] == 2
    assert api.summary() == {"day": 3, "open_exposures": 1, "overdue": 0, "exploited_open": 1, "risk": 3750}
    again = api.post("ops", "/plans", {"day": 3, "slots": 5}, key="plan")
    upgrade = {"deployment_id": "d1", "ecosystem": "plain", "package": "libz", "version": "1.2.0"}
    assert again.json()["plan"]["upgrades"] == [upgrade]
    assert_error(api.post("ops", "/plans", {"day": 3, "slots": 5}), 409, "already_planned")
    taken = {"role": "feed", "token": "tok-t1", "day": 3}
    assert_error(api.post("ops", "/tokens", taken), 409, "token_taken")
    yank = {"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 3}
    assert_error(api.post("feed", "/yanks", yank), 409, "already_yanked")
    assert (len(api.plan(7, 5)), len(api.plan(14, 5))) == (0, 1)


def test_state_survives_without_a_shutdown(api, data_dir):
    populated(api)
    export = api.http.get("/_test/export").json()
    with TestClient(create_app(data_dir)) as http:  # the first service never closed its database
        assert_same_service(Api(http), export)


def test_export_import(api, tmp_path):
    populated(api)
    export = api.http.get("/_test/export").json()
    with TestClient(create_app(tmp_path / "other")) as http:
        other = Api(http)
        other.reset()
        other.release("junk", "1.0.0", day=99)
        # A client may reformat the document on the way.
        response = http.post("/_test/import", content=json.dumps(export, indent=1, sort_keys=True))
        assert response.status_code == 204
        assert_same_service(other, export)


@pytest.mark.parametrize("tamper", [
    lambda d: {}, lambda d: [], lambda d: None, lambda d: RESET, lambda d: {**d, "x": 1},
    lambda d: {**d, "rows": d["rows"][:-1]}, lambda d: {**d, "checksum": "0"}, lambda d: {**d, "rows": 1}])
def test_import_refuses_other_documents(api, tamper):
    populated(api)
    export = api.http.get("/_test/export").json()
    assert_error(api.http.post("/_test/import", json=tamper(export)), 422, "validation_failed")
    assert api.http.get("/_test/export").json() == export


STAGE_1_EXPORT = Path(__file__).with_name("stage_1_export.json").read_bytes()
STAGE_1_RELEASE = {"package": "libz", "version": "1.3.0", "day": 3}


def test_import_of_a_stage_1_export(api):
    assert api.http.post("/_test/import", content=STAGE_1_EXPORT).status_code == 204
    # The quarter continues where the export left it, with every package in plain.
    assert api.exposures("x") == [
        {"deployment_id": "d1", "advisory_id": "A1", "ecosystem": "plain", "package": "libz",
         "version": "1.0.0", "via": ["libz"], "opened_day": 2, "fix_by": 32, "exploited": True,
         "overdue": False, "accepted_until": None}]
    assert api.summary() == {"day": 3, "open_exposures": 1, "overdue": 0, "exploited_open": 1, "risk": 3750}
    assert api.get("ops", "/advisories/A1").json()["advisory"]["ecosystem"] == "plain"
    assert api.get("x", "/deployments/d1").json()["deployment"]["packages"] == [
        {"ecosystem": "plain", "package": "libz", "version": "1.0.0"}]
    explicit = {**STAGE_1_RELEASE, "ecosystem": "plain"}
    assert_error(api.post("feed", "/releases", explicit), 409, "already_released")
    assert_error(api.post("ops", "/plans", {"day": 3, "slots": 5}), 409, "already_planned")
    assert {u["ecosystem"] for u in api.plan(7, 5)} == {"plain"}
    api.scan("d1", day=8, libz="1.3.0")
    assert api.exposures("x") == []


def test_stage_1_responses_are_repeated_exactly(api, data_dir):
    api.http.post("/_test/import", content=STAGE_1_EXPORT)
    first = '{"release":{"package":"libz","version":"1.3.0","day":3}}'
    again = api.post("feed", "/releases", STAGE_1_RELEASE, key="release")
    assert (again.status_code, again.text) == (201, first)
    stale = {**STAGE_1_RELEASE, "day": 2}
    assert_error(api.post("feed", "/releases", stale, key="stale"), 409, "stale_time")
    plan = api.post("ops", "/plans", {"day": 3, "slots": 5}, key="plan").json()["plan"]
    assert [sorted(u) for u in plan["upgrades"]] == [["deployment_id", "package", "version"]]
    # The imported state exports and restarts like any other.
    export = api.http.get("/_test/export").json()
    with TestClient(create_app(data_dir)) as http:
        assert http.get("/_test/export").json() == export
        assert Api(http).post("feed", "/releases", STAGE_1_RELEASE, key="release").text == first


STAGE_2_EXPORT = Path(__file__).with_name("stage_2_export.json").read_bytes()
STAGE_2_RESPONSES = {
    (row["caller"], row["key"]): row
    for kind, _, text in json.loads(STAGE_2_EXPORT)["rows"] if kind == "response"
    for row in [json.loads(text)]
}


def test_import_of_a_stage_2_export(api):
    assert api.http.post("/_test/import", content=STAGE_2_EXPORT).status_code == 204
    both = {"deployment_id": "d1", "package": "libz", "via": ["libz"], "opened_day": 2}
    assert api.exposures("x") == [
        {**both, "advisory_id": "A1", "ecosystem": "heron", "version": "1", "fix_by": 32,
         "exploited": True, "overdue": False, "accepted_until": None},
        {**both, "advisory_id": "A2", "ecosystem": "plain", "version": "1.0.0", "fix_by": 9,
         "exploited": False, "overdue": True, "accepted_until": None}]
    # 5 * 75 * 10 for the exploited one and 5 * 95 * 5 for the overdue one.
    assert api.summary() == {"day": 10, "open_exposures": 2, "overdue": 1, "exploited_open": 1, "risk": 6125}
    assert api.deployment("d1")["last_scan_day"] == 1
    assert (api.deployment("d2")["packages"], api.deployment("d2")["last_scan_day"]) == ([], None)
    yank = {"ecosystem": "heron", "package": "libz", "version": "2", "day": 10}
    assert_error(api.post("feed", "/yanks", yank), 409, "already_yanked")
    planned = {(u["ecosystem"], u["package"], u["version"]) for u in api.plan(12, 5)}
    assert planned == {("heron", "libz", "3.0"), ("plain", "libz", "1.2.0")}
    api.release("web", "1.0", day=12, ecosystem="heron", requires={"libz": ("1", "2")})
    listed = [{"ecosystem": "heron", "package": p, "version": v} for p, v in (("web", "1"), ("libz", "1.0"))]
    api.scan_list("d1", listed, day=13)
    assert [(e["version"], e["via"], e["opened_day"]) for e in api.exposures()] == [("1.0", ["web"], 2)]
    assert len(api.exposures(as_of=12)) == 2


def test_stage_2_responses_are_repeated_exactly(api):
    api.http.post("/_test/import", content=STAGE_2_EXPORT)
    listed = [{"ecosystem": "heron", "package": "libz", "version": "1"},
              {"package": "libz", "version": "1.0.0"}]
    for who, path, body, key in (
        ("feed", "/releases", {"package": "libz", "version": "1.2.0", "day": 0}, "release"),
        ("feed", "/releases", {"package": "libz", "version": "9.0.0", "day": 1}, "stale"),
        ("scanner", "/deployments/d1/scans", {"day": 1, "packages": listed}, "scan"),
        ("ops", "/plans", {"day": 5, "slots": 1}, "plan"),
    ):
        first, again = STAGE_2_RESPONSES[who, key], api.post(who, path, body, key=key)
        assert (again.status_code, again.text) == (first["status"], first["body"])


@pytest.mark.parametrize("document,first_day", [(STAGE_1_EXPORT, 3), (STAGE_2_EXPORT, 10)])
def test_the_past_starts_at_the_import_of_an_earlier_stage(api, data_dir, document, first_day):
    api.http.post("/_test/import", content=document)
    before = {path: api.get("ops", path).json() for path in ("/exposures", "/summary", "/deployments/d1")}
    api.post("ops", "/deployments/d1/changes", {"day": first_day + 2, "criticality": 1})
    api.scan("d1", day=first_day + 2)

    def check(client):
        for path, expected in before.items():
            assert client.get("ops", path, as_of=first_day).json() == expected
            assert_error(client.get("ops", path, as_of=first_day - 1), 422, "validation_failed")
            assert_error(client.get("ops", path, as_of=first_day + 3), 422, "validation_failed")

    check(api)
    export = api.http.get("/_test/export").content
    with TestClient(create_app(data_dir)) as http:
        check(Api(http))
    assert api.http.post("/_test/import", content=export).status_code == 204
    check(api)
    api.reset()
    assert api.summary(as_of=0)["day"] == 0


def test_altered_stage_1_export_is_refused(api):
    document = json.loads(STAGE_1_EXPORT)
    for altered in ({**document, "rows": document["rows"][1:]}, {**document, "format": "exposure-export-2"}):
        assert_error(api.http.post("/_test/import", json=altered), 422, "validation_failed")


def test_reset_clears_everything(api):
    populated(api)
    api.reset()
    assert api.summary() == {"day": 0, "open_exposures": 0, "overdue": 0, "exploited_open": 0, "risk": 0}
    assert_error(api.get("ops", "/advisories/A1"), 404, "not_found")
    assert api.post("feed", "/releases", RELEASE, key="plan").status_code == 201


def test_concurrent_writes(api):
    with ThreadPoolExecutor(50) as pool:
        same_key = list(pool.map(lambda _: api.post("feed", "/releases", RELEASE, key="k"), range(50)))
        assert {(r.status_code, r.content) for r in same_key} == {(201, same_key[0].content)}
        plans = list(pool.map(lambda _: api.post("ops", "/plans", {"day": 5, "slots": 1}), range(50)))
        assert sorted(r.status_code for r in plans) == [201] + [409] * 49
        versions = [{**RELEASE, "version": f"2.0.{n}"} for n in range(200)]
        created = list(pool.map(lambda body: api.post("feed", "/releases", body), versions))
        assert {r.status_code for r in created} == {201}
    assert sum(row[0] == "release" for row in api.http.get("/_test/export").json()["rows"]) == 201
