"""The HTTP endpoints. Handlers only translate between HTTP and the service."""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from fastapi import APIRouter, Request, Response

from app import operations as ops
from app.domain import Exposure, Reading
from app.errors import validation_failed
from app.models import (
    ID_PATTERN,
    AcceptanceBody,
    AdvisoryBody,
    AmendmentBody,
    ChangeBody,
    ExploitedBody,
    FreezeBody,
    PlanBody,
    ReleaseBody,
    ScanBody,
    TokenBody,
    WithdrawalBody,
    YankBody,
)
from app.operations import find_advisory, find_deployment, find_visible_deployment
from app.service import Action, Service, WriteRequest, authenticate, require_role
from app.state import Caller, State
from app.storage import encode_json
from app.versions import ECOSYSTEMS
from app.views import advisory_view, deployment_view, exposure_view

DEFAULT_LIMIT = 100
MAX_LIMIT = 500
LATE_SCAN_DAYS = 14

GIVE_TOKEN = Action(("ops",), TokenBody, ops.give_token)
PUBLISH_RELEASE = Action(("feed",), ReleaseBody, ops.publish_release)
YANK_RELEASE = Action(("feed",), YankBody, ops.yank_release)
PUBLISH_ADVISORY = Action(("feed",), AdvisoryBody, ops.publish_advisory)
FLAG_EXPLOITED = Action(("feed",), ExploitedBody, ops.flag_exploited, find_advisory)
AMEND_ADVISORY = Action(
    ("feed",), AmendmentBody, ops.amend_advisory, find_advisory, check=ops.check_amendment
)
WITHDRAW_ADVISORY = Action(("feed",), WithdrawalBody, ops.withdraw_advisory, find_advisory)
REPORT_SCAN = Action(
    ("scanner",), ScanBody, ops.report_scan, find_deployment, late_days=LATE_SCAN_DAYS
)
CHANGE_DEPLOYMENT = Action(("ops",), ChangeBody, ops.change_deployment, find_deployment)
FREEZE_DEPLOYMENT = Action(("team", "ops"), FreezeBody, ops.freeze_deployment)
ACCEPT_RISK = Action(("team", "ops"), AcceptanceBody, ops.accept_risk)
MAKE_PLAN = Action(("ops",), PlanBody, ops.make_plan)

router = APIRouter()


def json_response(text: str, status: int = 200) -> Response:
    return Response(text, status_code=status, media_type="application/json")


def _service(request: Request) -> Service:
    return request.app.state.service


def _bearer_token(request: Request) -> str | None:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    try:
        return token.encode("latin-1").decode("utf-8")  # headers arrive decoded as Latin-1
    except UnicodeDecodeError:
        return token


async def _write(request: Request, action: Action, target_id: str | None = None) -> Response:
    completed = await _service(request).write(
        WriteRequest(
            action=action,
            path=request.url.path,
            target_id=target_id,
            token=_bearer_token(request),
            key=request.headers.get("idempotency-key"),
            raw_body=await request.body(),
        )
    )
    return json_response(completed.body, completed.status)


def _reader(request: Request, *roles: str) -> tuple[State, Caller]:
    state = _service(request).state
    caller = authenticate(state, _bearer_token(request))
    require_role(caller, *roles)
    return state, caller


# Service and state transfer


@router.get("/health")
async def health() -> Response:
    return json_response('{"status":"ok"}')


@router.post("/_test/reset")
async def reset(request: Request) -> Response:
    await _service(request).reset(await request.body())
    return Response(status_code=204)


@router.get("/_test/export")
async def export_state(request: Request) -> Response:
    return json_response(await _service(request).export_document())


@router.post("/_test/import")
async def import_state(request: Request) -> Response:
    await _service(request).import_document(await request.body())
    return Response(status_code=204)


# Writes


@router.post("/tokens")
async def give_token(request: Request) -> Response:
    return await _write(request, GIVE_TOKEN)


@router.post("/releases")
async def publish_release(request: Request) -> Response:
    return await _write(request, PUBLISH_RELEASE)


@router.post("/yanks")
async def yank_release(request: Request) -> Response:
    return await _write(request, YANK_RELEASE)


@router.post("/advisories")
async def publish_advisory(request: Request) -> Response:
    return await _write(request, PUBLISH_ADVISORY)


@router.post("/advisories/{advisory_id}/exploited")
async def flag_exploited(request: Request, advisory_id: str) -> Response:
    return await _write(request, FLAG_EXPLOITED, advisory_id)


@router.post("/advisories/{advisory_id}/amendments")
async def amend_advisory(request: Request, advisory_id: str) -> Response:
    return await _write(request, AMEND_ADVISORY, advisory_id)


@router.post("/advisories/{advisory_id}/withdrawal")
async def withdraw_advisory(request: Request, advisory_id: str) -> Response:
    return await _write(request, WITHDRAW_ADVISORY, advisory_id)


@router.post("/deployments/{deployment_id}/scans")
async def report_scan(request: Request, deployment_id: str) -> Response:
    return await _write(request, REPORT_SCAN, deployment_id)


