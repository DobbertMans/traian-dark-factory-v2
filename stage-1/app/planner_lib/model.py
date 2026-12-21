"""What each release of a package is exposed to, built once per plan from the snapshot."""
from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence

from app.domain import FIX_DAYS, Advisory, FleetSnapshot, Version


def fix_days(severity: int) -> int:
    return next(days for floor, days in FIX_DAYS if severity >= floor)


class Package:
    """One package: its releases oldest first, and for each advisory the release indices it
    covers, as merged half-open intervals."""

    __slots__ = ("name", "versions", "advisories", "_held")

    def __init__(self, name: str, versions: Sequence[Version]):
        self.name = name
        self.versions = versions                                  # ascending
        self.advisories: list[tuple[Advisory, list]] = []
        self._held: dict[int, list] = {}

    def add(self, advisory: Advisory) -> None:
        versions = self.versions
        spans = []
        for r in advisory.ranges:
            lo = 0 if r.introduced is None else bisect_left(versions, r.introduced)
            hi = len(versions) if r.fixed is None else bisect_left(versions, r.fixed)
            if lo < hi:
                spans.append((lo, hi))
        if not spans:
            return
        spans.sort()
        merged = [spans[0]]
        for lo, hi in spans[1:]:
            if lo <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(hi, merged[-1][1]))
            else:
                merged.append((lo, hi))
        self.advisories.append((advisory, merged))

    def position(self, version: Version) -> int | None:
        i = bisect_left(self.versions, version)
        return i if i < len(self.versions) and self.versions[i] == version else None

    def held(self, current: int) -> list[tuple[Advisory, list, int]]:
        """(advisory, spans, end of the span holding `current`) of the advisories that cover
        release `current`."""
        found = self._held.get(current)
        if found is None:
            found = []
            for advisory, spans in self.advisories:
                for lo, hi in spans:
                    if lo <= current < hi:
                        found.append((advisory, spans, hi))
                        break
            self._held[current] = found
        return found


def covers(spans: list, i: int) -> bool:
    return any(lo <= i < hi for lo, hi in spans)


def packages_of(snapshot: FleetSnapshot) -> dict[str, Package]:
    packages = {}
    for name, versions in snapshot.releases.items():
        package = packages[name] = Package(name, versions)
        for advisory in snapshot.advisories_by_package.get(name, {}).values():
            package.add(advisory)
    return packages


def residuals(package: Package, weights: dict[str, int]) -> list[int]:
    """For each release, the total weight of the advisories that cover it."""
    diff = [0] * (len(package.versions) + 1)
    for advisory, spans in package.advisories:
        w = weights[advisory.advisory_id]
        for lo, hi in spans:
            diff[lo] += w
            diff[hi] -= w
    total, out = 0, []
    for i in range(len(package.versions)):
        total += diff[i]
        out.append(total)
    return out


def suffix_best(residual: list[int]) -> list[int]:
    """best[i]: the release of index >= i with the least residual, the newest among ties."""
    n = len(residual)
    best = [0] * n
    at, low = n - 1, None
    for i in range(n - 1, -1, -1):
        if low is None or residual[i] < low:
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
