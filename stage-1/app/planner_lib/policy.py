"""Candidate generation, valuation and selection of a day's upgrades.

Structure of a plan, which holds rules 3 and 4 of spec §1 whatever the valuation says:
  1. one candidate per (deployment in window, package it runs) that has a newer release;
  2. a selector picks at most `slots` candidates;
  3. if fewer were picked, every remaining candidate that can close an open exposure is added,
     until `slots` is reached or none is left.
All loops are bounded by the snapshot (spec §2 data volume); there is no search to time out.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .model import (EXPLOITED, OVERDUE, Package, covers, fix_days, gap, open_days,
                    packages_of, residuals, suffix_best)


@dataclass(frozen=True)
class Params:
    selector: str = "index"     # "index": best values first; "rolling": capacity-aware week
    horizon: int = 7            # days of future weight a valuation averages over
    alpha: float = 0.5          # priority grows as (days to the next window) ** alpha
    tau: float = 10.0           # mean days from publication to first exploitation
    prevent: float = 0.0        # weight of avoiding future advisories by being up to date
    lag: float = 3.0            # releases behind at which that exposure risk is half its limit
    exploit: float = 1.0        # how far unflagged exploit likelihood is believed (0..1)


class Candidate:
    __slots__ = ("deployment", "package", "target", "value", "closes", "wait", "windows")

    def __init__(self, deployment, package, target, value, closes, wait, windows):
        self.deployment, self.package, self.target = deployment, package, target
        self.value, self.closes, self.wait, self.windows = value, closes, wait, windows

    def upgrade(self) -> dict:
        return {"deployment_id": self.deployment, "package": self.package,
                "version": self.target}


class Forecast:
    """Expected weight factor of an advisory's exposure over the next `horizon` days."""

    def __init__(self, day: int, params: Params):
        self.day, self.p = day, params
        self.rise = [1 - math.exp(-k / params.tau) for k in range(params.horizon)]
        self._curves: dict[str, list[float]] = {}

    def curve(self, advisory_id: str, advisory: dict) -> list[float]:
        """Prefix sums of the expected exploit factor over the horizon."""
        found = self._curves.get(advisory_id)
        if found is None:
            flagged = advisory["exploited_day"]
            q = 0.0
            if flagged is None or flagged > self.day:
                p = advisory["likelihood"] / 1000 * self.p.exploit
                s = math.exp(-max(0, self.day - advisory["published_day"]) / self.p.tau)
                q = p * s / (1 - p + p * s) if p < 1 else 1.0
            found, total = [0.0], 0.0
            for k in range(self.p.horizon):
                total += (EXPLOITED if flagged is not None and flagged <= self.day
                          else 1 + (EXPLOITED - 1) * q * self.rise[k])
                found.append(total)
            self._curves[advisory_id] = found
        return found

    def factor(self, advisory_id: str, advisory: dict, fix_by: int) -> float:
        curve = self.curve(advisory_id, advisory)
        h = self.p.horizon
        first_late = min(h, max(0, fix_by + 1 - self.day))
        return (curve[h] + (OVERDUE - 1) * (curve[h] - curve[first_late])) / h


