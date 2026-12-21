"""Black-box tests for Stage 2: ecosystems, 4 version schemes, shared-slot plans, yanks, freezes, and /dashboard."""
from __future__ import annotations

import html.parser
import importlib.util
import re
import unittest
import urllib.parse

from client import (
    ECOSYSTEMS,
    ExposureClient,
    canonical_version_key,
    compare_versions,
    get_base_url,
    new_key,
    standard_reset_payload,
)
from test_01_contract_auth_validation import assert_error


class _AssetParser(html.parser.HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.asset_urls: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if tag in ("script", "img", "iframe", "source") and attr_map.get("src"):
            self.asset_urls.append(attr_map["src"] or "")
        elif tag == "link" and attr_map.get("href"):
            self.asset_urls.append(attr_map["href"] or "")


class TestStage2EcosystemsYanksFreezesDashboard(unittest.TestCase):
    def setUp(self) -> None:
        self.client = ExposureClient()
        res = self.client.reset(standard_reset_payload())
        self.assertEqual(res.status, 204, f"reset failed: {res.status} {res.text}")

    def _release(self, pkg: str, ver: str, day: int, ecosystem: str | None = None) -> dict:
        body: dict[str, object] = {"package": pkg, "version": ver, "day": day}
        if ecosystem is not None:
            body["ecosystem"] = ecosystem
        r = self.client.request(
            "POST", "/releases", token="tok-feed", idempotency_key=new_key(), json_body=body
        )
        self.assertEqual(r.status, 201, f"release failed: {r.status} {r.text}")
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
    ) -> dict:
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
            "POST", "/advisories", token="tok-feed", idempotency_key=new_key(), json_body=body
        )
        self.assertEqual(r.status, 201, f"advisory failed: {r.status} {r.text}")
        return r.json()["advisory"]

    def _scan(self, dep_id: str, day: int, pkgs: list[dict[str, str]]) -> dict:
        r = self.client.request(
            "POST",
            f"/deployments/{dep_id}/scans",
            token="tok-scanner",
            idempotency_key=new_key(),
            json_body={"day": day, "packages": pkgs},
        )
        self.assertEqual(r.status, 200, f"scan failed: {r.status} {r.text}")
        return r.json()["deployment"]

    def test_ecosystems_isolation_ordering_and_validation(self) -> None:
        # Invalid ecosystem values on releases, advisories, scans, yanks, and GET /exposures
        for bad_eco in ("", "Plain", "npm", "pip", None, 123, True):
            assert_error(
                self,
                self.client.request(
                    "POST",
                    "/releases",
                    token="tok-feed",
                    idempotency_key=new_key(),
                    json_body={"ecosystem": bad_eco, "package": "libz", "version": "1.0.0", "day": 0},
                ),
                422,
                "validation_failed",
            )
            assert_error(
                self,
                self.client.request(
                    "POST",
                    "/advisories",
                    token="tok-feed",
                    idempotency_key=new_key(),
                    json_body={
                        "advisory_id": "BAD-ECO",
                        "ecosystem": bad_eco,
                        "package": "libz",
                        "ranges": [{"introduced": "1.0.0", "fixed": "2.0.0"}],
                        "severity": 50,
                        "likelihood": 100,
                        "day": 0,
                    },
                ),
                422,
                "validation_failed",
            )
            assert_error(
                self,
                self.client.request(
                    "POST",
                    "/deployments/d1/scans",
                    token="tok-scanner",
                    idempotency_key=new_key(),
                    json_body={"day": 0, "packages": [{"ecosystem": bad_eco, "package": "libz", "version": "1.0.0"}]},
                ),
                422,
                "validation_failed",
            )
            assert_error(
                self,
                self.client.request(
                    "POST",
                    "/yanks",
                    token="tok-feed",
                    idempotency_key=new_key(),
                    json_body={"ecosystem": bad_eco, "package": "libz", "version": "1.0.0", "day": 0},
                ),
                422,
                "validation_failed",
            )

        for bad_q in ("", "unknown", "HERON"):
            assert_error(
                self,
                self.client.request("GET", "/exposures", token="tok-ops", query={"ecosystem": bad_q}),
                422,
                "validation_failed",
            )

        # Same package name "libz" in all 4 ecosystems is completely independent
        self._release("libz", "1.0.0", 0)  # omitted -> plain
        self._release("libz", "1.0.0", 0, ecosystem="wren")
        self._release("libz", "1.0", 0, ecosystem="heron")
        self._release("libz", "1.0-1", 0, ecosystem="crane")
        self._release("aaa", "1.0.0", 0, ecosystem="wren")

        # Duplicate (ecosystem, package) in scan -> 422, while different ecosystems with same package name succeed
        assert_error(
            self,
            self.client.request(
                "POST",
                "/deployments/d1/scans",
                token="tok-scanner",
                idempotency_key=new_key(),
                json_body={
                    "day": 0,
                    "packages": [
                        {"package": "libz", "version": "1.0.0"},
                        {"ecosystem": "plain", "package": "libz", "version": "1.0.0"},
                    ],
                },
            ),
            422,
            "validation_failed",
        )

        dep = self._scan(
            "d1",
            0,
            [
                {"ecosystem": "wren", "package": "libz", "version": "1.0.0"},
                {"package": "libz", "version": "1.0.0"},
                {"ecosystem": "crane", "package": "libz", "version": "1.0-1"},
                {"ecosystem": "wren", "package": "aaa", "version": "1.0.0"},
                {"ecosystem": "heron", "package": "libz", "version": "1.0"},
            ],
        )
        # Sorted by ecosystem name then package name: crane < heron < plain < wren
        self.assertEqual(
            [(p["ecosystem"], p["package"]) for p in dep["packages"]],
            [
                ("crane", "libz"),
                ("heron", "libz"),
                ("plain", "libz"),
                ("wren", "aaa"),
                ("wren", "libz"),
            ],
        )

        # Advisory on (wren, libz) exposes ONLY (wren, libz), not (plain, libz) or (crane, libz)
        self._advisory("A-WREN", "libz", [{"introduced": "1.0.0", "fixed": "2.0.0"}], day=0, ecosystem="wren")
        self._advisory("A-HERON", "libz", [{"introduced": "1.0", "fixed": "2.0"}], day=0, ecosystem="heron")

        exps_all = self.client.request("GET", "/exposures", token="tok-ops").json()["exposures"]
        self.assertEqual([(e["advisory_id"], e["ecosystem"]) for e in exps_all], [("A-HERON", "heron"), ("A-WREN", "wren")])

        exps_wren = self.client.request("GET", "/exposures", token="tok-ops", query={"ecosystem": "wren"}).json()["exposures"]
        self.assertEqual([e["advisory_id"] for e in exps_wren], ["A-WREN"])

        exps_crane = self.client.request("GET", "/exposures", token="tok-ops", query={"ecosystem": "crane"}).json()["exposures"]
        self.assertEqual(exps_crane, [])

    def test_version_syntax_length_ordering_equivalence_and_text_preservation(self) -> None:
        # >64 characters rejected even when syntactically valid
        max64_wren = "1.0.0-" + ("a" * 58)
        self.assertEqual(len(max64_wren), 64)
        self._release("wlen", max64_wren, 0, ecosystem="wren")
        too_long_wren = "1.0.0-" + ("a" * 59)
        self.assertEqual(len(too_long_wren), 65)
        assert_error(
            self,
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"ecosystem": "wren", "package": "wlen", "version": too_long_wren, "day": 0},
            ),
            422,
            "validation_failed",
        )

        # Cross-ecosystem invalid version syntax -> 422
        invalid_by_eco = {
            "plain": ["1.2", "1.2.3.4", "01.2.3", "1.2.3-rc1", "1.2.3+b1", "1000000000.0.0"],
            "wren": [
                "1.4",
                "1.4.0-",
                "1.4.0+",
                "1.4.0-a..b",
                "1.4.0+a..b",
                "1.4.0-a_b",
                "1.4.0~1",
                "1.4.0-01",
                "1.4.0-00",
                "1.4.0-1000000000",
            ],
            "heron": [
                "1.2.3.4.5.6",
                "01!1.0",
                "1.01",
                "2.0rc",
                "2.0rc01",
                "2.0alpha1",
                "2.0.rc1",
                "2.0post1",
                "2.0a1.dev0",
                "2.0.post1.dev0",
                "1.0-1",
            ],
            "crane": [
                "a1",
                "~1.0",
                ".1",
                "1.2-",
                "1:2:3",
                "1.2-3-4",
                "01:1.2",
                "1.1000000000",
                "1.2-1000000000",
                "1.2_3",
                "1.2!3",
            ],
        }
        for eco, bad_vers in invalid_by_eco.items():
            for bv in bad_vers:
                assert_error(
                    self,
                    self.client.request(
                        "POST",
                        "/releases",
                        token="tok-feed",
                        idempotency_key=new_key(),
                        json_body={"ecosystem": eco, "package": "vtest", "version": bv, "day": 0},
                    ),
                    422,
                    "validation_failed",
                )

        # Equivalent bounds in advisory ranges must be rejected with 422 (introduced not strictly < fixed)
        equiv_ranges = [
            ("wren", "1.4.0+a", "1.4.0+b"),
            ("wren", "1.4.0-1", "1.4.0-alpha"),  # numeric > alphanumeric in Stage 2 wren!
            ("heron", "2.0", "2.0.0"),
            ("heron", "2.0.post1", "2.0"),
            ("crane", "1.2", "1.02-00"),
            ("crane", "1.0", "1.0~rc1"),
        ]
        for idx, (eco, intro, fixed) in enumerate(equiv_ranges):
            assert_error(
                self,
                self.client.request(
                    "POST",
                    "/advisories",
                    token="tok-feed",
                    idempotency_key=new_key(),
                    json_body={
                        "advisory_id": f"BAD-EQ-{idx}",
                        "ecosystem": eco,
                        "package": "vtest",
                        "ranges": [{"introduced": intro, "fixed": fixed}],
                        "severity": 50,
                        "likelihood": 100,
                        "day": 0,
                    },
                ),
                422,
                "validation_failed",
            )

        # wren ordering: 01a < alpha < alpha.1 < rc.2 < rc.10 < 1 (numeric > alphanumeric!) < release; build metadata ignored
        wren_chain = ["1.4.0-01a", "1.4.0-alpha", "1.4.0-alpha.1", "1.4.0-rc.2", "1.4.0-rc.10", "1.4.0-1", "1.4.0+exp.1"]
        for i in range(len(wren_chain) - 1):
            self.assertEqual(compare_versions("wren", wren_chain[i], wren_chain[i + 1]), -1)
        for v in wren_chain:
            self._release("wpkg", v, 0, ecosystem="wren")
        # Equivalent build metadata -> 409 already_released
        assert_error(
            self,
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"ecosystem": "wren", "package": "wpkg", "version": "1.4.0+other.9", "day": 0},
            ),
            409,
            "already_released",
        )
        # Advisory [1.4.0-alpha, 1.4.0-1) must expose 1.4.0-alpha.1 and NOT 1.4.0-1 or 1.4.0+other
        self._advisory("ADV-WREN-ORD", "wpkg", [{"introduced": "1.4.0-alpha", "fixed": "1.4.0-1"}], day=0, ecosystem="wren")
        # Scan using equivalent build metadata spelling "1.4.0-alpha.1+local" (valid even though released as "1.4.0-alpha.1")
        dep_w = self._scan("d1", 0, [{"ecosystem": "wren", "package": "wpkg", "version": "1.4.0-alpha.1+local"}])
        self.assertEqual(dep_w["packages"][0]["version"], "1.4.0-alpha.1+local")
        exps_w = self.client.request("GET", "/exposures", token="tok-ops", query={"ecosystem": "wren"}).json()["exposures"]
        self.assertEqual(len(exps_w), 1)
        self.assertEqual(exps_w[0]["version"], "1.4.0-alpha.1+local")
        # Scan "1.4.0-1" closes it (since numeric > alpha and fixed=1.4.0-1 is exclusive)
        self._scan("d1", 0, [{"ecosystem": "wren", "package": "wpkg", "version": "1.4.0-1"}])
        self.assertEqual(self.client.request("GET", "/exposures", token="tok-ops", query={"ecosystem": "wren"}).json()["exposures"], [])

        # heron ordering & equivalence & raw text preservation
        heron_chain = ["2.0.dev9", "2.0a0", "2.0b0", "2.0rc0", "2.0", "2.0.post0", "1!0.1.dev0"]
        for i in range(len(heron_chain) - 1):
            self.assertEqual(compare_versions("heron", heron_chain[i], heron_chain[i + 1]), -1)
        for v in heron_chain:
            self._release("hpkg", v, 0, ecosystem="heron")
        assert_error(
            self,
            self.client.request(
                "POST",
                "/releases",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"ecosystem": "heron", "package": "hpkg", "version": "0!2.0.0.0", "day": 0},
            ),
            409,
            "already_released",
        )
        # Scan with equivalent "2.0.0" when "2.0" was released: accepted & preserved as "2.0.0",
        # while yank with "2.0.0" returns original released text "2.0"!
        self._advisory("ADV-HERON-ORD", "hpkg", [{"introduced": "2.0.dev0", "fixed": "2.0.post0"}], day=0, ecosystem="heron")
        dep_h = self._scan("d2", 0, [{"ecosystem": "heron", "package": "hpkg", "version": "2.0.0"}])
        self.assertEqual(dep_h["packages"][0]["version"], "2.0.0")
        exp_h = self.client.request("GET", "/exposures", token="tok-ops", query={"ecosystem": "heron"}).json()["exposures"][0]
        self.assertEqual(exp_h["version"], "2.0.0")
        yank_h = self.client.request(
            "POST",
            "/yanks",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body={"ecosystem": "heron", "package": "hpkg", "version": "2.0.0", "day": 0},
        )
        self.assertEqual(yank_h.status, 200, yank_h.text)
        self.assertEqual(
            yank_h.json(),
            {"yank": {"ecosystem": "heron", "package": "hpkg", "version": "2.0", "day": 0}},
        )

        # crane ordering & equivalence
        crane_chain = ["1.0~~", "1.0~", "1.0~rc1", "1.0", "1.0A", "1.0a", "1.0.0", "1.0.1", "1.0+dfsg", "1.2-0~1", "1.2", "1.2-a", "1.10-1", "1:0.1"]
        for i in range(len(crane_chain) - 1):
            self.assertEqual(compare_versions("crane", crane_chain[i], crane_chain[i + 1]), -1)
        for v in crane_chain:
            self._release("cpkg", v, 0, ecosystem="crane")
        for eq_v in ("0:1.2", "1.2-0", "1.02-00"):
            assert_error(
                self,
                self.client.request(
                    "POST",
                    "/releases",
                    token="tok-feed",
                    idempotency_key=new_key(),
                    json_body={"ecosystem": "crane", "package": "cpkg", "version": eq_v, "day": 0},
                ),
                409,
                "already_released",
            )
        # Scan equivalent "1.02-00" when "1.2" was released
        dep_c = self._scan("d3", 0, [{"ecosystem": "crane", "package": "cpkg", "version": "1.02-00"}])
        self.assertEqual(dep_c["packages"][0]["version"], "1.02-00")

    def test_yanks_contract_plans_and_scans(self) -> None:
        self._release("libz", "1.0", 1, ecosystem="heron")
        self._release("libz", "2.0", 1, ecosystem="heron")
        self._release("libz", "3.0", 1, ecosystem="heron")

        # Unknown release -> 409 unknown_release (does not advance highest_accepted_day)
        assert_error(
            self,
            self.client.request(
                "POST",
                "/yanks",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"ecosystem": "heron", "package": "libz", "version": "9.9", "day": 50},
            ),
            409,
            "unknown_release",
        )
        self.assertEqual(self.client.request("GET", "/summary", token="tok-ops").json()["day"], 1)

        # Yank 2.0 (using equivalent 2.0.0) on day 2
        y = self.client.request(
            "POST",
            "/yanks",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body={"ecosystem": "heron", "package": "libz", "version": "2.0.0", "day": 2},
        )
        self.assertEqual(y.status, 200)
        self.assertEqual(y.json()["yank"]["version"], "2.0")

        # Already yanked (same or equivalent) -> 409 already_yanked
        assert_error(
            self,
            self.client.request(
                "POST",
                "/yanks",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"ecosystem": "heron", "package": "libz", "version": "2.0", "day": 2},
            ),
            409,
            "already_yanked",
        )
        # Stale time -> 409 stale_time
        assert_error(
            self,
            self.client.request(
                "POST",
                "/yanks",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"ecosystem": "heron", "package": "libz", "version": "3.0", "day": 1},
            ),
            409,
            "stale_time",
        )

        # Scan may still report yanked release 2.0!
        self._advisory("ADV-Y", "libz", [{"introduced": "1.0", "fixed": "3.0"}], day=2, ecosystem="heron")
        dep = self._scan("d1", 2, [{"ecosystem": "heron", "package": "libz", "version": "2.0"}])
        self.assertEqual(dep["packages"], [{"ecosystem": "heron", "package": "libz", "version": "2.0"}])

        # Yank 3.0 before planning: now NO non-yanked release closes ADV-Y, so plan on day 7 (window 0) must emit 0 upgrades!
        self.assertEqual(
            self.client.request(
                "POST",
                "/yanks",
                token="tok-feed",
                idempotency_key=new_key(),
                json_body={"ecosystem": "heron", "package": "libz", "version": "3.0", "day": 3},
            ).status,
            200,
        )
        # Also test omitted ecosystem on POST /yanks defaults to plain
        self._release("plainpkg", "1.0.0", 3)
        yp = self.client.request(
            "POST",
            "/yanks",
            token="tok-feed",
            idempotency_key=new_key(),
            json_body={"package": "plainpkg", "version": "1.0.0", "day": 3},
        )
        self.assertEqual(yp.status, 200)
        self.assertEqual(yp.json()["yank"]["ecosystem"], "plain")

        # Scan d3 (window 0) with 1.0, yank 2.0 was already yanked, 3.0 is yanked -> plan must NOT upgrade to 2.0 or 3.0!
        self._scan("d3", 3, [{"ecosystem": "heron", "package": "libz", "version": "1.0"}])
        plan_res = self.client.request(
            "POST", "/plans", token="tok-ops", idempotency_key=new_key(), json_body={"day": 7, "slots": 5}
        )
        self.assertEqual(plan_res.status, 201)
        self.assertEqual(plan_res.json()["plan"]["upgrades"], [])

    def test_freezes_contract_boundaries_and_plan_blocking(self) -> None:
        self._release("libz", "1.0.0", 0)
        self._release("libz", "2.0.0", 0)
        self._advisory("ADV-F", "libz", [{"introduced": "1.0.0", "fixed": "2.0.0"}], day=0)
        self._scan("d1", 0, [{"package": "libz", "version": "1.0.0"}])  # windows [0, 3]
        self._scan("d3", 0, [{"package": "libz", "version": "1.0.0"}])  # windows [0, 2, 5]

        # Validation failures -> 422
        for bad_body in (
            {"deployment_id": "d1", "from": 1, "until": 5, "day": 2},  # from < day
            {"deployment_id": "d1", "from": 5, "until": 4, "day": 2},  # until < from
            {"deployment_id": "d1", "from": True, "until": 5, "day": 2},
            {"deployment_id": "d1", "from": 2, "until": False, "day": 2},
            {"deployment_id": "d1", "from": 2, "until": 5, "day": 2, "extra": 1},
        ):
            assert_error(
                self,
                self.client.request("POST", "/freezes", token="tok-ops", idempotency_key=new_key(), json_body=bad_body),
                422,
                "validation_failed",
            )

        # Unknown deployment -> 404 (both team and ops)
        assert_error(
            self,
            self.client.request(
                "POST",
                "/freezes",
                token="tok-ops",
                idempotency_key=new_key(),
                json_body={"deployment_id": "missing", "from": 5, "until": 5, "day": 2},
            ),
            404,
            "not_found",
        )

        # Team t1 freezes own d1 for [10, 14] on day 5; ops adds overlapping freeze [13, 17] on day 5
        f1 = self.client.request(
            "POST",
            "/freezes",
            token="tok-t1",
            idempotency_key=new_key(),
            json_body={"deployment_id": "d1", "from": 10, "until": 14, "day": 5},
        )
        self.assertEqual(f1.status, 201, f1.text)
        self.assertEqual(f1.json(), {"freeze": {"deployment_id": "d1", "from": 10, "until": 14, "day": 5}})

        f2 = self.client.request(
            "POST",
            "/freezes",
            token="tok-ops",
            idempotency_key=new_key(),
            json_body={"deployment_id": "d1", "from": 13, "until": 17, "day": 5},
        )
        self.assertEqual(f2.status, 201, f2.text)

        # Stale time -> 409 stale_time
        assert_error(
            self,
            self.client.request(
                "POST",
                "/freezes",
                token="tok-t1",
                idempotency_key=new_key(),
                json_body={"deployment_id": "d1", "from": 10, "until": 10, "day": 4},
            ),
            409,
            "stale_time",
        )

        # Day 7 (7%7==0, before freeze): d1 IS upgradable!
        p7 = self.client.request(
            "POST", "/plans", token="tok-ops", idempotency_key=new_key(), json_body={"day": 7, "slots": 5}
        ).json()["plan"]
        self.assertEqual({u["deployment_id"] for u in p7["upgrades"]}, {"d1", "d3"})

        # Day 10 (10%7==3, in d1's window, start of freeze [10, 17]): d1 MUST NOT be upgraded!
        p10 = self.client.request(
            "POST", "/plans", token="tok-ops", idempotency_key=new_key(), json_body={"day": 10, "slots": 5}
        ).json()["plan"]
        self.assertEqual(p10["upgrades"], [])

        # Day 14 (14%7==0, overlap boundary, d3 in window and NOT frozen): ONLY d3 is upgraded!
        p14 = self.client.request(
            "POST", "/plans", token="tok-ops", idempotency_key=new_key(), json_body={"day": 14, "slots": 5}
        ).json()["plan"]
        self.assertEqual([u["deployment_id"] for u in p14["upgrades"]], ["d3"])

        # Day 17 (17%7==3, inclusive end of [13, 17]): d1 STILL frozen!
        p17 = self.client.request(
            "POST", "/plans", token="tok-ops", idempotency_key=new_key(), json_body={"day": 17, "slots": 5}
        ).json()["plan"]
        self.assertEqual(p17["upgrades"], [])

        # Day 21 (21%7==0, after freeze ends): d1 IS upgradable again!
        p21 = self.client.request(
            "POST", "/plans", token="tok-ops", idempotency_key=new_key(), json_body={"day": 21, "slots": 5}
        ).json()["plan"]
        self.assertIn("d1", {u["deployment_id"] for u in p21["upgrades"]})

    def test_shared_slot_plans_across_ecosystems(self) -> None:
        # 5 deployments all in window 0 (day 7)
        self.assertEqual(
            self.client.reset(
                {
                    "teams": [{"team_id": "t1", "token": "tok-t1"}],
                    "deployments": [
                        {"deployment_id": f"d{i}", "team_id": "t1", "criticality": 3, "windows": [0]}
                        for i in range(1, 6)
                    ],
                    "feed_token": "tok-feed",
                    "scanner_token": "tok-scanner",
                    "ops_token": "tok-ops",
                }
            ).status,
            204,
        )

        # heron libz: 1.0 (exposed), 2.0 (fixes A-H), 2.1 (also fixes A-H)
        # crane libz: 1.0 (exposed), 2.0 (fixes A-C)
        # plain libz: 1.0.0 (exposed), 2.0.0 (fixes A-P)
        for v in ("1.0", "2.0", "2.1"):
            self._release("libz", v, 0, ecosystem="heron")
        for v in ("1.0", "2.0"):
            self._release("libz", v, 0, ecosystem="crane")
        for v in ("1.0.0", "2.0.0"):
            self._release("libz", v, 0, ecosystem="plain")

        self._advisory("A-H", "libz", [{"introduced": "1.0", "fixed": "2.0"}], day=0, ecosystem="heron")
        self._advisory("A-C", "libz", [{"introduced": "1.0", "fixed": "2.0"}], day=0, ecosystem="crane")
        self._advisory("A-P", "libz", [{"introduced": "1.0.0", "fixed": "2.0.0"}], day=0, ecosystem="plain")

        # d1, d2, d3 run heron libz@1.0; d1 also runs crane libz@1.0!
        # d4, d5 run plain libz@1.0.0
        self._scan(
            "d1",
            0,
            [
                {"ecosystem": "heron", "package": "libz", "version": "1.0"},
                {"ecosystem": "crane", "package": "libz", "version": "1.0"},
            ],
        )
        self._scan("d2", 0, [{"ecosystem": "heron", "package": "libz", "version": "1.0"}])
        self._scan("d3", 0, [{"ecosystem": "heron", "package": "libz", "version": "1.0"}])
        self._scan("d4", 0, [{"ecosystem": "plain", "package": "libz", "version": "1.0.0"}])
        self._scan("d5", 0, [{"ecosystem": "plain", "package": "libz", "version": "1.0.0"}])

        # With slots=4 on day 7:
        # Total unique closable upgrades:
        # - heron libz on d1, d2, d3 (all to 2.0 or 2.1 -> 1 slot if same version!)
        # - crane libz on d1 (1 slot)
        # - plain libz on d4 (1 slot)
        # - plain libz on d5 (1 slot)
        # Note: even with slots=1, multiple heron upgrades to the same version share 1 slot;
        # with slots=4, ALL 6 upgrades can fit if heron uses one shared version (1 + 1 + 1 + 1 = 4 slots)!
        # Let's check Rule 3 & Rule 4 strictly without over-constraining exact planner picks:
        for idx, slots_req in enumerate((1, 4)):
            day_p = 7 * (idx + 1)
            res = self.client.request(
                "POST",
                "/plans",
                token="tok-ops",
                idempotency_key=new_key(),
                json_body={"day": day_p, "slots": slots_req},
            )
            self.assertEqual(res.status, 201, res.text)
            plan = res.json()["plan"]
            upgrades = plan["upgrades"]

            # Verify Rule 3: unique (dep, eco, pkg), valid non-yanked released strictly newer version, shared-slot count <= slots_req
            seen_triples: set[tuple[str, str, str]] = set()
            slot_keys: set[tuple[str, ...]] = set()
            for u in upgrades:
                dep_id, eco, pkg, ver = u["deployment_id"], u["ecosystem"], u["package"], u["version"]
                self.assertIn(eco, ECOSYSTEMS)
                triple = (dep_id, eco, pkg)
                self.assertNotIn(triple, seen_triples)
                seen_triples.add(triple)
                if eco == "plain":
                    slot_keys.add(("plain", dep_id, pkg, ver))
                    self.assertEqual(compare_versions("plain", ver, "1.0.0"), 1)
                else:
                    slot_keys.add((eco, pkg, str(canonical_version_key(eco, ver))))
                    self.assertEqual(compare_versions(eco, ver, "1.0"), 1)

            self.assertLessEqual(len(slot_keys), slots_req)

        # Explicitly check slots=1 shared-slot behavior on a dedicated fleet with ONLY heron libz@1.0 on d1, d2, d3:
        # With slots=1, upgrading all 3 to the SAME version uses 1 slot; check that slots_used == 1 and <= 3 upgrades are valid.
        self.assertEqual(
            self.client.reset(
                {
                    "teams": [{"team_id": "t1", "token": "tok-t1"}],
                    "deployments": [
                        {"deployment_id": f"d{i}", "team_id": "t1", "criticality": 3, "windows": [0]}
                        for i in range(1, 4)
                    ],
                    "feed_token": "tok-feed",
                    "scanner_token": "tok-scanner",
                    "ops_token": "tok-ops",
                }
            ).status,
            204,
        )
        self._release("libz", "1.0", 0, ecosystem="heron")
        self._release("libz", "2.0", 0, ecosystem="heron")
        self._advisory("A-H1", "libz", [{"introduced": "1.0", "fixed": "2.0"}], day=0, ecosystem="heron")
        for i in range(1, 4):
            self._scan(f"d{i}", 0, [{"ecosystem": "heron", "package": "libz", "version": "1.0"}])
        p_shared = self.client.request(
            "POST", "/plans", token="tok-ops", idempotency_key=new_key(), json_body={"day": 7, "slots": 1}
        ).json()["plan"]
        self.assertGreaterEqual(len(p_shared["upgrades"]), 1)
        self.assertLessEqual(len(p_shared["upgrades"]), 3)
        for u in p_shared["upgrades"]:
            self.assertEqual(u["ecosystem"], "heron")
            self.assertEqual(u["package"], "libz")
            self.assertEqual(u["version"], "2.0")

    def test_dashboard_http_local_assets_and_optional_browser(self) -> None:
        base_url = get_base_url()
        parsed_base = urllib.parse.urlparse(base_url)

        # 1) GET /dashboard requires no token, returns HTTP 200 HTML, references zero external hosts
        dash = self.client.request("GET", "/dashboard")
        self.assertEqual(dash.status, 200, dash.text)
        self.assertIn("text/html", dash.headers.get("content-type", "").lower())

        parser = _AssetParser()
        parser.feed(dash.text)
        for asset_url in parser.asset_urls:
            parsed_asset = urllib.parse.urlparse(asset_url)
            if parsed_asset.scheme in ("http", "https") or asset_url.startswith("//"):
                self.assertEqual(
                    parsed_asset.netloc,
                    parsed_base.netloc,
                    f"Dashboard references external host in asset URL: {asset_url!r}",
                )
            elif parsed_asset.scheme in ("data", "javascript"):
                continue
            asset_path = asset_url if asset_url.startswith("/") else f"/{asset_url}"
            asset_res = self.client.request("GET", asset_path)
            self.assertEqual(asset_res.status, 200, f"Dashboard asset {asset_path!r} failed: {asset_res.status}")
            # Ensure local JS/CSS assets do not contain external fetch/url calls (strip block/line comments & SVG xmlns)
            no_comments = re.sub(r"/\*.*?\*/", "", asset_res.text, flags=re.DOTALL)
            no_comments = re.sub(r"(?m)//.*$", "", no_comments)
            cleaned = no_comments.replace("http://www.w3.org/2000/svg", "")
            ext_urls = re.findall(r"https?://[^\s'\"`<>)]+", cleaned)
            for ext in ext_urls:
                self.assertEqual(
                    urllib.parse.urlparse(ext).netloc,
                    parsed_base.netloc,
                    f"External URL {ext!r} found in dashboard asset {asset_path!r}",
                )

        # 2) If Playwright is installed in this runner, verify live /dashboard DOM contract end-to-end
        if importlib.util.find_spec("playwright") is not None:
            from playwright.sync_api import sync_playwright  # type: ignore

            # Seed 55 exposures across ecosystems (including exploited & overdue) to test 50-row cap, state precedence, and filter
            self._release("p", "1.0.0", 0, ecosystem="plain")
            self._release("p", "1.0.0", 0, ecosystem="wren")
            self._release("p", "1.0", 0, ecosystem="heron")
            self._release("p", "1.0-1", 0, ecosystem="crane")
            # 20 advisories on plain p -> d1 & d2 & d3 = 60 exposures in plain!
            for idx in range(20):
                self._advisory(
                    f"DP-{idx:02d}",
                    "p",
                    [{"introduced": "1.0.0", "fixed": "2.0.0"}],
                    severity=95 if idx == 0 else (95 if idx == 1 else 50),
                    day=0,
                    ecosystem="plain",
                )
            self._advisory("DH-00", "p", [{"introduced": "1.0", "fixed": "2.0"}], severity=60, day=0, ecosystem="heron")
            self._scan("d1", 0, [{"ecosystem": "plain", "package": "p", "version": "1.0.0"}, {"ecosystem": "heron", "package": "p", "version": "1.0"}])
            self._scan("d2", 0, [{"ecosystem": "plain", "package": "p", "version": "1.0.0"}])
            self._scan("d3", 0, [{"ecosystem": "plain", "package": "p", "version": "1.0.0"}])
            # Flag DP-00 exploited on day 1; advance day to 8 so DP-00 & DP-01 (sev 95 -> fix_by 7) are overdue
            self.assertEqual(
                self.client.request(
                    "POST", "/advisories/DP-00/exploited", token="tok-feed", idempotency_key=new_key(), json_body={"day": 1}
                ).status,
                200,
            )
            self._release("tick", "1.0.0", 8)

            expected_summary = self.client.request("GET", "/summary", token="tok-ops").json()
            expected_plain_50 = self.client.request(
                "GET", "/exposures", token="tok-ops", query={"ecosystem": "plain", "limit": 50}
            ).json()["exposures"]

            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                try:
                    page = browser.new_page()
                    external_reqs: list[str] = []

                    def on_req(req) -> None:
                        u = urllib.parse.urlparse(req.url)
                        if u.scheme in ("http", "https") and u.netloc != parsed_base.netloc:
                            external_reqs.append(req.url)

                    page.on("request", on_req)
                    page.goto(f"{base_url}/dashboard", wait_until="networkidle")

                    # Pre-open: no summary-* or exposure-* visible; dashboard-error absent/hidden
                    self.assertEqual(page.locator('[data-testid^="summary-"]:visible').count(), 0)
                    self.assertEqual(page.locator('[data-testid^="exposure-"]:visible').count(), 0)
                    self.assertEqual(page.locator('[data-testid="dashboard-error"]:visible').count(), 0)

                    # Bad token (team token) -> dashboard-error visible, no fleet shown
                    page.get_by_test_id("dashboard-token").fill("tok-t1")
                    page.get_by_test_id("dashboard-open").click()
                    page.get_by_test_id("dashboard-error").wait_for(state="visible", timeout=5000)
                    self.assertTrue(page.get_by_test_id("dashboard-error").inner_text().strip())
                    self.assertEqual(page.locator('[data-testid^="summary-"]:visible').count(), 0)
                    self.assertEqual(page.locator('[data-testid^="exposure-"]:visible').count(), 0)

                    # Valid ops token -> fleet visible, error hidden
                    page.get_by_test_id("dashboard-token").fill("tok-ops")
                    page.get_by_test_id("dashboard-open").click()
                    page.get_by_test_id("summary-day").wait_for(state="visible", timeout=5000)
                    self.assertEqual(page.locator('[data-testid="dashboard-error"]:visible').count(), 0)

                    for field, tid in (
                        ("day", "summary-day"),
                        ("open_exposures", "summary-open-exposures"),
                        ("overdue", "summary-overdue"),
                        ("exploited_open", "summary-exploited-open"),
                        ("risk", "summary-risk"),
                    ):
                        val = page.get_by_test_id(tid).inner_text().strip()
                        self.assertRegex(val, r"^[0-9]+$")
                        self.assertEqual(int(val), expected_summary[field])

                    # Check select options (any order allowed, exact set of 5 values)
                    opt_vals = page.eval_on_selector_all(
                        '[data-testid="exposures-ecosystem"] option',
                        "els => els.map(e => e.value)",
                    )
                    self.assertEqual(len(opt_vals), 5)
                    self.assertEqual(set(opt_vals), {"", "plain", "wren", "heron", "crane"})

                    # Choose plain -> exactly 50 rows in order
                    page.get_by_test_id("exposures-ecosystem").select_option("plain")
                    page.wait_for_function(
                        "() => document.querySelectorAll('[data-testid=\"exposures\"] > *').length === 50",
                        timeout=5000,
                    )
                    rows = page.locator('[data-testid="exposures"] > *')
                    self.assertEqual(rows.count(), 50)
                    first_exp = expected_plain_50[0]
                    fid = f"{first_exp['deployment_id']}/{first_exp['advisory_id']}"
                    self.assertEqual(page.get_by_test_id(f"exposure-{fid}-package").inner_text().strip(), "plain p")
                    self.assertEqual(page.get_by_test_id(f"exposure-{fid}-version").inner_text().strip(), "1.0.0")
                    self.assertEqual(page.get_by_test_id(f"exposure-{fid}-due").inner_text().strip(), str(first_exp["fix_by"]))
                    # DP-00 is both exploited and overdue -> must say "exploited"
                    self.assertEqual(page.get_by_test_id("exposure-d1/DP-00-state").inner_text().strip(), "exploited")
                    # DP-01 is overdue and not exploited -> "overdue"
                    self.assertEqual(page.get_by_test_id("exposure-d1/DP-01-state").inner_text().strip(), "overdue")

                    # Refresh keeps token and ecosystem filter ("plain") and reflects backend state changes
                    self.assertEqual(
                        self.client.request(
                            "POST", "/advisories/DP-01/exploited", token="tok-feed", idempotency_key=new_key(), json_body={"day": 8}
                        ).status,
                        200,
                    )
                    page.get_by_test_id("dashboard-refresh").click()
                    page.wait_for_function(
                        "() => (document.querySelector('[data-testid=\"exposure-d1/DP-01-state\"]')?.textContent || '').trim() === 'exploited'",
                        timeout=5000,
                    )
                    self.assertEqual(page.get_by_test_id("exposures-ecosystem").input_value(), "plain")
                    self.assertEqual(page.get_by_test_id("exposure-d1/DP-01-state").inner_text().strip(), "exploited")
                    self.assertEqual(external_reqs, [])
                finally:
                    browser.close()
