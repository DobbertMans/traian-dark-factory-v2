"""Stage 4 ideas tried on top of the planner before any goes into it, on tuning seeds.

    python stage-4/bench/proto.py '{"blocked": 0.2}' '{"low": 0.5}' ...

`blocked`: what a deployment's upgrades are worth when its team carried out fewer than `below`
of those planned for it lately (`memory` days back at most). `low`: what closing an exposure
of severity under 40, which its team may accept, is worth.
"""
from __future__ import annotations

import json
import multiprocessing
import statistics
import sys

import sim  # noqa: I001  (first: it puts the stage's app on the path)
from app.planner_lib import policy, site
from app.planner_lib.starting import starting_plan
from app.planner_lib.valuation import Catalog, Params

KNOBS = {"blocked": 1.0, "below": 0.5, "memory": 1, "least": 2, "low": 1.0}
_value, _sites_of, _factor = site.Site.value, policy.sites_of, Catalog.factor


def carried_lately(snapshot, day: int, memory: int, least: int) -> dict:
    """{team: share carried out} of the upgrades of the latest plan that had at least `least`
    for the team, `memory` days back at most."""
    share: dict = {}
    for past in sorted((d for d in snapshot.plans if day - memory <= d < day), reverse=True):
        moved: dict = {}                    # deployment -> whether anything of it shows
        for upgrade in snapshot.plans[past].upgrades:
            running = snapshot.deployments[upgrade.deployment_id].packages.get(upgrade.package)
            moved[upgrade.deployment_id] = moved.get(upgrade.deployment_id, False) or \
                running is None or running >= upgrade.version
        seen: dict = {}
        for deployment_id, any_ in moved.items():
            team = snapshot.deployments[deployment_id].team_id
            done, all_ = seen.get(team, (0, 0))
            seen[team] = (done + any_, all_ + 1)
        for team, (done, all_) in seen.items():
            if all_ >= least:
                share.setdefault(team, done / all_)
    return share


def sites_of(catalog):
    sites = _sites_of(catalog)
    share = carried_lately(catalog.snapshot, catalog.day, KNOBS["memory"], KNOBS["least"])
    for found in sites.values():
        blocked = share.get(found.deployment.team_id, 1.0) < KNOBS["below"]
        found.available = KNOBS["blocked"] if blocked else 1.0
    return sites


def value(self, i, a):
    return int(_value(self, i, a) * self.available)


def factor(self, advisory, due):
    found = _factor(self, advisory, due)
    return int(found * KNOBS["low"]) if advisory.severity < 40 else found


policy.sites_of, site.Site.value, Catalog.factor = sites_of, value, factor


def _one(job):
    index, spec, seed, profile, size = job
    if spec is None:
        return index, sim.play(seed, profile, size, starting_plan)
    spec = dict(spec)
    KNOBS.update({"blocked": 1.0, "below": 0.5, "memory": 1, "least": 2, "low": 1.0})
    KNOBS.update({k: spec.pop(k) for k in list(spec) if k in KNOBS})
    params = Params(seconds=float("inf"), **spec)
    return index, sim.play(seed, profile, size,
                           lambda snapshot, day, slots: policy.plan(snapshot, day, slots, params))


def sweep(specs: list, seeds: list, sizes: list = ("default",)) -> list:
    jobs = [(i, spec, seed, profile, size) for i, spec in enumerate([None, *specs])
            for seed in seeds for profile in sim.PROFILES for size in sizes]
    with multiprocessing.Pool() as pool:
        rows = pool.map(_one, jobs, chunksize=1)
    base = {(r["seed"], r["profile"], r["size"]): r["loss"] for i, r in rows if i == 0}
    out = []
    for index, spec in enumerate(specs, 1):
        mine = [r for i, r in rows if i == index]
        gains = [0.0 if r["broke"] else 100 * (1 - r["loss"] / base[(r["seed"], r["profile"],
                                                                     r["size"])])
                 for r in mine]
        out.append({"spec": spec, "mean": round(statistics.mean(gains), 2),
                    "worst": round(min(gains), 2),
                    "violations": sum(r["broke"] is not None for r in mine),
                    "by_profile": {p: round(statistics.mean(
                        g for g, r in zip(gains, mine) if r["profile"] == p), 2)
                        for p in sim.PROFILES}})
    return out


if __name__ == "__main__":
    for row in sweep([json.loads(a) for a in sys.argv[1:]], list(range(100, 105))):
        print(json.dumps(row))
