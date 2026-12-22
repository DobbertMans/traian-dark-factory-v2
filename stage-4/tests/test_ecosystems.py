import pytest
from conftest import assert_error

HERON = {"ecosystem": "heron", "package": "libz"}


def test_same_name_in_two_ecosystems_is_two_packages(api):
    api.release("libz", "1.0", ecosystem="heron")
    api.release("libz", "1.0", ecosystem="crane")
    api.release("libz", "1.0.0")
    crane = {"ecosystem": "crane", "package": "libz", "version": "1.0"}
    heron = {**HERON, "version": "1.0"}
    plain = {"package": "libz", "version": "1.0.0"}
    api.release("alib", "1.0", ecosystem="heron")
    alib = {**heron, "package": "alib"}
    deployment = api.scan_list("d1", [plain, heron, crane, alib])
    assert deployment["packages"] == [crane, alib, heron, {"ecosystem": "plain", **plain}]
    api.advisory("A1", ecosystem="heron")
    assert [(e["ecosystem"], e["package"]) for e in api.exposures()] == [("heron", "libz")]


def test_versions_are_kept_as_written_and_matched_as_versions(api):
    response = api.post("feed", "/releases", {**HERON, "version": "2.0", "day": 0})
    assert response.json() == {"release": {**HERON, "version": "2.0", "day": 0, "requires": []}}
    for same in ("2.0", "2", "2.0.0", "0!2"):
        response = api.post("feed", "/releases", {**HERON, "version": same, "day": 0})
        assert_error(response, 409, "already_released")
    api.release("libz", "3.0", ecosystem="heron")
    api.advisory("A1", introduced="2.0.0", fixed="3.0.0", ecosystem="heron")
    ranges = api.get("ops", "/advisories/A1").json()["advisory"]["ranges"]
    assert ranges == [{"introduced": "2.0.0", "fixed": "3.0.0"}]
    listed = [{**HERON, "version": "2.0.0.0"}]
    assert api.scan_list("d1", listed)["packages"] == listed
    assert api.exposures()[0]["version"] == "2.0.0.0"
    api.scan_list("d1", [{**HERON, "version": "2"}], day=4)  # the same version, written again
    assert (api.exposures()[0]["version"], api.exposures()[0]["opened_day"]) == ("2", 0)
    assert [u["version"] for u in api.plan(7, 1)] == ["3.0"]


def test_exposures_by_ecosystem(api):
    for ecosystem, version in (("heron", "1.0"), ("crane", "1.0"), ("plain", "1.0.0")):
        api.release("libz", version, ecosystem=ecosystem)
        api.advisory(f"A-{ecosystem}", ecosystem=ecosystem)
        api.advisory(f"B-{ecosystem}", ecosystem=ecosystem)
        for deployment_id in ("d1", "d2"):
            running = api.get("ops", f"/deployments/{deployment_id}").json()["deployment"]["packages"]
            entry = {"ecosystem": ecosystem, "package": "libz", "version": version}
            api.scan_list(deployment_id, [*running, entry])
    seen = api.exposures(ecosystem="heron")
    assert [(e["deployment_id"], e["advisory_id"]) for e in seen] == [
        ("d1", "A-heron"), ("d1", "B-heron"), ("d2", "A-heron"), ("d2", "B-heron")]
    page = api.get("ops", "/exposures", ecosystem="heron", limit=3).json()
    assert (page["exposures"], page["has_more"]) == (seen[:3], True)
    page = api.get("ops", "/exposures", ecosystem="heron", limit=3, after="d1/A-heron").json()
    assert (page["exposures"], page["has_more"]) == (seen[1:], False)
    assert api.exposures("t1", ecosystem="heron") == seen[:2]
    assert api.exposures(ecosystem="wren") == []
    for bad in ("", "Heron", "npm"):
        assert_error(api.get("ops", "/exposures", ecosystem=bad), 422, "validation_failed")


@pytest.mark.parametrize("ecosystem", [None, "", "Plain", "npm", 1])
def test_unknown_ecosystems(api, ecosystem):
    release = {"ecosystem": ecosystem, "package": "libz", "version": "1.0.0", "day": 0}
    assert_error(api.post("feed", "/releases", release), 422, "validation_failed")
    assert_error(api.post("feed", "/yanks", release), 422, "validation_failed")
    del release["day"]
    scan = {"day": 0, "packages": [release]}
    assert_error(api.post("scanner", "/deployments/d1/scans", scan), 422, "validation_failed")


