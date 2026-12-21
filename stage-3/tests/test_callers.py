import pytest
from conftest import assert_error

ALLOWED = [
    ("POST", "/tokens", {"ops"}), ("POST", "/releases", {"feed"}), ("POST", "/advisories", {"feed"}),
    ("POST", "/advisories/A/exploited", {"feed"}), ("POST", "/deployments/d1/scans", {"scanner"}),
    ("POST", "/deployments/d1/changes", {"ops"}), ("POST", "/plans", {"ops"}),
    ("POST", "/yanks", {"feed"}), ("POST", "/freezes", {"ops", "t1"}),
    ("GET", "/advisories/A", {"ops"}), ("GET", "/deployments/d1", {"ops", "t1"}),
    ("GET", "/exposures", {"ops", "t1"}), ("GET", "/summary", {"ops"}),
]


@pytest.mark.parametrize("method,path,allowed", ALLOWED)
def test_permissions(api, method, path, allowed):
    for headers in ({}, {"Authorization": "Bearer nobody"}, {"Authorization": "Basic tok-ops"}):
        assert_error(api.http.request(method, path, headers=headers), 401, "unauthenticated")
    for who in ("feed", "scanner", "ops", "t1"):
        response = api.http.request(method, path, headers={"Authorization": f"Bearer tok-{who}"})
        assert (response.status_code == 403) == (who not in allowed), (who, response.text)


def test_team_sees_only_its_own(fleet):
    fleet.advisory("A1")
    assert [e["deployment_id"] for e in fleet.exposures("t1")] == ["d1"]
    assert [e["deployment_id"] for e in fleet.exposures("ops")] == ["d1", "d2"]
    for path in ("/deployments/d2", "/deployments/zz", "/exposures?deployment_id=d2",
                 "/exposures?deployment_id=zz"):
        response = fleet.http.get(path, headers={"Authorization": "Bearer tok-t1"})
        assert_error(response, 404, "not_found")


@pytest.mark.parametrize("name,who", [({"role": "feed"}, "feed"), ({"team_id": "t1"}, "t1")])
def test_new_token_replaces_the_old(api, name, who):
    response = api.post("ops", "/tokens", {**name, "token": "tok-new", "day": 12})
    assert (response.status_code, response.json()) == (200, {"token": {**name, "day": 12}})
    assert api.get(who, "/summary").status_code == 401
    assert api.get("new", "/summary").status_code == 403
    assert api.summary()["day"] == 12


def test_token_refusals(api):
    body = {"team_id": "t9", "token": "tok-new", "day": 0}
    assert_error(api.post("ops", "/tokens", body), 404, "not_found")
    body["team_id"] = "t1"
    assert api.post("ops", "/tokens", body).status_code == 200
    for taken in ("tok-t1", "tok-new", "tok-ops", "tok-t2"):
        response = api.post("ops", "/tokens", {"role": "feed", "token": taken, "day": 0})
        assert_error(response, 409, "token_taken")


def test_any_token_text_works(api):
    token = "tok-ключ 'x'"
    assert api.post("ops", "/tokens", {"role": "feed", "token": token, "day": 0}).status_code == 200
    headers = {"Authorization": f"Bearer {token}".encode()}
    assert api.http.get("/summary", headers=headers).status_code == 403
