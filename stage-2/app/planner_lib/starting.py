"""The starting policy of §14, with the slots, yanks and freezes of stage 2."""
from __future__ import annotations

from collections.abc import Iterable

from app.domain import Advisory, FleetSnapshot, Upgrade, exposure_weight
from app.versions import Version


def starting_plan(snapshot: FleetSnapshot, day: int, slots: int) -> list[Upgrade]:
    """Take the ranked fixes in order, each that still fits: a fix that shares a slot already
    taken fits even when no slot is left."""
    chosen: dict[tuple[str, object], Upgrade] = {}
    taken: set[tuple[object, ...]] = set()
    for upgrade in _ranked_fixes(snapshot, day):
        target = (upgrade.deployment_id, upgrade.package)
        if target not in chosen and (upgrade.slot in taken or len(taken) < slots):
            chosen[target] = upgrade
            taken.add(upgrade.slot)
    return list(chosen.values())


def _ranked_fixes(snapshot: FleetSnapshot, day: int) -> Iterable[Upgrade]:
    """The oldest fix of each closable exposure, heaviest exposure first."""
    ranked = []
    for deployment in snapshot.deployments.values():
        if not deployment.can_upgrade_on(day):
            continue
        for exposure in deployment.exposures.values():
            advisory = snapshot.advisories[exposure.advisory_id]
            fix = _oldest_fix(snapshot, advisory, deployment.packages[advisory.package])
            if fix is not None:
                weight = exposure_weight(deployment.criticality, advisory, exposure.fix_by, day)
                rank = (-weight, deployment.deployment_id, advisory.advisory_id)
                ranked.append((rank, Upgrade(deployment.deployment_id, advisory.package, fix)))
    ranked.sort(key=lambda entry: entry[0])
    return (upgrade for _, upgrade in ranked)


def _oldest_fix(snapshot: FleetSnapshot, advisory: Advisory, running: Version) -> Version | None:
    versions = snapshot.installable[advisory.package]
    return next((v for v in versions if v > running and not advisory.affects(v)), None)
