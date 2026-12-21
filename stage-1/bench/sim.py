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


class _NoService:
    def reset(self, body: dict) -> None:
        pass


class BenchWorld(world_1.World):
    def __init__(self, quarter: dict, planner):
        super().__init__(quarter, _NoService())
        self.planner = planner
        self.plan_seconds: list[float] = []

    def state(self) -> dict:
        deployments = {d: {"criticality": row["criticality"], "windows": row["windows"],
                           "packages": dict(self.reported[d] or {})}
                       for d, row in self.deployments.items()}
        advisories = {a: {"package": v["package"], "ranges": v["ranges"],
                          "severity": v["severity"], "likelihood": v["likelihood"],
                          "published_day": v["day"], "exploited_day": v["exploited_day"]}
                      for a, v in self.advisories.items()}
        exposures = {(d, a): {"opened_day": e["opened_day"],
                              "fix_by": world_1.fix_by(e["opened_day"],
                                                       self.advisories[a]["severity"])}
                     for d, held in self.open.items() for a, e in held.items()}
        return {"deployments": deployments, "releases": self.releases,
                "advisories": advisories, "exposures": exposures}

    def send(self, path: str, token: str, body: dict, *expected: int) -> dict:
        self.accepted = max(self.accepted, body["day"])
        if path != "/plans":
            return {}
        state = self.state()
        started = time.perf_counter()
        upgrades = self.planner(state, body["day"], body["slots"])
        self.plan_seconds.append(time.perf_counter() - started)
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
