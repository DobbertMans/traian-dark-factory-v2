"""Plays a quarter of the Stage 4 harness against a planner, without HTTP.

`world_4.World` keeps the truth, asks for one plan a day and checks it against rules 3 and 4
with its own code; only the transport and the read-backs are replaced. It reports some changes
late, accepts some risk and leaves some upgrades undone. The planner is called as
`planner(snapshot, day, slots)` with the service's own `FleetSnapshot`, holding the latest
settings and scan of each deployment (no history), what has been told of each advisory, the
open exposures, the acceptances and the plans made so far. Set EXPOSURE_HARNESS to the
harness's test folder.
"""
from __future__ import annotations

import os
import pathlib
import sys
import time

HARNESS = pathlib.Path(os.environ.get(
    "EXPOSURE_HARNESS",
    pathlib.Path.home() / "starfield-buildathon-2026/challenges/exposure/test"))
sys.path.insert(0, str(HARNESS))
sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))

import world_3  # noqa: E402
import world_4  # noqa: E402

from app.domain import (Acceptance, Advisory, Deployment, Exposure,  # noqa: E402
                        FleetSnapshot, Freeze, PackageId, Plan, Range, Release, Requirement,
                        Revision, Scan, Settings)
from app.versions import parse_version  # noqa: E402

PROFILES = world_4.PROFILES


class _NoService:
    def reset(self, body: dict) -> None:
        pass


def _key(name: str) -> PackageId:
    return PackageId(*name.split("/"))


class BenchWorld(world_4.World):
    def __init__(self, quarter: dict, planner):
        self._parsed: dict[tuple, object] = {}
        self._records: dict[tuple, Release] = {}
        super().__init__(quarter, _NoService())
        self.planner = planner
        self.plan_seconds: list[float] = []
        self.plans: dict[int, Plan] = {}

    def version(self, ecosystem: str, text: str | None):
        if text is None:
            return None
        found = self._parsed.get((ecosystem, text))
        if found is None:
            found = self._parsed[(ecosystem, text)] = parse_version(ecosystem, text)
        return found

    def record(self, package: PackageId, version) -> Release:
        found = self._records.get((package, version.key))
        if found is None:
            name = f"{package.ecosystem}/{package.name}"
            requires = tuple(
                Requirement(_key(dep),
                            Range(self.version(package.ecosystem, wanted["introduced"]),
                                  self.version(package.ecosystem, wanted["fixed"])))
                for dep, wanted in self.needs(name, version.text))
            found = self._records[(package, version.key)] = Release(
                package, version, 0, None, requires)
        return found

    def ranges(self, package: PackageId, rows: list) -> tuple:
        return tuple(Range(self.version(package.ecosystem, r["introduced"]),
                           self.version(package.ecosystem, r["fixed"])) for r in rows)

    def snapshot(self) -> FleetSnapshot:
        """What the service would hand `plan_day` after being told what this world told it."""
        releases, installable = {}, {}
        for name, texts in self.releases.items():
            key = _key(name)
            releases[key] = sorted(self.version(key.ecosystem, v) for v in texts)
            gone = {self.version(key.ecosystem, v) for v in self.yanked.get(name, ())}
            installable[key] = [v for v in releases[key] if v not in gone]
        advisories, by_package = {}, {}
        for advisory_id, row in self.advisories.items():
            if advisory_id in self.gone:        # withdrawn: it exposes nothing
                continue
            key = _key(self.key_of(row))
            revisions = [Revision(day, number, self.ranges(key, ranges), severity)
                         for day, number, ranges, severity in self.revisions[advisory_id]]
            advisory = Advisory(advisory_id, key, revisions[-1].ranges, row["severity"],
                                row["likelihood"], row["day"], row["exploited_day"],
                                revisions=revisions)
            advisories[advisory_id] = advisory
            by_package.setdefault(key, {})[advisory_id] = advisory
        deployments = {}
        for deployment_id, row in self.deployments.items():
            packages = {_key(name): self.version(name.split("/")[0], v)
                        for name, v in (self.reported[deployment_id] or {}).items()}
            exposures = {
                e["advisory_id"]: Exposure(deployment_id, advisories[e["advisory_id"]],
                                           e["opened_day"], e["opened_day"])
                for e in self.history(deployment_id) if e["closed"] is None}
            acceptances = {
                a: [Acceptance(row["from"], row["until"]) for row in rows]
                for (d, a), rows in self.acceptances.items() if d == deployment_id}
            freezes = [Freeze(deployment_id, first, last)
                       for first, last in self.frozen.get(deployment_id, ())]
            scanned = self.scanned[deployment_id]
            deployments[deployment_id] = Deployment(
                deployment_id, row["team_id"],
                [Settings(0, row["criticality"], tuple(row["windows"]))],
                [] if scanned is None else [Scan(scanned, 0, scanned, packages)], exposures,
                acceptances=acceptances, freezes=freezes)
        records = {(key, v): self.record(key, v) for key, found in releases.items()
                   for v in found}
        return FleetSnapshot(self.accepted, deployments, advisories, by_package, releases,
                             installable, records, dict(self.plans))

    def send(self, path: str, token: str, body: dict, *expected: int) -> dict:
        self.sequence += 1                      # orders the moments of one day
        self.accepted = max(self.accepted, body["day"])
        if path != "/plans":
            return {}
        snapshot = self.snapshot()
        started = time.perf_counter()
        chosen = self.planner(snapshot, body["day"], body["slots"])
        self.plan_seconds.append(time.perf_counter() - started)
        self.plans[body["day"]] = Plan(body["day"], body["slots"], tuple(chosen))
        upgrades = [{"deployment_id": u.deployment_id, "ecosystem": u.package.ecosystem,
                     "package": u.package.name, "version": u.version.text} for u in chosen]
        return {"plan": {**body, "upgrades": upgrades}}

    def compare(self) -> None:
        pass


def quarter_of(seed: int, profile: str, size: str) -> dict:
    sizes = world_4.largest("shared" if profile == "interrupted" else profile) \
        if size == "largest" else {}
    return world_4.make_quarter(seed, profile=profile, **sizes)


def play(seed: int, profile: str, size: str, planner) -> dict:
    """One quarter: its loss and the planner's latencies; a broken rule is reported."""
    world = BenchWorld(quarter_of(seed, profile, size), planner)
    broke = None
    try:
        world.play()
    except world_3.WorldError as error:
        broke = str(error)[:300]
    return {"seed": seed, "profile": profile, "size": size, "loss": world.result.loss,
            "broke": broke, "plan_seconds": world.plan_seconds}
