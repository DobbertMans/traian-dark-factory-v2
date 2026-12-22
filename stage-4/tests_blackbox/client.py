"""Black-box HTTP client and pure specification helpers for Stage 4 Exposure tests."""
from __future__ import annotations

import itertools
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import deque
from dataclasses import dataclass
from typing import Any


ECOSYSTEMS = ("plain", "wren", "heron", "crane")

_NUM_RE = re.compile(r"^(?:0|[1-9][0-9]{0,8})$")
_PLAIN_RE = re.compile(r"^(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})$")
_WREN_CORE_RE = re.compile(r"^(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})$")
_WREN_IDENT_RE = re.compile(r"^[0-9A-Za-z-]+$")
_WREN_DIGITS_RE = re.compile(r"^[0-9]+$")
_HERON_RE = re.compile(
    r"^(?:(0|[1-9][0-9]{0,8})!)?"
    r"((?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){0,4})"
    r"(?:(\.dev|a|b|rc|\.post)(0|[1-9][0-9]{0,8}))?$"
)
_CRANE_PART_RE = re.compile(r"^[0-9A-Za-z.+~]+$")
_CRANE_LONG_DIGITS_RE = re.compile(r"[0-9]{10}")
_CRANE_TOKEN_RE = re.compile(r"([^0-9]*)([0-9]*)")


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


def get_stage1_url() -> str | None:
    url = os.environ.get("BLACKBOX_STAGE1_URL", "").strip()
    return url.rstrip("/") if url else None


def get_stage1_export_file() -> str | None:
    path = os.environ.get("BLACKBOX_STAGE1_EXPORT_FILE", "").strip()
    return path or None


def get_stage2_url() -> str | None:
    url = os.environ.get("BLACKBOX_STAGE2_URL", "").strip()
    return url.rstrip("/") if url else None


def get_stage2_export_file() -> str | None:
    path = os.environ.get("BLACKBOX_STAGE2_EXPORT_FILE", "").strip()
    return path or None


def get_stage3_url() -> str | None:
    url = os.environ.get("BLACKBOX_STAGE3_URL", "").strip()
    return url.rstrip("/") if url else None


def get_stage3_export_file() -> str | None:
    path = os.environ.get("BLACKBOX_STAGE3_EXPORT_FILE", "").strip()
    return path or None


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


def _parse_plain(v: str) -> tuple[int, int, int]:
    m = _PLAIN_RE.match(v)
    if not m:
        raise ValueError(f"Invalid plain version: {v!r}")
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)))


def _parse_wren(v: str) -> tuple[tuple[int, int, int], int, tuple[tuple[int, int | str], ...]]:
    core_and_pre, sep_build, build = v.partition("+")
    if sep_build:
        if not build:
            raise ValueError(f"Invalid wren build metadata: {v!r}")
        for ident in build.split("."):
            if not ident or not _WREN_IDENT_RE.match(ident):
                raise ValueError(f"Invalid wren build identifier: {v!r}")

    core_str, sep_pre, pre = core_and_pre.partition("-")
    m = _WREN_CORE_RE.match(core_str)
    if not m:
        raise ValueError(f"Invalid wren core version: {v!r}")
    core = (int(m.group(1)), int(m.group(2)), int(m.group(3)))

    if not sep_pre:
        # No pre-release is newer than any pre-release
        return (core, 1, ())

    if not pre:
        raise ValueError(f"Invalid wren pre-release: {v!r}")
    parsed_pre: list[tuple[int, int | str]] = []
    for ident in pre.split("."):
        if not ident or not _WREN_IDENT_RE.match(ident):
            raise ValueError(f"Invalid wren pre-release identifier: {v!r}")
        if _WREN_DIGITS_RE.match(ident):
            if not _NUM_RE.match(ident):
                raise ValueError(f"Invalid wren numeric pre-release identifier: {v!r}")
            # Numeric is NEWER than alphanumeric in Stage 2 wren spec
            parsed_pre.append((1, int(ident)))
        else:
            parsed_pre.append((0, ident))
    return (core, 0, tuple(parsed_pre))


