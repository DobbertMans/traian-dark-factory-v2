"""Which top-level packages bring a package in (stage 3, "Top-level packages")."""
from __future__ import annotations

from collections.abc import Mapping

from app.domain import PackageId, Release
from app.versions import Version

Via = Mapping[PackageId, tuple[str, ...]]


def via_of(
    packages: Mapping[PackageId, Version], releases: Mapping[tuple[PackageId, Version], Release]
) -> Via:
    """For each running package, the names of the top-level packages that reach it, in order."""
    required = {
        package: [
            requirement.package
            for requirement in releases[package, version].requires
            if requirement.package in packages
        ]
        for package, version in packages.items()
    }
    not_top_level = {package for needed in required.values() for package in needed}
    via: dict[PackageId, list[str]] = {package: [] for package in packages}
    for top_level in sorted(packages.keys() - not_top_level):
        for package in _reached_from(top_level, required):
            via[package].append(top_level.name)
    return {package: tuple(names) for package, names in via.items()}


def _reached_from(start: PackageId, required: Mapping[PackageId, list[PackageId]]) -> set[PackageId]:
    reached = {start}
    waiting = [start]
    while waiting:
        for package in required[waiting.pop()]:
            if package not in reached:
                reached.add(package)
                waiting.append(package)
    return reached
