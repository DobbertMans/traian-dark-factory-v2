"""Amendments, withdrawals and exploits found late."""
import pytest
from conftest import assert_error

BEFORE_1_2 = [{"introduced": None, "fixed": "1.2.0"}]
AMEND, WITHDRAW, FLAG = (f"/advisories/A1/{action}" for action in ("amendments", "withdrawal", "exploited"))


@pytest.fixture
def advised(fleet):
    """A1 covers what d1 and d2 run, since day 2."""
    fleet.advisory("A1", fixed="1.2.0", severity=75, day=2)
    return fleet


def shown(api, **params):
    return [(e["deployment_id"], e["opened_day"], e["fix_by"]) for e in api.exposures(**params)]


def test_records_show_the_current_advisory(advised):
    first = advised.get("ops", "/advisories/A1").json()
    assert (first["advisory"]["amended_day"], first["advisory"]["withdrawn_day"]) == (None, None)
    ranges = [{"introduced": "1.0.0", "fixed": "1.10.0"}, {"introduced": "2.0.0", "fixed": None}]
    amended = {"advisory": {**first["advisory"], "ranges": ranges, "amended_day": 4}}
    response = advised.post("feed", AMEND, {"day": 4, "ranges": ranges})
    assert (response.status_code, response.json()) == (200, amended)
    amended["advisory"].update(severity=0, amended_day=5)
    assert advised.post("feed", AMEND, {"day": 5, "severity": 0}).json() == amended
    amended["advisory"].update(exploited_day=5)
    assert advised.post("feed", FLAG, {"day": 5}).json() == amended
    amended["advisory"].update(withdrawn_day=6)
    response = advised.post("feed", WITHDRAW, {"day": 6})
    assert (response.status_code, response.json()) == (200, amended)
    assert advised.get("ops", "/advisories/A1").json() == amended


def test_new_ranges_open_and_close_exposures(advised):
    advised.scan("d2", day=3, libz="1.2.0")
    assert shown(advised) == [("d1", 2, 32)]
    advised.post("feed", AMEND, {"day": 4, "ranges": [{"introduced": "1.2.0", "fixed": None}]})
    assert shown(advised) == [("d2", 4, 34)]
    advised.post("feed", AMEND, {"day": 5, "ranges": [{"introduced": None, "fixed": None}]})
    assert shown(advised) == [("d1", 5, 35), ("d2", 4, 34)]
    assert shown(advised, as_of=3) == [("d1", 2, 32)]
    assert shown(advised, as_of=4) == [("d2", 4, 34)]


def test_an_exposure_that_stops_and_starts_on_one_day_is_a_new_one(advised):
    advised.post("feed", AMEND, {"day": 4, "ranges": [{"introduced": "2.0.0", "fixed": None}]})
    assert shown(advised) == []
    advised.post("feed", AMEND, {"day": 4, "ranges": BEFORE_1_2})
    assert shown(advised) == [("d1", 4, 34), ("d2", 4, 34)]
    advised.post("feed", AMEND, {"day": 6, "ranges": BEFORE_1_2})  # changes nothing that is exposed
    assert shown(advised) == [("d1", 4, 34), ("d2", 4, 34)]


def test_fix_by_follows_the_severity_of_the_day_read(advised):
    advised.post("feed", AMEND, {"day": 10, "severity": 95})
    assert shown(advised) == [("d1", 2, 9), ("d2", 2, 9)]
    assert advised.summary()["overdue"] == 2
    assert advised.summary()["risk"] == (3 + 5) * 95 * 5
    assert shown(advised, as_of=9) == [("d1", 2, 32), ("d2", 2, 32)]
    assert advised.summary(as_of=9) == {"day": 9, "open_exposures": 2, "overdue": 0, "exploited_open": 0,
                                        "risk": (3 + 5) * 75}
    advised.post("feed", AMEND, {"day": 11, "severity": 40})
    assert shown(advised) == [("d1", 2, 92), ("d2", 2, 92)]
    assert advised.summary()["overdue"] == 0


def test_a_withdrawn_advisory_exposes_nothing(advised):
    advised.post("feed", WITHDRAW, {"day": 5}, key="w")
    advised.scan("d1", day=5)
    advised.scan("d1", day=6, libz="1.0.0")
    assert advised.exposures() == []
    assert shown(advised, as_of=4) == [("d1", 2, 32), ("d2", 2, 32)]
    assert advised.exposures(as_of=5) == []
    assert advised.plan(7, 5) == []
    for path, body in ((AMEND, {"severity": 1}), (WITHDRAW, {}), (FLAG, {}), (FLAG, {"since": 0})):
        assert_error(advised.post("feed", path, {**body, "day": 7}), 409, "withdrawn")
        assert_error(advised.post("feed", path, {**body, "day": 6}), 409, "stale_time")
    assert advised.post("feed", WITHDRAW, {"day": 5}, key="w").status_code == 200