_HERON_SUFFIX_RANK = {
    ".dev": 0,
    "a": 1,
    "b": 2,
    "rc": 3,
    None: 4,
    ".post": 5,
}


def _parse_heron(v: str) -> tuple[int, tuple[int, ...], int, int]:
    m = _HERON_RE.match(v)
    if not m:
        raise ValueError(f"Invalid heron version: {v!r}")
    epoch = int(m.group(1)) if m.group(1) is not None else 0
    rel_parts = [int(x) for x in m.group(2).split(".")]
    while len(rel_parts) < 5:
        rel_parts.append(0)
    suf_kind = m.group(3)
    suf_num = int(m.group(4)) if m.group(4) is not None else 0
    return (epoch, tuple(rel_parts), _HERON_SUFFIX_RANK[suf_kind], suf_num)


def _crane_nondigit_key(s: str) -> tuple[tuple[int, int], ...]:
    # '~' < end-of-run < letters < '.' < '+'
    res: list[tuple[int, int]] = []
    for ch in s:
        if ch == "~":
            res.append((0, 0))
        elif ch == ".":
            res.append((3, 0))
        elif ch == "+":
            res.append((4, 0))
        else:
            res.append((2, ord(ch)))
    return tuple(res)


def _crane_part_cmp(a: str, b: str) -> int:
    ia = 0
    ib = 0
    la = len(a)
    lb = len(b)
    while ia < la or ib < lb:
        ma = _CRANE_TOKEN_RE.match(a, ia)
        mb = _CRANE_TOKEN_RE.match(b, ib)
        assert ma is not None and mb is not None
        na, da = ma.group(1), ma.group(2)
        nb, db = mb.group(1), mb.group(2)
        ia = ma.end()
        ib = mb.end()

        if na != nb:
            # Compare char by char with end-of-run rank 1
            for k in range(max(len(na), len(nb))):
                ca = (
                    (1, 0)
                    if k >= len(na)
                    else (0, 0) if na[k] == "~" else (3, 0) if na[k] == "." else (4, 0) if na[k] == "+" else (2, ord(na[k]))
                )
                cb = (
                    (1, 0)
                    if k >= len(nb)
                    else (0, 0) if nb[k] == "~" else (3, 0) if nb[k] == "." else (4, 0) if nb[k] == "+" else (2, ord(nb[k]))
                )
                if ca != cb:
                    return -1 if ca < cb else 1

        va = int(da) if da else 0
        vb = int(db) if db else 0
        if va != vb:
            return -1 if va < vb else 1
    return 0


def _parse_crane(v: str) -> tuple[int, str, str]:
    if ":" in v:
        epoch_str, sep, rest = v.partition(":")
        if not _NUM_RE.match(epoch_str) or not rest or ":" in rest:
            raise ValueError(f"Invalid crane epoch: {v!r}")
        epoch = int(epoch_str)
    else:
        epoch = 0
        rest = v

    if "-" in rest:
        upstream, _, revision = rest.partition("-")
        if "-" in revision or not revision:
            raise ValueError(f"Invalid crane revision: {v!r}")
    else:
        upstream = rest
        revision = "0"

    if not upstream or not upstream[0].isdigit():
        raise ValueError(f"Invalid crane upstream: {v!r}")
    if not _CRANE_PART_RE.match(upstream) or not _CRANE_PART_RE.match(revision):
        raise ValueError(f"Invalid crane characters: {v!r}")
    if _CRANE_LONG_DIGITS_RE.search(upstream) or _CRANE_LONG_DIGITS_RE.search(revision):
        raise ValueError(f"Crane digit run > 9 digits: {v!r}")
    return (epoch, upstream, revision)


