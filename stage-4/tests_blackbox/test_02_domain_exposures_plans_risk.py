"""Black-box tests for Stage 1 §§1, 6-11, 14: releases, advisories, scans, exposures, plans, risk."""
from __future__ import annotations

import unittest

from client import (
    ExposureClient,
    expected_fix_by,
    expected_weight,
    new_key,
    parse_version,
    standard_reset_payload,
    version_in_ranges,
)
from test_01_contract_auth_validation import assert_error


class TestDomainExposuresPlansRisk(unittest.TestCase):
    def setUp(self) -> None:
        self.client = ExposureClient()
        res = self.client.reset(standard_reset_payload())
        self.assertEqual(res.status, 204, f"reset failed: {res.status} {res.text}")

    def _release(self, pkg: str, ver: str, day: int, ecosystem: str | None = None) -> None:
        body: dict[str, object] = {"package": pkg, "version": ver, "day": day}
        if ecosystem is not None:
            body["ecosystem"] = ecosystem
        r = self.client.request(
            "POST",
            "/releases",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body=body,
        )
        self.assertEqual(r.status, 201, f"release {ecosystem or 'plain'} {pkg} {ver} failed: {r.text}")
        self.assertEqual(
            r.json(),
            {
                "release": {
                    "ecosystem": ecosystem or "plain",
                    "package": pkg,
                    "version": ver,
                    "day": day,
                    "requires": [],
                }
            },
        )

    def _advisory(
        self,
        adv_id: str,
        pkg: str,
        ranges: list[dict[str, str | None]],
        severity: int,
        likelihood: int,
        day: int,
        ecosystem: str | None = None,
    ) -> None:
        body: dict[str, object] = {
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
            "POST",
            "/advisories",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body=body,
        )
        self.assertEqual(r.status, 201, f"advisory {adv_id} failed: {r.text}")
        self.assertEqual(
            r.json(),
            {
                "advisory": {
                    "advisory_id": adv_id,
                    "ecosystem": ecosystem or "plain",
                    "package": pkg,
                    "ranges": ranges,
                    "severity": severity,
                    "likelihood": likelihood,
                    "published_day": day,
                    "exploited_day": None,
                    "amended_day": None,
                    "withdrawn_day": None,
                }
            },
        )

    def _scan(self, dep_id: str, day: int, pkgs: list[dict[str, str]]) -> dict:
        r = self.client.request(
            "POST",
            f"/deployments/{dep_id}/scans",
            token="tok-scanner",
            idempotency_key=new_key(),
            json_body={"day": day, "packages": pkgs},
        )
        self.assertEqual(r.status, 200, f"scan {dep_id} failed: {r.text}")
        return r.json()["deployment"]

    def test_releases_and_advisories_lifecycle(self) -> None:
        # Older version can be released after newer version; duplicate is 409
        self._release("libz", "1.10.0", 0)
        self._release("libz", "1.9.0", 1)
        dup_rel = self.client.request(
            "POST",
            "/releases",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body={"package": "libz", "version": "1.9.0", "day": 1},
        )
        assert_error(self, dup_rel, 409, "already_released")

        # Advisory on a package with NO releases yet is allowed
        self._advisory(
            "ADV-NORELEASE",
            "unreleased-pkg",
            [{"introduced": None, "fixed": "2.0.0"}],
            severity=50,
            likelihood=200,
            day=1,
        )
        dup_adv = self.client.request(
            "POST",
            "/advisories",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body={
                "advisory_id": "ADV-NORELEASE",
                "package": "unreleased-pkg",
                "ranges": [{"introduced": None, "fixed": "2.0.0"}],
                "severity": 50,
                "likelihood": 200,
                "day": 1,
            },
        )
        assert_error(self, dup_adv, 409, "already_exists")

        # GET /advisories/{id}
        get_adv = self.client.request("GET", "/advisories/ADV-NORELEASE", token="tok-ops")
        self.assertEqual(get_adv.status, 200)
        self.assertEqual(get_adv.json()["advisory"]["exploited_day"], None)
        assert_error(self, self.client.request("GET", "/advisories/MISSING", token="tok-ops"), 404, "not_found")

        # Flag exploited & duplicate exploited
        exp_res = self.client.request(
            "POST",
            "/advisories/ADV-NORELEASE/exploited",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body={"day": 2},
        )
        self.assertEqual(exp_res.status, 200)
        self.assertEqual(exp_res.json()["advisory"]["exploited_day"], 2)

        exp_dup = self.client.request(
            "POST",
            "/advisories/ADV-NORELEASE/exploited",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body={"day": 2},
        )
        assert_error(self, exp_dup, 409, "already_exploited")

    def test_scans_ordering_unknown_release_and_replacement(self) -> None:
        # Before first scan: last_scan_day is null, packages is []
        initial = self.client.request("GET", "/deployments/d1", token="tok-t1")
        self.assertEqual(initial.status, 200)
        self.assertIsNone(initial.json()["deployment"]["last_scan_day"])
        self.assertEqual(initial.json()["deployment"]["packages"], [])

        self._release("zeta", "1.0.0", 0)
        self._release("alpha", "2.0.0", 0)

        # Duplicate package in scan -> 422
        dup_pkg_scan = self.client.request(
            "POST",
            "/deployments/d1/scans",
            token="tok-scanner",
            idempotency_key=new_key(),
            json_body={
                "day": 1,
                "packages": [
                    {"package": "alpha", "version": "2.0.0"},
                    {"package": "alpha", "version": "2.0.0"},
                ],
            },
        )
        assert_error(self, dup_pkg_scan, 422, "validation_failed")

        # Unreleased version -> 409 unknown_release
        unrel = self.client.request(
            "POST",
            "/deployments/d1/scans",
            token="tok-scanner",
            idempotency_key=new_key(),
            json_body={"day": 1, "packages": [{"package": "alpha", "version": "9.9.9"}]},
        )
        assert_error(self, unrel, 409, "unknown_release")

        # Scan with unsorted input -> returned sorted by package name
        dep = self._scan(
            "d1",
            1,
            [{"package": "zeta", "version": "1.0.0"}, {"package": "alpha", "version": "2.0.0"}],
        )
        self.assertEqual(
            dep["packages"],
            [
                {"ecosystem": "plain", "package": "alpha", "version": "2.0.0"},
                {"ecosystem": "plain", "package": "zeta", "version": "1.0.0"},
            ],
        )
        self.assertEqual(dep["last_scan_day"], 1)

        # Empty scan replaces all packages
        dep_empty = self._scan("d1", 2, [])
        self.assertEqual(dep_empty["packages"], [])
        self.assertEqual(dep_empty["last_scan_day"], 2)

    def test_exposure_lifecycle_fix_by_boundaries_and_changes(self) -> None:
        for v in ("1.0.0", "1.5.0", "1.9.0", "1.10.0", "2.0.0"):
            self._release("libz", v, 0)

        # Severity tiers: 90 (+7), 89 (+30), 70 (+30), 69 (+90), 40 (+90), 39 (+180), 0 (+180)
        tiers = [
            ("ADV-S90", 90),
            ("ADV-S89", 89),
            ("ADV-S70", 70),
            ("ADV-S69", 69),
            ("ADV-S40", 40),
            ("ADV-S39", 39),
            ("ADV-S00", 0),
        ]
        # Publish first batch BEFORE scan (opens on scan day 4)
        for adv_id, sev in tiers[:4]:
            self._advisory(
                adv_id,
                "libz",
                [{"introduced": "1.0.0", "fixed": "1.10.0"}],
                severity=sev,
                likelihood=500,
                day=1,
            )

        # Scan d1 on day 4 with 1.9.0 (inside [1.0.0, 1.10.0), numeric comparison!)
        self._scan("d1", 4, [{"package": "libz", "version": "1.9.0"}])

        # Publish remaining advisories AFTER scan (opens on publication day 5!)
        for adv_id, sev in tiers[4:]:
            self._advisory(
                adv_id,
                "libz",
                [{"introduced": "1.0.0", "fixed": "1.10.0"}],
                severity=sev,
                likelihood=500,
                day=5,
            )

        exps = self.client.request("GET", "/exposures", token="tok-t1").json()["exposures"]
        self.assertEqual([e["advisory_id"] for e in exps], sorted(a for a, _ in tiers))
        by_adv = {e["advisory_id"]: e for e in exps}
        for adv_id, sev in tiers[:4]:
            self.assertEqual(by_adv[adv_id]["opened_day"], 4)
            self.assertEqual(by_adv[adv_id]["fix_by"], expected_fix_by(4, sev))
        for adv_id, sev in tiers[4:]:
            self.assertEqual(by_adv[adv_id]["opened_day"], 5)
            self.assertEqual(by_adv[adv_id]["fix_by"], expected_fix_by(5, sev))

        # Re-scan d1 on day 6 with 1.5.0 (still exposed) -> opened_day and fix_by MUST NOT change, version updates
        self._scan("d1", 6, [{"package": "libz", "version": "1.5.0"}])
        exps2 = {e["advisory_id"]: e for e in self.client.request("GET", "/exposures", token="tok-t1").json()["exposures"]}
        self.assertEqual(exps2["ADV-S90"]["version"], "1.5.0")
        self.assertEqual(exps2["ADV-S90"]["opened_day"], 4)
        self.assertEqual(exps2["ADV-S90"]["fix_by"], expected_fix_by(4, 90))

        # Deployment change (invalid empty change -> 422; valid change -> does not move fix_by!)
        assert_error(
            self,
            self.client.request(
                "POST",
                "/deployments/d1/changes",
                token="tok-ops",
                idempotency_key=new_key(),
                json_body={"day": 7},
            ),
            422,
            "validation_failed",
        )
        chg = self.client.request(
            "POST",
            "/deployments/d1/changes",
            token="tok-ops",
            idempotency_key=new_key(),
            json_body={"day": 7, "criticality": 5, "windows": [2, 5]},
        )
        self.assertEqual(chg.status, 200)
        self.assertEqual(chg.json()["deployment"]["criticality"], 5)
        self.assertEqual(set(chg.json()["deployment"]["windows"]), {2, 5})
        exps3 = {e["advisory_id"]: e for e in self.client.request("GET", "/exposures", token="tok-t1").json()["exposures"]}
        self.assertEqual(exps3["ADV-S90"]["fix_by"], 11)

        # Summary risk on day 7 immediately reflects updated criticality=5
        sum_day7 = self.client.request("GET", "/summary", token="tok-ops").json()
        expected_day7_risk = sum(
            expected_weight(criticality=5, severity=sev, exploited_day=None, fix_by=exps3[aid]["fix_by"], day=7)
            for aid, sev in tiers
        )
        self.assertEqual(sum_day7["risk"], expected_day7_risk)

        # Plan on day 7 (7 % 7 == 0, old window) must NOT include d1 (now windows=[2, 5]),
        # while plan on day 9 (9 % 7 == 2, new window) DOES include d1!
        p_day7 = self.client.request(
            "POST",
            "/plans",
            token="tok-ops",
            idempotency_key=new_key(),
            json_body={"day": 7, "slots": 5},
        )
        self.assertEqual(p_day7.status, 201)
        self.assertEqual(p_day7.json()["plan"]["upgrades"], [])

        p_day9 = self.client.request(
            "POST",
            "/plans",
            token="tok-ops",
            idempotency_key=new_key(),
            json_body={"day": 9, "slots": 5},
        )
        self.assertEqual(p_day9.status, 201)
        self.assertEqual(len(p_day9.json()["plan"]["upgrades"]), 1)
        self.assertEqual(p_day9.json()["plan"]["upgrades"][0]["deployment_id"], "d1")

        # Day 11: overdue is STILL false (highest_accepted_day == fix_by)
        self._release("dummy", "1.0.0", 11)
        exps_day11 = {e["advisory_id"]: e for e in self.client.request("GET", "/exposures", token="tok-t1").json()["exposures"]}
        self.assertFalse(exps_day11["ADV-S90"]["overdue"])

        # Day 12: highest_accepted_day > fix_by -> overdue is true!
        self._release("dummy", "1.0.1", 12)
        exps_day12 = {e["advisory_id"]: e for e in self.client.request("GET", "/exposures", token="tok-t1").json()["exposures"]}
        self.assertTrue(exps_day12["ADV-S90"]["overdue"])

        # Close exposures by scanning fixed version 1.10.0 (half-open fixed bound is excluded)
        self._scan("d1", 13, [{"package": "libz", "version": "1.10.0"}])
        self.assertEqual(self.client.request("GET", "/exposures", token="tok-t1").json()["exposures"], [])

        # Re-expose on day 14 -> NEW exposure with opened_day=14 and new fix_by=21
        self._scan("d1", 14, [{"package": "libz", "version": "1.0.0"}])
        exps_re = {e["advisory_id"]: e for e in self.client.request("GET", "/exposures", token="tok-t1").json()["exposures"]}
        self.assertEqual(exps_re["ADV-S90"]["opened_day"], 14)
        self.assertEqual(exps_re["ADV-S90"]["fix_by"], 21)
        self.assertFalse(exps_re["ADV-S90"]["overdue"])

    def test_exposures_pagination_filtering_and_summary_risk(self) -> None:
        self._release("pkg-a", "1.0.0", 0)
        self._release("pkg-b", "1.0.0", 0)
        self._advisory("A10", "pkg-a", [{"introduced": None, "fixed": "2.0.0"}], severity=90, likelihood=100, day=0)
        self._advisory("A02", "pkg-b", [{"introduced": None, "fixed": "2.0.0"}], severity=70, likelihood=100, day=0)
        self._scan("d1", 0, [{"package": "pkg-a", "version": "1.0.0"}, {"package": "pkg-b", "version": "1.0.0"}])
        self._scan("d2", 0, [{"package": "pkg-a", "version": "1.0.0"}])
        self._scan("d3", 0, [{"package": "pkg-b", "version": "1.0.0"}])

        # Flag A10 exploited on day 1
        self.assertEqual(
            self.client.request(
                "POST",
                "/advisories/A10/exploited",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"day": 1},
            ).status,
            200,
        )

        # Advance to day 8 (A10 fix_by=7 -> overdue!; A02 fix_by=30 -> not overdue)
        self._release("tick", "1.0.0", 8)

        # Exact risk check on GET /summary
        # d1(crit=3): A10 (90 * 10 * 5 = 13500) + A02 (70 * 1 * 1 = 210)
        # d2(crit=5): A10 (90 * 10 * 5 = 22500)
        # d3(crit=2): A02 (70 * 1 * 1 = 140)
        expected_total_risk = (
            expected_weight(criticality=3, severity=90, exploited_day=1, fix_by=7, day=8)
            + expected_weight(criticality=3, severity=70, exploited_day=None, fix_by=30, day=8)
            + expected_weight(criticality=5, severity=90, exploited_day=1, fix_by=7, day=8)
            + expected_weight(criticality=2, severity=70, exploited_day=None, fix_by=30, day=8)
        )
        summary = self.client.request("GET", "/summary", token="tok-ops").json()
        self.assertEqual(
            summary,
            {
                "day": 8,
                "open_exposures": 4,
                "overdue": 2,
                "exploited_open": 2,
                "risk": expected_total_risk,
            },
        )

        # Pagination on GET /exposures (ops sees 4 sorted by (deployment_id, advisory_id))
        p1 = self.client.request("GET", "/exposures", token="tok-ops", query={"limit": 2}).json()
        self.assertTrue(p1["has_more"])
        self.assertEqual([(e["deployment_id"], e["advisory_id"]) for e in p1["exposures"]], [("d1", "A02"), ("d1", "A10")])
        p2 = self.client.request(
            "GET",
            "/exposures",
            token="tok-ops",
            query={"limit": 2, "after": "d1/A10"},
        ).json()
        self.assertFalse(p2["has_more"])
        self.assertEqual([(e["deployment_id"], e["advisory_id"]) for e in p2["exposures"]], [("d2", "A10"), ("d3", "A02")])

        # Team t1 sees only d1 and d2 (3 exposures), never d3
        t1_exps = self.client.request("GET", "/exposures", token="tok-t1").json()["exposures"]
        self.assertEqual([(e["deployment_id"], e["advisory_id"]) for e in t1_exps], [("d1", "A02"), ("d1", "A10"), ("d2", "A10")])

        # Query validation
        for bad_q in (
            {"limit": 0},
            {"limit": 501},
            {"limit": "abc"},
            {"after": "no-slash"},
            {"after": "a/b/c"},
            {"after": "/A1"},
            {"after": "d1/"},
            {"after": "bad id/A1"},
        ):
            assert_error(self, self.client.request("GET", "/exposures", token="tok-ops", query=bad_q), 422, "validation_failed")
        assert_error(
            self,
            self.client.request("GET", "/exposures", token="tok-ops", query={"deployment_id": "missing"}),
            404,
            "not_found",
        )

    def test_plan_invariants_windows_slots_and_saturation(self) -> None:
        # Releases: p1 has 1.0.0 -> 1.1.0 (still affected) -> 1.2.0 (fixes); p2 has 1.0.0 -> 1.1.0 (fixes)
        for pkg, vers in [("p1", ("1.0.0", "1.1.0", "1.2.0")), ("p2", ("1.0.0", "1.1.0")), ("p3", ("1.0.0", "2.0.0"))]:
            for v in vers:
                self._release(pkg, v, 0)

        advs = {
            "A-P1": ("p1", [{"introduced": "1.0.0", "fixed": "1.2.0"}], 80),
            "A-P2": ("p2", [{"introduced": "1.0.0", "fixed": "1.1.0"}], 70),
            # p3 advisory has fixed=null, so NO newer release closes it!
            "A-P3-UNFIXABLE": ("p3", [{"introduced": "1.0.0", "fixed": None}], 95),
        }
        for aid, (pkg, rngs, sev) in advs.items():
            self._advisory(aid, pkg, rngs, severity=sev, likelihood=100, day=0)

        # d1 (windows [0, 3]) runs p1@1.0.0, p2@1.0.0, p3@1.0.0
        # d2 (windows [1, 4]) runs p1@1.0.0 (NOT in window on day 7 mod 7 == 0!)
        # d3 (windows [0, 2, 5]) runs p1@1.0.0
        self._scan(
            "d1",
            0,
            [
                {"package": "p1", "version": "1.0.0"},
                {"package": "p2", "version": "1.0.0"},
                {"package": "p3", "version": "1.0.0"},
            ],
        )
        self._scan("d2", 0, [{"package": "p1", "version": "1.0.0"}])
        self._scan("d3", 0, [{"package": "p1", "version": "1.0.0"}])

        # Day 7 (7 mod 7 == 0): d1 and d3 are in window; d2 is NOT in window.
        # Closable (deployment, package) pairs in window on day 7: (d1, p1), (d1, p2), (d3, p1) -> 3 pairs!
        # (d1, p3) is NOT closable because A-P3-UNFIXABLE has fixed=null.
        # Request slots=10 -> must return exactly 3 upgrades (Rule 3 & Rule 4), and must NOT modify what deployments run!
        before_d1 = self.client.request("GET", "/deployments/d1", token="tok-ops").json()["deployment"]["packages"]

        res_plan = self.client.request(
            "POST",
            "/plans",
            token="tok-ops",
            idempotency_key=new_key(),
            json_body={"day": 7, "slots": 10},
        )
        self.assertEqual(res_plan.status, 201, res_plan.text)
        plan = res_plan.json()["plan"]
        self.assertEqual(plan["day"], 7)
        self.assertEqual(plan["slots"], 10)
        upgrades = plan["upgrades"]

        # Check all §1 rules 3 & 4 without over-constraining exact choice
        seen_pairs: set[tuple[str, str]] = set()
        in_window_day7 = {"d1", "d3"}
        running_day7 = {
            "d1": {"p1": "1.0.0", "p2": "1.0.0", "p3": "1.0.0"},
            "d2": {"p1": "1.0.0"},
            "d3": {"p1": "1.0.0"},
        }
        released_vers = {
            "p1": {"1.0.0", "1.1.0", "1.2.0"},
            "p2": {"1.0.0", "1.1.0"},
            "p3": {"1.0.0", "2.0.0"},
        }
        required_closing_pairs = {("d1", "p1"), ("d1", "p2"), ("d3", "p1")}

        self.assertLessEqual(len(upgrades), 10)
        for u in upgrades:
            dep_id, eco, pkg, ver = u["deployment_id"], u["ecosystem"], u["package"], u["version"]
            self.assertEqual(eco, "plain")
            pair = (dep_id, pkg)
            self.assertIn(dep_id, in_window_day7)
            self.assertIn(pkg, running_day7[dep_id])
            self.assertNotIn(pair, seen_pairs)
            seen_pairs.add(pair)
            self.assertIn(ver, released_vers[pkg])
            self.assertGreater(parse_version(ver), parse_version(running_day7[dep_id][pkg]))

        # Rule 4: since len(upgrades) <= 10 and at most 4 (dep, pkg) pairs exist on in-window deployments,
        # if any pair in required_closing_pairs were omitted, a further Rule-3 upgrade would close an exposure.
        self.assertTrue(required_closing_pairs.issubset(seen_pairs))

        # Plan changes nothing a deployment runs (§1 rule 1)
        after_d1 = self.client.request("GET", "/deployments/d1", token="tok-ops").json()["deployment"]["packages"]
        self.assertEqual(after_d1, before_d1)

        # Duplicate plan for day 7 -> 409 already_planned
        dup_plan = self.client.request(
            "POST",
            "/plans",
            token="tok-ops",
            idempotency_key=new_key(),
            json_body={"day": 7, "slots": 1},
        )
        assert_error(self, dup_plan, 409, "already_planned")

        # slots=0 -> 0 upgrades; slots=1 on day 8 (8 mod 7 == 1 -> d2 only) -> 1 upgrade
        p_zero = self.client.request(
            "POST",
            "/plans",
            token="tok-ops",
            idempotency_key=new_key(),
            json_body={"day": 14, "slots": 0},
        )
        self.assertEqual(p_zero.status, 201)
        self.assertEqual(p_zero.json()["plan"]["upgrades"], [])

        p_one = self.client.request(
            "POST",
            "/plans",
            token="tok-ops",
            idempotency_key=new_key(),
            json_body={"day": 15, "slots": 1},
        )
        self.assertEqual(p_one.status, 201)
        self.assertEqual(len(p_one.json()["plan"]["upgrades"]), 1)
        self.assertEqual(p_one.json()["plan"]["upgrades"][0]["deployment_id"], "d2")

        p_max = self.client.request(
            "POST",
            "/plans",
            token="tok-ops",
            idempotency_key=new_key(),
            json_body={"day": 16, "slots": 1000},
        )
        self.assertEqual(p_max.status, 201)
        self.assertEqual(p_max.json()["plan"]["slots"], 1000)

        # Invalid slots -> 422
        for bad_slots in (-1, 1001, True, "1"):
            assert_error(
                self,
                self.client.request(
                    "POST",
                    "/plans",
                    token="tok-ops",
                    idempotency_key=new_key(),
                    json_body={"day": 17, "slots": bad_slots},
                ),
                422,
                "validation_failed",
            )
