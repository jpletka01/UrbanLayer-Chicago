"""The result envelope every connector tool returns (PRD §6).

An outside model gets none of our 40 chat prompt rules, so each result carries its own: facts labeled by kind
(record, code rule, calculation, unknown), a ``must_say`` line for each warning, real source URLs, and the
disclaimer. Pydantic only; no ``mcp`` import, so it is testable with the flag off.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = 1
MAX_CHARS = 16_000  # default results stay under this (PRD §6)

DISCLAIMER = ("A screening analysis, not a zoning determination. The City's Zoning Verification Letter is the "
              "official confirmation.")

Status = Literal["ok", "partial", "building", "multiple", "approximate", "not_found", "unavailable"]
IdentityStatus = Literal["verified", "multiple", "approximate", "not_found"]


class Identity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: IdentityStatus
    pin: str | None = None
    candidates: list[str] = Field(default_factory=list)
    multiple_parcels: bool = False


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["record", "code_rule", "calculation", "unknown"]
    id: str
    value: Any = None
    source_id: str | None = None
    as_of: str | None = None
    section: str | None = None
    arithmetic: str | None = None
    caveat: str | None = None
    reason: str | None = None


class Warning(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str
    must_say: str


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str
    url: str
    section: str | None = None
    as_of: str | None = None


class CodeCurrency(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: str | None = None
    title17_amendments_since: int | None = None


class Envelope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: int = SCHEMA_VERSION
    status: Status
    identity: Identity | None = None
    facts: list[Fact] = Field(default_factory=list)
    warnings: list[Warning] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    code_current_through: CodeCurrency | None = None
    disclaimer: str = DISCLAIMER
    view_on_urbanlayer: str | None = None

    def dump(self) -> dict:
        """JSON without empty optional fields, except ``identity.pin``: a withheld PIN is said as null."""
        data = self.model_dump(mode="json", exclude_none=True)
        if self.identity is not None:
            data["identity"]["pin"] = self.identity.pin
        return data