def test_versions_must_belong_to_the_ecosystem(api):
    release = {**HERON, "version": "1.0.0-rc.1", "day": 0}
    assert_error(api.post("feed", "/releases", release), 422, "validation_failed")
    assert api.post("feed", "/releases", {**release, "ecosystem": "wren"}).status_code == 201
    advisory = {"advisory_id": "A1", "package": "libz", "severity": 1, "likelihood": 1, "day": 0}
    heron_order = [{"introduced": "1.0.dev1", "fixed": "1.0a1"}]
    for ecosystem, ranges, status in (("heron", heron_order, 201), ("plain", heron_order, 422),
                                      ("heron", [{"introduced": "1.0", "fixed": "1.0.0"}], 422)):
        body = {**advisory, "advisory_id": f"A-{status}", "ecosystem": ecosystem, "ranges": ranges}
        assert api.post("feed", "/advisories", body).status_code == status


def test_a_package_may_be_scanned_once_per_ecosystem(api):
    api.release("libz", "1.0", ecosystem="heron")
    scan = {"day": 0, "packages": [{**HERON, "version": "1.0"}, {**HERON, "version": "1"}]}
    assert_error(api.post("scanner", "/deployments/d1/scans", scan), 422, "validation_failed")
    explicit = [{"package": "libz", "version": "1.0.0"},
                {"ecosystem": "plain", "package": "libz", "version": "1.0.0"}]
    scan = {"day": 0, "packages": explicit}
    assert_error(api.post("scanner", "/deployments/d1/scans", scan), 422, "validation_failed")


def test_yank(api):
    api.release("libz", "2.0", ecosystem="heron", day=1)
    yank = {**HERON, "version": "2.0.0", "day": 9}
    first = api.post("feed", "/yanks", yank, key="yank")
    assert (first.status_code, first.json()) == (200, {"yank": {**HERON, "version": "2.0", "day": 9}})
    assert api.post("feed", "/yanks", yank, key="yank").content == first.content
    assert api.summary()["day"] == 9
    assert_error(api.post("feed", "/yanks", {**yank, "version": "2"}), 409, "already_yanked")
    assert_error(api.post("feed", "/yanks", {**yank, "version": "3"}), 409, "unknown_release")
    assert_error(api.post("feed", "/yanks", {**yank, "ecosystem": "crane"}), 409, "unknown_release")
    assert_error(api.post("feed", "/yanks", {**yank, "day": 8}), 409, "stale_time")
    assert_error(api.post("feed", "/releases", {**yank, "version": "2"}), 409, "already_released")
    assert api.scan_list("d1", [{**HERON, "version": "2.0"}], day=9)["last_scan_day"] == 9


def test_freeze(api):
    body = {"deployment_id": "d1", "from": 12, "until": 15, "day": 10}
    response = api.post("t1", "/freezes", body, key="freeze")
    assert (response.status_code, response.json()) == (201, {"freeze": body})
    assert api.post("t1", "/freezes", body, key="freeze").content == response.content
    assert api.post("ops", "/freezes", {**body, "from": 10, "until": 10}).status_code == 201
    assert api.summary()["day"] == 10
    assert_error(api.post("t1", "/freezes", {**body, "deployment_id": "d2"}), 404, "not_found")
    assert_error(api.post("ops", "/freezes", {**body, "deployment_id": "zz"}), 404, "not_found")
    assert_error(api.post("ops", "/freezes", {**body, "deployment_id": "zz", "day": 9}), 409, "stale_time")


@pytest.mark.parametrize("fields", [
    {"from": 9}, {"until": 11}, {"from": None}, {"until": 15.0}, {"from": True}, {"first": 12},
    {"deployment_id": "a/b"}, {"deployment_id": None}, {"day": 13}])
def test_invalid_freezes(api, fields):
    body = {"deployment_id": "d1", "from": 12, "until": 15, "day": 10, **fields}
    assert_error(api.post("ops", "/freezes", body), 422, "validation_failed")
    del body["from"]
    assert_error(api.post("ops", "/freezes", body), 422, "validation_failed")
