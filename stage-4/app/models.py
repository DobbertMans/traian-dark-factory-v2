"""Request bodies, validated strictly: no coercion, no unknown fields (§§3-10)."""
from __future__ import annotations

import json
from collections.abc import Hashable, Iterable
from typing import Annotated, Any, Literal, TypeVar

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.domain import PackageId, Range, Requirement
from app.errors import validation_failed
from app.versions import DEFAULT_ECOSYSTEM, Version, parse_version

ID_PATTERN = r"^[A-Za-z0-9_.:-]{1,64}$"
MAX_REQUIREMENTS = 10
PACKAGE_PATTERN = r"^[a-z0-9][a-z0-9-]{0,63}$"


def _require_distinct(values: Iterable[Hashable], what: str) -> None:
    items = list(values)
    if len(set(items)) != len(items):
        raise ValueError(f"{what} must be distinct")


def _distinct_windows(windows: list[int]) -> list[int]:
    _require_distinct(windows, "windows")
    return windows


Id = Annotated[str, Field(pattern=ID_PATTERN)]
PackageName = Annotated[str, Field(pattern=PACKAGE_PATTERN)]
Ecosystem = Literal["plain", "wren", "heron", "crane"]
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


class PackageFields(Body):
    ecosystem: Ecosystem = DEFAULT_ECOSYSTEM
    package: PackageName

    @property
    def package_id(self) -> PackageId:
        return PackageId(self.ecosystem, self.package)


class PackageVersion(PackageFields):
    version: str

    @property
    def parsed_version(self) -> Version:
        return parse_version(self.ecosystem, self.version)

    @model_validator(mode="after")
    def _version_of_ecosystem(self) -> PackageVersion:
        parse_version(self.ecosystem, self.version)
        return self


class RangeBody(Body):
    introduced: str | None
    fixed: str | None

    def to_domain(self, ecosystem: str) -> Range:
        """The range, its bounds read as versions of ``ecosystem``."""
        introduced, fixed = (
            None if text is None else parse_version(ecosystem, text)
            for text in (self.introduced, self.fixed)
        )
        if introduced is not None and fixed is not None and introduced >= fixed:
            raise ValueError("introduced must be older than fixed")
        return Range(introduced, fixed)


Ranges = Annotated[list[RangeBody], Field(min_length=1, max_length=10)]
Severity = Annotated[int, Field(ge=0, le=100)]


def parse_ranges(ranges: list[RangeBody], ecosystem: str) -> tuple[Range, ...]:
    return tuple(r.to_domain(ecosystem) for r in ranges)


class RequirementBody(Body):
    package: PackageName
    range: RangeBody


class ReleaseBody(DatedBody, PackageVersion):
    requires: Annotated[list[RequirementBody], Field(max_length=MAX_REQUIREMENTS)] = []

    @property
    def parsed_requires(self) -> tuple[Requirement, ...]:
        return tuple(
            Requirement(PackageId(self.ecosystem, r.package), r.range.to_domain(self.ecosystem))
            for r in self.requires
        )

    @model_validator(mode="after")
    def _requirements_of_ecosystem(self) -> ReleaseBody:
        _require_distinct([self.package, *(r.package for r in self.requires)], "required packages")
        _ = self.parsed_requires
        return self


class YankBody(DatedBody, PackageVersion):
    pass


class AdvisoryBody(DatedBody, PackageFields):
    advisory_id: Id
    ranges: Ranges
    severity: Severity
    likelihood: Annotated[int, Field(ge=0, le=1000)]

    @property
    def parsed_ranges(self) -> tuple[Range, ...]:
        return parse_ranges(self.ranges, self.ecosystem)

    @model_validator(mode="after")
    def _ranges_of_ecosystem(self) -> AdvisoryBody:
        _ = self.parsed_ranges
        return self


class AmendmentBody(DatedBody):
    ranges: Ranges = None  # type: ignore[assignment]
    severity: Severity = None  # type: ignore[assignment]

    @model_validator(mode="after")
    def _amends_something(self) -> AmendmentBody:
        if self.ranges is None and self.severity is None:
            raise ValueError("ranges or severity is required")
        return self


class WithdrawalBody(DatedBody):
    pass


class ExploitedBody(DatedBody):
    since: Day = None  # type: ignore[assignment]

    @model_validator(mode="after")
    def _not_ahead(self) -> ExploitedBody:
        if self.since is not None and self.since > self.day:
            raise ValueError("since must not be after day")
        return self


class AcceptanceBody(DatedBody):
    deployment_id: Id
    advisory_id: Id
    until: Day

    @model_validator(mode="after")
    def _ordered(self) -> AcceptanceBody:
        if self.until < self.day:
            raise ValueError("until must not be before day")
        return self


class ScanBody(DatedBody):
    packages: list[PackageVersion]

    @model_validator(mode="after")
    def _packages_once(self) -> ScanBody:
        _require_distinct((p.package_id for p in self.packages), "packages")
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


class FreezeBody(DatedBody):
    deployment_id: Id
    first: Day = Field(alias="from")
    until: Day

    @model_validator(mode="after")
    def _ordered(self) -> FreezeBody:
        if not self.day <= self.first <= self.until:
            raise ValueError("day, from and until must be in order")
        return self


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