def compare_versions(ecosystem: str, v1: str, v2: str) -> int:
    if len(v1) > 64 or len(v2) > 64:
        raise ValueError("Version length > 64")
    if ecosystem == "plain":
        k1, k2 = _parse_plain(v1), _parse_plain(v2)
        return -1 if k1 < k2 else (1 if k1 > k2 else 0)
    if ecosystem == "wren":
        k1, k2 = _parse_wren(v1), _parse_wren(v2)
        return -1 if k1 < k2 else (1 if k1 > k2 else 0)
    if ecosystem == "heron":
        k1, k2 = _parse_heron(v1), _parse_heron(v2)
        return -1 if k1 < k2 else (1 if k1 > k2 else 0)
    if ecosystem == "crane":
        e1, u1, r1 = _parse_crane(v1)
        e2, u2, r2 = _parse_crane(v2)
        if e1 != e2:
            return -1 if e1 < e2 else 1
        uc = _crane_part_cmp(u1, u2)
        if uc != 0:
            return uc
        return _crane_part_cmp(r1, r2)
    raise ValueError(f"Unknown ecosystem: {ecosystem!r}")


def canonical_version_key(ecosystem: str, v: str) -> Any:
    """Hashable canonical equivalence key for shared-slot accounting."""
    if len(v) > 64:
        raise ValueError("Version length > 64")
    if ecosystem == "plain":
        return _parse_plain(v)
    if ecosystem == "wren":
        return _parse_wren(v)
    if ecosystem == "heron":
        return _parse_heron(v)
    if ecosystem == "crane":
        epoch, upstream, revision = _parse_crane(v)
        def _part_key(p: str) -> tuple[tuple[tuple[tuple[int, int], ...], int], ...]:
            items = []
            i = 0
            while i < len(p):
                m = _CRANE_TOKEN_RE.match(p, i)
                assert m is not None
                nd, dg = m.group(1), m.group(2)
                i = m.end()
                items.append((_crane_nondigit_key(nd), int(dg) if dg else 0))
            while items and items[-1] == ((), 0):
                items.pop()
            return tuple(items)
        return (epoch, _part_key(upstream), _part_key(revision))
    raise ValueError(f"Unknown ecosystem: {ecosystem!r}")


def parse_version(v: str) -> tuple[int, int, int]:
    return _parse_plain(v)


def version_in_range(v: str, rng: dict[str, str | None], ecosystem: str = "plain") -> bool:
    intro = rng["introduced"]
    fixed = rng["fixed"]
    if intro is not None and compare_versions(ecosystem, v, intro) < 0:
        return False
    if fixed is not None and compare_versions(ecosystem, v, fixed) >= 0:
        return False
    return True


def version_in_ranges(
    v: str, ranges: list[dict[str, str | None]], ecosystem: str = "plain"
) -> bool:
    return any(version_in_range(v, r, ecosystem=ecosystem) for r in ranges)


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


def compute_via(
    running_by_eco: dict[str, dict[str, str]],
    release_requires: dict[tuple[str, str, Any], list[dict[str, Any]]],
    target_eco: str,
    target_pkg: str,
) -> list[str]:
    """Compute Stage 3 exposure `via` list strictly from specification."""
    running = running_by_eco.get(target_eco, {})
    if target_pkg not in running:
        return []
    adj: dict[str, list[str]] = {pkg: [] for pkg in running}
    in_deg: dict[str, int] = {pkg: 0 for pkg in running}
    for pkg, ver in running.items():
        reqs = release_requires.get((target_eco, pkg, canonical_version_key(target_eco, ver)), [])
        for req in reqs:
            dep_pkg = req["package"]
            if dep_pkg in running:
                adj[pkg].append(dep_pkg)
                in_deg[dep_pkg] += 1

    top_levels = sorted(pkg for pkg, deg in in_deg.items() if deg == 0)
    reaching: list[str] = []
    for top in top_levels:
        seen = {top}
        q = deque([top])
        while q:
            cur = q.popleft()
            if cur == target_pkg:
                reaching.append(top)
                break
            for nxt in adj[cur]:
                if nxt not in seen:
                    seen.add(nxt)
                    q.append(nxt)
    return sorted(reaching)


