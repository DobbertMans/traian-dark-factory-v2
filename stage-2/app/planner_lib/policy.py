"""Candidate upgrades, what each is worth, and which to take with the day's slots.

A plan is built in three steps, which hold rules 3 and 4 of §1 (slots counted as stage 2's
"Plans" says) whatever the valuation:
  1. each package run by a deployment a plan may upgrade today gets one target release: newer,
     not yanked;
  2. slots go to what is worth most: one upgrade of a `plain` package, or one (package,
     version) of another ecosystem with every upgrade to it together;
  3. if slots are left, every pair that can still close an exposure is added until none is
     left or the slots are used up.

An upgrade's value is the weight (§11) it is expected to take off over the next `horizon`
days, less what its target version would still leave open. All arithmetic is in integers.
There is no search and no clock: every loop is bounded by the snapshot (§2), so a plan does
not depend on the speed of the machine.
"""
from __future__ import annotations

import math
from bisect import bisect_left
from dataclasses import dataclass
from itertools import accumulate

from app.domain import (EXPLOITED_FACTOR as EXPLOITED, OVERDUE_FACTOR as OVERDUE,
                        UNSHARED_ECOSYSTEM, Advisory, FleetSnapshot, Upgrade)

from .model import Package, covers, fix_days, packages_of

ONE = 1_000_000          # fixed-point unit of a probability
PRIOR = 20               # advisories' worth of belief that a package draws them as it is used
FAR = 14                 # days: a next chance this far off or further counts the same


@dataclass(frozen=True)
class Params:
    """Constants tuned on the Stage 2 harness: see stage-2/bench/results.json."""
    horizon: int = 7            # days of future weight a valuation sums over
    gap_percent: int = 35       # priority grows as (days to the next chance) ** (this / 100)
    tau: int = 10               # mean days from publication to first exploitation
    exploit_percent: int = 30   # how far unflagged exploit likelihood is believed
    leftover: int = 2           # discount for what the target version would still leave open
    spread: int = 2             # less priority for packages that keep drawing advisories


class Option:
    """One deployment moving one package to release `target`, with what that is worth.
    `closes`: it closes an exposure. `harmless`: it opens or keeps none."""

    __slots__ = ("deployment", "package", "target", "value", "priority", "closes", "harmless")

    def __init__(self, deployment, package, target, value, priority, closes, harmless):
        self.deployment, self.package, self.target = deployment, package, target
        self.value, self.priority = value, priority
        self.closes, self.harmless = closes, harmless


class Forecast:
    """Expected weight of one unit of severity over the next `horizon` days."""

    def __init__(self, day: int, params: Params):
        self.day, self.p = day, params
        self.rise = [round(1000 * (1 - math.exp(-k / params.tau))) for k in range(params.horizon)]
        self._curves: dict[str, list[int]] = {}

    def curve(self, advisory: Advisory) -> list[int]:
        """Prefix sums, in billionths, of the expected exploit factor over the horizon."""
        found = self._curves.get(advisory.advisory_id)
        if found is None:
            flagged = advisory.exploited_day
            known = flagged is not None and flagged <= self.day
            q = 0                                   # per mille: will yet be exploited
            if not known:
                p = advisory.likelihood * self.p.exploit_percent // 100
                age = max(0, self.day - advisory.published_day)
                s = round(ONE * math.exp(-age / self.p.tau))
                q = 1000 * p * s // ((1000 - p) * ONE + p * s) if p < 1000 else 1000
            found, total = [0], 0
            for k in range(self.p.horizon):
                total += (EXPLOITED * ONE if known
                          else ONE + (EXPLOITED - 1) * q * self.rise[k])
                found.append(total)
            self._curves[advisory.advisory_id] = found
        return found

    def factor(self, advisory: Advisory, fix_by: int) -> int:
        curve = self.curve(advisory)
        h = self.p.horizon
        first_late = min(h, max(0, fix_by + 1 - self.day))
        return curve[h] + (OVERDUE - 1) * (curve[h] - curve[first_late])


def is_shared(package: tuple) -> bool:
    return package.ecosystem != UNSHARED_ECOSYSTEM


