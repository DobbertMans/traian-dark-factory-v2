"""What a release is worth, and which releases of two packages go together.

All of it is worked out once per plan and shared by the deployments, which differ only in
criticality, windows, fix-by days and in which packages they run. Arithmetic is in integers.
"""
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from dataclasses import dataclass

from app.domain import (EXPLOITED_FACTOR as EXPLOITED, OVERDUE_FACTOR as OVERDUE,
                        Advisory, FleetSnapshot, PackageId)
from app.versions import Version

from .model import bits, fix_days, packages_of

ONE = 1_000_000          # fixed-point unit of a probability
PRIOR = 20               # advisories' worth of belief that a package draws them as it is used
FAR = 14                 # days: a next chance this far off or further counts the same


@dataclass(frozen=True)
class Params:
    """Constants tuned on the Stage 2 and 3 harnesses: see the stages' bench/results.json."""
    horizon: int = 7            # days of future weight a valuation sums over
    gap_percent: int = 35       # priority grows as (days to the next chance) ** (this / 100)
    tau: int = 10               # mean days from publication to first exploitation
    exploit_percent: int = 30   # how far unflagged exploit likelihood is believed
    leftover: int = 2           # discount for what the target version would still leave open
    spread: int = 2             # less priority for packages that keep drawing advisories
    exponent: float = 0.8       # a set of slots scores gain / slots ** exponent
    # Bounds. Work is counted in packages revised by arc consistency and bounds a whole plan's
    # proposals, at four times what a harness quarter needs. Only on a machine much slower than
    # that count assumes does the clock cut in: `seconds` after the plan was begun, proposals
    # stop searching, and a plan may then differ from a faster machine's.
    nodes: int = 300            # search nodes for one exposed package
    work: int = 40_000
    seconds: float = 0.55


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
        self._domains: dict = {}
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

    def factor(self, advisory: Advisory, due: int) -> int:
        found = self._factors.get((advisory.advisory_id, due))
        if found is None:
            found = self._factors[(advisory.advisory_id, due)] = \
                advisory.severity * self.forecast.factor(advisory, due)
        return found

    def damp(self, key: PackageId) -> int:
        package = self.packages[key]
        share = len(package.advisories) * self.total_runners + PRIOR * self.runners[key]
        return max(self.scale // 10, self.scale - self.params.spread * share)

    # -- requirements -----------------------------------------------------------------

    def requires(self, key: PackageId, version: Version) -> dict:
        record = self.snapshot.release_records.get((key, version))
        return {} if record is None else {r.package: r.range for r in record.requires}

    def domain(self, key: PackageId, current: Version) -> tuple:
        """What a deployment running `current` of `key` may run after today: the versions
        (the current one first, then newer ones ascending), their release positions, their
        requirements, every package any of them requires, and their sort keys."""
        found = self._domains.get((key, current.key))
        if found is None:
            versions, positions = [current], [None]
            needs = [self.requires(key, current)]
            package = self.packages.get(key)
            if package is not None:
                for i in range(bisect_right(package.keys, current.key), len(package.keys)):
                    if i not in package.gone:
                        versions.append(package.versions[i])
                        positions.append(i)
                        needs.append(self.requires(key, versions[-1]))
            deps = tuple(sorted({dep for wanted in needs for dep in wanted}))
            keys = [v.key for v in versions]
            found = self._domains[(key, current.key)] = (versions, positions, needs, deps, keys)
        return found

    def pair(self, u: PackageId, u_now: Version, v: PackageId, v_now: Version) -> tuple:
        """Which values of two linked packages go together (0 is "stay"): for each value of
        one, the mask of the other's, both ways. Staying both is always fine."""
        found = self._pairs.get((u, u_now.key, v, v_now.key))
        if found is None:
            first, second = self.domain(u, u_now), self.domain(v, v_now)
            on_v = self._accepted(first, v, second[4])      # values of v each of u allows
            on_u = self._accepted(second, u, first[4])
            forward = [m & t for m, t in zip(masks(on_v), transposed(on_u, len(first[4])))]
            back = [m & t for m, t in zip(masks(on_u), transposed(on_v, len(second[4])))]
            forward[0] |= 1
            back[0] |= 1
            found = self._pairs[(u, u_now.key, v, v_now.key)] = (forward, back)
            self._pairs[(v, v_now.key, u, u_now.key)] = (back, forward)
        return found

    @staticmethod
    def _accepted(holder: tuple, key: PackageId, keys: list) -> list:
        """For each value of `holder`, the run of values of `key` its requirement allows: the
        values of a domain ascend, so a range holds neighbouring ones."""
        made, everything = [], (0, len(keys))
        for wanted in holder[2]:
            allowed = wanted.get(key)
            if allowed is None:
                made.append(everything)
                continue
            made.append((
                0 if allowed.introduced is None else bisect_left(keys, allowed.introduced.key),
                len(keys) if allowed.fixed is None else bisect_left(keys, allowed.fixed.key)))
        return made
