"""One-factor sweeps of the planner on tuning seeds, default size, every profile.

    python stage-4/bench/sweep.py '{"exponent": 1.0}' '{"gap_percent": 20}' ...

Each argument overrides fields of `valuation.Params`; "{}" is what the service runs.
"""
from __future__ import annotations

import json
import multiprocessing
import os
import statistics
import sys
from functools import partial

import sim  # noqa: I001  (first: it puts the stage's app on the path)
from app.planner_lib.policy import plan
from app.planner_lib.starting import starting_plan
from app.planner_lib.valuation import Params


def _one(job):
    index, spec, seed, profile, size = job
    planner = starting_plan if spec is None else partial(plan, params=Params(**spec))
    return index, sim.play(seed, profile, size, planner)


def sweep(specs: list, seeds: list, sizes: list = ("default",)) -> list:
    jobs = [(i, spec, seed, profile, size) for i, spec in enumerate([None, *specs])
            for seed in seeds for profile in sim.PROFILES for size in sizes]
    with multiprocessing.Pool() as pool:
        rows = pool.map(_one, jobs, chunksize=1)
    base = {(r["seed"], r["profile"], r["size"]): r["loss"] for i, r in rows if i == 0}
    out = []
    for index, spec in enumerate(specs, 1):
        mine = [r for i, r in rows if i == index]
        gains = [0.0 if r["broke"] else       # as the harness scores a broken quarter
                 100 * (1 - r["loss"] / base[(r["seed"], r["profile"], r["size"])])
                 for r in mine]
        latency = sorted(s for r in mine for s in r["plan_seconds"])
        out.append({"spec": spec, "mean": round(statistics.mean(gains), 2),
                    "worst": round(min(gains), 2),
                    "violations": sum(r["broke"] is not None for r in mine),
                    "p99_ms": round(1000 * latency[int(0.99 * len(latency))], 1),
                    "by_profile": {p: round(statistics.mean(
                        g for g, r in zip(gains, mine) if r["profile"] == p), 2)
                        for p in sim.PROFILES}})
    return out


if __name__ == "__main__":
    last = int(os.environ.get("LAST", "105"))      # tuning seeds from 100 up to this one
    for row in sweep([json.loads(a) for a in sys.argv[1:]], list(range(100, last))):
        print(json.dumps(row))
