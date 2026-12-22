"""Black-box tests for Stage 1 §§2-5, 12: health, reset, auth, RBAC, tokens, validation, precedence."""
from __future__ import annotations

import unittest

from client import ExposureClient, new_key, standard_reset_payload


def assert_error(tc: unittest.TestCase, res, status: int, code: str) -> None:
    tc.assertEqual(res.status, status, f"Expected HTTP {status} ({code}), got {res.status}: {res.text}")
    body = res.json()
    tc.assertIsInstance(body, dict)
    tc.assertIn("error", body)
    err = body["error"]
    tc.assertIsInstance(err, dict)
    tc.assertEqual(err.get("code"), code, f"Expected error code {code!r}, got {err!r}")
    tc.assertIsInstance(err.get("message"), str)


class TestContractAuthValidation(unittest.TestCase):
    def setUp(self) -> None:
        self.client = ExposureClient()
        res = self.client.reset(standard_reset_payload())
        self.assertEqual(res.status, 204, f"reset failed: {res.status} {res.text}")

    def test_health_and_dashboard_unauthenticated(self) -> None:
        res = self.client.request("GET", "/health")
        self.assertEqual(res.status, 200, res.text)
        dash = self.client.request("GET", "/dashboard")
        self.assertEqual(dash.status, 200, dash.text)
        self.assertIn("text/html", dash.headers.get("content-type", "").lower())

    def test_reset_validation_and_rollback(self) -> None:
        # Establish some state before attempting invalid resets
        r_rel = self.client.request(
            "POST",
            "/releases",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body={"package": "libz", "version": "1.0.0", "day": 5},
        )
        self.assertEqual(r_rel.status, 201, r_rel.text)

        # Malformed JSON
        bad_json = self.client.request("POST", "/_test/reset", raw_body=b"{not-json")
        assert_error(self, bad_json, 422, "validation_failed")

        invalid_payloads = [
            # missing field
            {"teams": [], "deployments": [], "feed_token": "f", "scanner_token": "s"},
            # extra field at root
            {**standard_reset_payload(), "extra": 1},
            # extra field in team
            {
                **standard_reset_payload(),
                "teams": [{"team_id": "t1", "token": "a", "extra": True}],
                "deployments": [],
            },
            # extra field in deployment
            {
                **standard_reset_payload(),
                "deployments": [
                    {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0], "extra": 1}
                ],
            },
            # duplicate team_id
            {
                **standard_reset_payload(),
                "teams": [{"team_id": "t1", "token": "a"}, {"team_id": "t1", "token": "b"}],
                "deployments": [],
            },
            # duplicate deployment_id
            {
                **standard_reset_payload(),
                "deployments": [
                    {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0]},
                    {"deployment_id": "d1", "team_id": "t1", "criticality": 4, "windows": [1]},
                ],
            },
            # duplicate token across roles/teams
            {
                **standard_reset_payload(),
                "feed_token": "tok-t1",
            },
            # empty token
            {
                **standard_reset_payload(),
                "ops_token": "",
            },
            # invalid criticality values
            {
                **standard_reset_payload(),
                "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 0, "windows": [0]}],
            },
            {
                **standard_reset_payload(),
                "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 6, "windows": [0]}],
            },
            {
                **standard_reset_payload(),
                "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": True, "windows": [0]}],
            },
            # empty / duplicate / out-of-range / bool windows
            {
                **standard_reset_payload(),
                "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": []}],
            },
            {
                **standard_reset_payload(),
                "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [1, 1]}],
            },
            {
                **standard_reset_payload(),
                "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [7]}],
            },
            {
                **standard_reset_payload(),
                "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [-1]}],
            },
            {
                **standard_reset_payload(),
                "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [False]}],
            },
            # deployment references unknown team
            {
                **standard_reset_payload(),
                "deployments": [{"deployment_id": "d1", "team_id": "t-missing", "criticality": 3, "windows": [0]}],
            },
            # invalid team_id / deployment_id characters
            {
                **standard_reset_payload(),
                "teams": [{"team_id": "bad team", "token": "tok-a"}],
                "deployments": [],
            },
        ]
        for payload in invalid_payloads:
            res = self.client.reset(payload)
            assert_error(self, res, 422, "validation_failed")

        # Prior state must be untouched (day is still 5, release libz 1.0.0 still exists)
        summary = self.client.request("GET", "/summary", token="tok-ops")
        self.assertEqual(summary.status, 200)
        self.assertEqual(summary.json()["day"], 5)

        dup = self.client.request(
            "POST",
            "/releases",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body={"package": "libz", "version": "1.0.0", "day": 5},
        )
        assert_error(self, dup, 409, "already_released")

    def test_authentication_401(self) -> None:
        endpoints = [
            ("GET", "/summary", None),
            ("GET", "/exposures", None),
            ("GET", "/deployments/d1", None),
            ("GET", "/advisories/A1", None),
            ("POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0}),
            (
                "POST",
                "/advisories",
                {
                    "advisory_id": "A1",
                    "package": "libz",
                    "ranges": [{"introduced": "1.0.0", "fixed": "1.1.0"}],
                    "severity": 50,
                    "likelihood": 100,
                    "day": 0,
                },
            ),
            ("POST", "/advisories/A1/exploited", {"day": 0}),
            ("POST", "/advisories/A1/amendments", {"day": 0, "severity": 60}),
            ("POST", "/advisories/A1/withdrawal", {"day": 0}),
            ("POST", "/deployments/d1/scans", {"day": 0, "packages": []}),
            ("POST", "/deployments/d1/changes", {"day": 0, "criticality": 4}),
            ("POST", "/tokens", {"team_id": "t1", "token": "new-t1", "day": 0}),
            ("POST", "/plans", {"day": 0, "slots": 1}),
            ("POST", "/yanks", {"package": "libz", "version": "1.0.0", "day": 0}),
            ("POST", "/freezes", {"deployment_id": "d1", "from": 0, "until": 0, "day": 0}),
            ("POST", "/acceptances", {"deployment_id": "d1", "advisory_id": "A1", "until": 5, "day": 0}),
        ]
        bad_auth_headers = [
            {},
            {"Authorization": "Basic dGVzdDp0ZXN0"},
            {"Authorization": "Bearer"},
            {"Authorization": "Bearer "},
            {"Authorization": "Bearer totally-unknown-token"},
        ]
        for method, path, body in endpoints:
            for hdrs in bad_auth_headers:
                res = self.client.request(
                    method,
                    path,
                    json_body=body,
                    idempotency_key=new_key() if method == "POST" else None,
                    extra_headers=hdrs,
                )
                assert_error(self, res, 401, "unauthenticated")

    def test_rbac_matrix_and_cross_team_isolation(self) -> None:
        # Publish one advisory so /advisories/A1 exists for role tests
        r_adv = self.client.request(
            "POST",
            "/advisories",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body={
                "advisory_id": "A1",
                "package": "libz",
                "ranges": [{"introduced": "1.0.0", "fixed": "1.1.0"}],
                "severity": 80,
                "likelihood": 100,
                "day": 0,
            },
        )
        self.assertEqual(r_adv.status, 201)

        forbidden_cases = [
            # feed cannot read or scan or plan or change or tokens
            ("tok-feed", "GET", "/summary", None),
            ("tok-feed", "GET", "/exposures", None),
            ("tok-feed", "GET", "/deployments/d1", None),
            ("tok-feed", "GET", "/advisories/A1", None),
            ("tok-feed", "POST", "/deployments/d1/scans", {"day": 0, "packages": []}),
            ("tok-feed", "POST", "/deployments/d1/changes", {"day": 0, "criticality": 2}),
            ("tok-feed", "POST", "/tokens", {"team_id": "t1", "token": "x1", "day": 0}),
            ("tok-feed", "POST", "/plans", {"day": 0, "slots": 1}),
            ("tok-feed", "POST", "/freezes", {"deployment_id": "d1", "from": 0, "until": 0, "day": 0}),
            ("tok-feed", "POST", "/acceptances", {"deployment_id": "d1", "advisory_id": "A1", "until": 5, "day": 0}),
            # scanner cannot read or publish or amend/withdraw/accept or plan or change or tokens or yank or freeze
            ("tok-scanner", "GET", "/summary", None),
            ("tok-scanner", "GET", "/exposures", None),
            ("tok-scanner", "GET", "/deployments/d1", None),
            ("tok-scanner", "GET", "/advisories/A1", None),
            ("tok-scanner", "POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0}),
            (
                "tok-scanner",
                "POST",
                "/advisories",
                {
                    "advisory_id": "A2",
                    "package": "libz",
                    "ranges": [{"introduced": "1.0.0", "fixed": "1.1.0"}],
                    "severity": 50,
                    "likelihood": 100,
                    "day": 0,
                },
            ),
            ("tok-scanner", "POST", "/advisories/A1/exploited", {"day": 0}),
            ("tok-scanner", "POST", "/advisories/A1/amendments", {"day": 0, "severity": 60}),
            ("tok-scanner", "POST", "/advisories/A1/withdrawal", {"day": 0}),
            ("tok-scanner", "POST", "/deployments/d1/changes", {"day": 0, "criticality": 2}),
            ("tok-scanner", "POST", "/tokens", {"team_id": "t1", "token": "x2", "day": 0}),
            ("tok-scanner", "POST", "/plans", {"day": 0, "slots": 1}),
            ("tok-scanner", "POST", "/yanks", {"package": "libz", "version": "1.0.0", "day": 0}),
            ("tok-scanner", "POST", "/freezes", {"deployment_id": "d1", "from": 0, "until": 0, "day": 0}),
            ("tok-scanner", "POST", "/acceptances", {"deployment_id": "d1", "advisory_id": "A1", "until": 5, "day": 0}),
            # team cannot mutate anything except freezing/accepting own deployments, or read summary/advisories
            ("tok-t1", "GET", "/summary", None),
            ("tok-t1", "GET", "/advisories/A1", None),
            ("tok-t1", "POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0}),
            ("tok-t1", "POST", "/advisories/A1/exploited", {"day": 0}),
            ("tok-t1", "POST", "/advisories/A1/amendments", {"day": 0, "severity": 60}),
            ("tok-t1", "POST", "/advisories/A1/withdrawal", {"day": 0}),
            ("tok-t1", "POST", "/deployments/d1/scans", {"day": 0, "packages": []}),
            ("tok-t1", "POST", "/deployments/d1/changes", {"day": 0, "criticality": 2}),
            ("tok-t1", "POST", "/tokens", {"team_id": "t1", "token": "x3", "day": 0}),
            ("tok-t1", "POST", "/plans", {"day": 0, "slots": 1}),
            ("tok-t1", "POST", "/yanks", {"package": "libz", "version": "1.0.0", "day": 0}),
            # ops cannot publish releases/advisories/exploited/yanks or report scans
            ("tok-ops", "POST", "/releases", {"package": "libz", "version": "1.0.0", "day": 0}),
            (
                "tok-ops",
                "POST",
                "/advisories",
                {
                    "advisory_id": "A2",
                    "package": "libz",
                    "ranges": [{"introduced": "1.0.0", "fixed": "1.1.0"}],
                    "severity": 50,
                    "likelihood": 100,
                    "day": 0,
                },
            ),
            ("tok-ops", "POST", "/advisories/A1/exploited", {"day": 0}),
            ("tok-ops", "POST", "/advisories/A1/amendments", {"day": 0, "severity": 60}),
            ("tok-ops", "POST", "/advisories/A1/withdrawal", {"day": 0}),
            ("tok-ops", "POST", "/deployments/d1/scans", {"day": 0, "packages": []}),
            ("tok-ops", "POST", "/yanks", {"package": "libz", "version": "1.0.0", "day": 0}),
        ]
        for tok, method, path, body in forbidden_cases:
            res = self.client.request(
                method,
                path,
                token=tok,
                json_body=body,
                idempotency_key=new_key() if method == "POST" else None,
            )
            assert_error(self, res, 403, "forbidden")

        # Cross-team deployment access is 404 not_found, NEVER 403
        cross_dep = self.client.request("GET", "/deployments/d3", token="tok-t1")
        assert_error(self, cross_dep, 404, "not_found")
        cross_exp = self.client.request("GET", "/exposures", token="tok-t1", query={"deployment_id": "d3"})
        assert_error(self, cross_exp, 404, "not_found")
        cross_frz = self.client.request(
            "POST",
            "/freezes",
            token="tok-t1",
            idempotency_key=new_key(),
            json_body={"deployment_id": "d3", "from": 0, "until": 0, "day": 0},
        )
        assert_error(self, cross_frz, 404, "not_found")
        cross_acc = self.client.request(
            "POST",
            "/acceptances",
            token="tok-t1",
            idempotency_key=new_key(),
            json_body={"deployment_id": "d3", "advisory_id": "A1", "until": 5, "day": 0},
        )
        assert_error(self, cross_acc, 404, "not_found")

    def test_token_rotation_and_validation(self) -> None:
        # Invalid POST /tokens bodies -> 422
        invalid_bodies = [
            {"token": "new1", "day": 1},
            {"team_id": "t1", "role": "feed", "token": "new1", "day": 1},
            {"role": "ops", "token": "new1", "day": 1},
            {"role": "team", "token": "new1", "day": 1},
            {"role": "team", "team_id": "t1", "token": "new1", "day": 1},
            {"team_id": "t1", "token": "", "day": 1},
            {"team_id": "t1", "token": "new1", "day": 1, "extra": 1},
            {"role": "feed", "token": 123, "day": 1},
        ]
        for body in invalid_bodies:
            res = self.client.request(
                "POST", "/tokens", token="tok-ops", idempotency_key=new_key(), json_body=body
            )
            assert_error(self, res, 422, "validation_failed")

        # Unknown team_id -> 404
        res_unknown = self.client.request(
            "POST",
            "/tokens",
            token="tok-ops",
            idempotency_key=new_key(),
            json_body={"team_id": "t-nope", "token": "tok-nope", "day": 1},
        )
        assert_error(self, res_unknown, 404, "not_found")

        # Currently held token -> 409 token_taken
        res_held = self.client.request(
            "POST",
            "/tokens",
            token="tok-ops",
            idempotency_key=new_key(),
            json_body={"team_id": "t1", "token": "tok-t2", "day": 1},
        )
        assert_error(self, res_held, 409, "token_taken")

        # Rotate team t1 token
        rot_t1 = self.client.request(
            "POST",
            "/tokens",
            token="tok-ops",
            idempotency_key=new_key(),
            json_body={"team_id": "t1", "token": "tok-t1-v2", "day": 2},
        )
        self.assertEqual(rot_t1.status, 200, rot_t1.text)
        self.assertEqual(rot_t1.json(), {"token": {"team_id": "t1", "day": 2}})
        self.assertNotIn("tok-t1-v2", rot_t1.text)

        # Old token is 401; new token works
        assert_error(self, self.client.request("GET", "/deployments/d1", token="tok-t1"), 401, "unauthenticated")
        self.assertEqual(self.client.request("GET", "/deployments/d1", token="tok-t1-v2").status, 200)

        # Previously held token or currently held ops_token cannot be reused -> 409 token_taken
        for taken_tok in ("tok-t1", "tok-t1-v2", "tok-ops"):
            reuse_tok = self.client.request(
                "POST",
                "/tokens",
                token="tok-ops",
                idempotency_key=new_key(),
                json_body={"team_id": "t2", "token": taken_tok, "day": 2},
            )
            assert_error(self, reuse_tok, 409, "token_taken")

        # Rotate feed and scanner tokens
        rot_feed = self.client.request(
            "POST",
            "/tokens",
            token="tok-ops",
            idempotency_key=new_key(),
            json_body={"role": "feed", "token": "tok-feed-v2", "day": 3},
        )
        self.assertEqual(rot_feed.status, 200, rot_feed.text)
        self.assertEqual(rot_feed.json(), {"token": {"role": "feed", "day": 3}})
        assert_error(
            self,
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"package": "libz", "version": "1.0.0", "day": 3},
            ),
            401,
            "unauthenticated",
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed-v2",
                idempotency_key=new_key(),
                json_body={"package": "libz", "version": "1.0.0", "day": 3},
            ).status,
            201,
        )

        rot_scan = self.client.request(
            "POST",
            "/tokens",
            token="tok-ops",
            idempotency_key=new_key(),
            json_body={"role": "scanner", "token": "tok-scanner-v2", "day": 3},
        )
        self.assertEqual(rot_scan.status, 200, rot_scan.text)
        self.assertEqual(rot_scan.json(), {"token": {"role": "scanner", "day": 3}})
        assert_error(
            self,
            self.client.request(
                "POST",
                "/deployments/d1/scans",
                token="tok-scanner",
                idempotency_key=new_key(),
                json_body={"day": 3, "packages": []},
            ),
            401,
            "unauthenticated",
        )
        self.assertEqual(
            self.client.request(
                "POST",
                "/deployments/d1/scans",
                token="tok-scanner-v2",
                idempotency_key=new_key(),
                json_body={"day": 3, "packages": []},
            ).status,
            200,
        )

    def test_version_name_id_range_and_day_validation(self) -> None:
        # Valid boundary versions
        for ver in ("0.0.0", "1.9.0", "1.10.0", "999999999.999999999.999999999"):
            res = self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"package": "a", "version": ver, "day": 0},
            )
            self.assertEqual(res.status, 201, f"version {ver} failed: {res.text}")

        # Invalid versions
        bad_versions = [
            "01.0.0",
            "1.01.0",
            "1.0.01",
            "1000000000.0.0",
            "1.0",
            "1.0.0.0",
            "v1.0.0",
            "1.0.0-alpha",
            " 1.0.0",
            "1.0.0 ",
            "-1.0.0",
            "1..0",
            "",
            100,
        ]
        for ver in bad_versions:
            res = self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"package": "a", "version": ver, "day": 0},
            )
            assert_error(self, res, 422, "validation_failed")

        # Package name boundaries
        max_pkg = "a" + "b0-" * 21  # length 64
        self.assertEqual(len(max_pkg), 64)
        self.assertEqual(
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"package": max_pkg, "version": "0.0.1", "day": 0},
            ).status,
            201,
        )
        for bad_pkg in ("", "-abc", "LibZ", "lib_z", "lib.z", "a" * 65, "libz "):
            res = self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"package": bad_pkg, "version": "0.0.1", "day": 0},
            )
            assert_error(self, res, 422, "validation_failed")

        # Advisory ID boundaries and range validation
        max_id = "A1_.:-" + ("x" * 58)  # length 64
        self.assertEqual(len(max_id), 64)
        self.assertEqual(
            self.client.request(
                "POST",
                "/advisories",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={
                    "advisory_id": max_id,
                    "package": "a",
                    "ranges": [{"introduced": None, "fixed": None}],
                    "severity": 0,
                    "likelihood": 0,
                    "day": 0,
                },
            ).status,
            201,
        )
        for bad_adv_id in ("", "bad id", "a/b", "A" * 65):
            res = self.client.request(
                "POST",
                "/advisories",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={
                    "advisory_id": bad_adv_id,
                    "package": "a",
                    "ranges": [{"introduced": "1.0.0", "fixed": "1.1.0"}],
                    "severity": 50,
                    "likelihood": 100,
                    "day": 0,
                },
            )
            assert_error(self, res, 422, "validation_failed")

        bad_ranges = [
            [],
            [{"introduced": "1.0.0", "fixed": "1.0.0"}],
            [{"introduced": "1.10.0", "fixed": "1.9.0"}],
            [{"introduced": "1.0.0"}],
            [{"introduced": "1.0.0", "fixed": "1.1.0", "extra": 1}],
            [{"introduced": "1.0.0", "fixed": "1.1.0"}] * 11,
        ]
        for idx, rngs in enumerate(bad_ranges):
            res = self.client.request(
                "POST",
                "/advisories",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={
                    "advisory_id": f"BAD-R-{idx}",
                    "package": "a",
                    "ranges": rngs,
                    "severity": 50,
                    "likelihood": 100,
                    "day": 0,
                },
            )
            assert_error(self, res, 422, "validation_failed")

        # Day validation (negative, bool, float, string)
        for bad_day in (-1, True, False, 1.5, "1"):
            res = self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"package": "a", "version": "2.0.0", "day": bad_day},
            )
            assert_error(self, res, 422, "validation_failed")

        # Severity and likelihood bounds & bool rejection
        for bad_sev in (-1, 101, True, False, "50"):
            res = self.client.request(
                "POST",
                "/advisories",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={
                    "advisory_id": "BAD-SEV",
                    "package": "a",
                    "ranges": [{"introduced": "1.0.0", "fixed": "1.1.0"}],
                    "severity": bad_sev,
                    "likelihood": 100,
                    "day": 0,
                },
            )
            assert_error(self, res, 422, "validation_failed")

        for bad_lik in (-1, 1001, True, False, "100"):
            res = self.client.request(
                "POST",
                "/advisories",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={
                    "advisory_id": "BAD-LIK",
                    "package": "a",
                    "ranges": [{"introduced": "1.0.0", "fixed": "1.1.0"}],
                    "severity": 50,
                    "likelihood": bad_lik,
                    "day": 0,
                },
            )
            assert_error(self, res, 422, "validation_failed")

    def test_check_precedence_and_stale_time(self) -> None:
        # Advance highest accepted day to 10 via valid release
        self.assertEqual(
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"package": "libz", "version": "1.0.0", "day": 10},
            ).status,
            201,
        )

        # 4xx refusal on day 50 must NOT raise highest_accepted_day
        r_refused = self.client.request(
            "POST",
            "/releases",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body={"package": "libz", "version": "1.0.0", "day": 50},
        )
        assert_error(self, r_refused, 409, "already_released")
        self.assertEqual(self.client.request("GET", "/summary", token="tok-ops").json()["day"], 10)

        # Equal day 10 still works
        self.assertEqual(
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"package": "libz", "version": "1.1.0", "day": 10},
            ).status,
            201,
        )

        # 1) token (401) beats role/path/body/stale_time
        assert_error(
            self,
            self.client.request(
                "POST", "/deployments/nope/scans", token="unknown", json_body={"day": 1, "bad": 1}
            ),
            401,
            "unauthenticated",
        )
        # 2) role (403) beats unknown path id, missing Idempotency-Key, bad body, stale_time
        assert_error(
            self,
            self.client.request(
                "POST", "/deployments/nope/scans", token="tok-feed", json_body={"day": 1, "bad": 1}
            ),
            403,
            "forbidden",
        )
        # 3) path id (404) beats missing Idempotency-Key, bad body, stale_time
        assert_error(
            self,
            self.client.request(
                "POST", "/deployments/nope/scans", token="tok-scanner", json_body={"day": 1, "bad": 1}
            ),
            404,
            "not_found",
        )
        assert_error(
            self,
            self.client.request(
                "POST", "/advisories/nope/exploited", token="tok-feed", json_body={"day": 1, "bad": 1}
            ),
            404,
            "not_found",
        )
        # 4) body/header validation (422) beats stale_time (409)
        assert_error(
            self,
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"package": "libz", "version": "bad", "day": 1},
            ),
            422,
            "validation_failed",
        )
        assert_error(
            self,
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                json_body={"package": "libz", "version": "1.2.0", "day": 1},
            ),
            422,
            "validation_failed",
        )
        # 4b) invalid body with an already-used Idempotency-Key -> 422 (step 4 beats step 5)
        k_used = new_key("used-422")
        self.assertEqual(
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=k_used,
                json_body={"package": "libz", "version": "1.1.5", "day": 10},
            ).status,
            201,
        )
        assert_error(
            self,
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=k_used,
                json_body={"package": "libz", "version": "bad-ver", "day": 10},
            ),
            422,
            "validation_failed",
        )

        # 5) repeated key (§12) beats stale_time (409)
        key_day10 = new_key("rep")
        first = self.client.request(
            "POST",
            "/releases",
            token="tok-feed",
            idempotency_key=key_day10,
            json_body={"package": "libz", "version": "1.2.0", "day": 10},
        )
        self.assertEqual(first.status, 201)
        # Move highest day to 20
        self.assertEqual(
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"package": "libz", "version": "1.3.0", "day": 20},
            ).status,
            201,
        )
        # Replay day 10 request with same key -> 201, NOT 409 stale_time
        replay = self.client.request(
            "POST",
            "/releases",
            token="tok-feed",
            idempotency_key=key_day10,
            json_body={"package": "libz", "version": "1.2.0", "day": 10},
        )
        self.assertEqual(replay.status, 201)
        self.assertEqual(replay.json(), first.json())

        # 6) stale_time (409) beats state checks (e.g. unknown_release, already_released, unknown team_id in POST /tokens)
        assert_error(
            self,
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"package": "libz", "version": "1.0.0", "day": 5},
            ),
            409,
            "stale_time",
        )
        assert_error(
            self,
            self.client.request(
                "POST",
                "/deployments/d1/scans",
                token="tok-scanner",
                idempotency_key=new_key(),
                json_body={"day": 5, "packages": [{"package": "libz", "version": "9.9.9"}]},
            ),
            409,
            "stale_time",
        )
        assert_error(
            self,
            self.client.request(
                "POST",
                "/tokens",
                token="tok-ops",
                idempotency_key=new_key(),
                json_body={"team_id": "unknown-team", "token": "tok-new", "day": 5},
            ),
            409,
            "stale_time",
        )
