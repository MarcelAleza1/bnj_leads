"""Résolution du domaine entreprise via site web (sans API payante)."""

from __future__ import annotations

import httpx

from agents.search.base_search_agent import BaseSearchAgent
from core.schemas import CompanyRead, JobPostRead
from services.website_contact_scraper import discover_website


async def resolve_company_domain(
    http_client: httpx.AsyncClient | None,
    job: JobPostRead,
    company: CompanyRead | None,
) -> tuple[str, str]:
    """
    Retourne (domain, website).
    Priorité : base → site connu → découverte web (probe + DuckDuckGo) → guess
    """
    website = ""
    domain = ""

    if company:
        website = company.website or ""
        domain = company.domain or ""
    elif job.company:
        website = job.company.website or ""
        domain = job.company.domain or ""

    if domain and website:
        return domain, website
    if domain:
        return domain, website
    if website:
        domain = BaseSearchAgent.guess_domain("", website)
        if domain:
            return domain, website

    company_name = (company.name if company else "") or (
        job.company.name if job.company else ""
    )
    if not company_name:
        return "", website

    if http_client:
        found_site, found_domain = await discover_website(
            http_client, company_name, website
        )
        if found_site:
            return found_domain or BaseSearchAgent.guess_domain("", found_site), found_site

    for suffix in (".com", ".fr", ".io"):
        slug = BaseSearchAgent.normalize_company_name(company_name).replace(" ", "")
        if slug:
            return f"{slug}{suffix}", website

    return BaseSearchAgent.guess_domain(company_name, website), website
