"""The JSON objects responses are made of (§§7-11)."""
from __future__ import annotations

from typing import Any

from app.domain import (
    Acceptance,
    Advisory,
    Deployment,
    Exposure,
    Freeze,
    PackageId,
    Range,
    Reading,
    Release,
    Scan,
    Settings,
    Upgrade,
)
from app.reachability import Via
from app.versions import Version


def package_view(package: PackageId) -> dict[str, str]:
    return {"ecosystem": package.ecosystem, "package": package.name}


def package_version_view(package: PackageId, version: Version) -> dict[str, str]:
    return {**package_view(package), "version": version.text}


def _bound_view(version: Version | None) -> str | None:
    return None if version is None else version.text


def range_view(versions: Range) -> dict[str, str | None]:
    return {"introduced": _bound_view(versions.introduced), "fixed": _bound_view(versions.fixed)}


def release_view(release: Release) -> dict[str, Any]:
    return {
        **package_version_view(release.package, release.version),
        "day": release.day,
        "requires": [
            {"package": requirement.package.name, "range": range_view(requirement.range)}
            for requirement in release.requires
        ],
    }


def advisory_view(advisory: Advisory) -> dict[str, Any]:
    return {
        "advisory_id": advisory.advisory_id,
        **package_view(advisory.package),
        "ranges": [range_view(versions) for versions in advisory.ranges],
        "severity": advisory.severity,
        "likelihood": advisory.likelihood,
        "published_day": advisory.published_day,
        "exploited_day": advisory.exploited_day,
        "amended_day": advisory.amended_day,
        "withdrawn_day": advisory.withdrawn_day,
    }


def deployment_view(
    deployment: Deployment, settings: Settings, scan: Scan | None
) -> dict[str, Any]:
    """The deployment with these settings, after this scan if there was one."""
    return {
        "deployment_id": deployment.deployment_id,
        "team_id": deployment.team_id,
        "criticality": settings.criticality,
        "windows": list(settings.windows),
        "packages": [
            package_version_view(package, version)
            for package, version in (sorted(scan.packages.items()) if scan else ())
        ],
        "last_scan_day": scan.day if scan else None,
    }


def exposure_view(
    exposure: Exposure, scan: Scan, via: Via, accepted_until: int | None, reading: Reading
) -> dict[str, Any]:
    """The exposure on the day read, when ``scan`` was the deployment's latest."""
    advisory, day = exposure.advisory, reading.day
    fix_by = exposure.fix_by_on(day)
    return {
        "deployment_id": exposure.deployment_id,
        "advisory_id": advisory.advisory_id,
        **package_version_view(advisory.package, scan.packages[advisory.package]),
        "via": via[advisory.package],
        "opened_day": exposure.opened_day,
        "fix_by": fix_by,
        "exploited": advisory.is_exploited_on(day) and advisory.flagged_day <= reading.known,
        "overdue": day > fix_by and accepted_until is None,
        "accepted_until": accepted_until,
    }


def acceptance_view(
    deployment_id: str, advisory_id: str, acceptance: Acceptance
) -> dict[str, Any]:
    return {
        "deployment_id": deployment_id,
        "advisory_id": advisory_id,
        "from": acceptance.first,
        "until": acceptance.last,
    }


def upgrade_view(upgrade: Upgrade) -> dict[str, str]:
    return {
        "deployment_id": upgrade.deployment_id,
        **package_version_view(upgrade.package, upgrade.version),
    }


def freeze_view(freeze: Freeze, day: int) -> dict[str, Any]:
    return {
        "deployment_id": freeze.deployment_id,
        "from": freeze.first,
        "until": freeze.last,
        "day": day,
    }
