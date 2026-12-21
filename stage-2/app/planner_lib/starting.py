"""The starting policy of spec §14: the scoring baseline, and the planner's fallback."""
from __future__ import annotations

from app.domain import FleetSnapshot, Upgrade, exposure_weight


def starting_plan(snapshot: FleetSnapshot, day: int, slots: int) -> list[Upgrade]:
    ranked = []
    for deployment in snapshot.deployments.values():
        if not deployment.in_window(day):
            continue
        for exposure in deployment.exposures.values():
            advisory = snapshot.advisories[exposure.advisory_id]
            running = deployment.packages[advisory.package]
            fix = next((v for v in snapshot.releases.get(advisory.package, ())
                        if v > running and not advisory.affects(v)), None)
            if fix is not None:
                weight = exposure_weight(deployment.criticality, advisory, exposure.fix_by, day)
                ranked.append((-weight, deployment.deployment_id, advisory.advisory_id,
                               advisory.package, fix))
    ranked.sort()
    chosen: dict[tuple[str, str], Upgrade] = {}
    for _, deployment_id, _, package, version in ranked:
        if len(chosen) >= slots:
            break
        chosen.setdefault((deployment_id, package), Upgrade(deployment_id, package, version))
    return list(chosen.values())
