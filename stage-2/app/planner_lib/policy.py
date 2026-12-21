"""Candidate upgrades, what each is worth, and which to take with the day's slots.

A plan is built in four steps, which hold rules 3 and 4 of §1 (slots counted as stage 2's
"Plans" says) whatever the valuation:
  1. for each deployment a plan may upgrade today, each package it runs gets a few target
     releases: newer, not yanked;
  2. slots are spent greedily on what adds most: one upgrade of a `plain` package, or one
     shared (package, version) with everything it adds across the deployments that would ride
     on it;
  3. every deployment then takes the best chosen upgrade it can, free of further slots;
  4. if slots are left, every pair that can still close an exposure is added until none is
     left or the slots are used up.

An upgrade's value is the weight (§11) it is expected to take off over the next `horizon`
days, less what its target version would still leave open. All arithmetic is in integers.
There is no search and no clock: every loop is bounded by the snapshot (§2), so a plan does
not depend on the speed of the machine.
"""
from __future__ import annotations

import heapq
import math
from bisect import bisect_left
from dataclasses import dataclass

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
    breadth: int = 6            # common targets tried per shared package, beyond each one's own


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


def options(snapshot: FleetSnapshot, day: int, params: Params) -> dict[tuple, dict[int, Option]]:
    """(deployment id, package) -> {target release position: Option}, for every pair a plan
    for `day` may upgrade."""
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

    found: dict[tuple, dict[int, Option]] = {}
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
    held: dict[int, list] = {}      # current -> [(advisory, spans, end of the covering span)]
    preferred: dict[int, int] = {}  # current -> the target this release would choose alone
    for current in set(positions.values()):
        exposed = held[current] = [
            (a, spans, next(hi for lo, hi in spans if lo <= current < hi))
            for a, spans in package.advisories if covers(spans, current)]
        target = best[current + 1]
        later = installable[bisect_left(installable, current + 1):]
        closable = [h for h in exposed if later and later[-1] >= h[2]]
        if closable and all(covers(h[1], target) for h in closable):
            # The cheapest release closes nothing: take the cheapest one that does.
            target = min((i for i in later if any(not covers(h[1], i) for h in closable)),
                         key=lambda i: (residual[i], -i))
        preferred[current] = target

    wanted_by: dict[int, int] = {}
    for current in positions.values():
        wanted_by[preferred[current]] = wanted_by.get(preferred[current], 0) + 1
    common = sorted(wanted_by, key=lambda t: (-wanted_by[t], -t))[:params.breadth]

    moves: dict[tuple, tuple] = {}  # (current, target) -> (closed advisories, cost, harmless)

    def move(current: int, target: int) -> tuple:
        got = moves.get((current, target))
        if got is None:
            closed, kept = [], 0
            for advisory, spans, _ in held[current]:
                if covers(spans, target):
                    kept += general[advisory.advisory_id]
                else:
                    closed.append(advisory)
            opened = residual[target] - kept
            cost = opened + params.leftover * residual[target]
            got = moves[(current, target)] = (closed, cost, opened == 0)
        return got

    for deployment in deployments:
        current = positions.get(deployment.deployment_id)
        if current is None:
            continue
        own = preferred[current]
        if not is_shared(package.key):
            targets = [own]
        else:
            targets = common if own in common else [*common, own]
        ways = {}
        for target in targets:
            if target <= current:
                continue
            closed, cost, harmless = move(current, target)
            value = -cost
            for advisory in closed:
                exposure = deployment.exposures.get(advisory.advisory_id)
                due = exposure.fix_by if exposure else day + fix_days(advisory.severity)
                value += advisory.severity * forecast.factor(advisory, due)
            value *= deployment.criticality
            priority = value * waits[deployment.deployment_id] * damp // scale
            ways[target] = Option(deployment.deployment_id, package.key, target, value,
                                  priority, bool(closed), harmless)
        if ways:
            found[(deployment.deployment_id, package.key)] = ways


