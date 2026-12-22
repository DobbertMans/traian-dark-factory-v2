"""What a release is worth, and which releases of two packages go together.

All of it is worked out once per plan and shared by the deployments, which differ only in
criticality, windows, fix-by days and in which packages they run. Arithmetic is in integers.
"""
from __future__ import annotations

import math
from bisect import bisect_left
from dataclasses import dataclass

from app.domain import (EXPLOITED_FACTOR as EXPLOITED, OVERDUE_FACTOR as OVERDUE,
                        Advisory, FleetSnapshot, PackageId)

from .model import bits, fix_days, packages_of

ONE = 1_000_000          # fixed-point unit of a probability
PRIOR = 20               # advisories' worth of belief that a package draws them as it is used
FAR = 14                 # days: a next chance this far off or further counts the same
LOW = 40                 # severity under which a team may well accept the risk instead


@dataclass(frozen=True)
class Params:
    """Constants tuned on the Stage 2 to 4 harnesses: see the stages' bench/results.json."""
    horizon: int = 7            # days of future weight a valuation sums over
    gap_percent: int = 35       # priority grows as (days to the next chance) ** (this / 100)
    tau: int = 10               # mean days from publication to first exploitation
    exploit_percent: int = 30   # how far unflagged exploit likelihood is believed
    leftover: int = 2           # discount for what the target version would still leave open
    spread: int = 2             # less priority for packages that keep drawing advisories
    exponent: float = 0.8       # a set of slots scores gain / slots ** exponent
    low_percent: int = 50       # how much closing an exposure of low severity is worth
    # A team that seems not to be carrying out its plans (stage 4): of the deployments the
    # latest plan, at most `memory` days back, upgraded for it, at least `least`, fewer than
    # `carried_percent` in a hundred show any of it. Its upgrades are worth `trust_percent`.
    trust_percent: int = 30
    carried_percent: int = 50
    memory: int = 2
    least: int = 2
    # Bounds. Work is counted in packages revised by arc consistency and bounds a whole plan's
    # proposals, above the most any harness quarter measured needs. Only on data far tighter than
    # the harness's, on a slow machine, does the clock cut in: `seconds` after the plan was begun
    # proposals not yet made search no further and sets are taken all at once, and such a plan
    # may differ from a faster machine's.
    nodes: int = 300            # search nodes for one exposed package
    work: int = 60_000
    seconds: float = 0.45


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

    def factor(self, advisory: Advisory, fix_by: int, accepted: int = 0) -> int:
        """`accepted`: on how many of the days from today on the risk is accepted, when the
        exposure weighs nothing."""
        curve = self.curve(advisory)
        h = self.p.horizon
        first = min(h, accepted)
        first_late = min(h, max(first, fix_by + 1 - self.day))
        return curve[h] - curve[first] + (OVERDUE - 1) * (curve[h] - curve[first_late])


def masks(runs: list) -> list:
    """Each run (low, high) as a mask of the positions from low up to, not including, high."""
    return [((1 << high) - 1) & ~((1 << low) - 1) if low < high else 0 for low, high in runs]


def transposed(runs: list, width: int) -> list:
    """For each position below `width`, the mask of the runs that hold it: one pass over both,
    as the positions where a run starts and ends are all that changes."""
    starts, ends = [0] * (width + 1), [0] * (width + 1)
    for n, (low, high) in enumerate(runs):
        if low < high:
            starts[low] |= 1 << n
            ends[high] |= 1 << n
    made, held = [], 0
    for i in range(width):
        held = (held | starts[i]) & ~ends[i]
        made.append(held)
    return made


