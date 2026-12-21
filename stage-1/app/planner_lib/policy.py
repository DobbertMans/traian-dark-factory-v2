"""Candidate generation, valuation and selection of a day's upgrades.

Structure of a plan, which holds rules 3 and 4 of spec §1 whatever the valuation says:
  1. one candidate per (deployment in window, package it runs) that has a newer release;
  2. a selector picks at most `slots` candidates of positive value, best first;
  3. if fewer were picked, every remaining candidate that can close an open exposure is added,
     until `slots` is reached or none is left.

A candidate's value is the weight (§11) it is expected to take off over the next `horizon`
days, less what its target version would still leave open. All arithmetic is in integers
(§1). Each pass is one loop over the snapshot, so the work is bounded by the data volume of §2
and a plan does not depend on the speed of the machine.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .model import (EXPLOITED, OVERDUE, Package, covers, fix_days, gap, packages_of,
                    residuals, suffix_best)

ONE = 1_000_000          # fixed-point unit of a probability
PRIOR = 20               # advisories' worth of belief that a package draws them as it is used


@dataclass(frozen=True)
class Params:
    """Constants tuned on the Stage 1 harness: see stage-1/bench/results.json."""
    horizon: int = 7            # days of future weight a valuation sums over
    gap_percent: int = 20       # priority grows as (days to next window) ** (this / 100)
    tau: int = 10               # mean days from publication to first exploitation
    exploit_percent: int = 30   # how far unflagged exploit likelihood is believed
    leftover: int = 4           # discount for what the target version would still leave open
    spread: int = 3             # less priority for packages that keep drawing advisories


class Candidate:
    __slots__ = ("deployment", "package", "target", "value", "priority", "closes", "windows")

    def __init__(self, deployment, package, target, value, priority, closes, windows):
        self.deployment, self.package, self.target = deployment, package, target
        self.value, self.priority = value, priority
        self.closes, self.windows = closes, windows

    def upgrade(self) -> dict:
        return {"deployment_id": self.deployment, "package": self.package,
                "version": self.target}


class Forecast:
    """Expected weight of one unit of severity over the next `horizon` days."""

    def __init__(self, day: int, params: Params):
        self.day, self.p = day, params
        self.rise = [round(1000 * (1 - math.exp(-k / params.tau))) for k in range(params.horizon)]
        self._curves: dict[str, list[int]] = {}

    def curve(self, advisory_id: str, advisory: dict) -> list[int]:
        """Prefix sums, in billionths, of the expected exploit factor over the horizon."""
        found = self._curves.get(advisory_id)
        if found is None:
            flagged = advisory["exploited_day"]
            known = flagged is not None and flagged <= self.day
            q = 0                                   # per mille: will yet be exploited
            if not known:
                p = advisory["likelihood"] * self.p.exploit_percent // 100
                age = max(0, self.day - advisory["published_day"])
                s = round(ONE * math.exp(-age / self.p.tau))
                q = 1000 * p * s // ((1000 - p) * ONE + p * s) if p < 1000 else 1000
            found, total = [0], 0
            for k in range(self.p.horizon):
                total += (EXPLOITED * ONE if known
                          else ONE + (EXPLOITED - 1) * q * self.rise[k])
                found.append(total)
            self._curves[advisory_id] = found
        return found

    def factor(self, advisory_id: str, advisory: dict, fix_by: int) -> int:
        curve = self.curve(advisory_id, advisory)
        h = self.p.horizon
        first_late = min(h, max(0, fix_by + 1 - self.day))
        return curve[h] + (OVERDUE - 1) * (curve[h] - curve[first_late])


def candidates(state: dict, day: int, params: Params) -> list[Candidate]:
    packages = packages_of(state)
    forecast = Forecast(day, params)
    exposures = state.get("exposures") or {}
    weekday = day % 7

    # What a version costs a deployment that has no exposure to the advisory yet.
    general = {aid: a["severity"] * forecast.factor(aid, a, day + fix_days(a["severity"]))
               for aid, a in state["advisories"].items()}

    runners: dict[str, int] = {}
    for deployment in state["deployments"].values():
        for name in deployment["packages"]:
            runners[name] = runners.get(name, 0) + 1
    total_runners = sum(runners.values()) or 1
    scale = (len(state["advisories"]) + PRIOR) * total_runners
    waits = [round(1000 * k ** (params.gap_percent / 100)) for k in range(8)]

    tables: dict[str, tuple] = {}
    moves: dict[tuple, tuple | None] = {}

    def move(package: Package, current: int) -> tuple | None:
        """(target, advisories it closes, what it leaves or opens, whether it closes any):
        the same for every deployment running release `current`."""
        newest = len(package.versions) - 1
        if current >= newest:
            return None
        table = tables.get(package.name)
        if table is None:
            residual = residuals(package, general)
            table = tables[package.name] = (residual, suffix_best(residual))
        residual, best = table
        held = package.held(current)
        closable = [h for h in held if h[3] <= newest]
        target = best[current + 1]
        if closable and all(covers(h[2], target) for h in closable):
            # The cheapest release closes nothing: take the cheapest one that does.
            target = min((i for i in range(current + 1, newest + 1)
                          if any(not covers(h[2], i) for h in closable)),
                         key=lambda i: (residual[i], -i))
        closed, kept = [], 0
        for advisory_id, advisory, spans, _ in held:
            if covers(spans, target):
                kept += general[advisory_id]
            else:
                closed.append((advisory_id, advisory))
        cost = (residual[target] - kept) + params.leftover * residual[target]
        return target, closed, cost, bool(closable)

    found: list[Candidate] = []
    for deployment_id in sorted(state["deployments"]):
        deployment = state["deployments"][deployment_id]
        if weekday not in deployment["windows"]:
            continue
        wait = waits[gap(deployment["windows"], day)]
        for name in sorted(deployment["packages"]):
            package = packages.get(name)
            if package is None:
                continue
            current = package.index.get(deployment["packages"][name])
            if current is None:
                continue
            key = (name, current)
            if key not in moves:
                moves[key] = move(package, current)
            if moves[key] is None:
                continue
            target, closed, cost, closes = moves[key]
            value = -cost
            for advisory_id, advisory in closed:
                exposure = exposures.get((deployment_id, advisory_id))
                due = exposure["fix_by"] if exposure else day + fix_days(advisory["severity"])
                value += advisory["severity"] * forecast.factor(advisory_id, advisory, due)
            value *= deployment["criticality"]
            share = len(package.advisories) * total_runners + PRIOR * runners[name]
            priority = value * wait * max(scale // 10, scale - params.spread * share) // scale
            found.append(Candidate(deployment_id, name, package.versions[target], value,
                                   priority, closes, deployment["windows"]))
    return found


def by_priority(found: list[Candidate]) -> list[Candidate]:
    return sorted(found, key=lambda c: (-c.priority, c.deployment, c.package))


def select_best(ordered: list[Candidate], day: int, slots: int) -> list[Candidate]:
    return [c for c in ordered[:slots] if c.value > 0]


def plan(state: dict, day: int, slots: int, params: Params = Params(),
         select=select_best) -> list[dict]:
    if slots <= 0:
        return []
    ordered = by_priority(candidates(state, day, params))
    chosen = select(ordered, day, slots)
    if len(chosen) < slots:                                   # rule 4
        picked = {(c.deployment, c.package) for c in chosen}
        for c in ordered:
            if len(chosen) >= slots:
                break
            if (c.deployment, c.package) not in picked and (c.closes or c.value > 0):
                chosen.append(c)
    return [c.upgrade() for c in chosen]
