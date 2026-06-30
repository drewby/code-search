"""Enrichment strategies — generate supplemental representations of code chunks."""

from __future__ import annotations

from codesearch.enrichers.base import EnrichmentStrategy
from codesearch.enrichers.identity import IdentityEnrichment
from codesearch.enrichers.none import NoneEnrichment
from codesearch.enrichers.summary import SummaryEnrichment

ENRICHMENT_REGISTRY: dict[str, type[EnrichmentStrategy]] = {
    "identity": IdentityEnrichment,
    "none": NoneEnrichment,
    "summary": SummaryEnrichment,
}

__all__ = [
    "ENRICHMENT_REGISTRY",
    "EnrichmentStrategy",
    "IdentityEnrichment",
    "NoneEnrichment",
    "SummaryEnrichment",
]
