"""What each write does (§§5-10).

An operation reads the state, refuses with ``ApiError`` or returns the response together with
the records that carry the change out. It never modifies the state itself.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any, Generic, NamedTuple, TypeVar

from app.domain import Acceptance, Advisory, Deployment, Freeze, Release, Scan, Settings, Upgrade
from app.errors import conflict, not_found, validation_failed
from app.models import (
    AcceptanceBody,
    AdvisoryBody,
    AmendmentBody,
    ChangeBody,
    DatedBody,
    ExploitedBody,
    FreezeBody,
    PlanBody,
    ReleaseBody,
    ResetBody,
    ScanBody,
    TokenBody,
    WithdrawalBody,
    YankBody,
    parse_ranges,
)
from app.planner import plan_day
from app.records import (
    acceptance_event,
    amendment_event,
    change_event,
    clock_record,
    deployment_record,
    flag_event,
    freeze_record,
    publication_event,
    release_record,
    scan_event,
    team_record,
    token_record,
    withdrawal_event,
)
from app.state import Caller, Clock, State
from app.storage import Record
from app.views import (
    acceptance_view,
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
    records = [clock_record(Clock())]
    for role, token in (
        ("feed", body.feed_token),
        ("scanner", body.scanner_token),
        ("ops", body.ops_token),
    ):
        records.append(token_record(token, Caller(role), current=True))
    for team in body.teams:
        records.append(team_record(team.team_id))
        records.append(token_record(team.token, Caller("team", team.team_id), current=True))
    for number, seed in enumerate(body.deployments, start=1):
        settings = Settings(0, seed.criticality, tuple(seed.windows))
        records.append(deployment_record(seed.deployment_id, seed.team_id))
        records.append(change_event(number, seed.deployment_id, settings))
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
    record = publication_event(state.event_count + 1, advisory)
    return Outcome(201, {"advisory": advisory_view(advisory)}, [record])


def check_amendment(body: AmendmentBody, advisory: Advisory) -> None:
    """The ranges must be of the advisory's ecosystem, which the body does not name."""
    if body.ranges is not None:
        try:
            parse_ranges(body.ranges, advisory.package.ecosystem)
        except ValueError as error:
            raise validation_failed(f"ranges: {error}") from None


def amend_advisory(state: State, call: Call[AmendmentBody, Advisory]) -> Outcome:
    body, advisory = call.body, call.target
    _refuse_withdrawn(advisory)
    ranges = body.ranges and parse_ranges(body.ranges, advisory.package.ecosystem)
    amended = replace(
        advisory,
        ranges=ranges or advisory.ranges,
        severity=advisory.severity if body.severity is None else body.severity,
        amended_day=body.day,
    )
    record = amendment_event(state.event_count + 1, amended)
    return Outcome(200, {"advisory": advisory_view(amended)}, [record])


def withdraw_advisory(state: State, call: Call[WithdrawalBody, Advisory]) -> Outcome:
    advisory, day = call.target, call.body.day
    _refuse_withdrawn(advisory)
    record = withdrawal_event(state.event_count + 1, advisory.advisory_id, day)
    view = advisory_view(replace(advisory, withdrawn_day=day))
    return Outcome(200, {"advisory": view}, [record])


def flag_exploited(state: State, call: Call[ExploitedBody, Advisory]) -> Outcome:
    advisory, day, since = call.target, call.body.day, call.body.since
    _refuse_withdrawn(advisory)
    if advisory.exploited_day is not None:
        raise conflict("already_exploited", "this advisory is already flagged")
    exploited_day = day if since is None else since
    if exploited_day < advisory.published_day:
        raise conflict("before_publication", "since is before the advisory was published")
    record = flag_event(state.event_count + 1, advisory.advisory_id, exploited_day, day)
    view = advisory_view(replace(advisory, exploited_day=exploited_day))
    return Outcome(200, {"advisory": view}, [record])


def _refuse_withdrawn(advisory: Advisory) -> None:
    if advisory.withdrawn_day is not None:
        raise conflict("withdrawn", "this advisory is withdrawn")


def report_scan(state: State, call: Call[ScanBody, Deployment]) -> Outcome:
    body, deployment = call.body, call.target
    packages = {p.package_id: p.parsed_version for p in body.packages}
    for package, version in packages.items():
        if state.release(package, version) is None:
            raise conflict("unknown_release", f"{package.name} has no such release")
    scan = Scan(body.day, state.event_count + 1, max(state.clock.day, body.day), packages)
    last = deployment.scans[-1] if deployment.scans else None
    latest = scan if last is None or scan.day >= last.day else last
    view = deployment_view(deployment, deployment.settings[-1], latest)
    return Outcome(200, {"deployment": view}, [scan_event(deployment, scan)])


def change_deployment(state: State, call: Call[ChangeBody, Deployment]) -> Outcome:
    body, deployment = call.body, call.target
    settings = Settings(
        day=body.day,
        criticality=deployment.criticality if body.criticality is None else body.criticality,
        windows=deployment.windows if body.windows is None else tuple(body.windows),
    )
    record = change_event(state.event_count + 1, deployment.deployment_id, settings)
    view = deployment_view(deployment, settings, deployment.last_scan_by(body.day))
    return Outcome(200, {"deployment": view}, [record])


def freeze_deployment(state: State, call: Call[FreezeBody, None]) -> Outcome:
    body = call.body
    deployment = find_visible_deployment(state, call.caller, body.deployment_id)
    freeze = Freeze(deployment.deployment_id, body.first, body.until)
    record = freeze_record(freeze, number=len(deployment.freezes))
    return Outcome(201, {"freeze": freeze_view(freeze, body.day)}, [record])


def accept_risk(state: State, call: Call[AcceptanceBody, None]) -> Outcome:
    body = call.body
    deployment = find_visible_deployment(state, call.caller, body.deployment_id)
    if body.advisory_id not in deployment.exposures:
        raise conflict("not_exposed", "the deployment has no open exposure to this advisory")
    acceptance = Acceptance(body.day, body.until)
    named = (deployment.deployment_id, body.advisory_id, acceptance)
    record = acceptance_event(state.event_count + 1, *named)
    return Outcome(201, {"acceptance": acceptance_view(*named)}, [record])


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
