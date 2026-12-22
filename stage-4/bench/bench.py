"""Parallel planner benchmark over every profile in world_4.PROFILES.

    python stage-4/bench/bench.py screen [NAME...]    # tuning seeds, default size
    python stage-4/bench/bench.py held [NAME...]      # held-out seeds, both sizes

Score is the harness's: 100 * (start_loss - loss) / start_loss against the starting policy.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing
import statistics
import time

import sim
from families import FAMILIES

TUNING = list(range(100, 110))
HELD = list(range(5000, 5020))


def _one(job):
    name, seed, profile, size = job
    return name, sim.play(seed, profile, size, FAMILIES[name]())


def quantile(values, q):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))] if ordered else 0.0


def summary(rows: list, base: dict) -> dict:
    gains = [0.0 if r["broke"] else       # as the harness scores a broken quarter
             100 * (base[(r["seed"], r["profile"], r["size"])] - r["loss"])
             / base[(r["seed"], r["profile"], r["size"])] for r in rows]
    latency = [s for r in rows for s in r["plan_seconds"]]
    return {
        "mean_score": round(statistics.mean(gains), 2),
        "worst_score": round(min(gains), 2),
        "mean_loss": round(statistics.mean(r["loss"] for r in rows)),
        "violations": sum(r["broke"] is not None for r in rows),
        "first_violation": next((r["broke"] for r in rows if r["broke"]), None),
        "plan_ms_p50": round(1000 * quantile(latency, 0.50), 1),
        "plan_ms_p99": round(1000 * quantile(latency, 0.99), 1),
        "plan_ms_max": round(1000 * max(latency, default=0), 1),
    }


def run(names: list, seeds: list, profiles: list, sizes: list, reference: str) -> dict:
    jobs = [(name, seed, profile, size) for name in names for seed in seeds
            for profile in profiles for size in sizes]
    with multiprocessing.Pool() as pool:
        rows = pool.map(_one, jobs, chunksize=1)
    base = {(r["seed"], r["profile"], r["size"]): r["loss"] for n, r in rows if n == reference}
    out = {}
    for name in names:
        mine = [r for n, r in rows if n == name]
        out[name] = summary(mine, base)
        out[name]["by_profile"] = {
            f"{profile}/{size}": {k: v for k, v in summary(
                [r for r in mine if (r["profile"], r["size"]) == (profile, size)], base).items()
                if k in ("mean_score", "worst_score", "violations", "plan_ms_p99")}
            for profile in profiles for size in sizes}
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["screen", "held"])
    parser.add_argument("names", nargs="*")
    parser.add_argument("--seeds", type=int, default=0, help="limit the number of seeds")
    parser.add_argument("--reference", default="start")
    parser.add_argument("--out")
    args = parser.parse_args()
    names = args.names or list(FAMILIES)
    if args.reference not in names:
        names = [args.reference, *names]
    held = args.mode == "held"
    seeds = (HELD if held else TUNING[:5])[: args.seeds or None]
    profiles = list(sim.PROFILES)
    sizes = ["default", "largest"] if held else ["default"]
    started = time.time()
    result = run(names, seeds, profiles, sizes, args.reference)
    report = {"mode": args.mode, "seeds": seeds, "profiles": profiles, "sizes": sizes,
              "reference": args.reference, "seconds": round(time.time() - started, 1),
              "results": result}
    print(json.dumps(report, indent=2))
    if args.out:
        with open(args.out, "w") as handle:
            json.dump(report, handle, indent=2)


if __name__ == "__main__":
    main()
