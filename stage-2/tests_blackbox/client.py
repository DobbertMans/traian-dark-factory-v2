"""Black-box HTTP client and pure specification helpers for Stage 1 Exposure tests."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from typing import Any


def get_base_url() -> str:
    url = os.environ.get("BLACKBOX_BASE_URL", "").strip()
    if not url:
        raise RuntimeError(
            "BLACKBOX_BASE_URL is not set. Run via run_blackbox.py --base-url <URL> "
            "or pytest --base-url <URL>."
        )
    return url.rstrip("/")


def get_restart_cmd() -> str | None:
    cmd = os.environ.get("BLACKBOX_RESTART_CMD", "").strip()
    return cmd or None


@dataclass
class HttpResult:
    status: int
    raw_body: bytes
    headers: dict[str, str]

    @property
    def text(self) -> str:
        return self.raw_body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.text)


class ExposureClient:
    """Minimal stdlib HTTP client against a live Exposure service."""

    def __init__(self, base_url: str | None = None, timeout: float = 10.0) -> None:
        self.base_url = (base_url or get_base_url()).rstrip("/")
        self.timeout = timeout

    def request(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        json_body: Any = None,
        raw_body: bytes | None = None,
        idempotency_key: str | None = None,
        extra_headers: dict[str, str] | None = None,
        query: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> HttpResult:
        url = f"{self.base_url}{path}"
        if query:
            qs = urllib.parse.urlencode(
                [(k, str(v)) for k, v in query.items() if v is not None]
            )
            if qs:
                url = f"{url}?{qs}"

        headers: dict[str, str] = {}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key
        if extra_headers:
            headers.update(extra_headers)

        data: bytes | None = raw_body
        if json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
            headers.setdefault("Content-Type", "application/json")
        elif raw_body is not None:
            headers.setdefault("Content-Type", "application/json")

        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        effective_timeout = self.timeout if timeout is None else timeout
        try:
            with urllib.request.urlopen(req, timeout=effective_timeout) as resp:
                resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                return HttpResult(resp.status, resp.read(), resp_headers)
        except urllib.error.HTTPError as exc:
            resp_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
            body = exc.read() if exc.fp else b""
            return HttpResult(exc.code, body, resp_headers)

    def reset(self, payload: dict[str, Any]) -> HttpResult:
        return self.request("POST", "/_test/reset", json_body=payload, timeout=15.0)

    def export_state(self) -> HttpResult:
        return self.request("GET", "/_test/export", timeout=15.0)

    def import_state(self, payload: Any) -> HttpResult:
        return self.request("POST", "/_test/import", json_body=payload, timeout=15.0)


def new_key(prefix: str = "k") -> str:
    return f"{prefix}-{uuid.uuid4().hex}"


def parse_version(v: str) -> tuple[int, int, int]:
    parts = v.split(".")
    if len(parts) != 3:
        raise ValueError(f"Invalid version: {v!r}")
    return (int(parts[0]), int(parts[1]), int(parts[2]))


def version_in_range(v: str, rng: dict[str, str | None]) -> bool:
    vt = parse_version(v)
    intro = rng["introduced"]
    fixed = rng["fixed"]
    if intro is not None and vt < parse_version(intro):
        return False
    if fixed is not None and vt >= parse_version(fixed):
        return False
    return True


def version_in_ranges(v: str, ranges: list[dict[str, str | None]]) -> bool:
    return any(version_in_range(v, r) for r in ranges)


def expected_fix_by(opened_day: int, severity: int) -> int:
    if severity >= 90:
        return opened_day + 7
    if severity >= 70:
        return opened_day + 30
    if severity >= 40:
        return opened_day + 90
    return opened_day + 180


def expected_weight(
    *,
    criticality: int,
    severity: int,
    exploited_day: int | None,
    fix_by: int,
    day: int,
) -> int:
    exp_mult = 10 if (exploited_day is not None and exploited_day <= day) else 1
    over_mult = 5 if day > fix_by else 1
    return criticality * severity * exp_mult * over_mult


def standard_reset_payload() -> dict[str, Any]:
    return {
        "teams": [
            {"team_id": "t1", "token": "tok-t1"},
            {"team_id": "t2", "token": "tok-t2"},
        ],
        "deployments": [
            {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
            {"deployment_id": "d2", "team_id": "t1", "criticality": 5, "windows": [1, 4]},
            {"deployment_id": "d3", "team_id": "t2", "criticality": 2, "windows": [0, 2, 5]},
        ],
        "feed_token": "tok-feed",
        "scanner_token": "tok-scanner",
        "ops_token": "tok-ops",
    }
