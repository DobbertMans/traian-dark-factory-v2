"""What each release of a package is exposed to, built once per plan from the snapshot."""
from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterator, Sequence

from app.domain import FIX_DAYS, Advisory, FleetSnapshot, PackageId
from app.versions import Version


def fix_days(severity: int) -> int:
    return next(days for floor, days in FIX_DAYS if severity >= floor)


def bits(mask: int) -> Iterator[int]:
    """The positions of a mask's set bits, lowest first."""
    while mask:
        low = mask & -mask
        yield low.bit_length() - 1
        mask ^= low


class Package:
    """One package: its releases oldest first, which of them are yanked, and for each advisory
    the release positions it covers, as merged half-open intervals."""

    __slots__ = ("key", "versions", "keys", "gone", "advisories")

    def __init__(self, key: PackageId, versions: Sequence[Version],
                 installable: Sequence[Version]):
        self.key = key
        self.versions = versions                                  # ascending
        self.keys = [v.key for v in versions]
        allowed = {v.key for v in installable}
        self.gone = {i for i, k in enumerate(self.keys) if k not in allowed}
        self.advisories: list[tuple[Advisory, list]] = []

    def add(self, advisory: Advisory) -> None:
        keys = self.keys
        spans = []
        for r in advisory.ranges:
            lo = 0 if r.introduced is None else bisect_left(keys, r.introduced.key)
            hi = len(keys) if r.fixed is None else bisect_left(keys, r.fixed.key)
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
        """The position of the release that is the same version as `version`."""
        i = bisect_left(self.keys, version.key)
        return i if i < len(self.keys) and self.keys[i] == version.key else None


def packages_of(snapshot: FleetSnapshot) -> dict[PackageId, Package]:
    packages = {}
    for key, versions in snapshot.releases.items():
        package = packages[key] = Package(key, versions, snapshot.installable.get(key, ()))
        for advisory in snapshot.advisories_by_package.get(key, {}).values():
            package.add(advisory)
    return packages