def check_deployment_requirements_for_upgrades(
    running_by_eco: dict[str, dict[str, str]],
    upgraded_versions: dict[tuple[str, str], str],
    release_requires: dict[tuple[str, str, Any], list[dict[str, Any]]],
) -> bool:
    """Verify Stage 3 Rule 3: every requirement of or on an upgraded package holds."""
    post: dict[str, dict[str, str]] = {
        eco: dict(pkgs) for eco, pkgs in running_by_eco.items()
    }
    for (eco, pkg), new_ver in upgraded_versions.items():
        post.setdefault(eco, {})[pkg] = new_ver

    upgraded_set = set(upgraded_versions.keys())
    for eco, pkgs in post.items():
        for pkg, ver in pkgs.items():
            reqs = release_requires.get((eco, pkg, canonical_version_key(eco, ver)), [])
            is_pkg_upgraded = (eco, pkg) in upgraded_set
            for req in reqs:
                req_pkg = req["package"]
                is_req_upgraded = (eco, req_pkg) in upgraded_set
                if is_pkg_upgraded or is_req_upgraded:
                    if req_pkg not in pkgs:
                        return False
                    if not version_in_range(pkgs[req_pkg], req["range"], ecosystem=eco):
                        return False
    return True


def count_plan_slots(upgrades: list[dict[str, str]]) -> int:
    """Count Stage 2/3 shared slots used by a list of plan upgrades."""
    slot_keys: set[tuple[str, ...]] = set()
    for u in upgrades:
        eco = u["ecosystem"]
        pkg = u["package"]
        ver = u["version"]
        if eco == "plain":
            slot_keys.add(("plain", u["deployment_id"], pkg, ver))
        else:
            slot_keys.add((eco, pkg, repr(canonical_version_key(eco, ver))))
    return len(slot_keys)


