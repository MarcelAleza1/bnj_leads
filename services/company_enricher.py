"""
Enrichissement taille entreprise — effectif et tranche.

Sources (par ordre) :
  1. Texte annonce / page (regex « 51-200 employés », etc.)
  2. API publique recherche-entreprises.api.gouv.fr (France)
  3. Hunter.io domain-search (headcount, si clé API)
  4. Page LinkedIn entreprise (si URL disponible)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

import httpx
from bs4 import BeautifulSoup

from agents.search.base_search_agent import BaseSearchAgent
from core.config import settings
from core.constants import CompanySize
from core.logging_config import get_logger

log = get_logger(__name__)

FRENCH_ENTERPRISE_API = "https://recherche-entreprises.api.gouv.fr/search"

# Codes INSEE tranche_effectif_salarie → (min, max, effectif estimé)
INSEE_TRANCHE: dict[str, tuple[int, int, int]] = {
    "00": (0, 0, 0),
    "01": (1, 2, 1),
    "02": (3, 5, 4),
    "03": (6, 9, 7),
    "11": (10, 19, 15),
    "12": (20, 49, 35),
    "21": (50, 99, 75),
    "22": (100, 199, 150),
    "31": (200, 249, 225),
    "32": (250, 499, 375),
    "41": (500, 999, 750),
    "42": (1000, 1999, 1500),
    "51": (2000, 4999, 3500),
    "52": (5000, 9999, 7500),
    "53": (10000, 100000, 10000),
}

_EMPLOYEE_TEXT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?P<min>\d[\d\s\u00a0\u202f.,]*)\s*(?:à|a|–|-)\s*"
        r"(?P<max>\d[\d\s\u00a0\u202f.,]*)\s*"
        r"(?:employ|salari|collaborateur|personnes?)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?P<min>\d[\d\s\u00a0\u202f.,]*)\s*\+\s*"
        r"(?:employ|salari|collaborateur)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:environ|approx\.?|~)\s*(?P<min>\d[\d\s\u00a0\u202f.,]*)\s*"
        r"(?:employ|salari|collaborateur)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?P<min>\d[\d\s\u00a0\u202f.,]*)\s*"
        r"(?:employ|salari|collaborateur|personnes?)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?P<range>1[\s-]*10|11[\s-]*50|51[\s-]*200|201[\s-]*500|"
        r"501[\s-]*1000|1000\+|10[\s\u00a0\u202f]*001\+)",
        re.IGNORECASE,
    ),
)


@dataclass
class CompanyEnrichment:
    employee_count: int | None = None
    company_size: CompanySize = CompanySize.UNKNOWN
    industry: str = ""
    siret: str = ""
    linkedin_url: str = ""
    source: str = ""
    extra: dict = field(default_factory=dict)


def _parse_int(raw: str) -> int | None:
    cleaned = re.sub(r"[\s\u00a0\u202f.,]", "", raw.strip())
    if not cleaned.isdigit():
        return None
    return int(cleaned)


def company_size_from_count(count: int) -> CompanySize:
    if count <= 0:
        return CompanySize.UNKNOWN
    if count <= 10:
        return CompanySize.MICRO
    if count <= 50:
        return CompanySize.SMALL
    if count <= 200:
        return CompanySize.MEDIUM
    if count <= 500:
        return CompanySize.LARGE
    if count <= 1000:
        return CompanySize.ENTERPRISE
    return CompanySize.CORPORATE


def company_size_from_insee_tranche(code: str) -> CompanySize:
    if code not in INSEE_TRANCHE:
        return CompanySize.UNKNOWN
    _, _, estimate = INSEE_TRANCHE[code]
    return company_size_from_count(estimate)


def parse_employee_text(text: str) -> CompanyEnrichment | None:
    """Extrait effectif depuis un bloc texte (description, HTML, metadata)."""
    if not text or len(text) < 4:
        return None

    for pattern in _EMPLOYEE_TEXT_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue

        groups = match.groupdict()
        if groups.get("range"):
            range_raw = groups["range"].replace("\u202f", " ").replace("\u00a0", " ")
            range_norm = re.sub(r"\s+", "", range_raw.lower())
            mapping = {
                "1-10": (5, CompanySize.MICRO),
                "11-50": (30, CompanySize.SMALL),
                "51-200": (125, CompanySize.MEDIUM),
                "201-500": (350, CompanySize.LARGE),
                "501-1000": (750, CompanySize.ENTERPRISE),
                "1000+": (1500, CompanySize.CORPORATE),
                "10001+": (10000, CompanySize.CORPORATE),
            }
            for key, (count, size) in mapping.items():
                if key.replace(" ", "") in range_norm:
                    return CompanyEnrichment(
                        employee_count=count,
                        company_size=size,
                        source="text_range",
                    )
            continue

        min_raw = groups.get("min", "")
        max_raw = groups.get("max")
        min_val = _parse_int(min_raw) if min_raw else None
        if min_val is None:
            continue

        if max_raw:
            max_val = _parse_int(max_raw)
            count = (min_val + max_val) // 2 if max_val else min_val
        elif "+" in match.group(0):
            count = min_val
        else:
            count = min_val

        if count <= 0:
            continue
        return CompanyEnrichment(
            employee_count=count,
            company_size=company_size_from_count(count),
            source="text",
        )
    return None


def _name_similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


class CompanyEnricher:
    """Résout effectif / taille entreprise pour les leads recrutement."""

    async def enrich_company(
        self,
        *,
        name: str,
        domain: str = "",
        linkedin_url: str = "",
        text_blobs: list[str] | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> CompanyEnrichment:
        result = CompanyEnrichment(linkedin_url=linkedin_url)

        for blob in text_blobs or []:
            parsed = parse_employee_text(blob)
            if parsed:
                result = self._merge(result, parsed)
                break

        if http_client and name.strip():
            french = await self._lookup_french_registry(name, http_client)
            result = self._merge(result, french)

            if domain and settings.contact_uses_paid_apis and settings.hunter_api_key:
                hunter = await self._lookup_hunter(domain, http_client)
                result = self._merge(result, hunter)

            li_url = result.linkedin_url or linkedin_url
            if li_url and (not result.employee_count or result.company_size == CompanySize.UNKNOWN):
                linkedin = await self._lookup_linkedin_company(li_url, http_client)
                result = self._merge(result, linkedin)

        return result

    @staticmethod
    def _merge(current: CompanyEnrichment, new: CompanyEnrichment) -> CompanyEnrichment:
        if not new or new.source == "":
            return current

        employee_count = current.employee_count
        if new.employee_count is not None:
            if employee_count is None or new.employee_count > employee_count:
                employee_count = new.employee_count

        company_size = current.company_size
        if new.company_size != CompanySize.UNKNOWN:
            if company_size == CompanySize.UNKNOWN or (
                new.employee_count is not None
                and (employee_count or 0) == new.employee_count
            ):
                company_size = new.company_size
        elif employee_count and company_size == CompanySize.UNKNOWN:
            company_size = company_size_from_count(employee_count)

        return CompanyEnrichment(
            employee_count=employee_count,
            company_size=company_size,
            industry=new.industry or current.industry,
            siret=new.siret or current.siret,
            linkedin_url=new.linkedin_url or current.linkedin_url,
            source=new.source or current.source,
            extra={**current.extra, **new.extra},
        )

    async def _lookup_french_registry(
        self, company_name: str, http_client: httpx.AsyncClient
    ) -> CompanyEnrichment:
        try:
            resp = await http_client.get(
                FRENCH_ENTERPRISE_API,
                params={"q": company_name, "page": 1, "per_page": 5},
                timeout=15,
            )
            if resp.status_code != 200:
                return CompanyEnrichment()

            results = resp.json().get("results") or []
            if not results:
                return CompanyEnrichment()

            target = BaseSearchAgent.normalize_company_name(company_name)
            best = max(
                results,
                key=lambda r: _name_similarity(
                    target,
                    BaseSearchAgent.normalize_company_name(
                        r.get("nom_complet") or r.get("nom_raison_sociale") or ""
                    ),
                ),
            )
            tranche = best.get("tranche_effectif_salarie") or best.get("siege", {}).get(
                "tranche_effectif_salarie"
            )
            if not tranche or tranche == "NN":
                return CompanyEnrichment(
                    siret=(best.get("siege") or {}).get("siret", ""),
                    industry=self._naf_label((best.get("siege") or {}).get("activite_principale", "")),
                    source="insee_partial",
                )

            _, _, estimate = INSEE_TRANCHE.get(tranche, (0, 0, 0))
            return CompanyEnrichment(
                employee_count=estimate or None,
                company_size=company_size_from_insee_tranche(tranche),
                siret=(best.get("siege") or {}).get("siret", ""),
                industry=self._naf_label((best.get("siege") or {}).get("activite_principale", "")),
                source="insee",
                extra={"insee_tranche": tranche},
            )
        except Exception as e:
            log.debug("company_enricher.insee_failed", company=company_name, error=str(e))
            return CompanyEnrichment()

    async def _lookup_hunter(
        self, domain: str, http_client: httpx.AsyncClient
    ) -> CompanyEnrichment:
        try:
            resp = await http_client.get(
                "https://api.hunter.io/v2/domain-search",
                params={"domain": domain, "api_key": settings.hunter_api_key, "limit": 1},
                timeout=15,
            )
            if resp.status_code != 200:
                return CompanyEnrichment()
            data = resp.json().get("data") or {}
            headcount = data.get("headcount")
            if not headcount or not isinstance(headcount, int):
                return CompanyEnrichment()
            return CompanyEnrichment(
                employee_count=headcount,
                company_size=company_size_from_count(headcount),
                industry=data.get("industry", "") or "",
                source="hunter",
            )
        except Exception as e:
            log.debug("company_enricher.hunter_failed", domain=domain, error=str(e))
            return CompanyEnrichment()

    async def _lookup_linkedin_company(
        self, linkedin_url: str, http_client: httpx.AsyncClient
    ) -> CompanyEnrichment:
        try:
            url = linkedin_url.split("?")[0].rstrip("/")
            resp = await http_client.get(url, timeout=20)
            if resp.status_code != 200:
                return CompanyEnrichment()

            parsed = parse_employee_text(resp.text)
            if parsed:
                parsed.linkedin_url = url
                parsed.source = "linkedin"
                return parsed

            soup = BeautifulSoup(resp.text, "lxml")
            for el in soup.select(
                ".org-top-card-summary-info-list__info-item, "
                ".org-about-company-module__company-size-definition-text"
            ):
                parsed = parse_employee_text(el.get_text(" ", strip=True))
                if parsed:
                    parsed.linkedin_url = url
                    parsed.source = "linkedin"
                    return parsed
        except Exception as e:
            log.debug("company_enricher.linkedin_failed", url=linkedin_url, error=str(e))
        return CompanyEnrichment()

    @staticmethod
    def _naf_label(code: str) -> str:
        if not code:
            return ""
        # Libellés simplifiés — suffisant pour le scoring secteur
        prefixes = {
            "62": "Services informatiques",
            "63": "Services informatiques",
            "70": "Conseil et gestion",
            "47": "Commerce de détail",
            "46": "Commerce de gros",
            "41": "Construction",
            "42": "Construction",
            "43": "Construction",
            "86": "Santé",
            "49": "Transport",
            "64": "Activités financières",
            "66": "Assurance",
        }
        return prefixes.get(code[:2], "")


company_enricher = CompanyEnricher()
