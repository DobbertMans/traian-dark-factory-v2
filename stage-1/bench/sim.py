"""Plays a quarter of the Stage 1 harness against a planner function, without HTTP.

`world_1.World` keeps the truth, asks for one plan a day and checks it against rules 3 and 4
with its own code; only the transport and the read-back of `/exposures` are replaced.
Set EXPOSURE_HARNESS to the directory holding the harness's `world_1.py`.
"""
from __future__ import annotations

import os
import pathlib
import sys
import time

HARNESS = pathlib.Path(os.environ.get(
    "EXPOSURE_HARNESS",
    pathlib.Path(__file__).resolve().parents[4] / "starfield-buildathon-2026/challenges/exposure/test"))
if not (HARNESS / "world_1.py").is_file():
    HARNESS = pathlib.Path.home() / "starfield-buildathon-2026/challenges/exposure/test"
sys.path.insert(0, str(HARNESS))
sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))

import world_1  # noqa: E402
from app.domain import (Advisory, Deployment, Exposure, FleetSnapshot, Range,  # noqa: E402
                        format_version, optional_version, parse_version)


class _NoService:
    def reset(self, body: dict) -> None:
        pass


class BenchWorld(world_1.World):
    def __init__(self, quarter: dict, planner):
        super().__init__(quarter, _NoService())
        self.planner = planner
        self.plan_seconds: list[float] = []

    def snapshot(self) -> FleetSnapshot:
        """What the service would hand `plan_day` after being told what this world told it."""
        deployments = {}
        for deployment_id, row in self.deployments.items():
            exposures = {
                a: Exposure(deployment_id, a, e["opened_day"],
                            world_1.fix_by(e["opened_day"], self.advisories[a]["severity"]))
                for a, e in self.open[deployment_id].items()}
            packages = {name: parse_version(v)
                        for name, v in (self.reported[deployment_id] or {}).items()}
            deployments[deployment_id] = Deployment(
                deployment_id, row["team_id"], row["criticality"], tuple(row["windows"]),
                packages, self.scanned[deployment_id], exposures)
        advisories, by_package = {}, {}
        for advisory_id, row in self.advisories.items():
            ranges = tuple(Range(optional_version(r["introduced"]), optional_version(r["fixed"]))
                           for r in row["ranges"])
            advisory = Advisory(advisory_id, row["package"], ranges, row["severity"],
                                row["likelihood"], row["day"], row["exploited_day"])
            advisories[advisory_id] = advisory
            by_package.setdefault(row["package"], {})[advisory_id] = advisory
        releases = {name: sorted(parse_version(v) for v in found)
                    for name, found in self.releases.items()}
        return FleetSnapshot(self.accepted, deployments, advisories, by_package, releases,
                             {}, {})

    def send(self, path: str, token: str, body: dict, *expected: int) -> dict:
        self.accepted = max(self.accepted, body["day"])
        if path != "/plans":
            return {}
        snapshot = self.snapshot()
        started = time.perf_counter()
        chosen = self.planner(snapshot, body["day"], body["slots"])
        self.plan_seconds.append(time.perf_counter() - started)
        upgrades = [{"deployment_id": u.deployment_id, "package": u.package,
                     "version": format_version(u.version)} for u in chosen]
        return {"plan": {**body, "upgrades": upgrades}}

    def compare(self) -> None:
        pass


def play(seed: int, profile: str, planner) -> dict:
    """One quarter: its loss and the planner's latencies; a broken rule is reported."""
    sizes = world_1.largest() if profile == "largest" else {}
    world = BenchWorld(world_1.make_quarter(seed, **sizes), planner)
    broke = None
    try:
        world.play()
    except world_1.WorldError as error:
        broke = str(error)[:300]
    return {"seed": seed, "profile": profile, "loss": world.result.loss, "broke": broke,
            "plan_seconds": world.plan_seconds}
