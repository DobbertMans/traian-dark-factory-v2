"""The export document (§13): the stored rows and a checksum over them.

Documents of the stage-1 service are accepted too. Theirs name packages without an ecosystem,
which means ``plain``; completed responses are kept exactly as they were.
"""
from __future__ import annotations

import hashlib
from collections.abc import Callable
from typing import Any

from app.errors import ApiError, validation_failed
from app.models import parse_json
from app.storage import KINDS, Record, StoredRow, decode_rows, encode_json
from app.versions import DEFAULT_ECOSYSTEM

EXPORT_FORMAT = "exposure-export-2"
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
        convert = _CONVERTERS[document["format"]]
        return [convert(record) for record in decode_rows(rows)]
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
        raise refuse_document() from None


def _checksum(rows_json: str) -> str:
    return hashlib.sha256(rows_json.encode("ascii")).hexdigest()


def _from_stage_1(record: Record) -> Record:
    convert = _STAGE_1_DOCUMENTS.get(record.kind)
    if convert is None:
        return record
    record_id = f"{DEFAULT_ECOSYSTEM}/{record.id}" if record.kind == "release" else record.id
    return Record(record.kind, record_id, convert(record.doc))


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
_CONVERTERS: dict[str, Callable[[Record], Record]] = {
    EXPORT_FORMAT: lambda record: record,
    STAGE_1_FORMAT: _from_stage_1,
}
