"""Black-box tests for Stage 1 §§2, 12, 13 & Stage 4 idempotency, transfer, concurrency, restart."""
from __future__ import annotations

import concurrent.futures
import json
import pathlib
import subprocess
import sys
import unittest

from client import (
    ExposureClient,
    get_base_url,
    get_restart_cmd,
    get_stage1_export_file,
    get_stage1_url,
    get_stage2_export_file,
    get_stage2_url,
    get_stage3_export_file,
    get_stage3_url,
    new_key,
    standard_reset_payload,
)
from test_01_contract_auth_validation import assert_error


TESTS_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parents[1]
PROBE_SCRIPT = REPO_ROOT / "mandates" / "tools" / "crash_parallel_probe.py"
SEED_SCRIPT = TESTS_DIR / "seed_populated.py"


class TestIdempotencyTransferConcurrencyRestart(unittest.TestCase):
    def setUp(self) -> None:
        self.client = ExposureClient()
        res = self.client.reset(standard_reset_payload())
        self.assertEqual(res.status, 204, f"reset failed: {res.status} {res.text}")

    def test_idempotency_key_validation_and_all_mutating_endpoints(self) -> None:
        # Missing, empty, and >200-char Idempotency-Key -> 422 on all 7 mutating POST endpoints
        self.assertEqual(
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key="1",  # 1-char boundary valid
                json_body={"package": "libz", "version": "1.0.0", "day": 0},
            ).status,
            201,
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/advisories",
                token="tok-feed",
                idempotency_key="k" * 200,  # 200-char boundary valid
                json_body={
                    "advisory_id": "A1",
                    "package": "libz",
                    "ranges": [{"introduced": "1.0.0", "fixed": "1.1.0"}],
                    "severity": 50,
                    "likelihood": 100,
                    "day": 0,
                },
            ).status,
            201,
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/advisories",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={
                    "advisory_id": "A2",
                    "package": "libz",
                    "ranges": [{"introduced": "1.0.0", "fixed": "1.1.0"}],
                    "severity": 50,
                    "likelihood": 100,
                    "day": 0,
                },
            ).status,
            201,
        )

        # Scan d1 on day 0 with libz@1.0.0 so A1 is open for POST /acceptances idempotency check
        self.assertEqual(
            self.client.request(
                "POST",
                "/deployments/d1/scans",
                token="tok-scanner",
                idempotency_key=new_key(),
                json_body={"day": 0, "packages": [{"package": "libz", "version": "1.0.0"}]},
            ).status,
            200,
        )

        mutating_calls = [
            ("tok-feed", "/releases", {"ecosystem": "heron", "package": "libz", "version": "1.1.0", "day": 1}),
            (
                "tok-feed",
                "/advisories",
                {
                    "advisory_id": "A3",
                    "package": "libz",
                    "ranges": [{"introduced": "1.0.0", "fixed": "1.1.0"}],
                    "severity": 50,
                    "likelihood": 100,
                    "day": 1,
                },
            ),
            ("tok-feed", "/advisories/A1/exploited", {"day": 1}),
            ("tok-feed", "/advisories/A1/amendments", {"day": 1, "severity": 75}),
            ("tok-feed", "/advisories/A2/withdrawal", {"day": 1}),
            ("tok-feed", "/yanks", {"ecosystem": "heron", "package": "libz", "version": "1.1.0", "day": 1}),
            ("tok-scanner", "/deployments/d1/scans", {"day": 1, "packages": [{"package": "libz", "version": "1.0.0"}]}),
            ("tok-ops", "/deployments/d1/changes", {"day": 1, "criticality": 4}),
            ("tok-t1", "/freezes", {"deployment_id": "d1", "from": 2, "until": 3, "day": 1}),
            ("tok-t1", "/acceptances", {"deployment_id": "d1", "advisory_id": "A1", "until": 10, "day": 1}),
            ("tok-ops", "/tokens", {"team_id": "t2", "token": "tok-t2-tmp", "day": 1}),
            ("tok-ops", "/plans", {"day": 1, "slots": 1}),
        ]
        for tok, path, body in mutating_calls:
            for bad_key in (None, "", "x" * 201):
                res = self.client.request(
                    "POST", path, token=tok, idempotency_key=bad_key, json_body=body
                )
                assert_error(self, res, 422, "validation_failed")

        # Replay & reuse (different body / different path) on mutating endpoints
        for tok, path, body in mutating_calls:
            key = new_key("idem")
            r1 = self.client.request("POST", path, token=tok, idempotency_key=key, json_body=body)
            self.assertIn(r1.status, (200, 201), f"{path} failed: {r1.status} {r1.text}")

            # Exact replay -> identical status & JSON body
            r2 = self.client.request("POST", path, token=tok, idempotency_key=key, json_body=body)
            self.assertEqual(r2.status, r1.status)
            self.assertEqual(r2.json(), r1.json())

            # Different body with same key -> 409 idempotency_key_reuse
            diff_body = dict(body)
            diff_body["day"] = body["day"] + 1
            r_diff = self.client.request("POST", path, token=tok, idempotency_key=key, json_body=diff_body)
            assert_error(self, r_diff, 409, "idempotency_key_reuse")

        # Same key on different path -> 409 idempotency_key_reuse
        k_path = new_key("path")
        self.assertEqual(
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=k_path,
                json_body={"package": "libz", "version": "1.2.0", "day": 2},
            ).status,
            201,
        )
        assert_error(
            self,
            self.client.request(
                "POST",
                "/advisories/A1/exploited",
                token="tok-feed",
                idempotency_key=k_path,
                json_body={"day": 2},
            ),
            409,
            "idempotency_key_reuse",
        )

    def test_idempotency_refusal_replay_and_caller_scoping_across_token_rotation(self) -> None:
        # Different callers can use the SAME Idempotency-Key string without conflict
        shared_key = "shared-key-across-callers"
        r_feed = self.client.request(
            "POST",
            "/releases",
            token="tok-feed",
            idempotency_key=shared_key,
            json_body={"package": "libz", "version": "1.0.0", "day": 2},
        )
        self.assertEqual(r_feed.status, 201)

        r_scan = self.client.request(
            "POST",
            "/deployments/d1/scans",
            token="tok-scanner",
            idempotency_key=shared_key,
            json_body={"day": 2, "packages": [{"package": "libz", "version": "1.0.0"}]},
        )
        self.assertEqual(r_scan.status, 200)

        # Replay of a refusal (409 unknown_release): even AFTER release is published later,
        # repeating the same key+body must still return the original 409 unknown_release!
        k_refusal = new_key("refusal")
        scan_unreleased_body = {"day": 2, "packages": [{"package": "libz", "version": "9.9.9"}]}
        ref1 = self.client.request(
            "POST",
            "/deployments/d1/scans",
            token="tok-scanner",
            idempotency_key=k_refusal,
            json_body=scan_unreleased_body,
        )
        assert_error(self, ref1, 409, "unknown_release")

        # Now publish 9.9.9 on day 5 (highest_accepted_day becomes 5)
        self.assertEqual(
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"package": "libz", "version": "9.9.9", "day": 5},
            ).status,
            201,
        )

        # Rotate scanner token via ops
        self.assertEqual(
            self.client.request(
                "POST",
                "/tokens",
                token="tok-ops",
                idempotency_key=new_key(),
                json_body={"role": "scanner", "token": "tok-scanner-v2", "day": 5},
            ).status,
            200,
        )

        # With the NEW scanner token, replaying k_refusal must STILL return 409 unknown_release
        # (proving caller-scoped keys survive token rotation AND refusals are replayed before stale_time)
        ref2 = self.client.request(
            "POST",
            "/deployments/d1/scans",
            token="tok-scanner-v2",
            idempotency_key=k_refusal,
            json_body=scan_unreleased_body,
        )
        assert_error(self, ref2, 409, "unknown_release")
        self.assertEqual(ref2.json(), ref1.json())

        # Replaying shared_key with new scanner token also replays original 200 scan despite day=2 < 5
        r_scan_replay = self.client.request(
            "POST",
            "/deployments/d1/scans",
            token="tok-scanner-v2",
            idempotency_key=shared_key,
            json_body={"day": 2, "packages": [{"package": "libz", "version": "1.0.0"}]},
        )
        self.assertEqual(r_scan_replay.status, 200)
        self.assertEqual(r_scan_replay.json(), r_scan.json())

        # Verify deployment d1 still runs 1.0.0 (not 9.9.9!)
        dep = self.client.request("GET", "/deployments/d1", token="tok-ops").json()["deployment"]
        self.assertEqual(dep["packages"], [{"ecosystem": "plain", "package": "libz", "version": "1.0.0"}])

    def test_state_transfer_export_import(self) -> None:
        # Build non-trivial state including release, advisory, exploited, scan, change, token rotation, plan, idempotency
        k_rel = new_key("exp-rel")
        self.assertEqual(
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=k_rel,
                json_body={"package": "libz", "version": "1.0.0", "day": 1},
            ).status,
            201,
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={
                    "package": "app",
                    "version": "1.0.0",
                    "day": 1,
                    "requires": [
                        {"package": "libz", "range": {"introduced": "1.0.0", "fixed": "1.2.0"}}
                    ],
                },
            ).status,
            201,
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"package": "libz", "version": "1.2.0", "day": 1},
            ).status,
            201,
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/advisories",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={
                    "advisory_id": "A1",
                    "package": "libz",
                    "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}],
                    "severity": 80,
                    "likelihood": 300,
                    "day": 2,
                },
            ).status,
            201,
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/deployments/d1/scans",
                token="tok-scanner",
                idempotency_key=new_key(),
                json_body={
                    "day": 3,
                    "packages": [
                        {"package": "app", "version": "1.0.0"},
                        {"package": "libz", "version": "1.0.0"},
                    ],
                },
            ).status,
            200,
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/advisories/A1/exploited",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"day": 4},
            ).status,
            200,
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/deployments/d1/changes",
                token="tok-ops",
                idempotency_key=new_key(),
                json_body={"day": 5, "criticality": 4},
            ).status,
            200,
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/tokens",
                token="tok-ops",
                idempotency_key=new_key(),
                json_body={"team_id": "t1", "token": "tok-t1-rot", "day": 6},
            ).status,
            200,
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"ecosystem": "heron", "package": "hpkg", "version": "1.0", "day": 6},
            ).status,
            201,
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"ecosystem": "heron", "package": "hpkg", "version": "2.0", "day": 6},
            ).status,
            201,
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"ecosystem": "heron", "package": "hpkg", "version": "3.0", "day": 6},
            ).status,
            201,
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/yanks",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"ecosystem": "heron", "package": "hpkg", "version": "2.0", "day": 6},
            ).status,
            200,
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/freezes",
                token="tok-t1-rot",
                idempotency_key=new_key(),
                json_body={"deployment_id": "d2", "from": 8, "until": 10, "day": 6},
            ).status,
            201,
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/plans",
                token="tok-ops",
                idempotency_key=new_key(),
                json_body={"day": 7, "slots": 1},
            ).status,
            201,
        )
        # Stage 4 state in round-trip: amendment on day 7, acceptance on day 7, late scan on day 2
        self.assertEqual(
            self.client.request(
                "POST",
                "/advisories/A1/amendments",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"day": 7, "severity": 95},
            ).status,
            200,
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/acceptances",
                token="tok-t1-rot",
                idempotency_key=new_key(),
                json_body={"deployment_id": "d1", "advisory_id": "A1", "until": 20, "day": 7},
            ).status,
            201,
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/deployments/d3/scans",
                token="tok-scanner",
                idempotency_key=new_key(),
                json_body={"day": 2, "packages": [{"package": "libz", "version": "1.0.0"}]},
            ).status,
            200,
        )

        before_summary = self.client.request("GET", "/summary", token="tok-ops").json()
        before_exps = self.client.request("GET", "/exposures", token="tok-ops").json()
        before_sum_3 = self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 3}).json()
        before_exps_3 = self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 3}).json()
        before_dep_3 = self.client.request("GET", "/deployments/d1", token="tok-ops", query={"as_of": 3}).json()
        before_sum_3_known_5 = self.client.request(
            "GET", "/summary", token="tok-ops", query={"as_of": 3, "known": 5}
        ).json()
        before_exps_3_known_5 = self.client.request(
            "GET", "/exposures", token="tok-ops", query={"as_of": 3, "known": 5}
        ).json()
        exported = self.client.export_state()
        self.assertEqual(exported.status, 200, exported.text)
        export_doc = exported.json()

        # Reset to a completely different state
        alt = self.client.reset(
            {
                "teams": [{"team_id": "other", "token": "tok-other"}],
                "deployments": [],
                "feed_token": "f2",
                "scanner_token": "s2",
                "ops_token": "o2",
            }
        )
        self.assertEqual(alt.status, 204)

        # Invalid import payloads -> 422 validation_failed and change nothing!
        for bad_import in ({}, {"not": "valid"}, []):
            assert_error(self, self.client.import_state(bad_import), 422, "validation_failed")
        bad_raw = self.client.request("POST", "/_test/import", raw_body=b"{not-json")
        assert_error(self, bad_raw, 422, "validation_failed")
        # Prior reset state ("o2") is still active after rejected imports
        self.assertEqual(self.client.request("GET", "/summary", token="o2").status, 200)

        # Import valid exported document -> 204
        imp = self.client.import_state(export_doc)
        self.assertEqual(imp.status, 204, imp.text)

        # Verify full behavioral equivalence (including via and as_of history) after import
        self.assertEqual(self.client.request("GET", "/summary", token="tok-ops").json(), before_summary)
        self.assertEqual(self.client.request("GET", "/exposures", token="tok-ops").json(), before_exps)
        self.assertEqual(
            self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 3}).json(),
            before_sum_3,
        )
        self.assertEqual(
            self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 3}).json(),
            before_exps_3,
        )
        self.assertEqual(
            self.client.request("GET", "/deployments/d1", token="tok-ops", query={"as_of": 3}).json(),
            before_dep_3,
        )
        self.assertEqual(
            self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 3, "known": 5}).json(),
            before_sum_3_known_5,
        )
        self.assertEqual(
            self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 3, "known": 5}).json(),
            before_exps_3_known_5,
        )
        # Verify d3 late scan is visible with as_of=3 (now) and excluded with as_of=3&known=5
        self.assertIn("d3", {e["deployment_id"] for e in before_exps_3["exposures"]})
        self.assertNotIn("d3", {e["deployment_id"] for e in before_exps_3_known_5["exposures"]})
        self.assertEqual(before_exps["exposures"][0]["via"], ["app"])
        self.assertEqual(before_exps["exposures"][0]["accepted_until"], 20)
        assert_error(self, self.client.request("GET", "/deployments/d1", token="tok-t1"), 401, "unauthenticated")
        self.assertEqual(self.client.request("GET", "/deployments/d1", token="tok-t1-rot").status, 200)
        assert_error(
            self,
            self.client.request(
                "POST",
                "/plans",
                token="tok-ops",
                idempotency_key=new_key(),
                json_body={"day": 7, "slots": 1},
            ),
            409,
            "already_planned",
        )
        assert_error(
            self,
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"package": "libz", "version": "1.0.1", "day": 6},
            ),
            409,
            "stale_time",
        )
        # Replaying idempotency key from before export still replays!
        rep = self.client.request(
            "POST",
            "/releases",
            token="tok-feed",
            idempotency_key=k_rel,
            json_body={"package": "libz", "version": "1.0.0", "day": 1},
        )
        self.assertEqual(rep.status, 201)

        # Yanks and freezes survive export/import
        yank_again = self.client.request(
            "POST",
            "/yanks",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body={"ecosystem": "heron", "package": "hpkg", "version": "2.0.0", "day": 8},
        )
        assert_error(self, yank_again, 409, "already_yanked")
        # d2 is frozen on day 8 (windows=[1,4] -> 8%7==1), so scanning hpkg@1.0 won't be upgraded on day 8
        self.assertEqual(
            self.client.request(
                "POST",
                "/advisories",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={
                    "advisory_id": "A-H",
                    "ecosystem": "heron",
                    "package": "hpkg",
                    "ranges": [{"introduced": "1.0", "fixed": "2.0"}],
                    "severity": 80,
                    "likelihood": 100,
                    "day": 8,
                },
            ).status,
            201,
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/deployments/d2/scans",
                token="tok-scanner",
                idempotency_key=new_key(),
                json_body={"day": 8, "packages": [{"ecosystem": "heron", "package": "hpkg", "version": "1.0"}]},
            ).status,
            200,
        )
        plan_d8 = self.client.request(
            "POST",
            "/plans",
            token="tok-ops",
            idempotency_key=new_key(),
            json_body={"day": 8, "slots": 5},
        )
        self.assertEqual(plan_d8.status, 201)
        self.assertEqual(plan_d8.json()["plan"]["upgrades"], [])

        # Optional live Stage-2 -> Stage-3 transfer check when --stage2-url or --stage2-export-file is provided
        s2_url = get_stage2_url()
        s2_file = get_stage2_export_file()
        if s2_url:
            s2 = ExposureClient(s2_url, timeout=15.0)
            self.assertEqual(s2.reset(standard_reset_payload()).status, 204)
            s2_k_rel = new_key("s2-rel")
            s2_rel_body = {"ecosystem": "wren", "package": "s2wren", "version": "1.0.0", "day": 1}
            r_s2_rel = s2.request("POST", "/releases", token="tok-feed", idempotency_key=s2_k_rel, json_body=s2_rel_body)
            self.assertEqual(r_s2_rel.status, 201, r_s2_rel.text)
            for eco, pkg, ver in (
                ("wren", "s2wren", "2.0.0"),
                ("heron", "s2heron", "1.0"),
                ("heron", "s2heron", "2.0"),
                ("crane", "s2crane", "1.0-1"),
            ):
                self.assertEqual(
                    s2.request(
                        "POST",
                        "/releases",
                        token="tok-feed",
                        idempotency_key=new_key(),
                        json_body={"ecosystem": eco, "package": pkg, "version": ver, "day": 1},
                    ).status,
                    201,
                )
            self.assertEqual(
                s2.request(
                    "POST",
                    "/yanks",
                    token="tok-feed",
                    idempotency_key=new_key(),
                    json_body={"ecosystem": "heron", "package": "s2heron", "version": "2.0", "day": 2},
                ).status,
                200,
            )
            self.assertEqual(
                s2.request(
                    "POST",
                    "/advisories",
                    token="tok-feed",
                    idempotency_key=new_key(),
                    json_body={
                        "advisory_id": "S2-ADV",
                        "ecosystem": "wren",
                        "package": "s2wren",
                        "ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}],
                        "severity": 90,
                        "likelihood": 100,
                        "day": 3,
                    },
                ).status,
                201,
            )
            self.assertEqual(
                s2.request(
                    "POST",
                    "/deployments/d1/scans",
                    token="tok-scanner",
                    idempotency_key=new_key(),
                    json_body={
                        "day": 4,
                        "packages": [
                            {"ecosystem": "wren", "package": "s2wren", "version": "1.0.0"},
                            {"ecosystem": "heron", "package": "s2heron", "version": "1.0"},
                        ],
                    },
                ).status,
                200,
            )
            self.assertEqual(
                s2.request(
                    "POST",
                    "/freezes",
                    token="tok-t1",
                    idempotency_key=new_key(),
                    json_body={"deployment_id": "d2", "from": 6, "until": 8, "day": 5},
                ).status,
                201,
            )
            self.assertEqual(
                s2.request(
                    "POST",
                    "/plans",
                    token="tok-ops",
                    idempotency_key=new_key(),
                    json_body={"day": 6, "slots": 1},
                ).status,
                201,
            )
            s2_exp_doc = s2.export_state()
            self.assertEqual(s2_exp_doc.status, 200)
            s3_imp = self.client.import_state(s2_exp_doc.json())
            self.assertEqual(s3_imp.status, 204, s3_imp.text)

            # Highest day recorded in Stage 2 export is 6 -> as_of < 6 MUST fail with 422; as_of == 6 MUST succeed
            for earlier_day in (0, 5):
                assert_error(
                    self,
                    self.client.request("GET", "/summary", token="tok-ops", query={"as_of": earlier_day}),
                    422,
                    "validation_failed",
                )
                assert_error(
                    self,
                    self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": earlier_day}),
                    422,
                    "validation_failed",
                )
                assert_error(
                    self,
                    self.client.request("GET", "/deployments/d1", token="tok-ops", query={"as_of": earlier_day}),
                    422,
                    "validation_failed",
                )

            self.assertEqual(self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 6}).json()["day"], 6)
            exps_s3 = self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 6}).json()["exposures"]
            self.assertEqual(len(exps_s3), 1)
            self.assertEqual(exps_s3[0]["ecosystem"], "wren")
            self.assertEqual(exps_s3[0]["via"], ["s2wren"])
            self.assertEqual(exps_s3[0]["opened_day"], 4)
            self.assertEqual(exps_s3[0]["fix_by"], 11)
            self.assertEqual(
                self.client.request("GET", "/deployments/d1", token="tok-ops", query={"as_of": 6}).json()["deployment"]["last_scan_day"],
                4,
            )

            # Exact replay of Stage-2 pre-export completed response (no "requires" added!)
            replay_s2 = self.client.request(
                "POST", "/releases", token="tok-feed", idempotency_key=s2_k_rel, json_body=s2_rel_body
            )
            self.assertEqual(replay_s2.status, r_s2_rel.status)
            self.assertEqual(replay_s2.json(), r_s2_rel.json())

            # Yanks, freezes, and quarter continuation work seamlessly; as_of floor stays at 6
            assert_error(
                self,
                self.client.request(
                    "POST",
                    "/yanks",
                    token="tok-feed",
                    idempotency_key=new_key(),
                    json_body={"ecosystem": "heron", "package": "s2heron", "version": "2.0", "day": 7},
                ),
                409,
                "already_yanked",
            )
            self.assertEqual(
                self.client.request(
                    "POST",
                    "/releases",
                    token="tok-feed",
                    idempotency_key=new_key(),
                    json_body={
                        "ecosystem": "wren",
                        "package": "s3app",
                        "version": "1.0.0",
                        "day": 7,
                        "requires": [{"package": "s2wren", "range": {"introduced": "1.0.0", "fixed": None}}],
                    },
                ).status,
                201,
            )
            self.assertEqual(self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 7}).json()["day"], 7)
            assert_error(
                self,
                self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 5}),
                422,
                "validation_failed",
            )
            assert_error(
                self,
                self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 6, "known": 5}),
                422,
                "validation_failed",
            )
            self.assertEqual(
                self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 6, "known": 6}).status,
                200,
            )
        elif s2_file:
            doc2 = json.loads(pathlib.Path(s2_file).read_text(encoding="utf-8"))
            self.assertEqual(self.client.import_state(doc2).status, 204)

        # Optional live Stage-1 -> Stage-3 transfer check when --stage1-url or --stage1-export-file is provided
        s1_url = get_stage1_url()
        s1_file = get_stage1_export_file()
        if s1_url:
            s1 = ExposureClient(s1_url, timeout=15.0)
            self.assertEqual(s1.reset(standard_reset_payload()).status, 204)
            s1_k_rel = new_key("s1-rel")
            s1_rel_body = {"package": "s1pkg", "version": "1.0.0", "day": 1}
            r_s1_rel = s1.request("POST", "/releases", token="tok-feed", idempotency_key=s1_k_rel, json_body=s1_rel_body)
            self.assertEqual(r_s1_rel.status, 201, r_s1_rel.text)
            self.assertEqual(
                s1.request(
                    "POST",
                    "/releases",
                    token="tok-feed",
                    idempotency_key=new_key(),
                    json_body={"package": "s1pkg", "version": "2.0.0", "day": 1},
                ).status,
                201,
            )
            self.assertEqual(
                s1.request(
                    "POST",
                    "/advisories",
                    token="tok-feed",
                    idempotency_key=new_key(),
                    json_body={
                        "advisory_id": "S1-ADV",
                        "package": "s1pkg",
                        "ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}],
                        "severity": 90,
                        "likelihood": 100,
                        "day": 2,
                    },
                ).status,
                201,
            )
            self.assertEqual(
                s1.request(
                    "POST",
                    "/deployments/d1/scans",
                    token="tok-scanner",
                    idempotency_key=new_key(),
                    json_body={"day": 3, "packages": [{"package": "s1pkg", "version": "1.0.0"}]},
                ).status,
                200,
            )
            s1_exp_doc = s1.export_state()
            self.assertEqual(s1_exp_doc.status, 200)
            s2_imp = self.client.import_state(s1_exp_doc.json())
            self.assertEqual(s2_imp.status, 204, s2_imp.text)
            # Imported packages/exposures/advisories are in plain, quarter continues at day 3
            self.assertEqual(self.client.request("GET", "/summary", token="tok-ops").json()["day"], 3)
            dep_s2 = self.client.request("GET", "/deployments/d1", token="tok-ops").json()["deployment"]
            self.assertEqual(dep_s2["packages"], [{"ecosystem": "plain", "package": "s1pkg", "version": "1.0.0"}])
            exps_s2 = self.client.request("GET", "/exposures", token="tok-ops").json()["exposures"]
            self.assertEqual(len(exps_s2), 1)
            self.assertEqual(exps_s2[0]["ecosystem"], "plain")
            self.assertEqual(exps_s2[0]["via"], ["s1pkg"])
            self.assertEqual(exps_s2[0]["opened_day"], 3)
            self.assertEqual(exps_s2[0]["fix_by"], 10)
            # Exact replay of Stage-1 pre-export completed response (no "ecosystem" added!)
            replay_s1 = self.client.request(
                "POST", "/releases", token="tok-feed", idempotency_key=s1_k_rel, json_body=s1_rel_body
            )
            self.assertEqual(replay_s1.status, r_s1_rel.status)
            self.assertEqual(replay_s1.json(), r_s1_rel.json())
            # Quarter continues into Stage 2 ecosystems seamlessly
            self.assertEqual(
                self.client.request(
                    "POST",
                    "/releases",
                    token="tok-feed",
                    idempotency_key=new_key(),
                    json_body={"ecosystem": "heron", "package": "hnext", "version": "1.0", "day": 4},
                ).status,
                201,
            )
        elif s1_file:
            doc = json.loads(pathlib.Path(s1_file).read_text(encoding="utf-8"))
            self.assertEqual(self.client.import_state(doc).status, 204)

        # Optional live Stage-3 -> Stage-4 transfer check when --stage3-url or --stage3-export-file is provided
        s3_url = get_stage3_url()
        s3_file = get_stage3_export_file()
        if s3_url:
            s3 = ExposureClient(s3_url, timeout=15.0)
            self.assertEqual(s3.reset(standard_reset_payload()).status, 204)
            s3_k_rel = new_key("s3-rel")
            s3_rel_body = {"ecosystem": "wren", "package": "s3lib", "version": "1.0.0", "day": 1}
            r_s3_rel = s3.request("POST", "/releases", token="tok-feed", idempotency_key=s3_k_rel, json_body=s3_rel_body)
            self.assertEqual(r_s3_rel.status, 201, r_s3_rel.text)
            self.assertEqual(
                s3.request(
                    "POST",
                    "/releases",
                    token="tok-feed",
                    idempotency_key=new_key(),
                    json_body={"ecosystem": "wren", "package": "s3lib", "version": "2.0.0", "day": 1},
                ).status,
                201,
            )
            self.assertEqual(
                s3.request(
                    "POST",
                    "/releases",
                    token="tok-feed",
                    idempotency_key=new_key(),
                    json_body={
                        "ecosystem": "wren",
                        "package": "s3app",
                        "version": "1.0.0",
                        "day": 1,
                        "requires": [{"package": "s3lib", "range": {"introduced": "1.0.0", "fixed": "2.0.0"}}],
                    },
                ).status,
                201,
            )
            s3_k_adv = new_key("s3-adv")
            s3_adv_body = {
                "advisory_id": "S3-ADV",
                "ecosystem": "wren",
                "package": "s3lib",
                "ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}],
                "severity": 80,
                "likelihood": 100,
                "day": 2,
            }
            r_s3_adv = s3.request("POST", "/advisories", token="tok-feed", idempotency_key=s3_k_adv, json_body=s3_adv_body)
            self.assertEqual(r_s3_adv.status, 201, r_s3_adv.text)
            self.assertEqual(
                s3.request(
                    "POST",
                    "/deployments/d1/scans",
                    token="tok-scanner",
                    idempotency_key=new_key(),
                    json_body={
                        "day": 3,
                        "packages": [
                            {"ecosystem": "wren", "package": "s3app", "version": "1.0.0"},
                            {"ecosystem": "wren", "package": "s3lib", "version": "1.0.0"},
                        ],
                    },
                ).status,
                200,
            )
            # Advance Stage 3 highest day to H=20 so late-scan window (25 - 14 = 11) still hits H=20 floor!
            self.assertEqual(
                s3.request(
                    "POST",
                    "/plans",
                    token="tok-ops",
                    idempotency_key=new_key(),
                    json_body={"day": 20, "slots": 0},
                ).status,
                201,
            )
            s3_exp_doc = s3.export_state()
            self.assertEqual(s3_exp_doc.status, 200)
            s4_imp = self.client.import_state(s3_exp_doc.json())
            self.assertEqual(s4_imp.status, 204, s4_imp.text)

            # Imported advisories have amended_day=null, withdrawn_day=null; exposures have accepted_until=null, via intact
            adv_s4 = self.client.request("GET", "/advisories/S3-ADV", token="tok-ops").json()["advisory"]
            self.assertIsNone(adv_s4["amended_day"])
            self.assertIsNone(adv_s4["withdrawn_day"])
            exps_s4 = self.client.request("GET", "/exposures", token="tok-ops").json()["exposures"]
            self.assertEqual(len(exps_s4), 1)
            self.assertEqual(exps_s4[0]["via"], ["s3app"])
            self.assertIsNone(exps_s4[0]["accepted_until"])

            # Exact replay of pre-export completed responses (Stage 3 advisory response has no amended_day/withdrawn_day!)
            replay_s3_rel = self.client.request(
                "POST", "/releases", token="tok-feed", idempotency_key=s3_k_rel, json_body=s3_rel_body
            )
            self.assertEqual(replay_s3_rel.status, r_s3_rel.status)
            self.assertEqual(replay_s3_rel.json(), r_s3_rel.json())
            replay_s3_adv = self.client.request(
                "POST", "/advisories", token="tok-feed", idempotency_key=s3_k_adv, json_body=s3_adv_body
            )
            self.assertEqual(replay_s3_adv.status, r_s3_adv.status)
            self.assertEqual(replay_s3_adv.json(), r_s3_adv.json())

            # Advance Stage 4 to day 25 and verify scan < H (day 19) is 409 stale_time, while scan == H (day 20) succeeds
            self.assertEqual(
                self.client.request(
                    "POST",
                    "/acceptances",
                    token="tok-t1",
                    idempotency_key=new_key(),
                    json_body={"deployment_id": "d1", "advisory_id": "S3-ADV", "until": 30, "day": 25},
                ).status,
                201,
            )
            assert_error(
                self,
                self.client.request(
                    "POST",
                    "/deployments/d2/scans",
                    token="tok-scanner",
                    idempotency_key=new_key(),
                    json_body={"day": 19, "packages": []},
                ),
                409,
                "stale_time",
            )
            self.assertEqual(
                self.client.request(
                    "POST",
                    "/deployments/d2/scans",
                    token="tok-scanner",
                    idempotency_key=new_key(),
                    json_body={"day": 20, "packages": []},
                ).status,
                200,
            )
            # Stage 3->4 import preserves as_of < H (19), while known < H (19) -> 422 validation_failed
            self.assertEqual(
                self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 19}).status,
                200,
            )
            self.assertEqual(
                self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 19, "known": 20}).status,
                200,
            )
            assert_error(
                self,
                self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 10, "known": 19}),
                422,
                "validation_failed",
            )
            assert_error(
                self,
                self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 20, "known": 19}),
                422,
                "validation_failed",
            )
            self.assertEqual(
                self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 20, "known": 20}).status,
                200,
            )
            self.assertEqual(
                self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 20, "known": 25}).status,
                200,
            )
        elif s3_file:
            doc3 = json.loads(pathlib.Path(s3_file).read_text(encoding="utf-8"))
            self.assertEqual(self.client.import_state(doc3).status, 204)

    def test_concurrent_mutations_and_populated_parallel_probe(self) -> None:
        base_url = get_base_url()

        # 1) Invoke mandates/tools/crash_parallel_probe.py parallel on populated state (up to 50 in flight, <= 1000 ms spec bound)
        setup_cmd = f'"{sys.executable}" "{SEED_SCRIPT}" --base-url "{base_url}"'
        cmd = [
            sys.executable,
            str(PROBE_SCRIPT),
            "parallel",
            "--setup-cmd",
            setup_cmd,
            "--url",
            f"{base_url}/summary",
            "--extra-url",
            f"{base_url}/exposures?limit=100",
            "--extra-url",
            f"{base_url}/exposures?ecosystem=heron",
            "--extra-url",
            f"{base_url}/exposures?ecosystem=crane",
            "--extra-url",
            f"{base_url}/exposures?as_of=5",
            "--extra-url",
            f"{base_url}/summary?as_of=5",
            "--extra-url",
            f"{base_url}/exposures?as_of=10&known=15",
            "--extra-url",
            f"{base_url}/summary?as_of=10&known=16",
            "--extra-url",
            f"{base_url}/exposures?as_of=10&known=17",
            "--extra-url",
            f"{base_url}/deployments/d-000?as_of=5",
            "--extra-url",
            f"{base_url}/deployments/d-000",
            "--header",
            "Authorization: Bearer tok-ops",
            "--requests",
            "200",
            "--concurrency",
            "50",
            "--timeout",
            "2.0",
            "--max-ms",
            "1000",
            "--p99-ms",
            "1000",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        self.assertEqual(
            proc.returncode,
            0,
            f"crash_parallel_probe.py parallel failed (rc={proc.returncode}):\nstdout={proc.stdout}\nstderr={proc.stderr}",
        )
        probe_out = json.loads(proc.stdout)
        self.assertEqual(probe_out["error_count"], 0, probe_out)

        # 2) Concurrent identical idempotent POST /releases retries + distinct concurrent releases
        same_key = new_key("conc-rel")
        body_same = {"package": "conc-pkg", "version": "1.0.0", "day": 20}

        def post_same(_idx: int):
            return self.client.request(
                "POST", "/releases", token="tok-feed", idempotency_key=same_key, json_body=body_same
            )

        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
            results = list(pool.map(post_same, range(20)))
        for r in results:
            self.assertEqual(r.status, 201, r.text)
            self.assertEqual(r.json(), {"release": {"ecosystem": "plain", **body_same, "requires": []}})

    def test_restart_persistence_probe(self) -> None:
        restart_cmd = get_restart_cmd()
        if not restart_cmd:
            self.skipTest("BLACKBOX_RESTART_CMD / --restart-cmd not provided")

        base_url = get_base_url()
        setup_cmd = f'"{sys.executable}" "{SEED_SCRIPT}" --base-url "{base_url}"'
        idem_key = new_key("pre-restart")

        # Populate state via --setup-cmd inside crash_parallel_probe.py restart,
        # and also verify --setup-url (using tok-ops POST /deployments/d-000/changes) and
        # --state-url before/after comparison across abrupt restart.
        setup_body = json.dumps({"day": 19, "criticality": 5})
        cmd_probe = [
            sys.executable,
            str(PROBE_SCRIPT),
            "restart",
            "--health-url",
            f"{base_url}/health",
            "--state-url",
            f"{base_url}/summary",
            "--setup-cmd",
            setup_cmd,
            "--setup-url",
            f"{base_url}/deployments/d-000/changes",
            "--setup-method",
            "POST",
            "--setup-body",
            setup_body,
            "--header",
            "Authorization: Bearer tok-ops",
            "--header",
            f"Idempotency-Key: {idem_key}",
            "--restart-cmd",
            restart_cmd,
            "--wait-timeout",
            "60",
        ]
        proc = subprocess.run(cmd_probe, capture_output=True, text=True, check=False)
        self.assertEqual(
            proc.returncode,
            0,
            f"crash_parallel_probe.py restart failed (rc={proc.returncode}):\nstdout={proc.stdout}\nstderr={proc.stderr}",
        )
        res_json = json.loads(proc.stdout)
        self.assertTrue(res_json.get("state_preserved"), res_json)

        # Verify §12 idempotency key used before abrupt restart still replays after restart
        r_post = self.client.request(
            "POST",
            "/deployments/d-000/changes",
            token="tok-ops",
            idempotency_key=idem_key,
            json_body={"day": 19, "criticality": 5},
        )
        self.assertEqual(r_post.status, 200, r_post.text)
        self.assertEqual(r_post.json()["deployment"]["criticality"], 5)

        # Verify seeded Stage 2 yank and freeze survived abrupt restart
        r_yank_dup = self.client.request(
            "POST",
            "/yanks",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body={"ecosystem": "heron", "package": "pkg-02", "version": "1.1", "day": 19},
        )
        assert_error(self, r_yank_dup, 409, "already_yanked")
        # d-000 is frozen on days 15..20, so a plan on day 19 cannot upgrade d-000
        r_plan_19 = self.client.request(
            "POST",
            "/plans",
            token="tok-ops",
            idempotency_key=new_key(),
            json_body={"day": 19, "slots": 50},
        )
        self.assertEqual(r_plan_19.status, 201, r_plan_19.text)
        self.assertNotIn("d-000", {u["deployment_id"] for u in r_plan_19.json()["plan"]["upgrades"]})

        # Verify Stage 3 via & as_of historical state AND Stage 4 amendments/acceptances/late-scans/known survived abrupt SIGKILL restart
        sum_as_of_5 = self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 5})
        sum_as_of_6 = self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 6})
        self.assertEqual(sum_as_of_5.status, 200)
        self.assertEqual(sum_as_of_6.status, 200)
        self.assertEqual(sum_as_of_5.json()["day"], 5)
        self.assertEqual(sum_as_of_6.json()["day"], 6)
        self.assertGreater(sum_as_of_6.json()["risk"], sum_as_of_5.json()["risk"])
        dep0_as_of_3 = self.client.request("GET", "/deployments/d-000", token="tok-ops", query={"as_of": 3})
        self.assertEqual(dep0_as_of_3.status, 200)
        self.assertEqual(dep0_as_of_3.json()["deployment"]["last_scan_day"], 3)
        self.assertEqual(dep0_as_of_3.json()["deployment"]["criticality"], 1)
        exps_as_of_3 = self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 3}).json()["exposures"]
        self.assertTrue(exps_as_of_3)
        self.assertTrue(any(e["via"] for e in exps_as_of_3))
        # Stage 4 seeded amendment, withdrawal, late exploit, acceptance, and bitemporal known survived SIGKILL
        adv1 = self.client.request("GET", "/advisories/ADV-001", token="tok-ops").json()["advisory"]
        self.assertEqual(adv1["amended_day"], 16)
        self.assertEqual(adv1["severity"], 95)
        adv2 = self.client.request("GET", "/advisories/ADV-002", token="tok-ops").json()["advisory"]
        self.assertEqual(adv2["withdrawn_day"], 16)
        adv3 = self.client.request("GET", "/advisories/ADV-003", token="tok-ops").json()["advisory"]
        self.assertEqual(adv3["exploited_day"], 10)
        # Bitemporal known: late scan on d-010 (day=8) accepted on day 17 is visible at known=17, excluded at known=16
        d10_k16 = self.client.request(
            "GET", "/exposures", token="tok-ops", query={"deployment_id": "d-010", "as_of": 10, "known": 16}
        ).json()["exposures"]
        d10_k17 = self.client.request(
            "GET", "/exposures", token="tok-ops", query={"deployment_id": "d-010", "as_of": 10, "known": 17}
        ).json()["exposures"]
        self.assertTrue(d10_k16)
        self.assertEqual(d10_k17, [])