class _Selection:
    """The upgrades taken so far and the slots they take."""

    def __init__(self, found: dict):
        self.found = found
        self.own: dict[tuple, Option] = {}          # pairs picked for their own sake
        self.shared: set[tuple] = set()             # (package, target) slots taken
        self.chosen: dict[tuple, Option] = {}       # pair -> upgrade
        self.used = 0

    def take(self, pair: tuple, option: Option) -> None:
        if not is_shared(option.package):
            self.used += 1
        else:
            self.share(option.package, option.target)

    def share(self, package: tuple, target: int) -> None:
        if (package, target) not in self.shared:
            self.shared.add((package, target))
            self.used += 1

    def rider(self, pair: tuple) -> Option | None:
        """The taken shared upgrade this pair gains most from joining, if any."""
        ways = [o for t, o in self.found[pair].items()
                if (o.package, t) in self.shared and (o.priority > 0 or o.closes or o.harmless)]
        return max(ways, key=lambda o: (o.priority, o.target), default=None)

    def ride(self) -> None:
        for pair in self.found:
            if pair not in self.chosen:
                option = self.rider(pair)
                if option is not None:
                    self.chosen[pair] = option

    def settle(self) -> bool:
        """Give every pair its best taken upgrade and hand back the slots of shared upgrades
        nobody joined. True if any was handed back."""
        self.chosen = dict(self.own)
        self.ride()
        live = {(o.package, o.target) for o in self.chosen.values() if is_shared(o.package)}
        dead = bool(self.shared - live)
        self.shared = live
        self.used = len(live) + sum(not is_shared(o.package) for o in self.chosen.values())
        return dead


def _spend(selection: _Selection, slots: int) -> None:
    """Lazy greedy: the gain of a shared upgrade only falls as others are taken, so a stale
    entry is put back with its current gain instead of recomputing them all."""
    found = selection.found
    groups: dict[tuple, list] = {}
    heap = []
    for (deployment_id, package), ways in found.items():
        for target, option in ways.items():
            if is_shared(package):
                groups.setdefault((package, target), []).append(option)
            elif option.priority > 0:
                heap.append((-option.priority, 0, package, target, deployment_id))
    covered: dict[tuple, int] = {}              # pair -> priority of its best taken upgrade

    def gain(group: tuple) -> int:
        return sum(max(0, o.priority - covered.get((o.deployment, o.package), 0))
                   for o in groups[group])

    for package, target in groups:
        worth = gain((package, target))
        if worth > 0:
            heap.append((-worth, 1, package, target, ""))
    heapq.heapify(heap)

    while True:
        while heap and selection.used < slots:
            _, is_group, package, target, deployment_id = heapq.heappop(heap)
            if not is_group:
                pair = (deployment_id, package)
                selection.own[pair] = found[pair][target]
                selection.take(pair, found[pair][target])
                continue
            worth = gain((package, target))
            if worth <= 0:
                continue
            if heap and -worth > heap[0][0]:
                heapq.heappush(heap, (-worth, 1, package, target, ""))
                continue
            selection.share(package, target)
            for o in groups[(package, target)]:
                pair = (o.deployment, o.package)
                if o.priority > covered.get(pair, 0):
                    covered[pair] = o.priority
        if not selection.settle() or not heap:
            return
        covered = {pair: o.priority for pair, o in selection.chosen.items()}


def _fill(selection: _Selection, slots: int) -> None:
    """Rule 4: while a slot is left, no pair that could close an exposure stays out."""
    closing = {}
    for pair, ways in selection.found.items():
        if pair not in selection.chosen:
            able = [o for o in ways.values() if o.closes]
            if able:
                closing[pair] = max(able, key=lambda o: (o.priority, o.target))
    for pair in sorted(closing, key=lambda pair: (-closing[pair].priority, pair)):
        option = selection.rider(pair)
        if option is None or not option.closes:
            if selection.used >= slots:
                continue
            option = closing[pair]
            selection.take(pair, option)
        selection.chosen[pair] = option
    selection.ride()


def upgrades(snapshot: FleetSnapshot, chosen) -> list[Upgrade]:
    """The plan's upgrades, naming each release as it was released."""
    return [Upgrade(o.deployment, o.package, snapshot.releases[o.package][o.target])
            for o in chosen]


def plan(snapshot: FleetSnapshot, day: int, slots: int,
         params: Params = Params()) -> list[Upgrade]:
    if slots <= 0:
        return []
    selection = _Selection(options(snapshot, day, params))
    _spend(selection, slots)
    if selection.used < slots:
        _fill(selection, slots)
    return upgrades(snapshot, selection.chosen.values())
