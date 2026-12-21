"""The running service: durable store, in-memory state and the one path every write takes.

Reads use ``service.state`` directly on the event loop and never wait for a write. Writes are
serialised by a lock. Each is decided and committed on a worker thread, then applied to the
state in one step on the event loop, so a read sees all of a write or none of it, and never
one that is not yet durable.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, NamedTuple

from app.errors import ApiError, conflict, validation_failed
from app.models import DatedBody, ResetBody, parse_json, validate_body
from app.operations import Outcome, initial_records
from app.state import Caller, CompletedResponse, State, clock_record, response_record
from app.storage import KINDS, Record, Store, StoredRow, decode_rows, encode_json

EXPORT_FORMAT = "exposure-export-1"
MAX_KEY_LENGTH = 200


@dataclass(frozen=True, slots=True)
class Action:
    """One kind of write: who may do it, what its path names and what it does."""

    role: str
    body: type[DatedBody]
    run: Callable[[State, Any, Any], Outcome]
    find: Callable[[State, str], Any] | None = None


@dataclass(frozen=True, slots=True)
class WriteRequest:
    action: Action
    path: str
    target_id: str | None
    token: str | None
    key: str | None
    raw_body: bytes


class Decision(NamedTuple):
    response: CompletedResponse
    records: list[Record]


class Service:
    def __init__(self, store: Store) -> None:
        self._store = store
        self._write_lock = asyncio.Lock()
        self.state = State(decode_rows(store.rows()))

    def close(self) -> None:
        self._store.close()

    async def write(self, request: WriteRequest) -> CompletedResponse:
        async with self._write_lock:
            decision = await asyncio.to_thread(self._decide_and_commit, request)
            self.state.apply(decision.records)
        return decision.response

    async def reset(self, raw_body: bytes) -> None:
        body = await asyncio.to_thread(lambda: validate_body(ResetBody, parse_json(raw_body)))
        await self._replace_state(initial_records(body))

    async def import_document(self, raw_body: bytes) -> None:
        await self._replace_state(await asyncio.to_thread(_read_export, raw_body))

    async def export_document(self) -> str:
        return await asyncio.to_thread(lambda: _write_export(self._store.rows()))

    async def _replace_state(self, records: list[Record]) -> None:
        async with self._write_lock:
            self.state = await asyncio.to_thread(self._commit_replacement, records)

    def _commit_replacement(self, records: list[Record]) -> State:
        try:
            state = State(records)
        except (KeyError, TypeError, ValueError, AttributeError):
            raise validation_failed("the document is not an export of this service") from None
        self._store.replace_all(records)
        return state

    def _decide_and_commit(self, request: WriteRequest) -> Decision:
        decision = decide(self.state, request)
        if decision.records:
            self._store.commit(decision.records)
        return decision


def authenticate(state: State, token: str | None) -> Caller:
    caller = None if token is None else state.callers.get(token)
    if caller is None:
        raise ApiError(401, "unauthenticated", "a known bearer token is required")
    return caller


def require_role(caller: Caller, *roles: str) -> None:
    if caller.role not in roles:
        raise ApiError(403, "forbidden", "this caller may not make this call")


def decide(state: State, request: WriteRequest) -> Decision:
    """Check a write in the order of §4 and work out its response and its records.

    Every answer to a well-formed request is remembered under its key, refusals included.
    A malformed one is refused before its key is looked at, so it does not use the key.
    """
    action = request.action
    caller = authenticate(state, request.token)
    require_role(caller, action.role)
    try:
        target = action.find(state, request.target_id) if action.find else None
    except ApiError as refusal:
        return _refuse_unknown_target(state, caller, request, refusal)
    body, key, fingerprint = _parse(request)

    first = state.responses.get((caller.key, key))
    if first is not None:
        if first.fingerprint != fingerprint:
            raise conflict("idempotency_key_reuse", "this key was used for another request")
        return Decision(first, [])

    outcome = _run(state, action, body, target)
    response = CompletedResponse(fingerprint, outcome.status, encode_json(outcome.payload))
    return Decision(response, [*outcome.records, response_record(caller, key, response)])


def _refuse_unknown_target(
    state: State, caller: Caller, request: WriteRequest, refusal: ApiError
) -> Decision:
    """Refuse at once, but remember it, so a retry is refused even if the target exists by then."""
    try:
        _, key, fingerprint = _parse(request)
    except ApiError:
        raise refusal from None
    if (caller.key, key) in state.responses:
        raise refusal
    response = CompletedResponse(fingerprint, refusal.status, encode_json(refusal.payload))
    return Decision(response, [response_record(caller, key, response)])


def _parse(request: WriteRequest) -> tuple[DatedBody, str, str]:
    """The validated body, the idempotency key and the request's fingerprint."""
    document = parse_json(request.raw_body)
    body = validate_body(request.action.body, document)
    return body, _require_key(request.key), _fingerprint(request.path, document)


def _run(state: State, action: Action, body: DatedBody, target: Any) -> Outcome:
    try:
        if body.day < state.highest_day:
            raise conflict("stale_time", "day is before the highest accepted day")
        outcome = action.run(state, body, target)
    except ApiError as refusal:
        return Outcome(refusal.status, refusal.payload, [])
    if body.day > state.highest_day:
        outcome.records.append(clock_record(body.day))
    return outcome


def _require_key(key: str | None) -> str:
    if key is None or not 1 <= len(key) <= MAX_KEY_LENGTH:
        raise validation_failed("an Idempotency-Key header of 1 to 200 characters is required")
    return key


def _fingerprint(path: str, document: Any) -> str:
    """Identifies path and body; formatting and field order of the JSON do not matter."""
    canonical = json.dumps([path, document], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


# State transfer (§13)


def _checksum(rows_json: str) -> str:
    return hashlib.sha256(rows_json.encode("ascii")).hexdigest()


def _write_export(rows: list[StoredRow]) -> str:
    rows_json = encode_json(rows)
    return f'{{"format":"{EXPORT_FORMAT}","checksum":"{_checksum(rows_json)}","rows":{rows_json}}}'


def _read_export(raw_body: bytes) -> list[Record]:
    """Decode an export; the checksum refuses any document that was altered or made up."""
    document = parse_json(raw_body)
    try:
        if set(document) != {"format", "checksum", "rows"} or document["format"] != EXPORT_FORMAT:
            raise ValueError("not an export")
        if document["checksum"] != _checksum(encode_json(document["rows"])):
            raise ValueError("checksum mismatch")
        rows = [StoredRow(*row) for row in document["rows"]]
        if not all(row.kind in KINDS for row in rows):
            raise ValueError("unknown record kind")
        return list(decode_rows(rows))
    except (TypeError, ValueError, RecursionError):
        raise validation_failed("the document is not an export of this service") from None
