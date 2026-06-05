"""Recherche et extraction des levées de fonds (web + LLM)."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

import httpx

from core.config import settings
from core.llm import llm_client
from core.logging_config import get_logger
from services.web_research import fetch_page_text, search_web

log = get_logger(__name__)

_FUNDING_KEYWORDS = re.compile(
    r"\b(levée|levee|funding|investissement|série|serie|seed|série\s*[abc]|"
    r"series\s*[abc]|pre-seed|pré-seed|capital.risque|venture|million|millions|m€|€)\b",
    re.I,
)

_FUNDING_TOOL = {
    "type": "function",
    "function": {
        "name": "save_funding_rounds",
        "description": "Levées de fonds identifiées pour une entreprise",
        "parameters": {
            "type": "object",
            "properties": {
                "funding_summary": {
                    "type": "string",
                    "description": "Une phrase : dernière levée + montant + année (ou 'Aucune levée identifiée')",
                },
                "rounds": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "year": {"type": "string", "description": "Année ex: 2024"},
                            "round_type": {
                                "type": "string",
                                "description": "Seed, Série A, Série B, Growth, etc.",
                            },
                            "amount": {
                                "type": "string",
                                "description": "Montant ex: 15 M€, 8 millions €",
                            },
                            "investors": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "Investisseurs principaux",
                            },
                            "source_url": {"type": "string"},
                            "notes": {"type": "string"},
                        },
                        "required": ["round_type"],
                    },
                },
            },
            "required": ["funding_summary", "rounds"],
        },
    },
}


@dataclass
class FundingRound:
    year: str = ""
    round_type: str = ""
    amount: str = ""
    investors: list[str] = field(default_factory=list)
    source_url: str = ""
    notes: str = ""

    def label(self) -> str:
        parts = [p for p in [self.round_type, self.amount, self.year] if p]
        return " · ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FundingRound:
        return cls(
            year=str(data.get("year") or "").strip(),
            round_type=str(data.get("round_type") or "").strip(),
            amount=str(data.get("amount") or "").strip(),
            investors=[str(i).strip() for i in (data.get("investors") or []) if str(i).strip()],
            source_url=str(data.get("source_url") or "").strip(),
            notes=str(data.get("notes") or "").strip(),
        )


def _funding_queries(company_name: str) -> list[str]:
    name = company_name.strip()
    if not name:
        return []
    return [
        f'"{name}" levée de fonds',
        f'"{name}" funding round investisseurs',
        f'"{name}" série A B seed millions',
        f'"{name}" lève des fonds',
    ]


def _parse_year(value: str) -> int | None:
    match = re.search(r"\b(20\d{2}|19\d{2})\b", value or "")
    if match:
        year = int(match.group(1))
        if 1990 <= year <= datetime.now().year + 1:
            return year
    return None


def latest_funding_round(rounds: list[FundingRound]) -> FundingRound | None:
    if not rounds:
        return None
    return sorted(
        rounds,
        key=lambda r: _parse_year(r.year) or 0,
        reverse=True,
    )[0]


def is_recent_funding(round: FundingRound | None, *, months: int = 18) -> bool:
    if not round:
        return False
    year = _parse_year(round.year)
    if not year:
        return False
    now = datetime.now()
    delta_months = (now.year - year) * 12 + (now.month - 1)
    return delta_months <= months


def funding_summary_text(rounds: list[FundingRound]) -> str:
    latest = latest_funding_round(rounds)
    if not latest:
        return ""
    investors = ", ".join(latest.investors[:3])
    parts = [latest.label()]
    if investors:
        parts.append(f"({investors})")
    return " ".join(parts)


def rounds_from_intel_data(data: dict[str, Any] | None) -> list[FundingRound]:
    if not data:
        return []
    raw = data.get("funding_rounds") or []
    return [FundingRound.from_dict(r) for r in raw if isinstance(r, dict)]


def intel_data_from_rounds(
    rounds: list[FundingRound],
    *,
    summary: str = "",
    sources: list[str] | None = None,
) -> dict[str, Any]:
    latest = latest_funding_round(rounds)
    summary = summary or funding_summary_text(rounds)
    return {
        "funding_rounds": [r.to_dict() for r in rounds[:8]],
        "funding_summary": summary,
        "recent_funding": is_recent_funding(latest),
        "last_funding_label": latest.label() if latest else "",
        "funding_sources": (sources or [])[:8],
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }


async def research_funding_online(
    http_client: httpx.AsyncClient,
    company_name: str,
) -> tuple[str, list[str]]:
    """Recherche web ciblée levées de fonds."""
    if not settings.web_research_enabled or not company_name.strip():
        return "", []

    sections: list[str] = []
    sources: list[str] = []
    fetched = 0

    for query in _funding_queries(company_name):
        hits = await search_web(http_client, query, max_results=5)
        if not hits:
            continue
        block = [f"Requête: {query}"]
        for hit in hits:
            snippet = f"{hit.title} — {hit.snippet}"
            # Requêtes déjà ciblées levée de fonds : garder les résultats même sans mot-clé dans le snippet
            if not _FUNDING_KEYWORDS.search(snippet) and not _FUNDING_KEYWORDS.search(query):
                continue
            block.append(f"• {snippet}")
            block.append(f"  URL: {hit.url}")
            sources.append(hit.url)
            if fetched < settings.web_research_fetch_pages and "linkedin.com" not in hit.url.lower():
                page = await fetch_page_text(http_client, hit.url, max_chars=1500)
                if len(page) > 100 and (
                    _FUNDING_KEYWORDS.search(page) or _FUNDING_KEYWORDS.search(query)
                ):
                    block.append(f"  Extrait: {page[:800]}")
                    fetched += 1
        if len(block) > 1:
            sections.append("\n".join(block))

    return "\n\n".join(sections)[:6000], sources[:12]


def _rounds_from_llm(data: dict[str, Any]) -> tuple[str, list[FundingRound]]:
    summary = str(data.get("funding_summary") or "").strip()
    rounds: list[FundingRound] = []
    for item in data.get("rounds") or []:
        if not isinstance(item, dict):
            continue
        rnd = FundingRound.from_dict(item)
        if rnd.round_type or rnd.amount:
            rounds.append(rnd)
    return summary, rounds


async def extract_funding_rounds(
    corpus: str,
    company_name: str,
) -> tuple[str, list[FundingRound]]:
    """Extrait les levées structurées depuis un corpus texte."""
    if not corpus.strip() or not _FUNDING_KEYWORDS.search(corpus):
        return "", []

    if not settings.llm_enabled:
        return _heuristic_funding(corpus)

    try:
        data, _ = await llm_client.call_with_tool(
            messages=[{"role": "user", "content": (
                f"Entreprise : {company_name}\n\n"
                f"Sources :\n{corpus[:5000]}\n\n"
                "Liste toutes les levées de fonds identifiées avec année, montant, investisseurs."
            )}],
            tool=_FUNDING_TOOL,
            system=(
                "Tu extrais les levées de fonds d'une entreprise depuis des sources web. "
                "Ne invente rien : uniquement ce qui est mentionné dans le texte. "
                "Montants en € si possible. round_type en français (Seed, Série A, etc.)."
            ),
            max_tokens=800,
        )
        if isinstance(data, dict):
            return _rounds_from_llm(data)
    except Exception as e:
        log.warning("funding_intel.llm_failed", company=company_name[:40], error=str(e))

    return _heuristic_funding(corpus)


def _heuristic_funding(corpus: str) -> tuple[str, list[FundingRound]]:
    rounds: list[FundingRound] = []
    for line in corpus.splitlines():
        line = line.strip(" •")
        if not line or not _FUNDING_KEYWORDS.search(line):
            continue
        year_match = re.search(r"\b(20\d{2})\b", line)
        amount_match = re.search(
            r"(\d+(?:[.,]\d+)?\s*(?:M|millions?|k|K)?\s*€|\d+\s*(?:M|millions?)\s*(?:d'|de\s)?euros?)",
            line,
            re.I,
        )
        round_match = re.search(
            r"(pre-?seed|seed|série\s*[abc]|series\s*[abc]|growth|tour\s*de\s*table)",
            line,
            re.I,
        )
        if year_match or amount_match or round_match:
            rounds.append(
                FundingRound(
                    year=year_match.group(1) if year_match else "",
                    round_type=(round_match.group(1) if round_match else "Levée de fonds").title(),
                    amount=amount_match.group(1).strip() if amount_match else "",
                    notes=line[:200],
                )
            )
    summary = funding_summary_text(rounds)
    return summary, rounds[:5]


async def fetch_company_funding(
    http_client: httpx.AsyncClient,
    company_name: str,
    *,
    extra_corpus: str = "",
) -> dict[str, Any]:
    """Pipeline complet : recherche web + extraction LLM."""
    web_corpus, sources = await research_funding_online(http_client, company_name)
    combined = "\n\n".join(part for part in [extra_corpus, web_corpus] if part).strip()
    summary, rounds = await extract_funding_rounds(combined, company_name)
    if not rounds and not summary:
        return {}
    return intel_data_from_rounds(rounds, summary=summary, sources=sources)
