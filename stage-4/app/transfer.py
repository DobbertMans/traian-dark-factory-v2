"""The export document (§13): the stored rows and a checksum over them.

Documents of the earlier services are accepted too and brought up to date one stage at a time;
completed responses are kept exactly as they were. The stage-1 service named packages without an
ecosystem, which means ``plain``. The stage-2 service kept each deployment only as it was at the
time of the export, so the past can be read from that day on. The stage-3 service kept each day
as it was known at its end, so what was known before the export can neither be read nor changed.
"""
from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable, Iterator
from typing import Any

from app.errors import ApiError, validation_failed
from app.models import parse_json
from app.records import carried_record, clock_record, event_record
from app.state import Clock
from app.storage import KINDS, Record, StoredRow, decode_rows, encode_json
from app.versions import DEFAULT_ECOSYSTEM

EXPORT_FORMAT = "exposure-export-4"
STAGE_3_FORMAT = "exposure-export-3"
STAGE_2_FORMAT = "exposure-export-2"
STAGE_1_FORMAT = "exposure-export-1"


def refuse_document() -> ApiError:
    return validation_failed("the document is not an export of this service")


def write_export(rows: list[StoredRow]) -> str:
    rows_json = encode_json(rows)
    return f'{{"format":"{EXPORT_FORMAT}","checksum":"{_checksum(rows_json)}","rows":{rows_json}}}'


def read_export(raw_body: bytes) -> list[Record]:
    """Decode an export; the checksum refuses any document that was altered or made up."""
    document = parse_json(raw_body)
    try:
        if set(document) != {"format", "checksum", "rows"}:
            raise ValueError("not an export")
        if document["checksum"] != _checksum(encode_json(document["rows"])):
            raise ValueError("checksum mismatch")
        records = decode_rows(StoredRow(*row) for row in document["rows"])
        for convert in _CONVERSIONS[document["format"]]:
            records = convert(records)
        return sorted(records, key=lambda record: (KINDS.index(record.kind), record.id))
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
        raise refuse_document() from None


def _checksum(rows_json: str) -> str:
    return hashlib.sha256(rows_json.encode("ascii")).hexdigest()


# Stage 1 to stage 2


def _from_stage_1(records: Iterable[Record]) -> Iterator[Record]:
    for record in records:
        convert = _STAGE_1_DOCUMENTS.get(record.kind)
        if convert is None:
            yield record
        else:
            record_id = f"{DEFAULT_ECOSYSTEM}/{record.id}" if record.kind == "release" else record.id
            yield Record(record.kind, record_id, convert(record.doc))


def _in_plain(doc: dict[str, Any]) -> dict[str, Any]:
    return {"ecosystem": DEFAULT_ECOSYSTEM, **doc}


def _stage_1_deployment(doc: dict[str, Any]) -> dict[str, Any]:
    packages = [_in_plain({"package": p, "version": v}) for p, v in doc["packages"].items()]
    return {**doc, "packages": packages}


_STAGE_1_DOCUMENTS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "release": lambda doc: {**_in_plain(doc), "yanked_day": None},
    "advisory": _in_plain,
    "deployment": _stage_1_deployment,
    "plan": lambda doc: {**doc, "upgrades": [_in_plain(u) for u in doc["upgrades"]]},
}


# Stage 2 to stage 3


def _from_stage_2(records: Iterable[Record]) -> Iterator[Record]:
    for record in records:
        if record.kind == "clock":
            yield record._replace(doc={**record.doc, "history_start": record.doc["day"]})
        elif record.kind == "release":
            yield record._replace(doc={**record.doc, "requires": []})
        elif record.kind == "deployment":
            yield from _stage_2_deployment(record.doc)
        else:
            yield record


def _stage_2_deployment(doc: dict[str, Any]) -> Iterator[Record]:
    """The deployment, its settings and its latest scan, if it had one."""
    deployment_id, named = doc["deployment_id"], {"deployment_id": doc["deployment_id"]}
    yield Record("deployment", deployment_id, {**named, "team_id": doc["team_id"]})
    settings = {"day": 0, "criticality": doc["criticality"], "windows": doc["windows"]}
    yield Record("change", deployment_id, {**named, **settings})
    if doc["last_scan_day"] is not None:
        scan = {"installed": doc["packages"], "removed": [], "closed": []}
        yield Record("scan", deployment_id, {**named, "day": doc["last_scan_day"], **scan})


# Stage 3 to stage 4


def _from_stage_3(records: Iterable[Record]) -> Iterator[Record]:
    history: dict[str, list[dict[str, Any]]] = {kind: [] for kind in _STAGE_3_HISTORY}
    for record in records:
        if record.kind == "clock":
            yield clock_record(Clock(**record.doc, sealed_day=record.doc["day"]))
        elif record.kind in history:
            history[record.kind].append(record.doc)
        else:
            yield record
    yield from _stage_3_carried(history["scan"], history["exposure"])
    events = [
        *(("change", doc) for doc in history["change"]),
        *(event for doc in history["advisory"] for event in _stage_3_advisory(doc)),
        *(("scan", _stage_3_scan(doc)) for doc in history["scan"]),
    ]
    # Which kind came first on a day was not kept, and makes no difference to how the day ended.
    events.sort(key=lambda event: event[1]["day"])
    for number, (event, doc) in enumerate(events, start=1):
        yield event_record(number, event, doc)


_STAGE_3_HISTORY = ("change", "advisory", "scan", "exposure")


def _stage_3_advisory(doc: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    published = {**doc, "day": doc["published_day"]}
    exploited_day = published.pop("exploited_day")
    del published["published_day"]
    yield "publication", published
    if exploited_day is not None:
        flag = {"advisory_id": doc["advisory_id"], "exploited_day": exploited_day}
        yield "flag", {**flag, "day": exploited_day}


def _stage_3_scan(doc: dict[str, Any]) -> dict[str, Any]:
    return {**{key: doc[key] for key in ("deployment_id", "day", "installed", "removed")},
            "known": doc["day"]}


def _stage_3_carried(
    scans: list[dict[str, Any]], exposures: list[dict[str, Any]]
) -> Iterator[Record]:
    """The exposures older than the first scan, which a stage-2 export had left out."""
    first_scan_day: dict[str, int] = {}
    opened = [(doc["deployment_id"], doc["advisory_id"], doc["opened_day"]) for doc in exposures]
    for doc in scans:
        first_scan_day.setdefault(doc["deployment_id"], doc["day"])
        opened += [(doc["deployment_id"], *closed) for closed in doc["closed"]]
    for deployment_id, advisory_id, opened_day in opened:
        if opened_day < first_scan_day[deployment_id]:
            yield carried_record(deployment_id, advisory_id, opened_day)


_CONVERSIONS: dict[str, tuple[Callable[[Iterable[Record]], Iterator[Record]], ...]] = {
    EXPORT_FORMAT: (),
    STAGE_3_FORMAT: (_from_stage_3,),
    STAGE_2_FORMAT: (_from_stage_2, _from_stage_3),
    STAGE_1_FORMAT: (_from_stage_1, _from_stage_2, _from_stage_3),
}
