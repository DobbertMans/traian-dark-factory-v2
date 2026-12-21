"""The starting policy: §14 with the shared slots, yanks and freezes of stage 2."""
from __future__ import annotations

from collections.abc import Iterator

from app.domain import Advisory, Deployment, FleetSnapshot, Upgrade, exposure_weight


def starting_plan(snapshot: FleetSnapshot, day: int, slots: int) -> list[Upgrade]:
    """Walk the exposures, heaviest first, adding the oldest fix that still fits the slots."""
    chosen: dict[tuple[str, object], Upgrade] = {}
    taken: set[tuple[object, ...]] = set()
    for deployment, advisory in _ranked_exposures(snapshot, day):
        target = (deployment.deployment_id, advisory.package)
        if target in chosen:
            continue
        for upgrade in _fixes(snapshot, deployment, advisory):
            if len(taken) < slots or upgrade.slot in taken:
                chosen[target] = upgrade
                taken.add(upgrade.slot)
                break
    return list(chosen.values())


def _ranked_exposures(snapshot: FleetSnapshot, day: int) -> list[tuple[Deployment, Advisory]]:
    ranked = []
    for deployment in snapshot.deployments.values():
        if not deployment.can_upgrade_on(day):
            continue
        for exposure in deployment.exposures.values():
            advisory = snapshot.advisories[exposure.advisory_id]
            weight = exposure_weight(deployment.criticality, advisory, exposure.fix_by, day)
            rank = (-weight, deployment.deployment_id, advisory.advisory_id)
            ranked.append((rank, (deployment, advisory)))
    ranked.sort(key=lambda entry: entry[0])
    return [exposed for _, exposed in ranked]


def _fixes(snapshot: FleetSnapshot, deployment: Deployment, advisory: Advisory) -> Iterator[Upgrade]:
    """Upgrades that close the exposure, oldest version first."""
    running = deployment.packages[advisory.package]
    for version in snapshot.installable[advisory.package]:
        if version > running and not advisory.affects(version):
            yield Upgrade(deployment.deployment_id, advisory.package, version)
