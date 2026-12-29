"""Common shape every data source is converted into.

Each source (funder-graph, ProPublica, a paid database added later) gets its
own adapter module. Adapters differ in how they fetch; they all return the
records below, so nothing downstream changes when a source is added.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Protocol


@dataclass(frozen=True)
class SourceRef:
    kind: str            # matches source.kind in db/schema.sql
    url: str
    retrieved_at: str    # ISO 8601, UTC
    version: str | None = None


@dataclass(frozen=True)
class GrantRecord:
    funder_ein: str
    funder_name: str | None
    recipient_ein: str | None
    recipient_name: str
    recipient_state: str | None
    tax_year: int
    amount_usd: int
    purpose: str | None
    match_confidence: float | None   # None when the source reports the EIN itself
    filing_object_id: str | None
    source: SourceRef


@dataclass(frozen=True)
class OrgRecord:
    ein: str
    name: str
    state: str | None
    ntee_code: str | None
    assets_usd: int | None
    is_private_foundation: bool
    source: SourceRef


class GrantSource(Protocol):
    """A source that can answer: who funded this organisation?"""

    def grants_to(self, recipient_ein: str, since_tax_year: int) -> Iterable[GrantRecord]:
        ...


class OrgSource(Protocol):
    """A source that can describe an organisation by EIN."""

    def lookup(self, ein: str) -> OrgRecord | None:
        ...
