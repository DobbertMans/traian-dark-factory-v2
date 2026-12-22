"""Reading the past: what was answered at the end of a day is what `as_of` that day answers."""
import random

import pytest
from conftest import RESET, Api, assert_error
from fastapi.testclient import TestClient

from app.main import create_app

PACKAGES = ("api", "codec", "libz", "worker")
VERSIONS = tuple(f"1.{n}.0" for n in range(6))
DEPLOYMENTS = [d["deployment_id"] for d in RESET["deployments"]]
LAST_DAY = 60


def everything(api, **as_of):
    reads = [("/summary", {}), ("/exposures", {"ecosystem": "plain"}), ("/exposures", {"after": "d1/A5"}),
             ("/exposures", {"limit": 2}), ("/exposures", {"deployment_id": "d10"})]
    reads += [(f"/deployments/{d}", {}) for d in DEPLOYMENTS]
    answers = [api.get("ops", path, **params, **as_of) for path, params in reads]
    answers.append(api.get("t1", "/exposures", **as_of))
    assert {a.status_code for a in answers} == {200}
    return [a.json() for a in answers]


def expected_summary(day, exposures, deployments, severities):
    """§11 worked out from the records the service shows."""
    risk = sum(
        deployments[e["deployment_id"]]["criticality"] * severities[e["advisory_id"]]
        * (10 if e["exploited"] else 1) * (5 if e["overdue"] else 1)
        for e in exposures)
    return {"day": day, "open_exposures": len(exposures), "overdue": sum(e["overdue"] for e in exposures),
            "exploited_open": sum(e["exploited"] for e in exposures), "risk": risk}


def random_write(api, rng, day, severities, exploited):
    deployment_id = rng.choice(DEPLOYMENTS)
    kind = rng.choice(("scan", "scan", "scan", "change", "advisory", "exploited", "plan"))
    if kind == "scan":
        running = rng.sample(PACKAGES, rng.randint(0, len(PACKAGES)))
        api.scan(deployment_id, day=day, **{p: rng.choice(VERSIONS) for p in running})
    elif kind == "change":
        body = {"day": day, "criticality": rng.randint(1, 5), "windows": [rng.randrange(7)]}
        assert api.post("ops", f"/deployments/{deployment_id}/changes", body).status_code == 200
    elif kind == "advisory" and len(severities) < 25:
        advisory_id, severity = f"A{len(severities)}", rng.choice((95, 80))
        api.advisory(advisory_id, rng.choice(PACKAGES), None, rng.choice(VERSIONS[1:]), severity, day)
        severities[advisory_id] = severity
    elif kind == "exploited" and severities.keys() - exploited:
        advisory_id = rng.choice(sorted(severities.keys() - exploited))
        assert api.post("feed", f"/advisories/{advisory_id}/exploited", {"day": day}).status_code == 200
        exploited.add(advisory_id)
    elif kind == "plan":
        api.post("ops", "/plans", {"day": day, "slots": 1})


@pytest.mark.parametrize("seed", range(4))
def test_every_past_day_reads_as_it_did_then(api, data_dir, seed):
    rng, severities, exploited, answers = random.Random(seed), {}, set(), {}
    for package in PACKAGES:
        for version in VERSIONS:
            needed = rng.sample([p for p in PACKAGES if p != package], rng.randint(0, 2))
            api.release(package, version, requires={p: (None, None) for p in needed})
    for day in range(LAST_DAY):
        if rng.random() < 0.3:
            continue  # nothing happens: this day reads like the one before it, a day later
        for _ in range(rng.randint(1, 5)):
            random_write(api, rng, day, severities, exploited)
        if api.summary()["day"] == day:
            answers[day] = everything(api)
            deployments = {d: api.deployment(d) for d in DEPLOYMENTS}
            assert api.summary() == expected_summary(day, api.exposures(), deployments, severities)
    last = api.summary()["day"]

    def check(client):
        for day, answer in answers.items():
            assert everything(client, as_of=day) == answer
        for day in range(last + 1):
            deployments = {d: client.deployment(d, as_of=day) for d in DEPLOYMENTS}
            exposures = client.exposures(as_of=day)
            assert client.summary(as_of=day) == expected_summary(day, exposures, deployments, severities)
        assert everything(client, as_of=last) == everything(client)

    check(api)
    with TestClient(create_app(data_dir)) as http:
        check(Api(http))
    export = api.http.get("/_test/export").content
    api.reset()
    assert api.http.post("/_test/import", content=export).status_code == 204
    check(api)


def test_a_day_ends_after_its_last_request(fleet):
    fleet.advisory("A1", fixed="1.10.0", day=1, severity=95)
    fleet.scan("d1", day=2, libz="1.10.0")
    fleet.scan("d1", day=2, libz="1.2.0")  # closed and opened again on the same day
    fleet.scan("d2", day=2, libz="1.2.0")
    fleet.scan("d2", day=2, libz="2.0.0")
    fleet.post("feed", "/advisories/A1/exploited", {"day": 12})
    assert [(e["deployment_id"], e["version"], e["opened_day"]) for e in fleet.exposures(as_of=1)] == [
        ("d1", "1.0.0", 1), ("d2", "1.0.0", 1)]
    assert [(e["deployment_id"], e["version"], e["opened_day"]) for e in fleet.exposures(as_of=2)] == [
        ("d1", "1.2.0", 2)]
    states = [(e["exploited"], e["overdue"]) for d in (9, 10, 11, 12) for e in fleet.exposures(as_of=d)]
    assert states == [(False, False), (False, True), (False, True), (True, True)]
    assert fleet.summary(as_of=11)["risk"] == 3 * 95 * 5


def test_deployment_before_its_first_scan(api):
    api.release("libz", "1.0.0", day=1)
    api.post("ops", "/deployments/d1/changes", {"day": 2, "windows": [5], "criticality": 1})
    api.scan("d1", day=3, libz="1.0.0")
    at_first = {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3], "packages": [],
                "last_scan_day": None}
    assert api.deployment("d1", as_of=1) == at_first
    assert api.deployment("d1", as_of=2) == {**at_first, "criticality": 1, "windows": [5]}
    assert api.deployment("d1", as_of=3)["last_scan_day"] == 3


@pytest.mark.parametrize("as_of", ["", "-1", "6", "1.0", "x", "+1", " 1", "1\n", "٣", "9" * 5000])
@pytest.mark.parametrize("path", ["/exposures", "/summary", "/deployments/d1"])
def test_invalid_as_of(api, path, as_of):
    api.release("libz", "1.0.0", day=5)
    assert api.get("ops", path, as_of="5").status_code == 200
    assert_error(api.get("ops", path, as_of=as_of), 422, "validation_failed")


def test_as_of_is_checked_after_the_caller_and_the_path(api):
    assert_error(api.get("nobody", "/summary", as_of="x"), 401, "unauthenticated")
    assert_error(api.get("t1", "/summary", as_of="x"), 403, "forbidden")
    assert_error(api.get("t2", "/deployments/d1", as_of="x"), 404, "not_found")
    messages = [
        api.get("ops", "/exposures", **params).json()["error"]["message"].split()[0]
        for params in ({"limit": "x", "after": "x", "as_of": "x"}, {"after": "x", "as_of": "x"},
                       {"as_of": "x"})]
    assert messages == ["limit", "after", "as_of"]
