"""Accepted risk."""
import pytest
from conftest import assert_error

BODY = {"deployment_id": "d1", "advisory_id": "A1", "until": 40, "day": 35}


@pytest.fixture
def advised(fleet):
    """d1 and d2 are exposed to A1 from day 2 to be fixed by day 32; it is day 35."""
    fleet.advisory("A1", fixed="1.2.0", day=2)
    fleet.release("other", "1.0.0", day=35)
    return fleet


def accept(api, who="ops", key=None, **changed):
    return api.post(who, "/acceptances", {**BODY, **changed}, key=key)


def until(api, **params):
    return [e["accepted_until"] for e in api.exposures(deployment_id="d1", **params)]


def test_an_accepted_exposure_is_neither_overdue_nor_weighed(advised):
    assert advised.summary()["risk"] == (3 + 5) * 75 * 5
    response = accept(advised, "t1")
    expected = {"deployment_id": "d1", "advisory_id": "A1", "from": 35, "until": 40}
    assert (response.status_code, response.json()) == (201, {"acceptance": expected})
    advised.post("feed", "/advisories/A1/exploited", {"day": 40})
    assert [(e["accepted_until"], e["overdue"], e["exploited"]) for e in advised.exposures()] == [
        (40, False, True), (None, True, True)]
    assert advised.summary() == {"day": 40, "open_exposures": 2, "overdue": 1, "exploited_open": 2,
                                 "risk": 5 * 75 * 10 * 5}
    assert until(advised, as_of=34) == [None]
    advised.release("other", "1.0.1", day=41)
    assert advised.summary()["overdue"] == 2
    assert [until(advised, as_of=d) for d in (34, 35, 40, 41)] == [[None], [40], [40], [None]]


def test_the_highest_day_of_the_acceptances_that_cover_the_day(advised):
    accept(advised, until=50)
    accept(advised, until=35)
    accept(advised, day=37, until=60)
    assert [until(advised, as_of=d) for d in (35, 36, 37)] == [[50], [50], [60]]


def test_an_acceptance_covers_an_exposure_that_opens_again(advised):
    accept(advised)
    advised.scan("d1", day=36)
    advised.scan("d1", day=37, libz="1.0.0")
    assert [(e["opened_day"], e["accepted_until"]) for e in advised.exposures("t1")] == [(37, 40)]


def test_only_an_open_exposure_can_be_accepted(advised):
    assert_error(accept(advised, advisory_id="A9"), 409, "not_exposed")
    assert_error(accept(advised, deployment_id="d10"), 409, "not_exposed")
    advised.scan("d1", day=35)
    assert_error(accept(advised), 409, "not_exposed")
    advised.post("feed", "/advisories/A1/withdrawal", {"day": 35})
    assert_error(accept(advised, deployment_id="d2"), 409, "not_exposed")


def test_callers_targets_and_repeats(advised):
    assert_error(accept(advised, "nobody"), 401, "unauthenticated")
    for who in ("feed", "scanner"):
        assert_error(accept(advised, who), 403, "forbidden")
    assert_error(accept(advised, "t2"), 404, "not_found")
    assert_error(accept(advised, deployment_id="d9"), 404, "not_found")
    first = accept(advised, key="k")
    assert first.status_code == 201
    assert accept(advised, key="k").content == first.content
    assert_error(accept(advised, key="k", until=41), 409, "idempotency_key_reuse")
    assert_error(accept(advised, day=34), 409, "stale_time")


@pytest.mark.parametrize("changed", [
    {"until": 34}, {"until": None}, {"until": 40.0}, {"until": True}, {"day": -1}, {"extra": 1},
    {"deployment_id": None}, {"deployment_id": "a/b"}, {"advisory_id": ""}, {"advisory_id": 1},
])
def test_invalid_acceptances(advised, changed):
    assert_error(accept(advised, **changed), 422, "validation_failed")
    assert_error(advised.post("ops", "/acceptances", {k: v for k, v in BODY.items() if k != "until"}),
                 422, "validation_failed")
