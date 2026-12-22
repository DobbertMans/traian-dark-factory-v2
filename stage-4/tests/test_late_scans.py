"""Scans up to 14 days late, and what was known before them."""
import pytest
from conftest import assert_error


@pytest.fixture
def late(fleet):
    """A1 covers versions before 1.2.0 from day 2 on; the highest accepted day is 20."""
    fleet.advisory("A1", fixed="1.2.0", day=2)
    fleet.release("other", "1.0.0", day=20)
    return fleet


def opened(api, deployment_id="d1", **params):
    return [e["opened_day"] for e in api.exposures(deployment_id=deployment_id, **params)]


def test_how_late_a_scan_may_be(late):
    body = {"day": 5, "packages": []}
    assert_error(late.post("scanner", "/deployments/d1/scans", body), 409, "stale_time")
    assert late.post("scanner", "/deployments/d1/scans", {**body, "day": 6}).status_code == 200
    assert late.summary()["day"] == 20
    for who, path, sent in (
        ("feed", "/releases", {"package": "x", "version": "1.0.0"}),
        ("feed", "/advisories/A1/amendments", {"severity": 1}),
        ("feed", "/advisories/A1/withdrawal", {}),
        ("feed", "/advisories/A1/exploited", {}),
        ("ops", "/deployments/d1/changes", {"criticality": 1}),
        ("ops", "/acceptances", {"deployment_id": "d2", "advisory_id": "A1", "until": 30}),
    ):
        assert_error(late.post(who, path, {**sent, "day": 19}), 409, "stale_time")


def test_a_late_scan_counts_until_the_next_scan(late):
    late.scan("d1", day=16, libz="1.0.0")
    record = late.scan("d1", day=10, libz="2.0.0")
    assert (record["last_scan_day"], record["packages"][0]["version"]) == (16, "1.0.0")
    past = late.deployment("d1", as_of=12)
    assert (past["last_scan_day"], past["packages"][0]["version"]) == (10, "2.0.0")
    assert [opened(late, as_of=d) for d in (9, 10, 15, 16, 20)] == [[2], [], [], [16], [16]]
    assert [opened(late, as_of=d, known=20) for d in (9, 10)] == [[2], []]


def test_a_late_scan_may_be_the_last_one(late):
    record = late.scan("d1", day=10, libz="2.0.0")
    assert (record["last_scan_day"], opened(late)) == (10, [])
    late.scan("d1", day=10, libz="1.0.0")  # of two scans with one day, the later accepted one counts
    assert opened(late) == [10]


def test_known_leaves_out_what_was_accepted_later(late):
    late.scan("d1", day=15)  # accepted on day 20
    late.release("other", "1.0.1", day=21)
    late.scan("d2", day=20)
    assert [opened(late, as_of=15, known=k) for k in (15, 19, 20, 21)] == [[2], [2], [], []]
    assert [opened(late, "d2", as_of=20, known=k) for k in (20, 21)] == [[2], []]
    risks = [late.summary(as_of=20, known=k)["risk"] for k in (20, 21)]
    assert risks == [5 * 75, 0]
    assert late.summary(as_of=20, known=20)["day"] == 20


def test_known_only_leaves_out_accepted_requests(late):
    refused = {"day": 25, "packages": [{"package": "libz", "version": "9.0.0"}]}
    assert_error(late.post("scanner", "/deployments/d1/scans", refused), 409, "unknown_release")
    late.scan("d1", day=15)
    late.release("other", "1.0.1", day=25)
    assert opened(late, as_of=15, known=20) == []


@pytest.mark.parametrize("path", ["/exposures", "/summary"])
def test_known_is_checked_after_as_of(late, path):
    for known in ("", "4", "21", "-1", "5.0", "x", " 9", "+9", "٣", "9" * 5000):
        assert_error(late.get("ops", path, as_of=5, known=known), 422, "validation_failed")
    assert_error(late.get("ops", path, known=20), 422, "validation_failed")
    for known in (5, 20):
        assert late.get("ops", path, as_of=5, known=known).status_code == 200
    message = late.get("ops", path, as_of="x", known="x").json()["error"]["message"]
    assert message.startswith("as_of")
    assert_error(late.get("nobody", path, known="x"), 401, "unauthenticated")
    assert_error(late.get("scanner", path, known="x"), 403, "forbidden")


def test_known_keeps_teams_filters_and_pages(late):
    late.advisory("A2", fixed="1.2.0", day=20)
    reading = {"as_of": 20, "known": 20}
    assert {e["deployment_id"] for e in late.exposures("t1", **reading)} == {"d1"}
    assert_error(late.get("t1", "/exposures", deployment_id="d2", **reading), 404, "not_found")
    page = late.get("ops", "/exposures", limit=3, **reading).json()
    assert (len(page["exposures"]), page["has_more"]) == (3, True)
    assert page["exposures"] + late.exposures(after="d2/A1", **reading) == late.exposures()
    assert late.exposures(ecosystem="wren", **reading) == []