def test_exploits_found_late(advised):
    advised.release("other", "1.0.0", day=9)
    before = {"day": 9, "since": 1}
    assert_error(advised.post("feed", FLAG, before), 409, "before_publication")
    response = advised.post("feed", FLAG, {"day": 10, "since": 4})
    assert (response.status_code, response.json()["advisory"]["exploited_day"]) == (200, 4)
    assert_error(advised.post("feed", FLAG, {**before, "day": 10}), 409, "already_exploited")

    def exploited(**params):
        seen = {e["exploited"] for e in advised.exposures(**params)}
        summary = advised.summary(**params)
        assert summary["risk"] == 8 * 75 * (10 if summary["exploited_open"] else 1)
        return seen

    assert (exploited(as_of=3), exploited(as_of=4), exploited()) == ({False}, {True}, {True})
    assert exploited(as_of=4, known=9) == exploited(as_of=9, known=9) == {False}
    assert exploited(as_of=4, known=10) == {True}


@pytest.mark.parametrize("since,day", [(2, 2), (2, 3), (3, 3)])
def test_since_may_be_any_day_from_publication_to_the_flag(advised, since, day):
    response = advised.post("feed", FLAG, {"day": day, "since": since})
    assert response.json()["advisory"]["exploited_day"] == since


def test_amended_ranges_are_read_in_the_ecosystem_of_the_advisory(api):
    versions = {"crane": "1.0-2", "plain": "1.0.0"}
    listed = [{"ecosystem": e, "package": "libz", "version": v} for e, v in versions.items()]
    for release in listed:
        api.release("libz", release["version"], ecosystem=release["ecosystem"])
    api.advisory("A1", ecosystem="crane", fixed="0.1")
    api.scan_list("d1", listed)
    for fixed, exposed in (("1.0-2", []), ("1.0-10", ["crane"])):  # 10 comes after 2
        body = {"day": 0, "ranges": [{"introduced": "1.0", "fixed": fixed}]}
        assert api.post("feed", AMEND, body).status_code == 200
        assert [e["ecosystem"] for e in api.exposures()] == exposed
    assert api.get("ops", "/advisories/A1").json()["advisory"]["ranges"] == body["ranges"]
    api.advisory("A2", fixed="1.2.0")
    assert_error(api.post("feed", "/advisories/A2/amendments", body), 422, "validation_failed")


@pytest.mark.parametrize("path,body", [
    (AMEND, {}), (AMEND, {"severity": None}), (AMEND, {"ranges": None, "severity": 5}),
    (AMEND, {"severity": 101}), (AMEND, {"severity": True}), (AMEND, {"ranges": []}),
    (AMEND, {"ranges": BEFORE_1_2 * 11}), (AMEND, {"ranges": [{"introduced": "2.0.0", "fixed": "1.0.0"}]}),
    (AMEND, {"ranges": [{"introduced": None, "fixed": "1.2"}]}), (AMEND, {"severity": 5, "likelihood": 5}),
    (WITHDRAW, {"severity": 5}), (WITHDRAW, {"day": None}), (WITHDRAW, {"day": True}),
    (FLAG, {"since": -1}), (FLAG, {"since": 6}), (FLAG, {"since": 4.0}), (FLAG, {"since": None}),
    (FLAG, {"since": True}), (FLAG, {"since": "4"}),
])
def test_invalid_revisions(advised, path, body):
    assert_error(advised.post("feed", path, {"day": 5, **body}), 422, "validation_failed")
    assert advised.get("ops", "/advisories/A1").json()["advisory"]["amended_day"] is None


@pytest.mark.parametrize("action,body", [("amendments", {"severity": 5}), ("withdrawal", {})])
def test_callers_and_targets_of_revisions(advised, action, body):
    path, body = f"/advisories/A1/{action}", {**body, "day": 5}
    assert_error(advised.post("nobody", path, body), 401, "unauthenticated")
    for who in ("ops", "scanner", "t1"):
        assert_error(advised.post(who, path, body), 403, "forbidden")
    assert_error(advised.post("feed", f"/advisories/A9/{action}", {}), 404, "not_found")
    first = advised.post("feed", path, body, key="k")
    assert first.status_code == 200
    assert advised.post("feed", path, body, key="k").content == first.content
    assert_error(advised.post("feed", path, {**body, "day": 6}, key="k"), 409, "idempotency_key_reuse")