class Catalog:
    """Releases, advisories and requirements of every package, read as they are needed."""

    def __init__(self, snapshot: FleetSnapshot, day: int, params: Params):
        self.snapshot, self.day, self.params = snapshot, day, params
        self.packages = packages_of(snapshot)
        self.forecast = Forecast(day, params)
        # What an advisory costs a deployment that has no exposure to it yet.
        self.general = {a.advisory_id:
                        a.severity * self.forecast.factor(a, day + fix_days(a.severity))
                        for a in snapshot.advisories.values()}
        self.steps = [round(1000 * k ** (params.gap_percent / 100)) for k in range(FAR + 1)]
        runners: dict[PackageId, int] = {}
        for deployment in snapshot.deployments.values():
            for key in deployment.packages:
                runners[key] = runners.get(key, 0) + 1
        self.runners = runners
        self.total_runners = sum(runners.values()) or 1
        self.scale = (len(snapshot.advisories) + PRIOR) * self.total_runners
        self.work = params.work             # what is left of the search budget
        self.closers: dict = {}             # (package, running) -> values that close something
        self._residual: dict = {}
        self._covered: dict = {}
        self._moves: dict = {}
        self._factors: dict = {}
        self._asks: dict = {}
        self._installable: dict = {}
        self._newer: dict = {}
        self._pairs: dict = {}

    # -- worth ------------------------------------------------------------------------

    def residual(self, key: PackageId) -> list:
        """For each release position, the weight its advisories would open on a newcomer."""
        found = self._residual.get(key)
        if found is None:
            package = self.packages[key]
            diff = [0] * (len(package.versions) + 1)
            for advisory, spans in package.advisories:
                for lo, hi in spans:
                    diff[lo] += self.general[advisory.advisory_id]
                    diff[hi] -= self.general[advisory.advisory_id]
            found, total = [], 0
            for i in range(len(package.versions)):
                total += diff[i]
                found.append(total)
            self._residual[key] = found
        return found

    def covered(self, key: PackageId) -> list:
        """For each release position, the mask of the package's advisories that cover it."""
        found = self._covered.get(key)
        if found is None:
            package = self.packages[key]
            found = self._covered[key] = [0] * len(package.versions)
            for n, (_, spans) in enumerate(package.advisories):
                bit = 1 << n
                for lo, hi in spans:
                    for i in range(lo, hi):
                        found[i] |= bit
        return found

    def move(self, key: PackageId, current: int, target: int) -> tuple:
        """What moving from release `current` to `target` closes, and what it costs: the
        weight `target` newly opens plus a discount for all it would still leave open."""
        found = self._moves.get((key, current, target))
        if found is None:
            package, covered = self.packages[key], self.covered(key)
            here, there = covered[current], covered[target]
            closed = [package.advisories[n][0] for n in bits(here & ~there)]
            kept = sum(self.general[package.advisories[n][0].advisory_id]
                       for n in bits(here & there))
            left = self.residual(key)[target]
            found = self._moves[(key, current, target)] = (
                closed, left - kept + self.params.leftover * left)
        return found

    def factor(self, advisory: Advisory, due: int, accepted: int) -> int:
        """What closing an exposure to the advisory, due on day `due`, is worth."""
        key = advisory.advisory_id, due, accepted
        found = self._factors.get(key)
        if found is None:
            found = advisory.severity * self.forecast.factor(advisory, due, accepted)
            if advisory.severity < LOW:
                found = found * self.params.low_percent // 100
            self._factors[key] = found
        return found

    def damp(self, key: PackageId) -> int:
        package = self.packages[key]
        share = len(package.advisories) * self.total_runners + PRIOR * self.runners[key]
        return max(self.scale // 10, self.scale - self.params.spread * share)

    # -- requirements -----------------------------------------------------------------
    # A version is named by its position among its package's releases, a set of versions by
    # the mask of their positions.

    def asks(self, key: PackageId) -> dict:
        """What the package's releases require, by required package in order: the mask of the
        releases that require it and {position: range}."""
        found = self._asks.get(key)
        if found is None:
            records, ranges = self.snapshot.release_records, {}
            for i, version in enumerate(self.packages[key].versions):
                for r in records[key, version].requires:
                    ranges.setdefault(r.package, {})[i] = r.range
            found = self._asks[key] = {
                dep: (sum(1 << i for i in ranges[dep]), ranges[dep]) for dep in sorted(ranges)}
        return found

    def newer(self, key: PackageId, current: int) -> tuple:
        """What a deployment running release `current` may move to, requirements aside; every
        package that release or one of those requires; and, for each of these, the mask of the
        newer releases that require it."""
        found = self._newer.get((key, current))
        if found is None:
            package = self.packages[key]
            installable = self._installable.get(key)
            if installable is None:
                installable = self._installable[key] = sum(
                    1 << i for i in range(len(package.versions)) if i not in package.gone)
            later = installable & -2 << current
            open_to, deps, asking = later | 1 << current, [], []
            for dep, (mask, _) in self.asks(key).items():
                if mask & open_to:
                    deps.append(dep)
                    asking.append(mask & later)
            found = self._newer[(key, current)] = (later, deps, asking)
        return found

    def pair(self, u: PackageId, v: PackageId) -> tuple:
        """Which releases of two packages go together: for each release of one, the mask of
        the other's that satisfy its requirement and whose requirement it satisfies; both
        ways round."""
        found = self._pairs.get((u, v))
        if found is None:
            on_v = self._accepted(u, v)         # releases of v each of u allows
            on_u = self._accepted(v, u)
            forward = [m & t for m, t in zip(masks(on_v), transposed(on_u, len(on_v)))]
            back = [m & t for m, t in zip(masks(on_u), transposed(on_v, len(on_u)))]
            found = self._pairs[(u, v)] = (forward, back)
            self._pairs[(v, u)] = (back, forward)
        return found

    def _accepted(self, holder: PackageId, key: PackageId) -> list:
        """For each release of `holder`, the run of releases of `key` its requirement allows:
        releases ascend, so a range holds neighbouring ones."""
        keys = self.packages[key].keys
        everything = (0, len(keys))
        made = [everything] * len(self.packages[holder].versions)
        wanted = self.asks(holder).get(key)
        if wanted:
            for i, allowed in wanted[1].items():
                made[i] = (
                    0 if allowed.introduced is None else bisect_left(keys, allowed.introduced.key),
                    everything[1] if allowed.fixed is None
                    else bisect_left(keys, allowed.fixed.key))
        return made
