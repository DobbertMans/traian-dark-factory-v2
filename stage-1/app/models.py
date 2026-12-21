"""Request bodies, validated strictly: no coercion, no unknown fields (§§3-10)."""
from __future__ import annotations

import json
from collections.abc import Hashable, Iterable
from typing import Annotated, Any, Literal, TypeVar

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.domain import Range, optional_version, parse_version
from app.errors import validation_failed

ID_PATTERN = r"^[A-Za-z0-9_.:-]{1,64}$"
PACKAGE_PATTERN = r"^[a-z0-9][a-z0-9-]{0,63}$"
VERSION_PATTERN = r"^(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})$"


def _require_distinct(values: Iterable[Hashable], what: str) -> None:
    items = list(values)
    if len(set(items)) != len(items):
        raise ValueError(f"{what} must be distinct")


def _distinct_windows(windows: list[int]) -> list[int]:
    _require_distinct(windows, "windows")
    return windows


Id = Annotated[str, Field(pattern=ID_PATTERN)]
PackageName = Annotated[str, Field(pattern=PACKAGE_PATTERN)]
VersionText = Annotated[str, Field(pattern=VERSION_PATTERN)]
Token = Annotated[str, Field(min_length=1)]
Day = Annotated[int, Field(ge=0)]
Criticality = Annotated[int, Field(ge=1, le=5)]
Windows = Annotated[
    list[Annotated[int, Field(ge=0, le=6)]], Field(min_length=1), AfterValidator(_distinct_windows)
]


class Body(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class DatedBody(Body):
    day: Day


class TeamSeed(Body):
    team_id: Id
    token: Token


class DeploymentSeed(Body):
    deployment_id: Id
    team_id: Id
    criticality: Criticality
    windows: Windows


class ResetBody(Body):
    teams: list[TeamSeed]
    deployments: list[DeploymentSeed]
    feed_token: Token
    scanner_token: Token
    ops_token: Token

    @model_validator(mode="after")
    def _consistent(self) -> ResetBody:
        _require_distinct((t.team_id for t in self.teams), "team ids")
        _require_distinct((d.deployment_id for d in self.deployments), "deployment ids")
        tokens = [t.token for t in self.teams]
        _require_distinct([*tokens, self.feed_token, self.scanner_token, self.ops_token], "tokens")
        if not {d.team_id for d in self.deployments} <= {t.team_id for t in self.teams}:
            raise ValueError("every deployment's team must be listed")
        return self


class TokenBody(DatedBody):
    token: Token
    # Absent fields stay None; an explicit null is rejected because the type does not allow it.
    role: Literal["feed", "scanner"] = None  # type: ignore[assignment]
    team_id: Id = None  # type: ignore[assignment]

    @model_validator(mode="after")
    def _one_caller(self) -> TokenBody:
        if (self.role is None) == (self.team_id is None):
            raise ValueError("exactly one of role and team_id is required")
        return self


class ReleaseBody(DatedBody):
    package: PackageName
    version: VersionText


class RangeBody(Body):
    introduced: VersionText | None
    fixed: VersionText | None

    @model_validator(mode="after")
    def _ordered(self) -> RangeBody:
        if self.introduced is not None and self.fixed is not None:
            if parse_version(self.introduced) >= parse_version(self.fixed):
                raise ValueError("introduced must be older than fixed")
        return self

    def to_domain(self) -> Range:
        return Range(optional_version(self.introduced), optional_version(self.fixed))


class AdvisoryBody(DatedBody):
    advisory_id: Id
    package: PackageName
    ranges: Annotated[list[RangeBody], Field(min_length=1, max_length=10)]
    severity: Annotated[int, Field(ge=0, le=100)]
    likelihood: Annotated[int, Field(ge=0, le=1000)]


class ExploitedBody(DatedBody):
    pass


class RunningPackage(Body):
    package: PackageName
    version: VersionText


class ScanBody(DatedBody):
    packages: list[RunningPackage]

    @model_validator(mode="after")
    def _packages_once(self) -> ScanBody:
        _require_distinct((p.package for p in self.packages), "packages")
        return self


class ChangeBody(DatedBody):
    criticality: Criticality = None  # type: ignore[assignment]
    windows: Windows = None  # type: ignore[assignment]

    @model_validator(mode="after")
    def _changes_something(self) -> ChangeBody:
        if self.criticality is None and self.windows is None:
            raise ValueError("criticality or windows is required")
        return self


class PlanBody(DatedBody):
    slots: Annotated[int, Field(ge=0, le=1000)]


AnyBody = TypeVar("AnyBody", bound=Body)


def parse_json(raw: bytes) -> Any:
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):
        raise validation_failed("the body is not valid JSON") from None


def validate_body(model: type[AnyBody], document: Any) -> AnyBody:
    try:
        return model.model_validate(document)
    except ValidationError as exc:
        first = exc.errors(include_url=False, include_input=False, include_context=False)[0]
        where = ".".join(str(part) for part in first["loc"]) or "body"
        raise validation_failed(f"{where}: {first['msg']}") from None
