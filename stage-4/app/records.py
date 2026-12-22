"""The stored form of everything the service keeps.

Most records are looked up by kind and id. What changes exposures is an event: events are
numbered in the order the service accepted them, and the state is made by going through them.
"""
from __future__ import annotations

from typing import Any

from app.domain import (
    Acceptance,
    Advisory,
    Deployment,
    Freeze,
    PackageId,
    Release,
    Scan,
    Settings,
)
from app.state import Caller, Clock, CompletedResponse
from app.storage import Record
from app.versions import Version
from app.views import package_version_view, package_view, range_view, release_view


def clock_record(clock: Clock) -> Record:
    return Record("clock", "clock", clock._asdict())


def team_record(team_id: str) -> Record:
    return Record("team", team_id, {"team_id": team_id})


def token_record(token: str, caller: Caller, *, current: bool) -> Record:
    # Escaped, so that a token with any characters makes a storable id.
    doc = {"token": token, "role": caller.role, "team_id": caller.team_id, "current": current}
    return Record("token", ascii(token), doc)


def deployment_record(deployment_id: str, team_id: str) -> Record:
    doc = {"deployment_id": deployment_id, "team_id": team_id}
    return Record("deployment", deployment_id, doc)


def freeze_record(freeze: Freeze, number: int) -> Record:
    """``number`` tells the deployment's freezes apart."""
    doc = {"deployment_id": freeze.deployment_id, "first": freeze.first, "last": freeze.last}
    return Record("freeze", f"{freeze.deployment_id}/{number}", doc)


def release_record(release: Release) -> Record:
    doc = {**release_view(release), "yanked_day": release.yanked_day}
    return Record("release", "/".join((*release.package, release.version.text)), doc)


def response_record(caller: Caller, key: str, response: CompletedResponse) -> Record:
    doc = {"caller": caller.key, "key": key, **response._asdict()}
    return Record("response", f"{caller.key} {key}", doc)


def carried_record(deployment_id: str, advisory_id: str, opened_day: int) -> Record:
    """An exposure that opened on this day, before the first scan there is of the deployment."""
    doc = {"deployment_id": deployment_id, "advisory_id": advisory_id, "opened_day": opened_day}
    return Record("carried", f"{deployment_id}/{advisory_id}", doc)


# Events


def event_record(number: int, event: str, doc: dict[str, Any]) -> Record:
    return Record("event", f"{number:09d}", {"event": event, **doc})


def change_event(number: int, deployment_id: str, settings: Settings) -> Record:
    doc = {
        "deployment_id": deployment_id,
        "day": settings.day,
        "criticality": settings.criticality,
        "windows": list(settings.windows),
    }
    return event_record(number, "change", doc)


def publication_event(number: int, advisory: Advisory) -> Record:
    doc = {
        "advisory_id": advisory.advisory_id,
        **package_view(advisory.package),
        "ranges": [range_view(versions) for versions in advisory.ranges],
        "severity": advisory.severity,
        "likelihood": advisory.likelihood,
        "day": advisory.published_day,
    }
    return event_record(number, "publication", doc)


def amendment_event(number: int, advisory: Advisory) -> Record:
    """``advisory`` as it is once amended."""
    doc = {
        "advisory_id": advisory.advisory_id,
        "ranges": [range_view(versions) for versions in advisory.ranges],
        "severity": advisory.severity,
        "day": advisory.amended_day,
    }
    return event_record(number, "amendment", doc)


def withdrawal_event(number: int, advisory_id: str, day: int) -> Record:
    return event_record(number, "withdrawal", {"advisory_id": advisory_id, "day": day})


def flag_event(number: int, advisory_id: str, exploited_day: int, day: int) -> Record:
    doc = {"advisory_id": advisory_id, "exploited_day": exploited_day, "day": day}
    return event_record(number, "flag", doc)


def scan_event(deployment: Deployment, scan: Scan) -> Record:
    """The scan as how it differs from the one it follows."""
    last = deployment.last_scan_by(scan.day)
    before: dict[PackageId, Version] = dict(last.packages) if last else {}
    doc = {
        "deployment_id": deployment.deployment_id,
        "day": scan.day,
        "known": scan.known,
        "installed": [
            package_version_view(package, version)
            for package, version in scan.packages.items()
            if package not in before or before[package].text != version.text
        ],
        "removed": [package_view(package) for package in before if package not in scan.packages],
    }
    return event_record(scan.number, "scan", doc)


def acceptance_event(
    number: int, deployment_id: str, advisory_id: str, acceptance: Acceptance
) -> Record:
    doc = {
        "deployment_id": deployment_id,
        "advisory_id": advisory_id,
        "first": acceptance.first,
        "last": acceptance.last,
    }
    return event_record(number, "acceptance", doc)