def candidates(state: dict, day: int, params: Params) -> list[Candidate]:
    packages = packages_of(state)
    forecast = Forecast(day, params)
    exposures = state.get("exposures") or {}
    weekday = day % 7

    # What a version of each package would cost a deployment that has no exposure to it yet.
    general = {aid: a["severity"] * forecast.factor(aid, a, day + fix_days(a["severity"]))
               for aid, a in state["advisories"].items()}

    runners: dict[str, int] = {}
    for deployment in state["deployments"].values():
        for name in deployment["packages"]:
            runners[name] = runners.get(name, 0) + 1
    total_runners = sum(runners.values()) or 1
    published = len(state["advisories"])
    mean_cost = (sum(general.values()) / published) if published else 60.0
    daily = (published + 4.0) / (day + 1.0)

    share: dict[str, float] = {}
    for name, package in packages.items():
        prior = runners.get(name, 0) / total_runners
        share[name] = (len(package.advisories) + 20 * prior) / (published + 20)

    cache: dict[str, tuple] = {}
    found: list[Candidate] = []
    for deployment_id in sorted(state["deployments"]):
        deployment = state["deployments"][deployment_id]
        if weekday not in deployment["windows"]:
            continue
        crit = deployment["criticality"]
        wait = gap(deployment["windows"], day)
        for name in sorted(deployment["packages"]):
            package: Package | None = packages.get(name)
            if package is None:
                continue
            current = package.index.get(deployment["packages"][name])
            newest = len(package.versions) - 1
            if current is None or current >= newest:
                continue
            tables = cache.get(name)
            if tables is None:
                residual = residuals(package, general)
                tables = cache[name] = (residual, suffix_best(residual))
            residual, best = tables
            held = package.held(current)
            closable = [h for h in held if h[3] <= newest]
            target = best[current + 1]
            if closable and not any(not covers(h[2], target) for h in closable):
                # The cheapest release closes nothing: take the cheapest one that closes.
                target = min((i for i in range(current + 1, newest + 1)
                              if any(not covers(h[2], i) for h in closable)),
                             key=lambda i: (residual[i], -i))

            value = 0.0
            held_ids = set()
            for advisory_id, advisory, spans, _ in held:
                held_ids.add(advisory_id)
                if not covers(spans, target):
                    exposure = exposures.get((deployment_id, advisory_id))
                    due = exposure["fix_by"] if exposure else day + fix_days(advisory["severity"])
                    value += advisory["severity"] * forecast.factor(advisory_id, advisory, due)
            for advisory_id, advisory, spans in package.advisories:
                if advisory_id not in held_ids and covers(spans, target):
                    value -= general[advisory_id]
            if params.prevent:
                behind, then = newest - current, newest - target
                saved = behind / (behind + params.lag) - then / (then + params.lag)
                value += params.prevent * daily * share[name] * mean_cost * saved
            found.append(Candidate(deployment_id, name, package.versions[target], crit * value,
                                   bool(closable), wait, deployment["windows"]))
    return found


def by_priority(found: list[Candidate], params: Params) -> list[Candidate]:
    return sorted(found, key=lambda c: (-c.value * c.wait ** params.alpha,
                                        c.deployment, c.package))


def select_index(ordered: list[Candidate], day: int, slots: int) -> list[Candidate]:
    return [c for c in ordered[:slots] if c.value > 0]


def select_rolling(ordered: list[Candidate], day: int, slots: int) -> list[Candidate]:
    """Lay the candidates out over the next week, best first, each on its earliest free window;
    one whose days are all full may move an item placed today onto a later window of its own.
    Today's share is the plan."""
    ordered = sorted(ordered, key=lambda c: (-c.value, c.deployment, c.package))
    free = [slots] * 7
    masks: dict[str, list[int]] = {}
    today: list[Candidate] = []
    movable: list[list[int]] = [[] for _ in range(7)]   # day -> positions in `today`
    moved: set[int] = set()

    def later(c: Candidate) -> list[int]:
        days = masks.get(c.deployment)
        if days is None:
            mask = open_days(c.windows)
            days = masks[c.deployment] = [k for k in range(1, 7) if mask[(day + k) % 7]]
        return days

    def place_today(c: Candidate) -> None:
        for k in later(c):
            movable[k].append(len(today))
        today.append(c)

    for c in ordered:
        if c.value <= 0:
            break
        if free[0]:
            free[0] -= 1
            place_today(c)
            continue
        spot = next((k for k in later(c) if free[k]), None)
        if spot is not None:
            free[spot] -= 1
            continue
        for k in range(1, 7):
            while free[k] and movable[k] and movable[k][-1] in moved:
                movable[k].pop()
            if free[k] and movable[k]:
                at = movable[k].pop()
                moved.add(at)
                free[k] -= 1
                place_today(c)
                break
    return [c for i, c in enumerate(today) if i not in moved]


SELECTORS = {"index": select_index, "rolling": select_rolling}


def plan(state: dict, day: int, slots: int, params: Params) -> list[dict]:
    if slots <= 0:
        return []
    ordered = by_priority(candidates(state, day, params), params)
    chosen = SELECTORS[params.selector](ordered, day, slots)
    if len(chosen) < slots:                                   # rule 4
        picked = {(c.deployment, c.package) for c in chosen}
        for c in ordered:
            if len(chosen) >= slots:
                break
            if (c.deployment, c.package) not in picked and (c.closes or c.value > 0):
                chosen.append(c)
                picked.add((c.deployment, c.package))
    return [c.upgrade() for c in chosen]