def verify_plan_rules_3_and_4(
    *,
    plan: dict[str, Any],
    day: int,
    slots: int,
    deployments: dict[str, dict[str, Any]],
    frozen_deployments: set[str],
    running_by_dep: dict[str, dict[str, dict[str, str]]],
    releases_by_pkg: dict[tuple[str, str], list[str]],
    yanked: set[tuple[str, str, Any]],
    release_requires: dict[tuple[str, str, Any], list[dict[str, Any]]],
    open_exposures: list[dict[str, Any]],
    advisories: dict[str, dict[str, Any]],
    accepted_exposures: set[tuple[str, str]] | None = None,
    check_rule4_exhaustive: bool = True,
) -> list[str]:
    """Return list of Rule 3 / Rule 4 violation strings (empty means valid)."""
    violations: list[str] = []
    upgrades = plan["upgrades"]

    if count_plan_slots(upgrades) > slots:
        violations.append(f"slots used {count_plan_slots(upgrades)} > {slots}")

    seen_triples: set[tuple[str, str, str]] = set()
    upgrades_by_dep: dict[str, dict[tuple[str, str], str]] = {}

    for u in upgrades:
        dep_id = u["deployment_id"]
        eco = u["ecosystem"]
        pkg = u["package"]
        ver = u["version"]
        triple = (dep_id, eco, pkg)
        if triple in seen_triples:
            violations.append(f"duplicate upgrade {triple}")
            continue
        seen_triples.add(triple)

        dep_meta = deployments.get(dep_id)
        if not dep_meta:
            violations.append(f"unknown deployment {dep_id}")
            continue
        if (day % 7) not in dep_meta["windows"]:
            violations.append(f"deployment {dep_id} not in window on day {day}")
        if dep_id in frozen_deployments:
            violations.append(f"deployment {dep_id} is frozen on day {day}")

        cur_ver = running_by_dep.get(dep_id, {}).get(eco, {}).get(pkg)
        if cur_ver is None:
            violations.append(f"package {(eco, pkg)} not running on {dep_id}")
            continue

        avail = releases_by_pkg.get((eco, pkg), [])
        if ver not in avail:
            violations.append(f"version {ver!r} not released as exact string for {(eco, pkg)}")
        if (eco, pkg, canonical_version_key(eco, ver)) in yanked:
            violations.append(f"version {ver!r} is yanked for {(eco, pkg)}")
        if compare_versions(eco, ver, cur_ver) <= 0:
            violations.append(f"version {ver!r} not strictly newer than {cur_ver!r} on {dep_id}")

        upgrades_by_dep.setdefault(dep_id, {})[(eco, pkg)] = ver

    for dep_id, dep_upgs in upgrades_by_dep.items():
        if not check_deployment_requirements_for_upgrades(
            running_by_dep[dep_id], dep_upgs, release_requires
        ):
            violations.append(f"Rule 3 requirement violation on deployment {dep_id}")

    if not check_rule4_exhaustive or count_plan_slots(upgrades) >= slots:
        return violations

    # Rule 4 check: no single deployment can add a Rule-3-valid set of upgrades
    # that fits in slots (considering shared slots) and closes an unaccepted open exposure.
    accepted_set = accepted_exposures or set()
    open_by_dep_pkg: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for exp in open_exposures:
        if (exp["deployment_id"], exp["advisory_id"]) in accepted_set:
            continue
        key = (exp["deployment_id"], exp["ecosystem"], exp["package"])
        open_by_dep_pkg.setdefault(key, []).append(advisories[exp["advisory_id"]])

    for dep_id, dep_meta in deployments.items():
        if (day % 7) not in dep_meta["windows"] or dep_id in frozen_deployments:
            continue
        existing_dep_upgs = upgrades_by_dep.get(dep_id, {})
        running_eco = running_by_dep.get(dep_id, {})
        # Candidate packages on dep_id not yet upgraded in plan
        candidates: list[tuple[str, str, list[str]]] = []
        for eco, pkgs in running_eco.items():
            for pkg, cur_ver in pkgs.items():
                if (eco, pkg) in existing_dep_upgs:
                    continue
                newer = [
                    v
                    for v in releases_by_pkg.get((eco, pkg), [])
                    if (eco, pkg, canonical_version_key(eco, v)) not in yanked
                    and compare_versions(eco, v, cur_ver) > 0
                ]
                if newer:
                    candidates.append((eco, pkg, newer))

        # Identify which (eco, pkg) have open exposures on dep_id
        exposed_pkgs = {
            (eco, pkg)
            for (d, eco, pkg) in open_by_dep_pkg
            if d == dep_id and (eco, pkg) not in existing_dep_upgs
        }
        if not exposed_pkgs:
            continue

        # Check subsets of candidates up to size len(candidates) (small test fleets)
        for r in range(1, len(candidates) + 1):
            for sub in itertools.combinations(candidates, r):
                # Must include at least one exposed package whose chosen version closes an exposure
                if not any((eco, pkg) in exposed_pkgs for eco, pkg, _ in sub):
                    continue
                for choice in itertools.product(*(vers for _, _, vers in sub)):
                    closes_any = False
                    add_upgs: list[dict[str, str]] = []
                    combined_dep_upgs = dict(existing_dep_upgs)
                    for (eco, pkg, _), new_ver in zip(sub, choice):
                        combined_dep_upgs[(eco, pkg)] = new_ver
                        add_upgs.append(
                            {
                                "deployment_id": dep_id,
                                "ecosystem": eco,
                                "package": pkg,
                                "version": new_ver,
                            }
                        )
                        for adv in open_by_dep_pkg.get((dep_id, eco, pkg), []):
                            if not version_in_ranges(new_ver, adv["ranges"], ecosystem=eco):
                                closes_any = True
                    if not closes_any:
                        continue
                    if count_plan_slots(upgrades + add_upgs) > slots:
                        continue
                    if check_deployment_requirements_for_upgrades(
                        running_eco, combined_dep_upgs, release_requires
                    ):
                        violations.append(
                            f"Rule 4 violated: {dep_id} could add {add_upgs} within slots={slots}"
                        )
                        return violations
    return violations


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
