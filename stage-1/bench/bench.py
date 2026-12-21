"""Parallel planner benchmark.

    python stage-1/bench/bench.py screen              # quick subset, all candidates
    python stage-1/bench/bench.py held NAME [NAME...] # held-out seeds, both profiles

Score is the harness's: 100 * (start_loss - loss) / start_loss against the starting policy.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing
import statistics
import time

import sim
from app.planner_lib.policy import Params, plan
from app.planner_lib.starting import starting_plan

TUNING = list(range(100, 110))
HELD = list(range(5000, 5020))

CANDIDATES: dict[str, Params | None] = {
    "start": None,           # spec §14, the scoring baseline
    "myopic": Params(horizon=1, alpha=0.0, exploit=0.0),
    "index": Params(),
    "index_prevent": Params(prevent=10.0),
    "rolling": Params(selector="rolling"),
    "rolling_prevent": Params(selector="rolling", prevent=10.0),
}


def planner_of(name_or_params):
    params = (CANDIDATES[name_or_params] if isinstance(name_or_params, str)
              else name_or_params)
    if params is None:
        return starting_plan
    return lambda state, day, slots: plan(state, day, slots, params)


def _one(job):
    name, params, seed, profile = job
    return name, sim.play(seed, profile, planner_of(params))


def quantile(values, q):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))] if ordered else 0.0


def run(candidates: dict, seeds: list, profiles: list, reference: str) -> dict:
    jobs = [(name, params, seed, profile) for name, params in candidates.items()
            for seed in seeds for profile in profiles]
    with multiprocessing.Pool() as pool:
        rows = pool.map(_one, jobs, chunksize=1)
    base = {(r["seed"], r["profile"]): r["loss"] for n, r in rows if n == reference}
    out = {}
    for name in candidates:
        mine = [r for n, r in rows if n == name]
        gains = [100 * (base[(r["seed"], r["profile"])] - r["loss"])
                 / base[(r["seed"], r["profile"])] for r in mine]
        latency = [s for r in mine for s in r["plan_seconds"]]
        out[name] = {
            "mean_score": round(statistics.mean(gains), 2),
            "worst_score": round(min(gains), 2),
            "mean_loss": round(statistics.mean(r["loss"] for r in mine)),
            "violations": sum(r["broke"] is not None for r in mine),
            "first_violation": next((r["broke"] for r in mine if r["broke"]), None),
            "plan_ms_p50": round(1000 * quantile(latency, 0.50), 1),
            "plan_ms_p99": round(1000 * quantile(latency, 0.99), 1),
            "plan_ms_max": round(1000 * max(latency, default=0), 1),
        }
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["screen", "held"])
    parser.add_argument("names", nargs="*")
    parser.add_argument("--seeds", type=int, default=0, help="limit the number of seeds")
    parser.add_argument("--reference", default="start")
    parser.add_argument("--out")
    args = parser.parse_args()
    names = args.names or list(CANDIDATES)
    if args.reference not in names:
        names = [args.reference, *names]
    held = args.mode == "held"
    seeds = (HELD if held else TUNING[:5])[: args.seeds or None]
    profiles = ["default", "largest"] if held else ["default"]
    started = time.time()
    result = run({n: CANDIDATES[n] for n in names}, seeds, profiles, args.reference)
    report = {"mode": args.mode, "seeds": seeds, "profiles": profiles,
              "reference": args.reference, "seconds": round(time.time() - started, 1),
              "results": result}
    print(json.dumps(report, indent=2))
    if args.out:
        with open(args.out, "w") as handle:
            json.dump(report, handle, indent=2)


if __name__ == "__main__":
    main()
