from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import create_app  # noqa: E402

RESET = {
    "teams": [{"team_id": "t1", "token": "tok-t1"}, {"team_id": "t2", "token": "tok-t2"}],
    "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
        {"deployment_id": "d2", "team_id": "t2", "criticality": 5, "windows": [1]},
        {"deployment_id": "d10", "team_id": "t1", "criticality": 1, "windows": [6, 0]},
    ],
    "feed_token": "tok-feed",
    "scanner_token": "tok-scanner",
    "ops_token": "tok-ops",
}


class Api:
    """A caller-aware client; every write gets a fresh idempotency key unless one is given."""

    def __init__(self, http: TestClient) -> None:
        self.http = http

    def post(self, who, path, body, key=None, **kwargs):
        headers = {"Authorization": f"Bearer tok-{who}", "Idempotency-Key": key or uuid.uuid4().hex}
        return self.http.post(path, json=body, headers=headers, **kwargs)

    def get(self, who, path, **params):
        return self.http.get(path, params=params, headers={"Authorization": f"Bearer tok-{who}"})

    def reset(self, body=None):
        response = self.http.post("/_test/reset", json=RESET if body is None else body)
        assert response.status_code == 204, response.text

    def release(self, package, version, day=0, requires=None, **ecosystem):
        """``requires`` maps package names to (introduced, fixed)."""
        body = {**ecosystem, "package": package, "version": version, "day": day}
        if requires:
            body["requires"] = [
                {"package": name, "range": {"introduced": introduced, "fixed": fixed}}
                for name, (introduced, fixed) in requires.items()
            ]
        response = self.post("feed", "/releases", body)
        assert response.status_code == 201, response.text

    def advisory(self, advisory_id, package="libz", introduced=None, fixed=None, severity=75, day=0,
                 **ecosystem):
        body = {
            **ecosystem,
            "advisory_id": advisory_id,
            "package": package,
            "ranges": [{"introduced": introduced, "fixed": fixed}],
            "severity": severity,
            "likelihood": 100,
            "day": day,
        }
        response = self.post("feed", "/advisories", body)
        assert response.status_code == 201, response.text

    def scan(self, deployment_id, day=0, **packages):
        return self.scan_list(deployment_id, [{"package": p, "version": v} for p, v in packages.items()], day)

    def scan_list(self, deployment_id, listed, day=0):
        path = f"/deployments/{deployment_id}/scans"
        response = self.post("scanner", path, {"day": day, "packages": listed})
        assert response.status_code == 200, response.text
        return response.json()["deployment"]

    def plan(self, day, slots):
        response = self.post("ops", "/plans", {"day": day, "slots": slots})
        assert response.status_code == 201, response.text
        assert (response.json()["plan"]["day"], response.json()["plan"]["slots"]) == (day, slots)
        return response.json()["plan"]["upgrades"]

    def exposures(self, who="ops", **params):
        response = self.get(who, "/exposures", **params)
        assert response.status_code == 200, response.text
        return response.json()["exposures"]

    def summary(self, **params):
        response = self.get("ops", "/summary", **params)
        assert response.status_code == 200, response.text
        return response.json()

    def deployment(self, deployment_id, **params):
        response = self.get("ops", f"/deployments/{deployment_id}", **params)
        assert response.status_code == 200, response.text
        return response.json()["deployment"]


def assert_error(response, status, code):
    assert (response.status_code, response.json()["error"]["code"]) == (status, code), response.text
    assert set(response.json()) == {"error"}
    assert set(response.json()["error"]) == {"code", "message"}


@pytest.fixture
def data_dir(tmp_path):
    return tmp_path


@pytest.fixture
def api(data_dir):
    with TestClient(create_app(data_dir)) as http:
        client = Api(http)
        client.reset()
        yield client


@pytest.fixture
def fleet(api):
    """libz 1.0.0 to 2.0.0 released, d1 and d2 scanned with 1.0.0 on day 0."""
    for version in ("1.0.0", "1.2.0", "1.10.0", "2.0.0"):
        api.release("libz", version)
    api.scan("d1", libz="1.0.0")
    api.scan("d2", libz="1.0.0")
    return api
