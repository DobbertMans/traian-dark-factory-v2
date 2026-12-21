"""Black-box tests for Stage 3: release requires, via chains, Rule 3/4 co-upgrades, and as_of past queries."""
from __future__ import annotations

import unittest
from typing import Any

from client import (
    ExposureClient,
    canonical_version_key,
    compute_via,
    expected_fix_by,
    expected_weight,
    new_key,
    standard_reset_payload,
    verify_plan_rules_3_and_4,
)
from test_01_contract_auth_validation import assert_error


class TestStage3RequiresViaPlansAsOf(unittest.TestCase):
    def setUp(self) -> None:
        self.client = ExposureClient()
        res = self.client.reset(standard_reset_payload())
        self.assertEqual(res.status, 204, f"reset failed: {res.status} {res.text}")

    def _release(
        self,
        pkg: str,
        ver: str,
        day: int,
        ecosystem: str | None = None,
        requires: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"package": pkg, "version": ver, "day": day}
        if ecosystem is not None:
            body["ecosystem"] = ecosystem
        if requires is not None:
            body["requires"] = requires
        r = self.client.request(
            "POST", "/releases", token="tok-feed", idempotency_key=new_key(), json_body=body
        )
        self.assertEqual(r.status, 201, f"release {ecosystem or 'plain'} {pkg} {ver} failed: {r.text}")
        rel = r.json()["release"]
        self.assertIn("requires", rel)
        return rel

    def _advisory(
        self,
        adv_id: str,
        pkg: str,
        ranges: list[dict[str, str | None]],
        severity: int = 80,
        likelihood: int = 100,
        day: int = 0,
        ecosystem: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "advisory_id": adv_id,
            "package": pkg,
            "ranges": ranges,
            "severity": severity,
            "likelihood": likelihood,
            "day": day,
        }
        if ecosystem is not None:
            body["ecosystem"] = ecosystem
        r = self.client.request(
            "POST", "/advisories", token="tok-feed", idempotency_key=new_key(), json_body=body
        )
        self.assertEqual(r.status, 201, f"advisory {adv_id} failed: {r.text}")
        return r.json()["advisory"]

    def _scan(self, dep_id: str, day: int, pkgs: list[dict[str, str]]) -> dict[str, Any]:
        r = self.client.request(
            "POST",
            f"/deployments/{dep_id}/scans",
            token="tok-scanner",
            idempotency_key=new_key(),
            json_body={"day": day, "packages": pkgs},
        )
        self.assertEqual(r.status, 200, f"scan {dep_id} failed: {r.text}")
        return r.json()["deployment"]

    def test_release_requires_validation_and_idempotency(self) -> None:
        # Omitted requires -> []
        rel_omit = self._release("app", "1.0.0", 2)
        self.assertEqual(rel_omit["requires"], [])

        # Explicit [] -> []
        rel_empty = self._release("app", "1.1.0", 2, requires=[])
        self.assertEqual(rel_empty["requires"], [])

        # Up to 10 requirements on packages that do not have releases yet
        ten_reqs = [
            {"package": f"dep-{i:02d}", "range": {"introduced": "1.0.0-alpha", "fixed": "2.0.0"}}
            for i in range(10)
        ]
        k_ten = new_key("req10")
        r_ten = self.client.request(
            "POST",
            "/releases",
            token="tok-feed",
            idempotency_key=k_ten,
            json_body={
                "ecosystem": "wren",
                "package": "mega-app",
                "version": "1.0.0",
                "day": 3,
                "requires": ten_reqs,
            },
        )
        self.assertEqual(r_ten.status, 201, r_ten.text)
        got_reqs = r_ten.json()["release"]["requires"]
        self.assertEqual({x["package"]: x for x in got_reqs}, {x["package"]: x for x in ten_reqs})

        # Raw text preservation in requires ranges (e.g. heron 0!2.0.0, wren 1.0.0+b1)
        raw_reqs = [{"package": "dep", "range": {"introduced": "1.0.0+b1", "fixed": "2.0.0+b2"}}]
        rel_raw = self._release("raw-app", "1.0.0+rel", 3, ecosystem="wren", requires=raw_reqs)
        self.assertEqual(rel_raw["requires"], raw_reqs)

        # Idempotent replay preserves exact requires; modified requires -> 409 idempotency_key_reuse
        r_ten_rep = self.client.request(
            "POST",
            "/releases",
            token="tok-feed",
            idempotency_key=k_ten,
            json_body={
                "ecosystem": "wren",
                "package": "mega-app",
                "version": "1.0.0",
                "day": 3,
                "requires": ten_reqs,
            },
        )
        self.assertEqual(r_ten_rep.status, 201)
        self.assertEqual(r_ten_rep.json(), r_ten.json())
        assert_error(
            self,
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=k_ten,
                json_body={
                    "ecosystem": "wren",
                    "package": "mega-app",
                    "version": "1.0.0",
                    "day": 3,
                    "requires": [],
                },
            ),
            409,
            "idempotency_key_reuse",
        )

        # Invalid requires payloads -> 422 validation_failed (even with stale day=0 < highest=3!)
        eleven_reqs = [
            {"package": f"dep-{i:02d}", "range": {"introduced": None, "fixed": "2.0.0"}}
            for i in range(11)
        ]
        bad_requires_cases: list[dict[str, Any]] = [
            # > 10 requirements
            {"ecosystem": "plain", "package": "p", "version": "1.0.0", "day": 0, "requires": eleven_reqs},
            # null or wrong type
            {"ecosystem": "plain", "package": "p", "version": "1.0.0", "day": 0, "requires": None},
            {"ecosystem": "plain", "package": "p", "version": "1.0.0", "day": 0, "requires": {}},
            {"ecosystem": "plain", "package": "p", "version": "1.0.0", "day": 0, "requires": ["dep"]},
            # self-requirement
            {
                "ecosystem": "plain",
                "package": "p",
                "version": "1.0.0",
                "day": 0,
                "requires": [{"package": "p", "range": {"introduced": "1.0.0", "fixed": "2.0.0"}}],
            },
            # duplicate required package
            {
                "ecosystem": "plain",
                "package": "p",
                "version": "1.0.0",
                "day": 0,
                "requires": [
                    {"package": "dep", "range": {"introduced": "1.0.0", "fixed": "1.5.0"}},
                    {"package": "dep", "range": {"introduced": "1.6.0", "fixed": "2.0.0"}},
                ],
            },
            # extra field on requirement item (e.g. ecosystem)
            {
                "ecosystem": "wren",
                "package": "p",
                "version": "1.0.0",
                "day": 0,
                "requires": [
                    {"ecosystem": "wren", "package": "dep", "range": {"introduced": "1.0.0", "fixed": "2.0.0"}}
                ],
            },
            # missing range
            {
                "ecosystem": "plain",
                "package": "p",
                "version": "1.0.0",
                "day": 0,
                "requires": [{"package": "dep"}],
            },
            # invalid package name
            {
                "ecosystem": "plain",
                "package": "p",
                "version": "1.0.0",
                "day": 0,
                "requires": [{"package": "Bad_Pkg", "range": {"introduced": None, "fixed": None}}],
            },
            # invalid version syntax for release ecosystem (pre-release in plain)
            {
                "ecosystem": "plain",
                "package": "p",
                "version": "1.0.0",
                "day": 0,
                "requires": [{"package": "dep", "range": {"introduced": "1.0.0-alpha", "fixed": None}}],
            },
            # inverted/equivalent bounds in release ecosystem (wren numeric > alpha; heron 2.0 == 2.0.0)
            {
                "ecosystem": "wren",
                "package": "p",
                "version": "1.0.0",
                "day": 0,
                "requires": [{"package": "dep", "range": {"introduced": "1.0.0-1", "fixed": "1.0.0-alpha"}}],
            },
            {
                "ecosystem": "heron",
                "package": "p",
                "version": "1.0",
                "day": 0,
                "requires": [{"package": "dep", "range": {"introduced": "2.0", "fixed": "2.0.0"}}],
            },
        ]
        for bad_body in bad_requires_cases:
            assert_error(
                self,
                self.client.request(
                    "POST", "/releases", token="tok-feed", idempotency_key=new_key(), json_body=bad_body
                ),
                422,
                "validation_failed",
            )

    def test_top_level_and_via_chains_cycles_diamonds_broken_reqs_and_ecosystems(self) -> None:
        # Build dependency graph in wren:
        # - worker, api -> mid -> libz
        # - ztop -> libz
        # - solo (standalone)
        # - cyc-a <-> cyc-b (pure cycle with no top-level entry)
        # - entry -> cyc-in-1 <-> cyc-in-2 (cycle reachable from top-level entry)
        # - strict-app -> broken-dep [2.0.0, 3.0.0), while deployment runs broken-dep@1.0.0 (broken requirement!)
        # - unrun-req-app -> not-installed (not running on deployment; unrun-req-app is still top-level)
        # Also release (crane, libz) to verify ecosystem isolation!
        self._release("libz", "1.0.0", 0, ecosystem="wren")
        self._release("libz", "1.0-1", 0, ecosystem="crane")
        self._release(
            "mid",
            "1.0.0",
            0,
            ecosystem="wren",
            requires=[{"package": "libz", "range": {"introduced": "1.0.0", "fixed": "2.0.0"}}],
        )
        self._release(
            "mid2",
            "1.0.0",
            0,
            ecosystem="wren",
            requires=[{"package": "libz", "range": {"introduced": "1.0.0", "fixed": "2.0.0"}}],
        )
        self._release(
            "worker",
            "1.0.0",
            0,
            ecosystem="wren",
            requires=[{"package": "mid", "range": {"introduced": "1.0.0", "fixed": "2.0.0"}}],
        )
        # Release api as "1.0.0+rel", scan it later as equivalent "1.0.0+scan" to verify equivalence lookup of requires;
        # also diamond api -> mid -> libz and api -> mid2 -> libz must list "api" only once in via!
        self._release(
            "api",
            "1.0.0+rel",
            0,
            ecosystem="wren",
            requires=[
                {"package": "mid", "range": {"introduced": "1.0.0", "fixed": "2.0.0"}},
                {"package": "mid2", "range": {"introduced": "1.0.0", "fixed": "2.0.0"}},
            ],
        )
        self._release(
            "ztop",
            "1.0.0",
            0,
            ecosystem="wren",
            requires=[{"package": "libz", "range": {"introduced": "1.0.0", "fixed": "2.0.0"}}],
        )
        self._release("solo", "1.0.0", 0, ecosystem="wren")
        self._release(
            "cyc-a",
            "1.0.0",
            0,
            ecosystem="wren",
            requires=[{"package": "cyc-b", "range": {"introduced": "1.0.0", "fixed": None}}],
        )
        self._release(
            "cyc-b",
            "1.0.0",
            0,
            ecosystem="wren",
            requires=[{"package": "cyc-a", "range": {"introduced": "1.0.0", "fixed": None}}],
        )
        self._release(
            "entry",
            "1.0.0",
            0,
            ecosystem="wren",
            requires=[{"package": "cyc-in-1", "range": {"introduced": "1.0.0", "fixed": None}}],
        )
        self._release(
            "cyc-in-1",
            "1.0.0",
            0,
            ecosystem="wren",
            requires=[{"package": "cyc-in-2", "range": {"introduced": "1.0.0", "fixed": None}}],
        )
        self._release(
            "cyc-in-2",
            "1.0.0",
            0,
            ecosystem="wren",
            requires=[{"package": "cyc-in-1", "range": {"introduced": "1.0.0", "fixed": None}}],
        )
        self._release("broken-dep", "1.0.0", 0, ecosystem="wren")
        self._release(
            "strict-app",
            "1.0.0",
            0,
            ecosystem="wren",
            requires=[{"package": "broken-dep", "range": {"introduced": "2.0.0", "fixed": "3.0.0"}}],
        )
        self._release(
            "unrun-req-app",
            "1.0.0",
            0,
            ecosystem="wren",
            requires=[{"package": "not-installed", "range": {"introduced": "1.0.0", "fixed": None}}],
        )

        # Publish advisories on each target
        for adv_id, eco, pkg in (
            ("A-LIBZ-W", "wren", "libz"),
            ("A-LIBZ-C", "crane", "libz"),
            ("A-MID", "wren", "mid"),
            ("A-API", "wren", "api"),
            ("A-SOLO", "wren", "solo"),
            ("A-CYCA", "wren", "cyc-a"),
            ("A-CYCIN", "wren", "cyc-in-2"),
            ("A-BROKEN", "wren", "broken-dep"),
            ("A-UNRUN", "wren", "unrun-req-app"),
        ):
            self._advisory(
                adv_id,
                pkg,
                [{"introduced": None, "fixed": "9.0.0" if eco == "wren" else "9.0-1"}],
                severity=60,
                day=0,
                ecosystem=eco,
            )

        wren_pkgs = [
            "libz",
            "mid",
            "mid2",
            "worker",
            "api",
            "ztop",
            "solo",
            "cyc-a",
            "cyc-b",
            "entry",
            "cyc-in-1",
            "cyc-in-2",
            "broken-dep",
            "strict-app",
            "unrun-req-app",
        ]
        scan_items = [
            {
                "ecosystem": "wren",
                "package": p,
                "version": "1.0.0+scan" if p == "api" else "1.0.0",
            }
            for p in wren_pkgs
        ]
        scan_items.append({"ecosystem": "crane", "package": "libz", "version": "1.0-1"})
        self._scan("d1", 1, scan_items)

        exps = {
            e["advisory_id"]: e
            for e in self.client.request("GET", "/exposures", token="tok-ops").json()["exposures"]
        }
        self.assertEqual(exps["A-LIBZ-W"]["via"], ["api", "worker", "ztop"])
        self.assertEqual(exps["A-LIBZ-C"]["via"], ["libz"])
        self.assertEqual(exps["A-MID"]["via"], ["api", "worker"])
        self.assertEqual(exps["A-API"]["via"], ["api"])
        self.assertEqual(exps["A-SOLO"]["via"], ["solo"])
        self.assertEqual(exps["A-CYCA"]["via"], [])
        self.assertEqual(exps["A-CYCIN"]["via"], ["entry"])
        # Even though strict-app's range [2.0.0, 3.0.0) does NOT hold on broken-dep 1.0.0,
        # strict-app STILL requires broken-dep on the deployment -> broken-dep is not top-level!
        self.assertEqual(exps["A-BROKEN"]["via"], ["strict-app"])
        self.assertEqual(exps["A-UNRUN"]["via"], ["unrun-req-app"])

        # Re-scan removing worker and adding libz-only standalone on day 2:
        # via updates on open exposure A-LIBZ-W without altering opened_day=1 or fix_by!
        old_fix_by = exps["A-LIBZ-W"]["fix_by"]
        self._scan(
            "d1",
            2,
            [
                {"ecosystem": "wren", "package": "libz", "version": "1.0.0"},
                {"ecosystem": "wren", "package": "mid", "version": "1.0.0"},
                {"ecosystem": "wren", "package": "api", "version": "1.0.0"},
            ],
        )
        exps2 = {
            e["advisory_id"]: e
            for e in self.client.request("GET", "/exposures", token="tok-ops").json()["exposures"]
        }
        self.assertEqual(exps2["A-LIBZ-W"]["via"], ["api"])
        self.assertEqual(exps2["A-LIBZ-W"]["opened_day"], 1)
        self.assertEqual(exps2["A-LIBZ-W"]["fix_by"], old_fix_by)

        # Verify pure compute_via helper agrees
        self.assertEqual(
            compute_via(
                {"wren": {"libz": "1.0.0", "mid": "1.0.0", "api": "1.0.0"}},
                {
                    ("wren", "mid", canonical_version_key("wren", "1.0.0")): [
                        {"package": "libz", "range": {"introduced": "1.0.0", "fixed": "2.0.0"}}
                    ],
                    ("wren", "api", canonical_version_key("wren", "1.0.0")): [
                        {"package": "mid", "range": {"introduced": "1.0.0", "fixed": "2.0.0"}}
                    ],
                },
                "wren",
                "libz",
            ),
            ["api"],
        )

    def test_plans_co_upgrade_spec_example_rules_3_and_4(self) -> None:
        # 1) Exact Stage 3 specification example:
        # libz, api, worker at 1.0.0; api 1.0.0 & worker 1.0.0 require libz < 1.1.0; advisory on libz < 1.1.0.
        # api 2.0.0 requires libz >= 1.1.0; worker 2.0.0 requires libz [1.1.0, 2.0.0).
        # libz 1.1.0 and libz 2.0.0 are both released.
        self._release("libz", "1.0.0", 0)
        self._release("libz", "1.1.0", 0)
        self._release("libz", "2.0.0", 0)
        self._release(
            "api",
            "1.0.0",
            0,
            requires=[{"package": "libz", "range": {"introduced": None, "fixed": "1.1.0"}}],
        )
        self._release(
            "api",
            "2.0.0",
            0,
            requires=[{"package": "libz", "range": {"introduced": "1.1.0", "fixed": None}}],
        )
        self._release(
            "worker",
            "1.0.0",
            0,
            requires=[{"package": "libz", "range": {"introduced": None, "fixed": "1.1.0"}}],
        )
        self._release(
            "worker",
            "2.0.0",
            0,
            requires=[{"package": "libz", "range": {"introduced": "1.1.0", "fixed": "2.0.0"}}],
        )
        self._advisory("A-SPEC", "libz", [{"introduced": None, "fixed": "1.1.0"}], severity=80, day=0)
        self._scan(
            "d1",
            0,
            [
                {"package": "libz", "version": "1.0.0"},
                {"package": "api", "version": "1.0.0"},
                {"package": "worker", "version": "1.0.0"},
            ],
        )

        # Day 7 (d1 window 0), slots=2 -> no Rule-3-valid set closes A-SPEC within 2 slots -> []
        p_two = self.client.request(
            "POST", "/plans", token="tok-ops", idempotency_key=new_key(), json_body={"day": 7, "slots": 2}
        )
        self.assertEqual(p_two.status, 201, p_two.text)
        self.assertEqual(p_two.json()["plan"]["upgrades"], [])

        # Day 14 (d1 window 0), slots=3 -> Rule 4 requires closing A-SPEC: api->2.0.0, worker->2.0.0, libz->1.1.0 (NOT 2.0.0!)
        p_three = self.client.request(
            "POST", "/plans", token="tok-ops", idempotency_key=new_key(), json_body={"day": 14, "slots": 3}
        )
        self.assertEqual(p_three.status, 201, p_three.text)
        upgs = {(u["deployment_id"], u["package"]): u["version"] for u in p_three.json()["plan"]["upgrades"]}
        self.assertEqual(
            upgs,
            {("d1", "api"): "2.0.0", ("d1", "worker"): "2.0.0", ("d1", "libz"): "1.1.0"},
        )

        # 2) Rule 3 guards:
        # - Upgrading pkg whose requirement is unmet (or unrun) is forbidden
        # - Upgrading pkg that breaks an existing non-upgraded consumer's requirement is forbidden
        # - Pre-existing broken requirement between unrelated packages does NOT block upgrading a third package
        self.assertEqual(
            self.client.reset(
                {
                    "teams": [{"team_id": "t1", "token": "tok-t1"}],
                    "deployments": [
                        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0]},
                        {"deployment_id": "d2", "team_id": "t1", "criticality": 4, "windows": [0]},
                        {"deployment_id": "d3", "team_id": "t1", "criticality": 5, "windows": [0]},
                    ],
                    "feed_token": "tok-feed",
                    "scanner_token": "tok-scanner",
                    "ops_token": "tok-ops",
                }
            ).status,
            204,
        )
        # On d1 (wren):
        # - pinned-client 1.0.0 requires blocked-lib < 2.0.0 (no newer pinned-client exists), blocked-lib 1.0.0 exposed
        # - unrun-req-pkg 1.0.0 exposed, 2.0.0 requires missing-pkg >= 1.0.0 (not running on d1)
        # - bad-a 1.0.0 requires bad-b >= 2.0.0 while d1 runs bad-b 1.0.0 (unrelated pre-existing broken req!)
        # - good 1.0.0 exposed, 2.0.0 has requires=[] -> MUST be upgraded despite unrelated bad-a->bad-b!
        self._release("blocked-lib", "1.0.0", 0, ecosystem="wren")
        self._release("blocked-lib", "2.0.0", 0, ecosystem="wren")
        self._release(
            "pinned-client",
            "1.0.0",
            0,
            ecosystem="wren",
            requires=[{"package": "blocked-lib", "range": {"introduced": "1.0.0", "fixed": "2.0.0"}}],
        )
        self._release("unrun-req-pkg", "1.0.0", 0, ecosystem="wren")
        self._release(
            "unrun-req-pkg",
            "2.0.0",
            0,
            ecosystem="wren",
            requires=[{"package": "missing-pkg", "range": {"introduced": "1.0.0", "fixed": None}}],
        )
        self._release(
            "bad-a",
            "1.0.0",
            0,
            ecosystem="wren",
            requires=[{"package": "bad-b", "range": {"introduced": "2.0.0", "fixed": None}}],
        )
        self._release("bad-b", "1.0.0", 0, ecosystem="wren")
        self._release("good", "1.0.0", 0, ecosystem="wren")
        self._release("good", "2.0.0", 0, ecosystem="wren")

        # On d2 & d3 (wren): shared-slot co-upgrade pair (co-api 1.0.0 -> 2.0.0, co-lib 1.0.0 -> 2.0.0)
        self._release("co-lib", "1.0.0", 0, ecosystem="wren")
        self._release("co-lib", "2.0.0", 0, ecosystem="wren")
        self._release(
            "co-api",
            "1.0.0",
            0,
            ecosystem="wren",
            requires=[{"package": "co-lib", "range": {"introduced": "1.0.0", "fixed": "2.0.0"}}],
        )
        self._release(
            "co-api",
            "2.0.0",
            0,
            ecosystem="wren",
            requires=[{"package": "co-lib", "range": {"introduced": "2.0.0", "fixed": None}}],
        )

        self._advisory("A-BLK", "blocked-lib", [{"introduced": "1.0.0", "fixed": "2.0.0"}], severity=90, day=0, ecosystem="wren")
        self._advisory("A-UNR", "unrun-req-pkg", [{"introduced": "1.0.0", "fixed": "2.0.0"}], severity=90, day=0, ecosystem="wren")
        self._advisory("A-GOOD", "good", [{"introduced": "1.0.0", "fixed": "2.0.0"}], severity=50, day=0, ecosystem="wren")
        self._advisory("A-COLIB", "co-lib", [{"introduced": "1.0.0", "fixed": "2.0.0"}], severity=80, day=0, ecosystem="wren")

        self._scan(
            "d1",
            0,
            [
                {"ecosystem": "wren", "package": "pinned-client", "version": "1.0.0"},
                {"ecosystem": "wren", "package": "blocked-lib", "version": "1.0.0"},
                {"ecosystem": "wren", "package": "unrun-req-pkg", "version": "1.0.0"},
                {"ecosystem": "wren", "package": "bad-a", "version": "1.0.0"},
                {"ecosystem": "wren", "package": "bad-b", "version": "1.0.0"},
                {"ecosystem": "wren", "package": "good", "version": "1.0.0"},
            ],
        )
        self._scan(
            "d2",
            0,
            [
                {"ecosystem": "wren", "package": "co-api", "version": "1.0.0"},
                {"ecosystem": "wren", "package": "co-lib", "version": "1.0.0"},
            ],
        )
        self._scan(
            "d3",
            0,
            [
                {"ecosystem": "wren", "package": "co-api", "version": "1.0.0"},
                {"ecosystem": "wren", "package": "co-lib", "version": "1.0.0"},
            ],
        )

        # Check plan with slots=10 on day 7 using exact Rule 3 & Rule 4 validator:
        # - d1 can ONLY upgrade good -> 2.0.0 (blocked-lib and unrun-req-pkg cannot satisfy Rule 3)
        # - d2 and d3 BOTH co-upgrade co-api->2.0.0 & co-lib->2.0.0 (taking 2 shared slots; 1 + 2 = 3 <= 10)
        plan_res = self.client.request(
            "POST", "/plans", token="tok-ops", idempotency_key=new_key(), json_body={"day": 7, "slots": 10}
        )
        self.assertEqual(plan_res.status, 201, plan_res.text)
        plan = plan_res.json()["plan"]

        deployments_meta = {
            "d1": {"windows": [0]},
            "d2": {"windows": [0]},
            "d3": {"windows": [0]},
        }
        running_by_dep = {
            "d1": {
                "wren": {
                    "pinned-client": "1.0.0",
                    "blocked-lib": "1.0.0",
                    "unrun-req-pkg": "1.0.0",
                    "bad-a": "1.0.0",
                    "bad-b": "1.0.0",
                    "good": "1.0.0",
                }
            },
            "d2": {"wren": {"co-api": "1.0.0", "co-lib": "1.0.0"}},
            "d3": {"wren": {"co-api": "1.0.0", "co-lib": "1.0.0"}},
        }
        releases_by_pkg = {
            ("wren", "blocked-lib"): ["1.0.0", "2.0.0"],
            ("wren", "pinned-client"): ["1.0.0"],
            ("wren", "unrun-req-pkg"): ["1.0.0", "2.0.0"],
            ("wren", "bad-a"): ["1.0.0"],
            ("wren", "bad-b"): ["1.0.0"],
            ("wren", "good"): ["1.0.0", "2.0.0"],
            ("wren", "co-lib"): ["1.0.0", "2.0.0"],
            ("wren", "co-api"): ["1.0.0", "2.0.0"],
        }
        rel_reqs = {
            ("wren", "pinned-client", canonical_version_key("wren", "1.0.0")): [
                {"package": "blocked-lib", "range": {"introduced": "1.0.0", "fixed": "2.0.0"}}
            ],
            ("wren", "unrun-req-pkg", canonical_version_key("wren", "2.0.0")): [
                {"package": "missing-pkg", "range": {"introduced": "1.0.0", "fixed": None}}
            ],
            ("wren", "bad-a", canonical_version_key("wren", "1.0.0")): [
                {"package": "bad-b", "range": {"introduced": "2.0.0", "fixed": None}}
            ],
            ("wren", "co-api", canonical_version_key("wren", "1.0.0")): [
                {"package": "co-lib", "range": {"introduced": "1.0.0", "fixed": "2.0.0"}}
            ],
            ("wren", "co-api", canonical_version_key("wren", "2.0.0")): [
                {"package": "co-lib", "range": {"introduced": "2.0.0", "fixed": None}}
            ],
        }
        open_exps = self.client.request("GET", "/exposures", token="tok-ops").json()["exposures"]
        adv_map = {
            "A-BLK": {"ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}]},
            "A-UNR": {"ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}]},
            "A-GOOD": {"ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}]},
            "A-COLIB": {"ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}]},
        }
        violations = verify_plan_rules_3_and_4(
            plan=plan,
            day=7,
            slots=10,
            deployments=deployments_meta,
            frozen_deployments=set(),
            running_by_dep=running_by_dep,
            releases_by_pkg=releases_by_pkg,
            yanked=set(),
            release_requires=rel_reqs,
            open_exposures=open_exps,
            advisories=adv_map,
            check_rule4_exhaustive=True,
        )
        self.assertEqual(violations, [], f"Rule 3/4 violations: {violations}")
        # Verify d1 upgraded good->2.0.0 and did NOT upgrade blocked-lib or unrun-req-pkg
        upg_set = {(u["deployment_id"], u["package"], u["version"]) for u in plan["upgrades"]}
        self.assertIn(("d1", "good", "2.0.0"), upg_set)
        self.assertIn(("d2", "co-api", "2.0.0"), upg_set)
        self.assertIn(("d2", "co-lib", "2.0.0"), upg_set)
        self.assertIn(("d3", "co-api", "2.0.0"), upg_set)
        self.assertIn(("d3", "co-lib", "2.0.0"), upg_set)
        self.assertEqual(len(upg_set), 5)

        # 3) Shared-slot co-upgrade with exact slots=2 across d2 and d3 (incremental slot cost=0 for d3!),
        # plus frozen deployment and yanked co-upgrade candidate blocking.
        self.assertEqual(
            self.client.request(
                "POST",
                "/freezes",
                token="tok-ops",
                idempotency_key=new_key(),
                json_body={"deployment_id": "d1", "from": 14, "until": 14, "day": 7},
            ).status,
            201,
        )
        plan_shared = self.client.request(
            "POST", "/plans", token="tok-ops", idempotency_key=new_key(), json_body={"day": 14, "slots": 2}
        )
        self.assertEqual(plan_shared.status, 201, plan_shared.text)
        violations_shared = verify_plan_rules_3_and_4(
            plan=plan_shared.json()["plan"],
            day=14,
            slots=2,
            deployments=deployments_meta,
            frozen_deployments={"d1"},
            running_by_dep=running_by_dep,
            releases_by_pkg=releases_by_pkg,
            yanked=set(),
            release_requires=rel_reqs,
            open_exposures=open_exps,
            advisories=adv_map,
            check_rule4_exhaustive=True,
        )
        self.assertEqual(violations_shared, [], f"Shared-slot Rule 3/4 violations: {violations_shared}")
        # Now yank co-api 2.0.0 on day 14 -> on day 21 no non-yanked co-api closes Rule 3 for d2/d3!
        self.assertEqual(
            self.client.request(
                "POST",
                "/yanks",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"ecosystem": "wren", "package": "co-api", "version": "2.0.0", "day": 14},
            ).status,
            200,
        )
        plan_yanked = self.client.request(
            "POST", "/plans", token="tok-ops", idempotency_key=new_key(), json_body={"day": 21, "slots": 10}
        )
        self.assertEqual(plan_yanked.status, 201, plan_yanked.text)
        yanked_upgs = {(u["deployment_id"], u["package"], u["version"]) for u in plan_yanked.json()["plan"]["upgrades"]}
        self.assertEqual(yanked_upgs, {("d1", "good", "2.0.0")})

    def test_reading_the_past_as_of_validation_precedence_and_history(self) -> None:
        # On fresh reset (highest_accepted_day=0): as_of=0 works; as_of=1 -> 422
        self.assertEqual(
            self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 0}).json(),
            {"day": 0, "open_exposures": 0, "overdue": 0, "exploited_open": 0, "risk": 0},
        )
        self.assertEqual(
            self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 0}).json(),
            {"exposures": [], "has_more": False},
        )
        d1_day0 = self.client.request("GET", "/deployments/d1", token="tok-t1", query={"as_of": 0})
        self.assertEqual(d1_day0.status, 200)
        self.assertEqual(
            d1_day0.json()["deployment"],
            {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3], "packages": [], "last_scan_day": None},
        )
        assert_error(self, self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 1}), 422, "validation_failed")

        # Day 1: releases & advisory (sev=90 -> fix_by = opened_day + 7) & initial scan of d1
        self._release("libz", "1.0.0", 1, ecosystem="wren")
        self._release("libz", "2.0.0", 1, ecosystem="wren")
        self._release("app", "1.0.0", 1, ecosystem="wren")
        self._release(
            "app",
            "2.0.0",
            1,
            ecosystem="wren",
            requires=[{"package": "libz", "range": {"introduced": "1.0.0", "fixed": None}}],
        )
        self._advisory("A1", "libz", [{"introduced": "1.0.0", "fixed": "2.0.0"}], severity=90, likelihood=500, day=1, ecosystem="wren")
        self._scan(
            "d1",
            1,
            [
                {"ecosystem": "wren", "package": "app", "version": "1.0.0"},
                {"ecosystem": "wren", "package": "libz", "version": "1.0.0"},
            ],
        )

        # Day 2: re-scan d1 upgrading app to 2.0.0 (which requires libz!) while libz stays 1.0.0
        # -> via on open exposure d1/A1 changes from ["libz"] to ["app"], opened_day stays 1, fix_by stays 8!
        self._scan(
            "d1",
            2,
            [
                {"ecosystem": "wren", "package": "app", "version": "2.0.0"},
                {"ecosystem": "wren", "package": "libz", "version": "1.0.0"},
            ],
        )

        # Day 3: multiple same-day requests on d1:
        # scan 1 closes A1 (libz 2.0.0), scan 2 re-opens A1 (libz 1.0.0, new opened_day=3, fix_by=10!)
        # change 1 sets criticality=4, change 2 sets criticality=5 and windows=[2, 5]
        self._scan("d1", 3, [{"ecosystem": "wren", "package": "app", "version": "2.0.0"}, {"ecosystem": "wren", "package": "libz", "version": "2.0.0"}])
        self._scan("d1", 3, [{"ecosystem": "wren", "package": "app", "version": "2.0.0"}, {"ecosystem": "wren", "package": "libz", "version": "1.0.0"}])
        self.assertEqual(
            self.client.request(
                "POST", "/deployments/d1/changes", token="tok-ops", idempotency_key=new_key(), json_body={"day": 3, "criticality": 4}
            ).status,
            200,
        )
        self.assertEqual(
            self.client.request(
                "POST", "/deployments/d1/changes", token="tok-ops", idempotency_key=new_key(), json_body={"day": 3, "criticality": 5, "windows": [2, 5]}
            ).status,
            200,
        )

        # Day 5: flag A1 exploited; scan d2 (crit=5) with libz 1.0.0 (opens d2/A1 with opened_day=5, fix_by=12)
        self.assertEqual(
            self.client.request(
                "POST", "/advisories/A1/exploited", token="tok-feed", idempotency_key=new_key(), json_body={"day": 5}
            ).status,
            200,
        )
        self._scan("d2", 5, [{"ecosystem": "wren", "package": "libz", "version": "1.0.0"}])

        # Day 11: close d1/A1 via scan (libz 2.0.0); d2/A1 remains open (fix_by=12 -> not overdue on day 11).
        # Also plan on day 11 (doesn't change running packages).
        self._scan("d1", 11, [{"ecosystem": "wren", "package": "app", "version": "2.0.0"}, {"ecosystem": "wren", "package": "libz", "version": "2.0.0"}])
        self.assertEqual(
            self.client.request(
                "POST", "/plans", token="tok-ops", idempotency_key=new_key(), json_body={"day": 11, "slots": 5}
            ).status,
            201,
        )

        # Validate as_of query parameter & §4 precedence at highest_accepted_day=11
        for bad_as_of in ("-1", "12", "abc", "1.5", "true", ""):
            assert_error(self, self.client.request("GET", "/summary", token="tok-ops", query={"as_of": bad_as_of}), 422, "validation_failed")
            assert_error(self, self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": bad_as_of}), 422, "validation_failed")
            assert_error(self, self.client.request("GET", "/deployments/d1", token="tok-ops", query={"as_of": bad_as_of}), 422, "validation_failed")

        # Auth (401), RBAC (403), and deployment path ID / team isolation (404) precede as_of validation (422)
        assert_error(self, self.client.request("GET", "/summary", query={"as_of": "bad"}), 401, "unauthenticated")
        assert_error(self, self.client.request("GET", "/summary", token="tok-t1", query={"as_of": "bad"}), 403, "forbidden")
        assert_error(self, self.client.request("GET", "/deployments/missing", token="tok-ops", query={"as_of": "bad"}), 404, "not_found")
        assert_error(self, self.client.request("GET", "/deployments/d3", token="tok-t1", query={"as_of": "bad"}), 404, "not_found")
        # limit and after checked before as_of on GET /exposures (all return 422)
        assert_error(self, self.client.request("GET", "/exposures", token="tok-ops", query={"limit": 0, "as_of": "bad"}), 422, "validation_failed")
        assert_error(self, self.client.request("GET", "/exposures", token="tok-ops", query={"after": "bad", "as_of": "bad"}), 422, "validation_failed")

        # Historical snapshot checks across days 0..11:
        # Day 0
        self.assertEqual(self.client.request("GET", "/deployments/d1", token="tok-ops", query={"as_of": 0}).json()["deployment"]["last_scan_day"], None)

        # Day 1: d1/A1 open, via=["libz"], crit=3, not exploited, not overdue
        e1 = self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 1}).json()["exposures"]
        self.assertEqual(len(e1), 1)
        self.assertEqual(e1[0]["via"], ["libz"])
        self.assertEqual(e1[0]["opened_day"], 1)
        self.assertEqual(e1[0]["fix_by"], 8)
        self.assertFalse(e1[0]["exploited"])
        self.assertFalse(e1[0]["overdue"])
        self.assertEqual(
            self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 1}).json(),
            {"day": 1, "open_exposures": 1, "overdue": 0, "exploited_open": 0, "risk": expected_weight(criticality=3, severity=90, exploited_day=5, fix_by=8, day=1)},
        )

        # Day 2: d1/A1 open, via=["app"], d1 packages has app@2.0.0
        e2 = self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 2}).json()["exposures"]
        self.assertEqual(e2[0]["via"], ["app"])
        self.assertEqual(e2[0]["opened_day"], 1)
        d1_2 = self.client.request("GET", "/deployments/d1", token="tok-ops", query={"as_of": 2}).json()["deployment"]
        self.assertEqual(d1_2["last_scan_day"], 2)
        self.assertEqual(d1_2["criticality"], 3)

        # Day 3: end-of-day wins -> d1 crit=5, windows=[2,5], d1/A1 opened_day=3, fix_by=10
        d1_3 = self.client.request("GET", "/deployments/d1", token="tok-ops", query={"as_of": 3}).json()["deployment"]
        self.assertEqual(d1_3["criticality"], 5)
        self.assertEqual(d1_3["windows"], [2, 5])
        self.assertEqual(d1_3["last_scan_day"], 3)
        e3 = self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 3}).json()["exposures"]
        self.assertEqual(e3[0]["opened_day"], 3)
        self.assertEqual(e3[0]["fix_by"], 10)
        self.assertEqual(
            self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 3}).json(),
            {"day": 3, "open_exposures": 1, "overdue": 0, "exploited_open": 0, "risk": expected_weight(criticality=5, severity=90, exploited_day=5, fix_by=10, day=3)},
        )

        # Day 5: d1/A1 & d2/A1 both open and exploited; neither overdue
        e5 = self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 5}).json()["exposures"]
        self.assertEqual([(x["deployment_id"], x["exploited"], x["overdue"]) for x in e5], [("d1", True, False), ("d2", True, False)])
        self.assertEqual(
            self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 5}).json(),
            {
                "day": 5,
                "open_exposures": 2,
                "overdue": 0,
                "exploited_open": 2,
                "risk": (
                    expected_weight(criticality=5, severity=90, exploited_day=5, fix_by=10, day=5)
                    + expected_weight(criticality=5, severity=90, exploited_day=5, fix_by=12, day=5)
                ),
            },
        )

        # Day 10: d1/A1 NOT overdue yet (10 == fix_by 10), d2/A1 NOT overdue
        e10 = self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 10}).json()["exposures"]
        self.assertEqual([x["overdue"] for x in e10], [False, False])

        # Day 11: d1/A1 closed on day 11; only d2/A1 open!
        e11 = self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 11}).json()["exposures"]
        self.assertEqual([(x["deployment_id"], x["via"], x["exploited"], x["overdue"]) for x in e11], [("d2", ["libz"], True, False)])
        self.assertEqual(
            self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 11}).json(),
            {
                "day": 11,
                "open_exposures": 1,
                "overdue": 0,
                "exploited_open": 1,
                "risk": expected_weight(criticality=5, severity=90, exploited_day=5, fix_by=12, day=11),
            },
        )

        # Other query params (limit, after, ecosystem, deployment_id, team scoping) work on as_of=5
        p1 = self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 5, "limit": 1}).json()
        self.assertTrue(p1["has_more"])
        self.assertEqual([x["deployment_id"] for x in p1["exposures"]], ["d1"])
        p2 = self.client.request(
            "GET", "/exposures", token="tok-ops", query={"as_of": 5, "limit": 1, "after": "d1/A1", "ecosystem": "wren"}
        ).json()
        self.assertFalse(p2["has_more"])
        self.assertEqual([x["deployment_id"] for x in p2["exposures"]], ["d2"])
        self.assertEqual(
            [x["deployment_id"] for x in self.client.request("GET", "/exposures", token="tok-t1", query={"as_of": 5, "deployment_id": "d2"}).json()["exposures"]],
            ["d2"],
        )
        assert_error(
            self,
            self.client.request("GET", "/exposures", token="tok-t1", query={"as_of": 5, "deployment_id": "d3"}),
            404,
            "not_found",
        )
        assert_error(
            self,
            self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 5, "ecosystem": "plain"}).json()
            if False
            else self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 5, "ecosystem": "bad"}),
            422,
            "validation_failed",
        )
        self.assertEqual(
            self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 5, "ecosystem": "plain"}).json()["exposures"],
            [],
        )
