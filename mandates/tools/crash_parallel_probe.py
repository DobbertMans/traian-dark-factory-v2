#!/usr/bin/env python3
"""Generic HTTP concurrency, latency, and restart-persistence probe.

Track-agnostic utility used by code-writing, testing, benchmarking, and review
seats to verify concurrency safety, tail latency (including under populated
state), and state persistence across abrupt restarts.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import statistics
import subprocess
import time
import urllib.error
import urllib.request


def _parse_headers(raw_headers: list[str] | None) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for item in raw_headers or []:
        if ":" not in item:
            raise ValueError(f"Invalid --header value (expected 'Name: Value'): {item!r}")
        name, value = item.split(":", 1)
        parsed[name.strip()] = value.strip()
    return parsed


def _run_setup_cmd(cmd: str) -> tuple[bool, dict[str, object]]:
    proc = subprocess.run(cmd, shell=True, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return False, {
            "ok": False,
            "phase": "setup-cmd",
            "returncode": proc.returncode,
            "stderr": proc.stderr.strip()[-300:],
            "stdout": proc.stdout.strip()[-300:],
        }
    return True, {}


def _request(
    url: str,
    method: str,
    body: bytes | None,
    timeout: float,
    headers: dict[str, str] | None = None,
) -> tuple[int, float, str, bytes]:
    start = time.monotonic()
    req = urllib.request.Request(url, data=body, method=method)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    if body is not None and not any(k.lower() == "content-type" for k in (headers or {})):
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = resp.read()
            return resp.status, (time.monotonic() - start) * 1000.0, "", payload
    except urllib.error.HTTPError as exc:
        payload = exc.read() if exc.fp else b""
        return exc.code, (time.monotonic() - start) * 1000.0, f"HTTP {exc.code}", payload
    except Exception as exc:  # noqa: BLE001
        return 0, (time.monotonic() - start) * 1000.0, str(exc), b""


def _normalize(payload: bytes) -> object:
    text = payload.decode("utf-8", errors="replace")
    try:
        return json.loads(text)
    except ValueError:
        return text


def cmd_parallel(args: argparse.Namespace) -> int:
    try:
        headers = _parse_headers(args.header)
    except ValueError as exc:
        print(json.dumps({"ok": False, "phase": "args", "error": str(exc)}))
        return 2

    if args.setup_cmd:
        ok, err_payload = _run_setup_cmd(args.setup_cmd)
        if not ok:
            print(json.dumps(err_payload, indent=2))
            return 1

    urls = [args.url, *(args.extra_url or [])]
    body = args.body.encode("utf-8") if args.body is not None else None
    latencies: list[float] = []
    statuses: dict[str, int] = {}
    errors: list[str] = []

    def worker(idx: int) -> tuple[int, float, str, bytes]:
        target_url = urls[idx % len(urls)]
        return _request(target_url, args.method, body, args.timeout, headers)

    t0 = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        for code, ms, err, _ in pool.map(worker, range(args.requests)):
            latencies.append(ms)
            key = str(code)
            statuses[key] = statuses.get(key, 0) + 1
            if err:
                errors.append(err)
    elapsed_s = time.monotonic() - t0

    latencies.sort()
    p50 = statistics.median(latencies) if latencies else 0.0
    p95 = latencies[int(0.95 * (len(latencies) - 1))] if latencies else 0.0
    p99 = latencies[int(0.99 * (len(latencies) - 1))] if latencies else 0.0
    summary: dict[str, object] = {
        "url": args.url,
        "method": args.method,
        "requests": args.requests,
        "concurrency": args.concurrency,
        "elapsed_s": round(elapsed_s, 3),
        "statuses": statuses,
        "latency_ms": {
            "p50": round(p50, 2),
            "p95": round(p95, 2),
            "p99": round(p99, 2),
            "max": round(max(latencies) if latencies else 0.0, 2),
        },
        "error_count": len(errors),
        "sample_errors": errors[:5],
    }
    if args.extra_url:
        summary["urls"] = urls
    if args.setup_cmd:
        summary["setup_ran"] = True
    print(json.dumps(summary, indent=2))
    if args.max_ms and summary["latency_ms"]["max"] > args.max_ms:
        return 1
    if args.p99_ms and summary["latency_ms"]["p99"] > args.p99_ms:
        return 1
    return 0 if not errors else 1


def cmd_restart(args: argparse.Namespace) -> int:
    try:
        headers = _parse_headers(args.header)
    except ValueError as exc:
        print(json.dumps({"ok": False, "phase": "args", "error": str(exc)}))
        return 2

    code, _, err, _ = _request(args.health_url, "GET", None, args.timeout, headers)
    if code != 200:
        print(json.dumps({"ok": False, "phase": "pre-health", "status": code, "error": err}))
        return 1

    if args.setup_cmd:
        ok, err_payload = _run_setup_cmd(args.setup_cmd)
        if not ok:
            print(json.dumps(err_payload, indent=2))
            return 1

    if args.setup_url:
        setup_body = args.setup_body.encode("utf-8") if args.setup_body is not None else None
        s_code, _, s_err, _ = _request(args.setup_url, args.setup_method, setup_body, args.timeout, headers)
        if not 200 <= s_code < 300:
            print(json.dumps({"ok": False, "phase": "setup-write", "status": s_code, "error": s_err}))
            return 1

    b_code, _, b_err, before_raw = _request(args.state_url, "GET", None, args.timeout, headers)
    if not 200 <= b_code < 300:
        print(json.dumps({"ok": False, "phase": "state-before", "status": b_code, "error": b_err}))
        return 1
    before_state = _normalize(before_raw)

    t0 = time.monotonic()
    proc = subprocess.run(args.restart_cmd, shell=True, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        print(json.dumps({
            "ok": False,
            "phase": "restart-cmd",
            "returncode": proc.returncode,
            "stderr": proc.stderr.strip()[-300:],
        }))
        return 1

    deadline = time.monotonic() + args.wait_timeout
    last_err = ""
    recovered = False
    while time.monotonic() < deadline:
        code, _, err, _ = _request(args.health_url, "GET", None, args.timeout, headers)
        if code == 200:
            recovered = True
            break
        last_err = err or f"HTTP {code}"
        time.sleep(0.2)

    if not recovered:
        print(json.dumps({"ok": False, "phase": "recovery", "error": last_err}))
        return 1

    recovery_ms = round((time.monotonic() - t0) * 1000.0, 2)
    a_code, _, a_err, after_raw = _request(args.state_url, "GET", None, args.timeout, headers)
    if not 200 <= a_code < 300:
        print(json.dumps({
            "ok": False,
            "phase": "state-after",
            "recovery_ms": recovery_ms,
            "status": a_code,
            "error": a_err,
        }))
        return 1
    after_state = _normalize(after_raw)

    if before_state != after_state:
        print(json.dumps({
            "ok": False,
            "phase": "state-compare",
            "recovery_ms": recovery_ms,
            "before": before_state,
            "after": after_state,
        }, indent=2))
        return 1

    print(json.dumps({
        "ok": True,
        "recovery_ms": recovery_ms,
        "state_preserved": True,
    }, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Generic HTTP concurrency and restart-persistence probe.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_par = sub.add_parser("parallel", help="Run concurrent HTTP requests and report tail latency.")
    p_par.add_argument("--url", required=True)
    p_par.add_argument(
        "--extra-url",
        action="append",
        default=[],
        help="Optional additional URLs mixed round-robin with --url during the burst (repeatable)",
    )
    p_par.add_argument(
        "--header",
        action="append",
        default=[],
        help="Optional HTTP header 'Name: Value' added to every request (repeatable)",
    )
    p_par.add_argument(
        "--setup-cmd",
        default=None,
        help="Optional shell command run before the timed burst (e.g. to populate realistic state)",
    )
    p_par.add_argument("--method", default="GET")
    p_par.add_argument("--body", default=None, help="Optional JSON request body string")
    p_par.add_argument("--requests", type=int, default=20)
    p_par.add_argument("--concurrency", type=int, default=10)
    p_par.add_argument("--timeout", type=float, default=5.0)
    p_par.add_argument("--max-ms", type=float, default=0.0, help="Fail if max latency exceeds this (ms)")
    p_par.add_argument("--p99-ms", type=float, default=0.0, help="Fail if p99 latency exceeds this (ms)")
    p_par.set_defaults(func=cmd_parallel)

    p_res = sub.add_parser("restart", help="Restart service and verify state persistence before vs. after.")
    p_res.add_argument("--health-url", required=True)
    p_res.add_argument("--state-url", required=True, help="GET URL whose response must remain identical across restart")
    p_res.add_argument("--restart-cmd", required=True, help="Shell command that kills/restarts the service")
    p_res.add_argument(
        "--header",
        action="append",
        default=[],
        help="Optional HTTP header 'Name: Value' added to every request (repeatable)",
    )
    p_res.add_argument(
        "--setup-cmd",
        default=None,
        help="Optional shell command run before capturing pre-restart state (e.g. to populate state)",
    )
    p_res.add_argument("--setup-url", default=None, help="Optional write URL invoked before reading initial state")
    p_res.add_argument("--setup-method", default="POST")
    p_res.add_argument("--setup-body", default=None, help="Optional JSON body for --setup-url")
    p_res.add_argument("--timeout", type=float, default=2.0)
    p_res.add_argument("--wait-timeout", type=float, default=30.0)
    p_res.set_defaults(func=cmd_restart)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