def options(snapshot: FleetSnapshot, day: int, params: Params) -> dict[tuple, Option]:
    """(deployment id, package) -> Option, for every pair a plan for `day` may upgrade."""
    packages = packages_of(snapshot)
    forecast = Forecast(day, params)

    # What a version costs a deployment that has no exposure to the advisory yet.
    general = {a.advisory_id: a.severity * forecast.factor(a, day + fix_days(a.severity))
               for a in snapshot.advisories.values()}

    runners: dict[tuple, int] = {}
    open_today: dict[tuple, list] = {}
    waits: dict[str, int] = {}
    steps = [round(1000 * k ** (params.gap_percent / 100)) for k in range(FAR + 1)]
    for deployment_id in sorted(snapshot.deployments):
        deployment = snapshot.deployments[deployment_id]
        today = deployment.can_upgrade_on(day)
        if today:
            waits[deployment_id] = steps[next(
                (k for k in range(1, FAR) if deployment.can_upgrade_on(day + k)), FAR)]
        for key in deployment.packages:
            runners[key] = runners.get(key, 0) + 1
            if today:
                open_today.setdefault(key, []).append(deployment)
    total_runners = sum(runners.values()) or 1
    scale = (len(snapshot.advisories) + PRIOR) * total_runners

    found: dict[tuple, Option] = {}
    for key in sorted(open_today):
        package = packages.get(key)
        if package is not None:
            share = len(package.advisories) * total_runners + PRIOR * runners[key]
            damp = max(scale // 10, scale - params.spread * share)
            _package_options(package, open_today[key], day, params, forecast, general,
                             waits, damp, scale, found)
    return found


def _package_options(package: Package, deployments: list, day: int, params: Params,
                     forecast: Forecast, general: dict, waits: dict, damp: int, scale: int,
                     found: dict) -> None:
    n = len(package.versions)
    diff = [0] * (n + 1)
    for advisory, spans in package.advisories:
        for lo, hi in spans:
            diff[lo] += general[advisory.advisory_id]
            diff[hi] -= general[advisory.advisory_id]
    residual, total = [], 0
    for i in range(n):
        total += diff[i]
        residual.append(total)
    # best[i]: the installable release >= i with the least residual, the newest among ties
    best: list[int | None] = [None] * (n + 1)
    at, low = None, None
    for i in range(n - 1, -1, -1):
        if i not in package.gone and (low is None or residual[i] < low):
            low, at = residual[i], i
        best[i] = at

    positions = {}
    for deployment in deployments:
        current = package.position(deployment.packages[package.key])
        if current is not None and best[current + 1] is not None:
            positions[deployment.deployment_id] = current
    if not positions:
        return

    installable = [i for i in range(n) if i not in package.gone]
    moves: dict[int, tuple] = {}    # current -> (target, closed advisories, cost, harmless)

    def closing(current: int, held: list) -> list[int]:
        """The installable releases after `current` that at least one held advisory spares."""
        change = [0] * (n + 1)
        for _, spans in held:
            for lo, hi in spans:
                change[lo] += 1
                change[hi] -= 1
        covering = list(accumulate(change))
        later = installable[bisect_left(installable, current + 1):]
        return [i for i in later if covering[i] < len(held)]

    def move(current: int) -> tuple:
        held = [(a, spans) for a, spans in package.advisories if covers(spans, current)]
        target = best[current + 1]
        if held and all(covers(spans, target) for _, spans in held):
            # The cheapest release closes nothing: take the cheapest one that does, if any
            # (a gap between two ranges may hold only yanked releases).
            found_closing = closing(current, held)
            if found_closing:
                target = min(found_closing, key=lambda i: (residual[i], -i))
        closed, kept = [], 0
        for advisory, spans in held:
            if covers(spans, target):
                kept += general[advisory.advisory_id]
            else:
                closed.append(advisory)
        opened = residual[target] - kept
        return target, closed, opened + params.leftover * residual[target], opened == 0

    for deployment in deployments:
        current = positions.get(deployment.deployment_id)
        if current is None:
            continue
        if current not in moves:
            moves[current] = move(current)
        target, closed, cost, harmless = moves[current]
        value = -cost
        for advisory in closed:
            exposure = deployment.exposures.get(advisory.advisory_id)
            due = exposure.fix_by if exposure else day + fix_days(advisory.severity)
            value += advisory.severity * forecast.factor(advisory, due)
        value *= deployment.criticality
        priority = value * waits[deployment.deployment_id] * damp // scale
        found[(deployment.deployment_id, package.key)] = Option(
            deployment.deployment_id, package.key, target, value, priority, bool(closed),
            harmless)


def slot_of(option: Option) -> tuple:
    """Options with equal slot keys share one slot."""
    if is_shared(option.package):
        return 1, option.package, option.target, ""
    return 0, option.package, option.target, option.deployment


def worth_slots(found: dict) -> list[tuple]:
    """Slot keys whose upgrades are together worth something, most first."""
    gains: dict[tuple, int] = {}
    for option in found.values():
        if option.priority > 0:
            slot = slot_of(option)
            gains[slot] = gains.get(slot, 0) + option.priority
    return sorted(gains, key=lambda slot: (-gains[slot], slot))


def complete(found: dict, taken: set, slots: int) -> list[Option]:
    """Every option that goes with the `taken` slots, and rule 4: while a slot is left, no
    pair that could close an exposure stays out."""
    def rides(option: Option) -> bool:
        return slot_of(option) in taken and (
            option.priority > 0 or option.closes or option.harmless)

    if len(taken) < slots:
        closing = sorted((pair for pair, o in found.items() if o.closes and not rides(o)),
                         key=lambda pair: (-found[pair].priority, pair))
        for pair in closing:
            slot = slot_of(found[pair])
            if slot not in taken and len(taken) < slots:
                taken.add(slot)
    return [o for o in found.values() if rides(o)]


def upgrades(snapshot: FleetSnapshot, chosen) -> list[Upgrade]:
    """The plan's upgrades, naming each release as it was released."""
    return [Upgrade(o.deployment, o.package, snapshot.releases[o.package][o.target])
            for o in sorted(chosen, key=lambda o: (o.deployment, o.package))]


def plan(snapshot: FleetSnapshot, day: int, slots: int,
         params: Params = Params()) -> list[Upgrade]:
    if slots <= 0:
        return []
    found = options(snapshot, day, params)
    return upgrades(snapshot, complete(found, set(worth_slots(found)[:slots]), slots))
