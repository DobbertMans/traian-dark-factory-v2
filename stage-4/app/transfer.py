"""The export document (§13): the stored rows and a checksum over them.

Documents of the earlier services are accepted too and brought up to date one stage at a time;
completed responses are kept exactly as they were. The stage-1 service named packages without an
ecosystem, which means ``plain``. The stage-2 service kept each deployment only as it was at the
time of the export, so the past can be read from that day on.
"""
from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable, Iterator
from typing import Any

from app.domain import Deployment, Scan, Settings
from app.errors import ApiError, validation_failed
from app.models import parse_json
from app.state import (
    change_record,
    clock_record,
    deployment_record,
    load_package_version,
    scan_record,
)
from app.storage import KINDS, Record, StoredRow, decode_rows, encode_json
from app.versions import DEFAULT_ECOSYSTEM

EXPORT_FORMAT = "exposure-export-3"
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
        rows = [StoredRow(*row) for row in document["rows"]]
        if not all(row.kind in KINDS for row in rows):
            raise ValueError("unknown record kind")
        records = decode_rows(rows)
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
            day = record.doc["day"]
            yield clock_record(day, history_start=day)
        elif record.kind == "release":
            yield record._replace(doc={**record.doc, "requires": []})
        elif record.kind == "deployment":
            yield from _stage_2_deployment(record.doc)
        else:
            yield record


def _stage_2_deployment(doc: dict[str, Any]) -> Iterator[Record]:
    """The deployment, its settings and its latest scan, if it had one."""
    deployment = Deployment(doc["deployment_id"], doc["team_id"])
    settings = Settings(0, doc["criticality"], tuple(doc["windows"]))
    yield deployment_record(deployment.deployment_id, deployment.team_id)
    yield change_record(deployment.deployment_id, settings, number=0)
    if doc["last_scan_day"] is not None:
        packages = dict(load_package_version(entry) for entry in doc["packages"])
        yield scan_record(deployment, Scan(doc["last_scan_day"], packages), closed=())


_CONVERSIONS: dict[str, tuple[Callable[[Iterable[Record]], Iterator[Record]], ...]] = {
    EXPORT_FORMAT: (),
    STAGE_2_FORMAT: (_from_stage_2,),
    STAGE_1_FORMAT: (_from_stage_1, _from_stage_2),
}
