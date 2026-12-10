"""The result envelope every connector tool returns (PRD §6).

An outside model gets none of our 40 chat prompt rules, so each result carries its own: facts labeled by kind
(record, code rule, calculation, AI reading, unknown), a ``must_say`` line for each warning, real source URLs, and the
disclaimer. Pydantic only; no ``mcp`` import, so it is testable with the flag off.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = 1
MAX_CHARS = 16_000  # default results stay under this (PRD §6)

DISCLAIMER = ("A screening analysis, not a zoning determination. The City's Zoning Verification Letter is the "
              "official confirmation.")

Status = Literal["ok", "partial", "building", "multiple", "approximate", "not_found", "unavailable"]
IdentityStatus = Literal["verified", "multiple", "approximate", "not_found"]


def _open_schema(schema: dict) -> None:
    """Publish no ``additionalProperties: false``. A client keeps the tool list (and its output schemas) it fetched
    when it connected, and checks every result against it; with the closed schema, one optional field added in a
    deploy made every result fail for every connected client until it reconnected (``moe``, 2026-12-10, Item 172).
    Our own code still can't build a model with an unknown field (``extra="forbid"`` stays)."""
    schema.pop("additionalProperties", None)


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra=_open_schema)


class Identity(_Out):
    status: IdentityStatus
    pin: str | None = None
    candidates: list[str] = Field(default_factory=list)
    multiple_parcels: bool = False


class Fact(_Out):
    # ai_read: read from the code text by a model offline (the zoning cache), not checked by a person (Item 161).
    kind: Literal["record", "code_rule", "calculation", "ai_read", "unknown"]
    id: str
    value: Any = None
    source_id: str | None = None
    as_of: str | None = None
    section: str | None = None
    arithmetic: str | None = None
    # A survey estimate's margin of error at 90%, in the value's own unit (percentage points for a percent): the
    # Profile's ACS figures carry it, and the result asks for it beside the figure (Item 166).
    moe: float | None = None
    caveat: str | None = None
    reason: str | None = None


class Warning(_Out):
    code: str
    must_say: str


class Source(_Out):
    label: str
    url: str
    section: str | None = None
    as_of: str | None = None


class CodeCurrency(_Out):
    date: str | None = None
    title17_amendments_since: int | None = None


class Amendment(_Out):
    """An ordinance City Council passed after the code text's date that touches a section (``amended_since``)."""
    record: str | None = None
    passed_on: str | None = None
    title: str | None = None
    summary: str | None = None
    sections: list[str] = Field(default_factory=list)
    url: str | None = None
    codified: bool | None = None


class CodeText(_Out):
    """Municipal Code text, quoted as indexed (``search_code``, ``get_code_section``)."""
    section: str
    title: str | None = None
    subsection: str | None = None
    text: str
    truncated: bool = False
    next_start: int | None = None  # get_code_section: pass as ``start`` for the rest of a long section
    cross_references: list[str] = Field(default_factory=list)
    amended_since: list[Amendment] = Field(default_factory=list)
    url: str | None = None


class ScreenRow(_Out):
    """One address of a ``screen_parcels`` call, in the order given."""
    index: int
    address: str | None = None
    status: Status
    identity: Identity
    facts: list[Fact] = Field(default_factory=list)
    warnings: list[Warning] = Field(default_factory=list)
    view_on_urbanlayer: str | None = None


class Envelope(_Out):
    schema_version: int = SCHEMA_VERSION
    status: Status
    identity: Identity | None = None
    facts: list[Fact] = Field(default_factory=list)
    warnings: list[Warning] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    code_current_through: CodeCurrency | None = None
    disclaimer: str = DISCLAIMER
    view_on_urbanlayer: str | None = None
    # ``building``: the Profile is still being built; call again after this many seconds (it is then cached).
    retry_after_s: int | None = None
    sections: list[str] | None = None  # get_parcel_profile: the sections this result covers
    rows: list[ScreenRow] | None = None  # screen_parcels
    code: list[CodeText] | None = None  # search_code, get_code_section

    def dump(self) -> dict:
        """JSON without empty optional fields, except ``identity.pin``: a withheld PIN is said as null."""
        data = self.model_dump(mode="json", exclude_none=True)
        if self.identity is not None:
            data["identity"]["pin"] = self.identity.pin
        for row, src in zip(data.get("rows") or [], self.rows or []):
            row["identity"]["pin"] = src.identity.pin
        return data

    def size(self, text: str = "") -> int:
        """Characters this result puts in the conversation: the structured JSON plus the text summary."""
        return len(json.dumps(self.dump(), ensure_ascii=False, separators=(",", ":"))) + len(text)
