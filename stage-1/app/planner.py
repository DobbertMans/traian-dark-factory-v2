"""Choosing a day's upgrades: the starting policy of §14.

Contract: ``plan_day(state_snapshot, day, slots)`` returns the plan's upgrades. It satisfies
rules 3 and 4 of §1, does not modify the snapshot and is a pure function of its arguments.
"""
from __future__ import annotations

from app.domain import Advisory, FleetSnapshot, Upgrade, Version, exposure_weight


def plan_day(state_snapshot: FleetSnapshot, day: int, slots: int) -> list[Upgrade]:
    chosen: dict[tuple[str, str], Upgrade] = {}
    for deployment_id, package, version in _ranked_fixes(state_snapshot, day):
        if len(chosen) == slots:
            break
        chosen.setdefault((deployment_id, package), Upgrade(deployment_id, package, version))
    return list(chosen.values())


def _ranked_fixes(snapshot: FleetSnapshot, day: int) -> list[tuple[str, str, Version]]:
    """(deployment, package, fixing version) per closable exposure, heaviest first."""
    ranked = []
    for deployment in snapshot.deployments.values():
        if not deployment.in_window(day):
            continue
        for exposure in deployment.exposures.values():
            advisory = snapshot.advisories[exposure.advisory_id]
            running = deployment.packages[advisory.package]
            fix = _oldest_fix(snapshot, advisory, running)
            if fix is not None:
                weight = exposure_weight(deployment.criticality, advisory, exposure.fix_by, day)
                key = (-weight, deployment.deployment_id, advisory.advisory_id)
                ranked.append((key, (deployment.deployment_id, advisory.package, fix)))
    ranked.sort()
    return [fix for _, fix in ranked]


def _oldest_fix(snapshot: FleetSnapshot, advisory: Advisory, running: Version) -> Version | None:
    newer = (v for v in snapshot.releases[advisory.package] if v > running)
    return next((v for v in newer if not advisory.affects(v)), None)
