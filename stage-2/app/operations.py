"""What each write does (§§5-10).

An operation reads the state, refuses with ``ApiError`` or returns the response together with
the records that carry the change out. It never modifies the state itself.
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from typing import Any, NamedTuple

from app.domain import (
    Advisory,
    Deployment,
    Exposure,
    Upgrade,
    Version,
    parse_version,
)
from app.errors import conflict, not_found
from app.models import (
    AdvisoryBody,
    ChangeBody,
    ExploitedBody,
    PlanBody,
    ReleaseBody,
    ResetBody,
    ScanBody,
    TokenBody,
)
from app.planner import plan_day
from app.state import (
    Caller,
    State,
    clock_record,
    closed_exposure_record,
    deployment_record,
    exposure_record,
    team_record,
    token_record,
)
from app.storage import Record
from app.views import advisory_view, deployment_view, upgrade_view


class Outcome(NamedTuple):
    status: int
    payload: dict[str, Any]
    records: list[Record]


def find_deployment(state: State, deployment_id: str) -> Deployment:
    deployment = state.deployments.get(deployment_id)
    if deployment is None:
        raise not_found("unknown deployment")
    return deployment


def find_advisory(state: State, advisory_id: str) -> Advisory:
    advisory = state.advisories.get(advisory_id)
    if advisory is None:
        raise not_found("unknown advisory")
    return advisory


def initial_records(body: ResetBody) -> list[Record]:
    """The complete state after a reset."""
    records = [clock_record(0)]
    for role, token in (
        ("feed", body.feed_token),
        ("scanner", body.scanner_token),
        ("ops", body.ops_token),
    ):
        records.append(token_record(token, Caller(role), current=True))
    for team in body.teams:
        records.append(team_record(team.team_id))
        records.append(token_record(team.token, Caller("team", team.team_id), current=True))
    for seed in body.deployments:
        deployment = Deployment(
            deployment_id=seed.deployment_id,
            team_id=seed.team_id,
            criticality=seed.criticality,
            windows=tuple(seed.windows),
            packages={},
            last_scan_day=None,
        )
        records.append(deployment_record(deployment))
    return records


def give_token(state: State, body: TokenBody, _target: None) -> Outcome:
    if body.team_id is None:
        caller, named = Caller(body.role), {"role": body.role}
    else:
        caller, named = Caller("team", body.team_id), {"team_id": body.team_id}
        if body.team_id not in state.teams:
            raise not_found("unknown team")
    if body.token in state.known_tokens:
        raise conflict("token_taken", "a caller holds or has held this token")
    records = [
        token_record(state.current_token(caller), caller, current=False),
        token_record(body.token, caller, current=True),
    ]
    return Outcome(200, {"token": {**named, "day": body.day}}, records)


def publish_release(state: State, body: ReleaseBody, _target: None) -> Outcome:
    if state.is_released(body.package, parse_version(body.version)):
        raise conflict("already_released", "this version is already released")
    release = {"package": body.package, "version": body.version, "day": body.day}
    record = Record("release", f"{body.package}/{body.version}", release)
    return Outcome(201, {"release": release}, [record])


def publish_advisory(state: State, body: AdvisoryBody, _target: None) -> Outcome:
    if body.advisory_id in state.advisories:
        raise conflict("already_exists", "this advisory is already published")
    advisory = Advisory(
        advisory_id=body.advisory_id,
        package=body.package,
        ranges=tuple(r.to_domain() for r in body.ranges),
        severity=body.severity,
        likelihood=body.likelihood,
        published_day=body.day,
        exploited_day=None,
    )
    records = [_advisory_record(advisory)]
    for deployment in state.deployments.values():
        version = deployment.packages.get(advisory.package)
        if version is not None and advisory.affects(version):
            records.append(_opened(deployment, advisory, body.day))
    return Outcome(201, {"advisory": advisory_view(advisory)}, records)


def flag_exploited(state: State, body: ExploitedBody, advisory: Advisory) -> Outcome:
    if advisory.exploited_day is not None:
        raise conflict("already_exploited", "this advisory is already flagged")
    flagged = replace(advisory, exploited_day=body.day)
    return Outcome(200, {"advisory": advisory_view(flagged)}, [_advisory_record(flagged)])


def report_scan(state: State, body: ScanBody, deployment: Deployment) -> Outcome:
    packages = {p.package: parse_version(p.version) for p in body.packages}
    for package, version in packages.items():
        if not state.is_released(package, version):
            raise conflict("unknown_release", f"{package} has no such release")
    scanned = replace(deployment, packages=packages, last_scan_day=body.day)
    records = [deployment_record(scanned), *_exposure_changes(state, deployment, packages, body.day)]
    return Outcome(200, {"deployment": deployment_view(scanned)}, records)


def change_deployment(state: State, body: ChangeBody, deployment: Deployment) -> Outcome:
    changed = replace(
        deployment,
        criticality=deployment.criticality if body.criticality is None else body.criticality,
        windows=deployment.windows if body.windows is None else tuple(body.windows),
    )
    return Outcome(200, {"deployment": deployment_view(changed)}, [deployment_record(changed)])


def make_plan(state: State, body: PlanBody, _target: None) -> Outcome:
    if body.day in state.plans:
        raise conflict("already_planned", "this day already has a plan")
    upgrades: list[Upgrade] = plan_day(state.snapshot(), body.day, body.slots)
    plan = {
        "day": body.day,
        "slots": body.slots,
        "upgrades": [upgrade_view(upgrade) for upgrade in upgrades],
    }
    return Outcome(201, {"plan": plan}, [Record("plan", str(body.day), plan)])


def _advisory_record(advisory: Advisory) -> Record:
    return Record("advisory", advisory.advisory_id, advisory_view(advisory))


def _opened(deployment: Deployment, advisory: Advisory, day: int) -> Record:
    exposure = Exposure(
        deployment.deployment_id, advisory.advisory_id, opened_day=day, fix_by=advisory.fix_by(day)
    )
    return exposure_record(exposure)


def _exposure_changes(
    state: State, deployment: Deployment, packages: dict[str, Version], day: int
) -> Iterator[Record]:
    """Close the exposures that stop holding with ``packages`` and open those that start."""
    for exposure in deployment.exposures.values():
        advisory = state.advisories[exposure.advisory_id]
        version = packages.get(advisory.package)
        if version is None or not advisory.affects(version):
            yield closed_exposure_record(exposure)
    for package, version in packages.items():
        for advisory in state.advisories_by_package.get(package, {}).values():
            if advisory.advisory_id not in deployment.exposures and advisory.affects(version):
                yield _opened(deployment, advisory, day)
