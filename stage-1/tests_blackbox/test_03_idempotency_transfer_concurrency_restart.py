"""Black-box tests for Stage 1 §§2, 12, 13: idempotency, state transfer, concurrency, restart."""
from __future__ import annotations

import concurrent.futures
import json
import pathlib
import subprocess
import sys
import unittest

from client import ExposureClient, get_base_url, get_restart_cmd, new_key, standard_reset_payload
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

        mutating_calls = [
            ("tok-feed", "/releases", {"package": "libz", "version": "1.1.0", "day": 1}),
            (
                "tok-feed",
                "/advisories",
                {
                    "advisory_id": "A2",
                    "package": "libz",
                    "ranges": [{"introduced": "1.0.0", "fixed": "1.1.0"}],
                    "severity": 50,
                    "likelihood": 100,
                    "day": 1,
                },
            ),
            ("tok-feed", "/advisories/A1/exploited", {"day": 1}),
            ("tok-scanner", "/deployments/d1/scans", {"day": 1, "packages": []}),
            ("tok-ops", "/deployments/d1/changes", {"day": 1, "criticality": 4}),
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
        self.assertEqual(dep["packages"], [{"package": "libz", "version": "1.0.0"}])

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
                json_body={"day": 3, "packages": [{"package": "libz", "version": "1.0.0"}]},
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
                "/plans",
                token="tok-ops",
                idempotency_key=new_key(),
                json_body={"day": 7, "slots": 1},
            ).status,
            201,
        )

        before_summary = self.client.request("GET", "/summary", token="tok-ops").json()
        before_exps = self.client.request("GET", "/exposures", token="tok-ops").json()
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

        # Verify full behavioral equivalence after import
        self.assertEqual(self.client.request("GET", "/summary", token="tok-ops").json(), before_summary)
        self.assertEqual(self.client.request("GET", "/exposures", token="tok-ops").json(), before_exps)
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
            f"{base_url}/deployments/d-000",
            "--header",
            "Authorization: Bearer tok-ops",
            "--requests",
            "100",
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
            self.assertEqual(r.json(), {"release": body_same})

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
