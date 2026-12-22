"""Exposures over time, with revisions, late scans and accepted risk (stage 4), against the
specification written down in `oracle.py`."""
import random

import pytest
from conftest import RESET, Api
from fastapi.testclient import TestClient
from oracle import Oracle

from app.main import create_app

PACKAGES = ("api", "codec", "libz")
VERSIONS = tuple(f"1.{n}.0" for n in range(5))
DEPLOYMENTS = [d["deployment_id"] for d in RESET["deployments"]]


class Quarter:
    """Random requests sent to the service and, once accepted, to the oracle."""

    def __init__(self, api, seed):
        self.api, self.rng, self.day = api, random.Random(seed), 0
        releases = [self._release(p, v) for p in PACKAGES for v in VERSIONS]
        self.oracle = Oracle(RESET["deployments"], releases)
        self.advisories, self.withdrawn, self.flagged = [], set(), set()

    def _release(self, package, version):
        others = [p for p in PACKAGES if p != package]
        requires = [{"package": p, "range": {"introduced": None, "fixed": None}}
                    for p in self.rng.sample(others, self.rng.randint(0, 2))]
        body = {"package": package, "version": version, "requires": requires, "day": 0}
        assert self.api.post("feed", "/releases", body).status_code == 201
        return body

    def step(self):
        self.day += self.rng.choice((0, 0, 0, 1, 1, 2, 5))
        for _ in range(self.rng.randint(1, 3)):
            getattr(self, self.rng.choice((
                "scan", "scan", "late_scan", "late_scan", "advisory", "amendment", "amendment",
                "withdrawal", "exploited", "acceptance", "acceptance", "change", "bump")))()

    def send(self, who, path, body, kind=None, **known):
        response = self.api.post(who, path, body)
        assert response.status_code in (200, 201), response.text
        if kind:
            self.oracle.add(kind, **{**body, **known})

    def ranges(self):
        low, high = sorted(self.rng.sample(range(5), 2))
        introduced = None if self.rng.random() < 0.5 else VERSIONS[low]
        return [{"introduced": introduced, "fixed": VERSIONS[high]}]

    def scan(self, day=None):
        deployment_id = self.rng.choice(DEPLOYMENTS)
        running = {p: self.rng.choice(VERSIONS) for p in self.rng.sample(PACKAGES, self.rng.randint(0, 3))}
        day = self.day if day is None else day
        listed = [{"package": p, "version": v} for p, v in running.items()]
        body = {"day": day, "packages": listed}
        self.send("scanner", f"/deployments/{deployment_id}/scans", body)
        self.oracle.add("scan", deployment_id=deployment_id, day=day, packages=running)

    def late_scan(self):
        self.scan(max(0, max(self.oracle.highest_day, 0) - self.rng.randint(0, 14)))

    def advisory(self):
        body = {"advisory_id": f"A{len(self.advisories):02}", "package": self.rng.choice(PACKAGES),
                "ranges": self.ranges(), "severity": self.rng.choice((95, 80, 95)), "likelihood": 5,
                "day": self.day}
        self.advisories.append(body["advisory_id"])
        self.send("feed", "/advisories", body, "advisory")

    def _an_advisory(self, without=()):
        choices = [a for a in self.advisories if a not in self.withdrawn and a not in without]
        return self.rng.choice(choices) if choices else None

    def amendment(self):
        if advisory_id := self._an_advisory():
            fields = {"ranges": self.ranges(), "severity": self.rng.choice((99, 75, 95, 91))}
            for dropped in self.rng.sample(sorted(fields), self.rng.randint(0, 1)):
                del fields[dropped]
            body = {**fields, "day": self.day}
            self.send("feed", f"/advisories/{advisory_id}/amendments", body, "amendment",
                      advisory_id=advisory_id)

    def withdrawal(self):
        if self.rng.random() < 0.4 and (advisory_id := self._an_advisory()):
            self.withdrawn.add(advisory_id)
            self.send("feed", f"/advisories/{advisory_id}/withdrawal", {"day": self.day}, "withdrawal",
                      advisory_id=advisory_id)

    def exploited(self):
        if advisory_id := self._an_advisory(self.flagged):
            self.flagged.add(advisory_id)
            published = self.api.get("ops", f"/advisories/{advisory_id}").json()["advisory"]["published_day"]
            since = self.rng.randint(published, self.day)
            body = {"day": self.day, "since": since}
            self.send("feed", f"/advisories/{advisory_id}/exploited", body, "exploited",
                      advisory_id=advisory_id)

    def acceptance(self):
        open_now = self.api.exposures()
        if open_now:
            exposure = self.rng.choice(open_now)
            named = {key: exposure[key] for key in ("deployment_id", "advisory_id")}
            body = {**named, "until": self.day + self.rng.randint(0, 20), "day": self.day}
            self.send("ops", "/acceptances", body, "acceptance")

    def change(self):
        deployment_id, criticality = self.rng.choice(DEPLOYMENTS), self.rng.randint(1, 5)
        self.send("ops", f"/deployments/{deployment_id}/changes",
                  {"day": self.day, "criticality": criticality}, "change", deployment_id=deployment_id)

    def bump(self):
        """A request that raises the day and changes nothing that is read here."""
        body = {"package": "other", "version": f"1.0.{len(self.oracle.accepted)}", "day": self.day}
        if self.api.post("feed", "/releases", body).status_code == 201:
            self.oracle.add("release", **body)


def assert_same_as_oracle(api, oracle, readings):
    highest_day = oracle.highest_day
    for as_of, known in readings:
        params = {"as_of": as_of} if known == highest_day else {"as_of": as_of, "known": known}
        assert api.exposures(**params) == oracle.exposures(as_of, known), params
        assert api.summary(**params) == oracle.summary(as_of, known), params
    for deployment_id in DEPLOYMENTS:
        for as_of in range(0, highest_day + 1, 5):
            shown = api.deployment(deployment_id, as_of=as_of)
            packages = {p["package"]: p["version"] for p in shown["packages"]}
            assert (packages, shown["last_scan_day"]) == oracle.deployment(deployment_id, as_of)


@pytest.mark.parametrize("seed", range(12))
def test_reads_are_as_specified(api, data_dir, seed):
    quarter = Quarter(api, seed)
    oracle = quarter.oracle
    for _ in range(45):
        quarter.step()
        now = oracle.highest_day
        assert api.exposures() == oracle.exposures(now, now)
        assert api.summary() == oracle.summary(now, now)
    readings = [(a, k) for k in range(now + 1) for a in range(k + 1)]
    chosen = random.Random(seed).sample(readings, min(250, len(readings)))
    chosen += [(a, now) for a in range(now + 1)]
    assert_same_as_oracle(api, oracle, chosen)
    with TestClient(create_app(data_dir)) as http:
        assert_same_as_oracle(Api(http), oracle, chosen[::5])
    export = api.http.get("/_test/export").content
    api.reset()
    assert api.http.post("/_test/import", content=export).status_code == 204
    assert api.http.get("/_test/export").content == export
    assert_same_as_oracle(api, oracle, chosen[::5])
