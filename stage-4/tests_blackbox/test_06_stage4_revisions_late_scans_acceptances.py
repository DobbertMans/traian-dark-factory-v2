"""Black-box tests for Stage 4: amendments, withdrawals, late exploits, moment timeline, late scans, known, acceptances, failed upgrades."""
from __future__ import annotations

import unittest
from typing import Any

from client import (
    ExposureClient,
    expected_fix_by,
    expected_weight,
    new_key,
    standard_reset_payload,
    verify_plan_rules_3_and_4,
)
from test_01_contract_auth_validation import assert_error


class TestStage4RevisionsLateScansAcceptances(unittest.TestCase):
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
        self.assertEqual(r.status, 201, f"release {pkg} {ver} failed: {r.text}")
        return r.json()["release"]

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

    def test_amendments_and_withdrawals_contract_validation_and_effects(self) -> None:
        self._release("libz", "1.0.0", 0, ecosystem="wren")
        self._release("libz", "1.2.0", 0, ecosystem="wren")
        self._release("libz", "1.5.0", 0, ecosystem="wren")
        adv = self._advisory(
            "A-W",
            "libz",
            [{"introduced": "1.0.0", "fixed": "1.2.0"}],
            severity=50,
            likelihood=200,
            day=2,
            ecosystem="wren",
        )
        self.assertIsNone(adv["amended_day"])
        self.assertIsNone(adv["withdrawn_day"])
        self._scan("d1", 2, [{"ecosystem": "wren", "package": "libz", "version": "1.0.0"}])

        # Invalid amendment payloads -> 422 validation_failed
        bad_amend_bodies = [
            {"day": 3},  # neither ranges nor severity
            {"day": 3, "ranges": None},
            {"day": 3, "severity": None},
            {"day": 3, "ranges": []},
            {"day": 3, "ranges": [{"introduced": "1.0.0", "fixed": "1.1.0"}] * 11},
            {"day": 3, "ranges": [{"introduced": "1.2.0", "fixed": "1.2.0"}]},  # invalid wren order
            {"day": 3, "ranges": [{"introduced": "1.0.0+a", "fixed": "1.0.0+b"}]},  # equivalent wren versions
            {"day": 3, "severity": -1},
            {"day": 3, "severity": 101},
            {"day": 3, "severity": True},
            {"day": True, "severity": 60},
            {"day": -1, "severity": 60},
            {"day": 3, "severity": 60, "extra": 1},
        ]
        for body in bad_amend_bodies:
            assert_error(
                self,
                self.client.request(
                    "POST", "/advisories/A-W/amendments", token="tok-feed", idempotency_key=new_key(), json_body=body
                ),
                422,
                "validation_failed",
            )

        # Unknown advisory -> 404; stale_time -> 409
        assert_error(
            self,
            self.client.request(
                "POST",
                "/advisories/MISSING/amendments",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"day": 3, "severity": 60},
            ),
            404,
            "not_found",
        )
        assert_error(
            self,
            self.client.request(
                "POST",
                "/advisories/A-W/amendments",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"day": 1, "severity": 60},
            ),
            409,
            "stale_time",
        )

        # Amend severity only on day 4 (preserves ranges, sets amended_day=4)
        a1 = self.client.request(
            "POST",
            "/advisories/A-W/amendments",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body={"day": 4, "severity": 85},
        )
        self.assertEqual(a1.status, 200, a1.text)
        self.assertEqual(
            a1.json()["advisory"],
            {
                "advisory_id": "A-W",
                "ecosystem": "wren",
                "package": "libz",
                "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}],
                "severity": 85,
                "likelihood": 200,
                "published_day": 2,
                "exploited_day": None,
                "amended_day": 4,
                "withdrawn_day": None,
            },
        )

        # Amend ranges only on day 6 (preserves severity=85 and raw range text, updates amended_day=6)
        new_ranges = [{"introduced": "1.0.0+raw", "fixed": "1.5.0"}]
        a2 = self.client.request(
            "POST",
            "/advisories/A-W/amendments",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body={"day": 6, "ranges": new_ranges},
        )
        self.assertEqual(a2.status, 200, a2.text)
        self.assertEqual(a2.json()["advisory"]["ranges"], new_ranges)
        self.assertEqual(a2.json()["advisory"]["severity"], 85)
        self.assertEqual(a2.json()["advisory"]["amended_day"], 6)
        self.assertIsNone(a2.json()["advisory"]["withdrawn_day"])

        # Amend both ranges & severity on day 7
        both_ranges = [{"introduced": "1.0.0", "fixed": "1.6.0"}]
        a3 = self.client.request(
            "POST",
            "/advisories/A-W/amendments",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body={"day": 7, "ranges": both_ranges, "severity": 92},
        )
        self.assertEqual(a3.status, 200, a3.text)
        self.assertEqual(a3.json()["advisory"]["ranges"], both_ranges)
        self.assertEqual(a3.json()["advisory"]["severity"], 92)
        self.assertEqual(a3.json()["advisory"]["amended_day"], 7)

        # Invalid withdrawal payloads -> 422; unknown -> 404; stale -> 409
        for body in ({}, {"day": -1}, {"day": True}, {"day": 7, "extra": 1}):
            assert_error(
                self,
                self.client.request(
                    "POST", "/advisories/A-W/withdrawal", token="tok-feed", idempotency_key=new_key(), json_body=body
                ),
                422,
                "validation_failed",
            )
        assert_error(
            self,
            self.client.request(
                "POST", "/advisories/MISSING/withdrawal", token="tok-feed", idempotency_key=new_key(), json_body={"day": 7}
            ),
            404,
            "not_found",
        )
        assert_error(
            self,
            self.client.request(
                "POST", "/advisories/A-W/withdrawal", token="tok-feed", idempotency_key=new_key(), json_body={"day": 6}
            ),
            409,
            "stale_time",
        )

        # Withdraw on day 8 -> 200, preserves ranges/severity/amended_day, closes open exposure
        k_wd = new_key("wd")
        wd = self.client.request(
            "POST",
            "/advisories/A-W/withdrawal",
            token="tok-feed",
            idempotency_key=k_wd,
            json_body={"day": 8},
        )
        self.assertEqual(wd.status, 200, wd.text)
        expected_wd_adv = {
            "advisory_id": "A-W",
            "ecosystem": "wren",
            "package": "libz",
            "ranges": both_ranges,
            "severity": 92,
            "likelihood": 200,
            "published_day": 2,
            "exploited_day": None,
            "amended_day": 7,
            "withdrawn_day": 8,
        }
        self.assertEqual(wd.json()["advisory"], expected_wd_adv)
        self.assertEqual(
            self.client.request("GET", "/advisories/A-W", token="tok-ops").json()["advisory"],
            expected_wd_adv,
        )
        self.assertEqual(self.client.request("GET", "/exposures", token="tok-ops").json()["exposures"], [])
        self.assertEqual(
            len(self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 7}).json()["exposures"]),
            1,
        )

        # Replaying original withdrawal key returns 200; amending/withdrawing/flagging withdrawn advisory -> 409 withdrawn
        wd_rep = self.client.request(
            "POST", "/advisories/A-W/withdrawal", token="tok-feed", idempotency_key=k_wd, json_body={"day": 8}
        )
        self.assertEqual(wd_rep.status, 200)
        self.assertEqual(wd_rep.json(), wd.json())

        assert_error(
            self,
            self.client.request(
                "POST",
                "/advisories/A-W/amendments",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"day": 10, "severity": 40},
            ),
            409,
            "withdrawn",
        )
        assert_error(
            self,
            self.client.request(
                "POST", "/advisories/A-W/withdrawal", token="tok-feed", idempotency_key=new_key(), json_body={"day": 10}
            ),
            409,
            "withdrawn",
        )
        assert_error(
            self,
            self.client.request(
                "POST", "/advisories/A-W/exploited", token="tok-feed", idempotency_key=new_key(), json_body={"day": 10}
            ),
            409,
            "withdrawn",
        )
        # Rejected 409 withdrawn on day 10 must NOT advance highest_accepted_day beyond 8
        self.assertEqual(self.client.request("GET", "/summary", token="tok-ops").json()["day"], 8)

    def test_exploits_found_late_since_validation_and_bitemporal_visibility(self) -> None:
        self._release("libz", "1.0.0", 0)
        self._advisory("A-ZERO", "pkg-zero", [{"introduced": "1.0.0", "fixed": "2.0.0"}], severity=40, day=0)
        self._advisory("A-LATE", "libz", [{"introduced": "1.0.0", "fixed": "2.0.0"}], severity=60, day=5)
        self._scan("d1", 5, [{"package": "libz", "version": "1.0.0"}])

        # Advance to day 20
        self._release("tick", "1.0.0", 20)

        # Invalid since -> 422 validation_failed
        for bad_since in (-1, 21, None, True, "10", 10.5):
            assert_error(
                self,
                self.client.request(
                    "POST",
                    "/advisories/A-LATE/exploited",
                    token="tok-feed",
                    idempotency_key=new_key(),
                    json_body={"day": 20, "since": bad_since},
                ),
                422,
                "validation_failed",
            )

        # since < published_day (4 < 5) -> 409 before_publication (does not advance day or flag advisory)
        assert_error(
            self,
            self.client.request(
                "POST",
                "/advisories/A-LATE/exploited",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"day": 25, "since": 4},
            ),
            409,
            "before_publication",
        )
        self.assertEqual(self.client.request("GET", "/summary", token="tok-ops").json()["day"], 20)

        # Flag on day 25 with since=12 -> exploited_day=12
        r_exp = self.client.request(
            "POST",
            "/advisories/A-LATE/exploited",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body={"day": 25, "since": 12},
        )
        self.assertEqual(r_exp.status, 200, r_exp.text)
        self.assertEqual(r_exp.json()["advisory"]["exploited_day"], 12)

        # Historical reads as known now: false for as_of=11, true for as_of=12..24
        self.assertFalse(
            self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 11}).json()["exposures"][0]["exploited"]
        )
        self.assertEqual(
            self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 11}).json()["exploited_open"],
            0,
        )
        for d in (12, 18, 24):
            exps_d = self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": d}).json()["exposures"]
            self.assertTrue(exps_d[0]["exploited"])
            sum_d = self.client.request("GET", "/summary", token="tok-ops", query={"as_of": d}).json()
            self.assertEqual(sum_d["exploited_open"], 1)
            self.assertEqual(
                sum_d["risk"],
                expected_weight(criticality=3, severity=60, exploited_day=12, fix_by=95, day=d),
            )

        # Bitemporal known < 25: flag not known yet at end of day 24 -> exploited=False; at known=25 -> exploited=True!
        exp_k24 = self.client.request(
            "GET", "/exposures", token="tok-ops", query={"as_of": 15, "known": 24}
        ).json()["exposures"][0]
        self.assertFalse(exp_k24["exploited"])
        sum_k24 = self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 15, "known": 24}).json()
        self.assertEqual(sum_k24["exploited_open"], 0)
        self.assertEqual(
            sum_k24["risk"],
            expected_weight(criticality=3, severity=60, exploited_day=None, fix_by=95, day=15),
        )

        exp_k25 = self.client.request(
            "GET", "/exposures", token="tok-ops", query={"as_of": 15, "known": 25}
        ).json()["exposures"][0]
        self.assertTrue(exp_k25["exploited"])

        # since == published_day boundary (including day 0) and since == day boundary
        r_zero = self.client.request(
            "POST",
            "/advisories/A-ZERO/exploited",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body={"day": 25, "since": 0},
        )
        self.assertEqual(r_zero.status, 200, r_zero.text)
        self.assertEqual(r_zero.json()["advisory"]["exploited_day"], 0)
        self._advisory("A-EQ", "libz", [{"introduced": "1.0.0", "fixed": "2.0.0"}], severity=40, day=25)
        r_eq = self.client.request(
            "POST",
            "/advisories/A-EQ/exploited",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body={"day": 25, "since": 25},
        )
        self.assertEqual(r_eq.status, 200, r_eq.text)
        self.assertEqual(r_eq.json()["advisory"]["exploited_day"], 25)

    def test_moment_ordered_timeline_and_dynamic_fix_by(self) -> None:
        self._release("libz", "1.0.0", 0)
        self._release("libz", "1.5.0", 0)

        # Day 2: scan d1 at 1.5.0, publish A1 covering [1.0.0, 1.5.0) sev=50 (+90) -> NOT exposed yet
        self._scan("d1", 2, [{"package": "libz", "version": "1.5.0"}])
        self._advisory("A1", "libz", [{"introduced": "1.0.0", "fixed": "1.5.0"}], severity=50, day=2)
        self.assertEqual(self.client.request("GET", "/exposures", token="tok-ops").json()["exposures"], [])

        # Day 6: widen A1 to [1.0.0, 2.0.0) -> exposure opens on opened_day=6, fix_by=6+90=96
        self.assertEqual(
            self.client.request(
                "POST",
                "/advisories/A1/amendments",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"day": 6, "ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}]},
            ).status,
            200,
        )
        e_d6 = self.client.request("GET", "/exposures", token="tok-ops").json()["exposures"]
        self.assertEqual(len(e_d6), 1)
        self.assertEqual(e_d6[0]["opened_day"], 6)
        self.assertEqual(e_d6[0]["fix_by"], 96)

        # Day 8: narrow A1 to [1.0.0, 1.4.0) -> closes exposure; widen again on day 10 -> NEW opened_day=10
        self.assertEqual(
            self.client.request(
                "POST",
                "/advisories/A1/amendments",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"day": 8, "ranges": [{"introduced": "1.0.0", "fixed": "1.4.0"}]},
            ).status,
            200,
        )
        self.assertEqual(self.client.request("GET", "/exposures", token="tok-ops").json()["exposures"], [])
        self.assertEqual(
            self.client.request(
                "POST",
                "/advisories/A1/amendments",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"day": 10, "ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}]},
            ).status,
            200,
        )
        e_d10 = self.client.request("GET", "/exposures", token="tok-ops").json()["exposures"]
        self.assertEqual(e_d10[0]["opened_day"], 10)
        self.assertEqual(e_d10[0]["fix_by"], 100)

        # Day 20: amend A1 severity 50 -> 95 (+7): fix_by becomes 10 + 7 = 17 -> immediately overdue (20 > 17)!
        # Meanwhile as_of=19 STILL uses severity=50 -> fix_by=100, overdue=False!
        self.assertEqual(
            self.client.request(
                "POST",
                "/advisories/A1/amendments",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"day": 20, "severity": 95},
            ).status,
            200,
        )
        e_now_20 = self.client.request("GET", "/exposures", token="tok-ops").json()["exposures"][0]
        self.assertEqual(e_now_20["opened_day"], 10)
        self.assertEqual(e_now_20["fix_by"], 17)
        self.assertTrue(e_now_20["overdue"])
        self.assertEqual(self.client.request("GET", "/summary", token="tok-ops").json()["overdue"], 1)

        e_as19 = self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 19}).json()["exposures"][0]
        self.assertEqual(e_as19["fix_by"], 100)
        self.assertFalse(e_as19["overdue"])
        self.assertEqual(
            self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 19}).json()["overdue"], 0
        )

        # Day 21: amend severity back down to 39 (+180): fix_by becomes 10 + 180 = 190 -> NOT overdue on day 21,
        # while as_of=20 STILL has fix_by=17 and overdue=True!
        self.assertEqual(
            self.client.request(
                "POST",
                "/advisories/A1/amendments",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"day": 21, "severity": 39},
            ).status,
            200,
        )
        e_now_21 = self.client.request("GET", "/exposures", token="tok-ops").json()["exposures"][0]
        self.assertEqual(e_now_21["fix_by"], 190)
        self.assertFalse(e_now_21["overdue"])
        e_as20 = self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 20}).json()["exposures"][0]
        self.assertEqual(e_as20["fix_by"], 17)
        self.assertTrue(e_as20["overdue"])

        # Same-day acceptance sequence ordering on day 22:
        # Scan d2 (exposed) -> publish A2 -> withdraw A2 all on day 22: end-of-day has 0 open exposures for A2;
        # and A3 published AFTER withdraw? No: publish A3, scan d2, then on day 22 amend A3 severity to 90 -> uses amended sev!
        self._scan("d2", 22, [{"package": "libz", "version": "1.0.0"}])
        self._advisory("A2", "libz", [{"introduced": "1.0.0", "fixed": "2.0.0"}], severity=70, day=22)
        self.assertEqual(
            self.client.request(
                "POST", "/advisories/A2/withdrawal", token="tok-feed", idempotency_key=new_key(), json_body={"day": 22}
            ).status,
            200,
        )
        exps_d2 = self.client.request("GET", "/exposures", token="tok-ops", query={"deployment_id": "d2"}).json()["exposures"]
        # Only A1 (opened day 22 when d2 was scanned) is open on d2, NOT withdrawn A2
        self.assertEqual([(e["advisory_id"], e["opened_day"]) for e in exps_d2], [("A1", 22)])

    def test_late_scans_14_day_window_bounded_override_and_span_recomputation(self) -> None:
        self._release("libz", "1.0.0", 0)
        self._release("libz", "2.0.0", 0)
        self._advisory("A1", "libz", [{"introduced": "1.0.0", "fixed": "2.0.0"}], severity=80, day=0)

        # Scan d1 on day 20 with safe 2.0.0; scan d2 on day 20 with exposed 1.0.0; d3 has no scans yet
        self._scan("d1", 20, [{"package": "libz", "version": "2.0.0"}])
        self._scan("d2", 20, [{"package": "libz", "version": "1.0.0"}])

        # 14-day window boundary at highest_accepted_day=20: day=5 (20-15) -> 409 stale_time; day=6 (20-14) -> 200
        assert_error(
            self,
            self.client.request(
                "POST",
                "/deployments/d1/scans",
                token="tok-scanner",
                idempotency_key=new_key(),
                json_body={"day": 5, "packages": []},
            ),
            409,
            "stale_time",
        )
        # All other mutating endpoints reject day=19 with 409 stale_time
        for tok, path, body in (
            ("tok-feed", "/releases", {"package": "libz", "version": "3.0.0", "day": 19}),
            ("tok-feed", "/advisories", {"advisory_id": "AX", "package": "libz", "ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}], "severity": 50, "likelihood": 100, "day": 19}),
            ("tok-feed", "/advisories/A1/amendments", {"day": 19, "severity": 50}),
            ("tok-feed", "/advisories/A1/exploited", {"day": 19}),
            ("tok-feed", "/advisories/A1/withdrawal", {"day": 19}),
            ("tok-feed", "/yanks", {"package": "libz", "version": "2.0.0", "day": 19}),
            ("tok-ops", "/deployments/d1/changes", {"day": 19, "criticality": 4}),
            ("tok-t1", "/freezes", {"deployment_id": "d1", "from": 20, "until": 21, "day": 19}),
            ("tok-t1", "/acceptances", {"deployment_id": "d2", "advisory_id": "A1", "until": 30, "day": 19}),
            ("tok-ops", "/tokens", {"team_id": "t2", "token": "tok-t2-st", "day": 19}),
            ("tok-ops", "/plans", {"day": 19, "slots": 1}),
        ):
            assert_error(
                self,
                self.client.request("POST", path, token=tok, idempotency_key=new_key(), json_body=body),
                409,
                "stale_time",
            )

        # Late scan on d1 dated day=6 (20 - 14) with exposed 1.0.0 -> 200, does NOT lower highest_accepted_day,
        # and does NOT override d1's day-20 scan (last_scan_day remains 20, current packages remain 2.0.0)!
        late_d1 = self._scan("d1", 6, [{"package": "libz", "version": "1.0.0"}])
        self.assertEqual(late_d1["last_scan_day"], 20)
        self.assertEqual(late_d1["packages"], [{"ecosystem": "plain", "package": "libz", "version": "2.0.0"}])
        self.assertEqual(self.client.request("GET", "/summary", token="tok-ops").json()["day"], 20)

        # Historical as_of on d1 shows the bounded late scan window [6, 20)
        d1_as5 = self.client.request("GET", "/deployments/d1", token="tok-ops", query={"as_of": 5}).json()["deployment"]
        self.assertIsNone(d1_as5["last_scan_day"])
        self.assertEqual(d1_as5["packages"], [])
        d1_as10 = self.client.request("GET", "/deployments/d1", token="tok-ops", query={"as_of": 10}).json()["deployment"]
        self.assertEqual(d1_as10["last_scan_day"], 6)
        self.assertEqual(d1_as10["packages"], [{"ecosystem": "plain", "package": "libz", "version": "1.0.0"}])
        e_d1_as10 = self.client.request(
            "GET", "/exposures", token="tok-ops", query={"deployment_id": "d1", "as_of": 10}
        ).json()["exposures"]
        self.assertEqual(len(e_d1_as10), 1)
        self.assertEqual(e_d1_as10[0]["opened_day"], 6)
        self.assertEqual(e_d1_as10[0]["fix_by"], 36)
        self.assertEqual(
            self.client.request("GET", "/exposures", token="tok-ops", query={"deployment_id": "d1"}).json()["exposures"],
            [],
        )

        # Late scan extending d2 backward from day 20 to day 8, then splitting at day 14 with safe 2.0.0!
        self._scan("d2", 8, [{"package": "libz", "version": "1.0.0"}])
        e_d2_back = self.client.request(
            "GET", "/exposures", token="tok-ops", query={"deployment_id": "d2"}
        ).json()["exposures"]
        self.assertEqual(e_d2_back[0]["opened_day"], 8)
        self.assertEqual(e_d2_back[0]["fix_by"], 38)

        self._scan("d2", 14, [{"package": "libz", "version": "2.0.0"}])
        self.assertEqual(
            self.client.request(
                "GET", "/exposures", token="tok-ops", query={"deployment_id": "d2", "as_of": 10}
            ).json()["exposures"][0]["opened_day"],
            8,
        )
        self.assertEqual(
            self.client.request(
                "GET", "/exposures", token="tok-ops", query={"deployment_id": "d2", "as_of": 15}
            ).json()["exposures"],
            [],
        )
        e_d2_split = self.client.request(
            "GET", "/exposures", token="tok-ops", query={"deployment_id": "d2"}
        ).json()["exposures"]
        self.assertEqual(e_d2_split[0]["opened_day"], 20)
        self.assertEqual(e_d2_split[0]["fix_by"], 50)

        # Deployment d3 had NO scans; late scan on day 14 sets last_scan_day=14 and opens exposure now!
        late_d3 = self._scan("d3", 14, [{"package": "libz", "version": "1.0.0"}])
        self.assertEqual(late_d3["last_scan_day"], 14)
        e_d3 = self.client.request("GET", "/exposures", token="tok-ops", query={"deployment_id": "d3"}).json()["exposures"]
        self.assertEqual(len(e_d3), 1)
        self.assertEqual(e_d3[0]["opened_day"], 14)

    def test_known_bitemporal_validation_precedence_and_cutoff_semantics(self) -> None:
        self._release("libz", "1.0.0", 0)
        self._release("app", "1.0.0", 0, requires=[{"package": "libz", "range": {"introduced": "1.0.0", "fixed": "2.0.0"}}])
        self._advisory("A1", "libz", [{"introduced": "1.0.0", "fixed": "2.0.0"}], severity=90, day=0)

        # Day 10: scan d1 (app + libz -> via=["app"])
        self._scan("d1", 10, [{"package": "app", "version": "1.0.0"}, {"package": "libz", "version": "1.0.0"}])
        # Late scan on d2 dated day=8 accepted BEFORE any request with day > 10 -> included in known=10!
        self._scan("d2", 8, [{"package": "libz", "version": "1.0.0"}])
        # Rejected 4xx requests with day=15 BEFORE any accepted request with day > 10 -> must NOT close known=10!
        assert_error(
            self,
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"package": "libz", "version": "1.0.0", "day": 15},
            ),
            409,
            "already_released",
        )

        # Day 12: FIRST accepted request with day > 10
        self._release("tick", "1.0.0", 12)
        # Accepted AFTER day=12: late scan on d3 dated day=9, and late exploit on A1 (day=12, since=8)
        self._scan("d3", 9, [{"package": "libz", "version": "1.0.0"}])
        self.assertEqual(
            self.client.request(
                "POST",
                "/advisories/A1/exploited",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"day": 12, "since": 8},
            ).status,
            200,
        )

        # Validation & precedence checks on GET /exposures and GET /summary
        for bad_q in (
            {"known": 10},  # known without as_of
            {"as_of": 9, "known": 8},  # known < as_of
            {"as_of": 9, "known": 13},  # known > highest_accepted_day
            {"as_of": 9, "known": -1},
            {"as_of": 9, "known": "abc"},
            {"as_of": 9, "known": "true"},
            {"as_of": 9, "known": "10.5"},
            {"as_of": 9, "known": ""},
            {"as_of": "bad", "known": "bad"},  # as_of checked before known
        ):
            assert_error(self, self.client.request("GET", "/exposures", token="tok-ops", query=bad_q), 422, "validation_failed")
            assert_error(self, self.client.request("GET", "/summary", token="tok-ops", query=bad_q), 422, "validation_failed")

        # Auth / RBAC / deployment_id 404 / limit & after precedence
        assert_error(self, self.client.request("GET", "/summary", query={"known": 5}), 401, "unauthenticated")
        assert_error(self, self.client.request("GET", "/summary", token="tok-t1", query={"known": 5}), 403, "forbidden")
        assert_error(
            self,
            self.client.request("GET", "/exposures", token="tok-t1", query={"deployment_id": "d3", "as_of": 9, "known": 10}),
            404,
            "not_found",
        )
        assert_error(
            self,
            self.client.request("GET", "/exposures", token="tok-ops", query={"limit": 0, "as_of": 9, "known": 10}),
            422,
            "validation_failed",
        )

        # known=10 at as_of=9: knows d2 (scanned at day=8 before day=12), does NOT know d3 or A1 exploit!
        exps_9_k10 = self.client.request(
            "GET", "/exposures", token="tok-ops", query={"as_of": 9, "known": 10}
        ).json()["exposures"]
        self.assertEqual([(e["deployment_id"], e["exploited"], e["via"]) for e in exps_9_k10], [("d2", False, ["libz"])])
        sum_9_k10 = self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 9, "known": 10}).json()
        self.assertEqual(
            sum_9_k10,
            {
                "day": 9,
                "open_exposures": 1,
                "overdue": 0,
                "exploited_open": 0,
                "risk": expected_weight(criticality=5, severity=90, exploited_day=None, fix_by=15, day=9),
            },
        )

        # known=12 (== highest_accepted_day) at as_of=9 matches as_of=9 without known: knows d2 + d3 + A1 exploit!
        exps_9_k12 = self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 9, "known": 12}).json()
        exps_9_now = self.client.request("GET", "/exposures", token="tok-ops", query={"as_of": 9}).json()
        self.assertEqual(exps_9_k12, exps_9_now)
        self.assertEqual(
            [(e["deployment_id"], e["exploited"]) for e in exps_9_k12["exposures"]],
            [("d2", True), ("d3", True)],
        )
        sum_9_k12 = self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 9, "known": 12}).json()
        self.assertEqual(sum_9_k12, self.client.request("GET", "/summary", token="tok-ops", query={"as_of": 9}).json())
        self.assertEqual(sum_9_k12["exploited_open"], 2)

        # Pagination + team filter with as_of + known
        p1 = self.client.request(
            "GET", "/exposures", token="tok-ops", query={"as_of": 9, "known": 12, "limit": 1}
        ).json()
        self.assertTrue(p1["has_more"])
        self.assertEqual([e["deployment_id"] for e in p1["exposures"]], ["d2"])
        p2 = self.client.request(
            "GET", "/exposures", token="tok-ops", query={"as_of": 9, "known": 12, "limit": 1, "after": "d2/A1"}
        ).json()
        self.assertFalse(p2["has_more"])
        self.assertEqual([e["deployment_id"] for e in p2["exposures"]], ["d3"])
        self.assertEqual(
            self.client.request("GET", "/exposures", token="tok-t1", query={"as_of": 9, "known": 12}).json()["exposures"],
            p1["exposures"],
        )

    def test_accepted_risk_contract_lifecycle_summary_and_rule4(self) -> None:
        self._release("libz", "1.0.0", 0)
        self._release("libz", "2.0.0", 0)
        self._advisory("A1", "libz", [{"introduced": "1.0.0", "fixed": "2.0.0"}], severity=90, day=0)
        self._advisory("A2", "libz", [{"introduced": "1.0.0", "fixed": "2.0.0"}], severity=80, day=0)
        # Withdraw A2 on day 1 so d1 is NOT exposed to A2
        self.assertEqual(
            self.client.request(
                "POST", "/advisories/A2/withdrawal", token="tok-feed", idempotency_key=new_key(), json_body={"day": 1}
            ).status,
            200,
        )
        self._scan("d1", 1, [{"package": "libz", "version": "1.0.0"}])  # windows [0, 3], fix_by=8 for A1
        self._scan("d3", 1, [{"package": "libz", "version": "1.0.0"}])  # windows [0, 2, 5], fix_by=8 for A1

        # Flag A1 exploited on day 2
        self.assertEqual(
            self.client.request(
                "POST", "/advisories/A1/exploited", token="tok-feed", idempotency_key=new_key(), json_body={"day": 2}
            ).status,
            200,
        )

        # Before acceptance, accepted_until is None
        exps_pre = self.client.request("GET", "/exposures", token="tok-ops").json()["exposures"]
        self.assertTrue(all(e["accepted_until"] is None for e in exps_pre))

        # Validation failures -> 422
        for bad_body in (
            {"deployment_id": "d1", "advisory_id": "A1", "until": 1, "day": 2},  # until < day
            {"deployment_id": "d1", "advisory_id": "A1", "until": True, "day": 2},
            {"deployment_id": "d1", "advisory_id": "A1", "until": 10, "day": True},
            {"deployment_id": "d1", "advisory_id": "A1", "until": 10, "day": -1},
            {"deployment_id": "d1", "advisory_id": "A1", "until": 10, "day": 2, "extra": 1},
            {"deployment_id": "bad dep", "advisory_id": "A1", "until": 10, "day": 2},
        ):
            assert_error(
                self,
                self.client.request(
                    "POST", "/acceptances", token="tok-ops", idempotency_key=new_key(), json_body=bad_body
                ),
                422,
                "validation_failed",
            )

        # Unknown / cross-team deployment -> 404; no open exposure (d2, unknown A-NOPE, withdrawn A2) -> 409 not_exposed
        assert_error(
            self,
            self.client.request(
                "POST",
                "/acceptances",
                token="tok-ops",
                idempotency_key=new_key(),
                json_body={"deployment_id": "missing", "advisory_id": "A1", "until": 10, "day": 2},
            ),
            404,
            "not_found",
        )
        assert_error(
            self,
            self.client.request(
                "POST",
                "/acceptances",
                token="tok-t1",
                idempotency_key=new_key(),
                json_body={"deployment_id": "d3", "advisory_id": "A1", "until": 10, "day": 2},
            ),
            404,
            "not_found",
        )
        for adv_bad in ("A-NOPE", "A2"):
            assert_error(
                self,
                self.client.request(
                    "POST",
                    "/acceptances",
                    token="tok-ops",
                    idempotency_key=new_key(),
                    json_body={"deployment_id": "d1", "advisory_id": adv_bad, "until": 10, "day": 2},
                ),
                409,
                "not_exposed",
            )
        assert_error(
            self,
            self.client.request(
                "POST",
                "/acceptances",
                token="tok-t1",
                idempotency_key=new_key(),
                json_body={"deployment_id": "d2", "advisory_id": "A1", "until": 10, "day": 2},
            ),
            409,
            "not_exposed",
        )

        # Team t1 accepts d1/A1 on day 5 until 10; ops adds overlapping acceptance on day 6 until 14 -> highest until=14
        acc1 = self.client.request(
            "POST",
            "/acceptances",
            token="tok-t1",
            idempotency_key=new_key(),
            json_body={"deployment_id": "d1", "advisory_id": "A1", "until": 10, "day": 5},
        )
        self.assertEqual(acc1.status, 201, acc1.text)
        self.assertEqual(acc1.json(), {"acceptance": {"deployment_id": "d1", "advisory_id": "A1", "from": 5, "until": 10}})

        acc2 = self.client.request(
            "POST",
            "/acceptances",
            token="tok-ops",
            idempotency_key=new_key(),
            json_body={"deployment_id": "d1", "advisory_id": "A1", "until": 14, "day": 6},
        )
        self.assertEqual(acc2.status, 201, acc2.text)

        # On day 10 (10 > fix_by 8!): d1/A1 is accepted (until=14), overdue=False, weight=0; d3/A1 is NOT accepted, overdue=True!
        self._release("tick", "1.0.0", 10)
        exps_10 = {
            e["deployment_id"]: e
            for e in self.client.request("GET", "/exposures", token="tok-ops").json()["exposures"]
        }
        self.assertEqual(exps_10["d1"]["accepted_until"], 14)
        self.assertFalse(exps_10["d1"]["overdue"])
        self.assertTrue(exps_10["d1"]["exploited"])
        self.assertIsNone(exps_10["d3"]["accepted_until"])
        self.assertTrue(exps_10["d3"]["overdue"])

        sum_10 = self.client.request("GET", "/summary", token="tok-ops").json()
        self.assertEqual(
            sum_10,
            {
                "day": 10,
                "open_exposures": 2,
                "overdue": 1,
                "exploited_open": 2,
                "risk": expected_weight(criticality=2, severity=90, exploited_day=2, fix_by=8, day=10),
            },
        )
        # Historical as_of=5 (before acc2) shows accepted_until=10; as_of=4 (before acc1) shows accepted_until=None
        self.assertEqual(
            self.client.request(
                "GET", "/exposures", token="tok-ops", query={"deployment_id": "d1", "as_of": 5}
            ).json()["exposures"][0]["accepted_until"],
            10,
        )
        self.assertIsNone(
            self.client.request(
                "GET", "/exposures", token="tok-ops", query={"deployment_id": "d1", "as_of": 4}
            ).json()["exposures"][0]["accepted_until"]
        )

        # Plan on day 14 (14 % 7 == 0 -> d1 & d3 in window; d1/A1 accepted through 14, d3/A1 unaccepted):
        # Rule 4 requires closing d3/A1, and does NOT require closing accepted d1/A1!
        self._release("tick", "1.0.1", 14)
        p14 = self.client.request(
            "POST", "/plans", token="tok-ops", idempotency_key=new_key(), json_body={"day": 14, "slots": 5}
        )
        self.assertEqual(p14.status, 201, p14.text)
        plan14 = p14.json()["plan"]
        violations14 = verify_plan_rules_3_and_4(
            plan=plan14,
            day=14,
            slots=5,
            deployments={
                "d1": {"windows": [0, 3]},
                "d2": {"windows": [1, 4]},
                "d3": {"windows": [0, 2, 5]},
            },
            frozen_deployments=set(),
            running_by_dep={
                "d1": {"plain": {"libz": "1.0.0"}},
                "d2": {},
                "d3": {"plain": {"libz": "1.0.0"}},
            },
            releases_by_pkg={("plain", "libz"): ["1.0.0", "2.0.0"]},
            yanked=set(),
            release_requires={},
            open_exposures=self.client.request("GET", "/exposures", token="tok-ops").json()["exposures"],
            advisories={"A1": {"ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}]}},
            accepted_exposures={("d1", "A1")},
        )
        self.assertEqual(violations14, [], violations14)

        # Day 15: d1/A1 acceptance expired (15 > 14)! accepted_until is None, overdue=True, full weight restored!
        self._release("tick", "1.0.2", 15)
        e_d1_15 = self.client.request(
            "GET", "/exposures", token="tok-ops", query={"deployment_id": "d1"}
        ).json()["exposures"][0]
        self.assertIsNone(e_d1_15["accepted_until"])
        self.assertTrue(e_d1_15["overdue"])
        sum_15 = self.client.request("GET", "/summary", token="tok-ops").json()
        self.assertEqual(sum_15["overdue"], 2)
        self.assertEqual(
            sum_15["risk"],
            expected_weight(criticality=3, severity=90, exploited_day=2, fix_by=8, day=15)
            + expected_weight(criticality=2, severity=90, exploited_day=2, fix_by=8, day=15),
        )

        # Single-day acceptance boundary (until == day): accepted on day 15, expired on day 16
        acc_one = self.client.request(
            "POST",
            "/acceptances",
            token="tok-ops",
            idempotency_key=new_key(),
            json_body={"deployment_id": "d3", "advisory_id": "A1", "until": 15, "day": 15},
        )
        self.assertEqual(acc_one.status, 201, acc_one.text)
        e_d3_15 = self.client.request(
            "GET", "/exposures", token="tok-ops", query={"deployment_id": "d3"}
        ).json()["exposures"][0]
        self.assertEqual(e_d3_15["accepted_until"], 15)
        self.assertFalse(e_d3_15["overdue"])
        self._release("tick", "1.0.3", 16)
        e_d3_16 = self.client.request(
            "GET", "/exposures", token="tok-ops", query={"deployment_id": "d3"}
        ).json()["exposures"][0]
        self.assertIsNone(e_d3_16["accepted_until"])
        self.assertTrue(e_d3_16["overdue"])

        # Plan on day 17 (17 % 7 == 3 -> d1 in window; acceptance expired): Rule 4 now requires closing d1/A1!
        p17 = self.client.request(
            "POST", "/plans", token="tok-ops", idempotency_key=new_key(), json_body={"day": 17, "slots": 1}
        )
        self.assertEqual(p17.status, 201)
        self.assertEqual(
            p17.json()["plan"]["upgrades"],
            [{"deployment_id": "d1", "ecosystem": "plain", "package": "libz", "version": "2.0.0"}],
        )

    def test_failed_upgrades_leave_state_unchanged_and_replan(self) -> None:
        self._release("libz", "1.0.0", 0)
        self._release("libz", "2.0.0", 0)
        self._advisory("A1", "libz", [{"introduced": "1.0.0", "fixed": "2.0.0"}], severity=80, day=0)
        self._scan("d1", 0, [{"package": "libz", "version": "1.0.0"}])
        self._scan("d3", 0, [{"package": "libz", "version": "1.0.0"}])

        # Day 7: plan upgrades both d1 and d3
        p7 = self.client.request(
            "POST", "/plans", token="tok-ops", idempotency_key=new_key(), json_body={"day": 7, "slots": 2}
        )
        self.assertEqual(p7.status, 201)
        self.assertEqual({u["deployment_id"] for u in p7.json()["plan"]["upgrades"]}, {"d1", "d3"})

        # d3 succeeds (scan reports 2.0.0 on day 8), d1 fails to upgrade (reports 1.0.0 on day 8)
        self._scan("d3", 8, [{"package": "libz", "version": "2.0.0"}])
        self._scan("d1", 8, [{"package": "libz", "version": "1.0.0"}])

        exps = self.client.request("GET", "/exposures", token="tok-ops").json()["exposures"]
        self.assertEqual(len(exps), 1)
        self.assertEqual(exps[0]["deployment_id"], "d1")
        self.assertEqual(exps[0]["version"], "1.0.0")
        self.assertEqual(exps[0]["opened_day"], 0)

        # Next plan in d1's window (day 10, 10 % 7 == 3) still plans d1 -> 2.0.0 cleanly
        p10 = self.client.request(
            "POST", "/plans", token="tok-ops", idempotency_key=new_key(), json_body={"day": 10, "slots": 1}
        )
        self.assertEqual(p10.status, 201)
        self.assertEqual(
            p10.json()["plan"]["upgrades"],
            [{"deployment_id": "d1", "ecosystem": "plain", "package": "libz", "version": "2.0.0"}],
        )
