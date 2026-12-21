"""Plays a quarter of the Stage 2 harness against a planner, without HTTP.

`world_2.World` keeps the truth, asks for one plan a day and checks it against rules 3 and 4
(slots counted per shared upgrade, yanks, freezes) with its own code; only the transport and
the read-back of `/exposures` are replaced. Set EXPOSURE_HARNESS to the harness's test folder.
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

import world_2  # noqa: E402

import proto  # noqa: E402


class _NoService:
    def reset(self, body: dict) -> None:
        pass


class BenchWorld(world_2.World):
    def __init__(self, quarter: dict, planner):
        super().__init__(quarter, _NoService())
        self.planner = planner
        self.plan_seconds: list[float] = []

    def problem(self) -> proto.Problem:
        packages = {}
        for name, found in self.releases.items():
            ecosystem = name.split("/")[0]
            ordered = sorted((world_2.order(ecosystem, v), v) for v in found)
            keys = [k for k, _ in ordered]
            gone = {world_2.order(ecosystem, v) for v in self.yanked.get(name, ())}
            packages[tuple(name.split("/"))] = proto.Pkg(
                tuple(name.split("/")), keys, [v for _, v in ordered],
                {i for i, k in enumerate(keys) if k in gone})
        advisories = {}
        for advisory_id, row in self.advisories.items():
            adv = advisories[advisory_id] = proto.Adv(
                advisory_id, row["severity"], row["likelihood"], row["day"], row["exploited_day"])
            name = self.key_of(row)
            pkg = packages.get(tuple(name.split("/")))
            if pkg is None:
                continue
            ecosystem = pkg.key[0]
            ranges = [tuple(None if v is None else world_2.order(ecosystem, v)
                            for v in (r["introduced"], r["fixed"])) for r in row["ranges"]]
            spans = proto.spans_of(pkg.versions, ranges)
            if spans:
                pkg.advisories.append((adv, spans))
        deployments = {}
        for deployment_id, row in self.deployments.items():
            running = {tuple(name.split("/")): world_2.order(name.split("/")[0], v)
                       for name, v in (self.reported[deployment_id] or {}).items()}
            due = {a: world_2.fix_by(e["opened_day"], self.advisories[a]["severity"])
                   for a, e in self.open[deployment_id].items()}
            deployments[deployment_id] = proto.Dep(
                deployment_id, row["criticality"], tuple(row["windows"]),
                self.frozen.get(deployment_id, []), running, due)
        return proto.Problem(packages, deployments, advisories)

    def send(self, path: str, token: str, body: dict, *expected: int) -> dict:
        self.accepted = max(self.accepted, body["day"])
        if path != "/plans":
            return {}
        problem = self.problem()
        started = time.perf_counter()
        chosen = self.planner(problem, body["day"], body["slots"])
        self.plan_seconds.append(time.perf_counter() - started)
        upgrades = [{"deployment_id": d, "ecosystem": key[0], "package": key[1],
                     "version": problem.packages[key].texts[t]} for d, key, t in chosen]
        return {"plan": {**body, "upgrades": upgrades}}

    def compare(self) -> None:
        pass


def play(seed: int, profile: str, planner) -> dict:
    """One quarter: its loss and the planner's latencies; a broken rule is reported."""
    sizes = world_2.largest() if profile == "largest" else {}
    world = BenchWorld(world_2.make_quarter(seed, **sizes), planner)
    broke = None
    try:
        world.play()
    except world_2.WorldError as error:
        broke = str(error)[:300]
    return {"seed": seed, "profile": profile, "loss": world.result.loss, "broke": broke,
            "plan_seconds": world.plan_seconds}