@router.post("/deployments/{deployment_id}/changes")
async def change_deployment(request: Request, deployment_id: str) -> Response:
    return await _write(request, CHANGE_DEPLOYMENT, deployment_id)


@router.post("/freezes")
async def freeze_deployment(request: Request) -> Response:
    return await _write(request, FREEZE_DEPLOYMENT)


@router.post("/acceptances")
async def accept_risk(request: Request) -> Response:
    return await _write(request, ACCEPT_RISK)


@router.post("/plans")
async def make_plan(request: Request) -> Response:
    return await _write(request, MAKE_PLAN)


# Reads


@router.get("/advisories/{advisory_id}")
async def get_advisory(request: Request, advisory_id: str) -> Response:
    state, _ = _reader(request, "ops")
    advisory = find_advisory(state, advisory_id)
    return json_response(encode_json({"advisory": advisory_view(advisory)}))


@router.get("/deployments/{deployment_id}")
async def get_deployment(request: Request, deployment_id: str) -> Response:
    state, caller = _reader(request, "team", "ops")
    deployment = find_visible_deployment(state, caller, deployment_id)
    day = _parse_as_of(state, request.query_params.get("as_of"))
    view = deployment_view(deployment, deployment.settings_on(day), deployment.last_scan_by(day))
    return json_response(encode_json({"deployment": view}))


@router.get("/exposures")
async def list_exposures(request: Request) -> Response:
    state, caller = _reader(request, "team", "ops")
    limit = _parse_limit(request.query_params.get("limit"))
    after = _parse_after(request.query_params.get("after"))
    reading = _parse_reading(state, request)
    ecosystem = _parse_ecosystem(request.query_params.get("ecosystem"))
    deployment_id = request.query_params.get("deployment_id")
    if deployment_id is None:
        deployment_ids = state.deployment_ids(caller.team_id)
    else:
        deployment_ids = [find_visible_deployment(state, caller, deployment_id).deployment_id]
    exposures = state.exposures_after(deployment_ids, after, reading)
    if ecosystem is not None:
        exposures = (e for e in exposures if e.advisory.package.ecosystem == ecosystem)
    return json_response(encode_json(_exposure_page(state, exposures, limit, reading)))


@router.get("/summary")
async def get_summary(request: Request) -> Response:
    state, _ = _reader(request, "ops")
    reading = _parse_reading(state, request)
    return json_response(encode_json(state.summary(reading)._asdict()))


def _exposure_page(
    state: State, exposures: Iterable[Exposure], limit: int, reading: Reading
) -> dict[str, Any]:
    page: list[dict[str, Any]] = []
    for exposure in exposures:
        if len(page) == limit:
            return {"exposures": page, "has_more": True}
        page.append(_exposure_on(state, exposure, reading))
    return {"exposures": page, "has_more": False}


def _exposure_on(state: State, exposure: Exposure, reading: Reading) -> dict[str, Any]:
    deployment = state.deployments[exposure.deployment_id]
    scan = deployment.scan_on(reading)
    accepted_until = deployment.accepted_until(exposure.advisory_id, reading.day)
    return exposure_view(exposure, scan, state.via(scan), accepted_until, reading)


def _parse_limit(text: str | None) -> int:
    if text is None:
        return DEFAULT_LIMIT
    if not re.fullmatch(r"[0-9]{1,9}", text) or not 1 <= int(text) <= MAX_LIMIT:
        raise validation_failed(f"limit must be an integer from 1 to {MAX_LIMIT}")
    return int(text)


def _parse_reading(state: State, request: Request) -> Reading:
    """What ``as_of`` and ``known`` ask for; without them, the present."""
    as_of, known = request.query_params.get("as_of"), request.query_params.get("known")
    day = _parse_as_of(state, as_of)
    if known is None:
        return Reading(day, state.clock.day)
    if as_of is None:
        raise validation_failed("known needs as_of")
    return Reading(day, _parse_day("known", known, max(day, state.clock.sealed_day), state.clock.day))


def _parse_as_of(state: State, text: str | None) -> int:
    """The day to read: the highest accepted one, or an earlier one the state goes back to."""
    if text is None:
        return state.clock.day
    return _parse_day("as_of", text, state.clock.history_start, state.clock.day)


def _parse_day(name: str, text: str, first: int, last: int) -> int:
    if not re.fullmatch(r"[0-9]{1,4000}", text) or not first <= int(text) <= last:
        raise validation_failed(f"{name} must be a day from {first} to {last}")
    return int(text)


def _parse_ecosystem(text: str | None) -> str | None:
    if text is not None and text not in ECOSYSTEMS:
        raise validation_failed(f"ecosystem must be one of {', '.join(ECOSYSTEMS)}")
    return text


def _parse_after(text: str | None) -> tuple[str, str] | None:
    if text is None:
        return None
    ids = text.split("/")
    if len(ids) != 2 or not all(re.fullmatch(ID_PATTERN[1:-1], part) for part in ids):
        raise validation_failed("after must be <deployment_id>/<advisory_id>")
    return ids[0], ids[1]
