"""Shared model of a plan request: candidate upgrades and what each one changes.

Every pass here is a single bounded loop over the snapshot, so the work is bounded by the data
volume of spec §2 and the result is the same on any CPU.

State contract (read-only):
  deployments {id: {criticality, windows, packages {package: version}}}
  releases    {package: collection of version strings}
  advisories  {id: {package, ranges, severity, likelihood, published_day, exploited_day}}
  exposures   {(deployment_id, advisory_id): {fix_by, ...}}   (open ones)
"""
from __future__ import annotations

from bisect import bisect_left

EXPLOITED = 10                                   # spec §11
OVERDUE = 5                                      # spec §11
BANDS = ((90, 7), (70, 30), (40, 90), (0, 180))  # spec §9


def vkey(text: str) -> tuple[int, int, int]:
    major, minor, patch = text.split(".")
    return int(major), int(minor), int(patch)


def fix_days(severity: int) -> int:
    return next(days for floor, days in BANDS if severity >= floor)


class Package:
    """One package: its releases oldest first, and for each advisory the release indices it
    covers, as merged half-open intervals."""

    __slots__ = ("name", "versions", "index", "advisories", "_held")

    def __init__(self, name: str, releases):
        ordered = sorted((vkey(v), v) for v in releases)
        self.name = name
        self.versions = [v for _, v in ordered]
        self.index = {v: i for i, v in enumerate(self.versions)}
        self.advisories: list[tuple[str, dict, list]] = []
        self._held: dict[int, list] = {}

    def add(self, advisory_id: str, advisory: dict, keys: list) -> None:
        spans = []
        for r in advisory["ranges"]:
            lo = 0 if r["introduced"] is None else bisect_left(keys, vkey(r["introduced"]))
            hi = len(keys) if r["fixed"] is None else bisect_left(keys, vkey(r["fixed"]))
            if lo < hi:
                spans.append((lo, hi))
        spans.sort()
        merged: list[tuple[int, int]] = []
        for lo, hi in spans:
            if merged and lo <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(hi, merged[-1][1]))
            else:
                merged.append((lo, hi))
        self.advisories.append((advisory_id, advisory, merged))

    def held(self, current: int) -> list[tuple[str, dict, list, int]]:
        """(advisory id, advisory, spans, end of the span holding `current`) of the advisories
        that cover release `current`."""
        found = self._held.get(current)
        if found is None:
            found = []
            for advisory_id, advisory, spans in self.advisories:
                for lo, hi in spans:
                    if lo <= current < hi:
                        found.append((advisory_id, advisory, spans, hi))
                        break
            self._held[current] = found
        return found


def covers(spans: list, i: int) -> bool:
    return any(lo <= i < hi for lo, hi in spans)


def packages_of(state: dict) -> dict[str, Package]:
    packages = {name: Package(name, releases) for name, releases in state["releases"].items()}
    keys = {name: [vkey(v) for v in p.versions] for name, p in packages.items()}
    for advisory_id in sorted(state["advisories"]):
        advisory = state["advisories"][advisory_id]
        name = advisory["package"]
        if name in packages:
            packages[name].add(advisory_id, advisory, keys[name])
    return packages


def residuals(package: Package, weights: dict[str, float]) -> list[float]:
    """For each release, the total weight of the advisories that cover it."""
    diff = [0.0] * (len(package.versions) + 1)
    for advisory_id, _, spans in package.advisories:
        w = weights[advisory_id]
        for lo, hi in spans:
            diff[lo] += w
            diff[hi] -= w
    total, out = 0.0, []
    for i in range(len(package.versions)):
        total += diff[i]
        out.append(total)
    return out


def suffix_best(residual: list[float]) -> list[int]:
    """best[i]: the release of index >= i with the least residual, the newest among ties."""
    n = len(residual)
    best = [0] * n
    at, low = n - 1, float("inf")
    for i in range(n - 1, -1, -1):
        if residual[i] < low - 1e-9:
            low, at = residual[i], i
        best[i] = at
    return best


def open_days(windows) -> list[bool]:
    days = [False] * 7
    for w in windows:
        days[w] = True
    return days


def gap(windows, day: int) -> int:
    """Days until the deployment's next window after `day` (1..7)."""
    mask = open_days(windows)
    for k in range(1, 8):
        if mask[(day + k) % 7]:
            return k
    return 7
