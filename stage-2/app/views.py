"""The JSON objects responses are made of (§§7-11)."""
from __future__ import annotations

from typing import Any

from app.domain import Advisory, Deployment, Exposure, Freeze, PackageId, Upgrade
from app.state import State
from app.versions import Version


def package_view(package: PackageId) -> dict[str, str]:
    return {"ecosystem": package.ecosystem, "package": package.name}


def package_version_view(package: PackageId, version: Version) -> dict[str, str]:
    return {**package_view(package), "version": version.text}


def _bound_view(version: Version | None) -> str | None:
    return None if version is None else version.text


def advisory_view(advisory: Advisory) -> dict[str, Any]:
    return {
        "advisory_id": advisory.advisory_id,
        **package_view(advisory.package),
        "ranges": [
            {"introduced": _bound_view(r.introduced), "fixed": _bound_view(r.fixed)}
            for r in advisory.ranges
        ],
        "severity": advisory.severity,
        "likelihood": advisory.likelihood,
        "published_day": advisory.published_day,
        "exploited_day": advisory.exploited_day,
    }


def deployment_view(deployment: Deployment) -> dict[str, Any]:
    return {
        "deployment_id": deployment.deployment_id,
        "team_id": deployment.team_id,
        "criticality": deployment.criticality,
        "windows": list(deployment.windows),
        "packages": [
            package_version_view(package, version)
            for package, version in sorted(deployment.packages.items())
        ],
        "last_scan_day": deployment.last_scan_day,
    }


def exposure_view(state: State, exposure: Exposure) -> dict[str, Any]:
    advisory = state.advisories[exposure.advisory_id]
    deployment = state.deployments[exposure.deployment_id]
    return {
        "deployment_id": exposure.deployment_id,
        "advisory_id": exposure.advisory_id,
        **package_version_view(advisory.package, deployment.packages[advisory.package]),
        "opened_day": exposure.opened_day,
        "fix_by": exposure.fix_by,
        "exploited": advisory.exploited_day is not None,
        "overdue": state.is_overdue(exposure),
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
