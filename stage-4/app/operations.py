"""What each write does (§§5-10).

An operation reads the state, refuses with ``ApiError`` or returns the response together with
the records that carry the change out. It never modifies the state itself.
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from typing import Any, Generic, NamedTuple, TypeVar

from app.domain import (
    Advisory,
    Deployment,
    Exposure,
    Freeze,
    PackageId,
    Release,
    Scan,
    Settings,
    Upgrade,
)
from app.errors import conflict, not_found
from app.models import (
    AdvisoryBody,
    ChangeBody,
    DatedBody,
    ExploitedBody,
    FreezeBody,
    PlanBody,
    ReleaseBody,
    ResetBody,
    ScanBody,
    TokenBody,
    YankBody,
)
from app.planner import plan_day
from app.state import (
    Caller,
    State,
    advisory_record,
    change_record,
    clock_record,
    closed_exposure_record,
    deployment_record,
    exposure_record,
    freeze_record,
    release_record,
    scan_record,
    team_record,
    token_record,
)
from app.storage import Record
from app.versions import Version
from app.views import (
    advisory_view,
    deployment_view,
    freeze_view,
    package_version_view,
    release_view,
    upgrade_view,
)


AnyBody = TypeVar("AnyBody", bound=DatedBody)
Target = TypeVar("Target")


class Call(NamedTuple, Generic[AnyBody, Target]):
    """A checked request: who makes it, its body and what its path names, if anything."""

    caller: Caller
    body: AnyBody
    target: Target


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


def find_visible_deployment(state: State, caller: Caller, deployment_id: str) -> Deployment:
    """Another team's deployment is as unknown to a team as one that does not exist (§5)."""
    deployment = find_deployment(state, deployment_id)
    if caller.role == "team" and deployment.team_id != caller.team_id:
        raise not_found("unknown deployment")
    return deployment


def initial_records(body: ResetBody) -> list[Record]:
    """The complete state after a reset."""
    records = [clock_record(0, history_start=0)]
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
        settings = Settings(0, seed.criticality, tuple(seed.windows))
        records.append(deployment_record(seed.deployment_id, seed.team_id))
        records.append(change_record(seed.deployment_id, settings, number=0))
    return records


def give_token(state: State, call: Call[TokenBody, None]) -> Outcome:
    body = call.body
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


def publish_release(state: State, call: Call[ReleaseBody, None]) -> Outcome:
    body = call.body
    release = Release(
        body.package_id, body.parsed_version, body.day, yanked_day=None, requires=body.parsed_requires
    )
    if state.release(release.package, release.version) is not None:
        raise conflict("already_released", "this version is already released")
    return Outcome(201, {"release": release_view(release)}, [release_record(release)])


def yank_release(state: State, call: Call[YankBody, None]) -> Outcome:
    body = call.body
    release = state.release(body.package_id, body.parsed_version)
    if release is None:
        raise conflict("unknown_release", "this version is not released")
    if release.yanked_day is not None:
        raise conflict("already_yanked", "this release is already yanked")
    view = {**package_version_view(release.package, release.version), "day": body.day}
    return Outcome(200, {"yank": view}, [release_record(replace(release, yanked_day=body.day))])


def publish_advisory(state: State, call: Call[AdvisoryBody, None]) -> Outcome:
    body = call.body
    if body.advisory_id in state.advisories:
        raise conflict("already_exists", "this advisory is already published")
    advisory = Advisory(
        advisory_id=body.advisory_id,
        package=body.package_id,
        ranges=body.parsed_ranges,
        severity=body.severity,
        likelihood=body.likelihood,
        published_day=body.day,
        exploited_day=None,
    )
    records = [advisory_record(advisory)]
    for deployment in state.deployments.values():
        version = deployment.packages.get(advisory.package)
        if version is not None and advisory.affects(version):
            records.append(_opened(deployment, advisory, body.day))
    return Outcome(201, {"advisory": advisory_view(advisory)}, records)


def flag_exploited(_state: State, call: Call[ExploitedBody, Advisory]) -> Outcome:
    advisory = call.target
    if advisory.exploited_day is not None:
        raise conflict("already_exploited", "this advisory is already flagged")
    flagged = replace(advisory, exploited_day=call.body.day)
    return Outcome(200, {"advisory": advisory_view(flagged)}, [advisory_record(flagged)])


def report_scan(state: State, call: Call[ScanBody, Deployment]) -> Outcome:
    body, deployment = call.body, call.target
    packages = {p.package_id: p.parsed_version for p in body.packages}
    for package, version in packages.items():
        if state.release(package, version) is None:
            raise conflict("unknown_release", f"{package.name} has no such release")
    scan = Scan(body.day, packages)
    closed = list(_closed_by(state, deployment, packages))
    records = [
        scan_record(deployment, scan, closed),
        *map(closed_exposure_record, closed),
        *_opened_by(state, deployment, packages, body.day),
    ]
    view = deployment_view(deployment, deployment.settings[-1], scan)
    return Outcome(200, {"deployment": view}, records)


def change_deployment(_state: State, call: Call[ChangeBody, Deployment]) -> Outcome:
    body, deployment = call.body, call.target
    settings = Settings(
        day=body.day,
        criticality=deployment.criticality if body.criticality is None else body.criticality,
        windows=deployment.windows if body.windows is None else tuple(body.windows),
    )
    record = change_record(deployment.deployment_id, settings, number=len(deployment.settings))
    view = deployment_view(deployment, settings, deployment.scan_on(body.day))
    return Outcome(200, {"deployment": view}, [record])


def freeze_deployment(state: State, call: Call[FreezeBody, None]) -> Outcome:
    body = call.body
    deployment = find_visible_deployment(state, call.caller, body.deployment_id)
    freeze = Freeze(deployment.deployment_id, body.first, body.until)
    record = freeze_record(freeze, number=len(deployment.freezes))
    return Outcome(201, {"freeze": freeze_view(freeze, body.day)}, [record])


def make_plan(state: State, call: Call[PlanBody, None]) -> Outcome:
    body = call.body
    if body.day in state.plans:
        raise conflict("already_planned", "this day already has a plan")
    upgrades: list[Upgrade] = plan_day(state.snapshot(), body.day, body.slots)
    plan = {
        "day": body.day,
        "slots": body.slots,
        "upgrades": [upgrade_view(upgrade) for upgrade in upgrades],
    }
    return Outcome(201, {"plan": plan}, [Record("plan", str(body.day), plan)])


def _opened(deployment: Deployment, advisory: Advisory, day: int) -> Record:
    exposure = Exposure(
        deployment.deployment_id, advisory.advisory_id, opened_day=day, fix_by=advisory.fix_by(day)
    )
    return exposure_record(exposure)


def _closed_by(
    state: State, deployment: Deployment, packages: dict[PackageId, Version]
) -> Iterator[Exposure]:
    """The open exposures that stop holding when the deployment runs ``packages``."""
    for exposure in deployment.exposures.values():
        advisory = state.advisories[exposure.advisory_id]
        version = packages.get(advisory.package)
        if version is None or not advisory.affects(version):
            yield exposure


def _opened_by(
    state: State, deployment: Deployment, packages: dict[PackageId, Version], day: int
) -> Iterator[Record]:
    """The exposures that start to hold when the deployment runs ``packages``."""
    for package, version in packages.items():
        for advisory in state.advisories_by_package.get(package, {}).values():
            if advisory.advisory_id not in deployment.exposures and advisory.affects(version):
                yield _opened(deployment, advisory, day)
