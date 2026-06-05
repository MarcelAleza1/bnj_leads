"""Recherche web publique — complète le scraping site entreprise."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import quote_plus, urlparse

import httpx
from bs4 import BeautifulSoup

from core.config import settings
from core.logging_config import get_logger
from services.website_contact_scraper import strip_html

log = get_logger(__name__)

_SEARCH_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
}

_SKIP_DOMAINS = frozenset(
    {
        "facebook.com",
        "instagram.com",
        "twitter.com",
        "x.com",
        "tiktok.com",
        "youtube.com",
    }
)


@dataclass
class SearchHit:
    title: str
    url: str
    snippet: str


@dataclass
class WebResearchBundle:
    corpus: str = ""
    sources: list[str] = field(default_factory=list)
    snippets: list[str] = field(default_factory=list)


def _domain(url: str) -> str:
    try:
        host = urlparse(url).netloc.lower().removeprefix("www.")
        return host
    except Exception:
        return ""


def _should_fetch(url: str) -> bool:
    domain = _domain(url)
    if not domain:
        return False
    if any(domain == d or domain.endswith(f".{d}") for d in _SKIP_DOMAINS):
        return False
    return True


async def search_web(
    http_client: httpx.AsyncClient,
    query: str,
    *,
    max_results: int = 5,
) -> list[SearchHit]:
    """Recherche DuckDuckGo HTML (sans clé API)."""
    url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"
    try:
        resp = await http_client.get(url, headers=_SEARCH_HEADERS, timeout=20)
        if resp.status_code >= 400:
            return []
        soup = BeautifulSoup(resp.text or "", "lxml")
        hits: list[SearchHit] = []
        for block in soup.select("div.result, div.web-result, div.results_links"):
            link_el = block.select_one("a.result__a, a.result-link")
            snippet_el = block.select_one("a.result__snippet, div.result__snippet")
            if not link_el:
                continue
            href = (link_el.get("href") or "").strip()
            title = link_el.get_text(" ", strip=True)
            snippet = snippet_el.get_text(" ", strip=True) if snippet_el else ""
            if not href or not title:
                continue
            hits.append(SearchHit(title=title[:200], url=href, snippet=snippet[:400]))
            if len(hits) >= max_results:
                break
        return hits
    except Exception as e:
        log.debug("web_research.search_failed", query=query[:80], error=str(e))
        return []


async def fetch_page_text(
    http_client: httpx.AsyncClient,
    url: str,
    *,
    max_chars: int = 1800,
) -> str:
    if not _should_fetch(url):
        return ""
    try:
        resp = await http_client.get(url, headers=_SEARCH_HEADERS, timeout=18, follow_redirects=True)
        if resp.status_code >= 400:
            return ""
        plain = strip_html(resp.text or "")
        plain = re.sub(r"\s+", " ", plain).strip()
        return plain[:max_chars]
    except Exception as e:
        log.debug("web_research.fetch_failed", url=url[:120], error=str(e))
        return ""


def _company_queries(company_name: str) -> list[str]:
    name = company_name.strip()
    if not name:
        return []
    return [
        f'"{name}" entreprise date création fondée',
        f'"{name}" projets réalisations références',
        f'"{name}" effectif collaborateurs chiffres',
        f'"{name}" PDG directeur fondateur direction',
        f'"{name}" France société',
    ][: settings.web_research_max_queries]


def _executive_queries(full_name: str, company_name: str) -> list[str]:
    return [
        f'"{full_name}" "{company_name}"',
        f'"{full_name}" {company_name} interview parcours',
        f'"{full_name}" LinkedIn {company_name}',
    ][:3]


async def research_company_online(
    http_client: httpx.AsyncClient,
    company_name: str,
) -> WebResearchBundle:
    if not settings.web_research_enabled or not company_name.strip():
        return WebResearchBundle()

    sections: list[str] = []
    sources: list[str] = []
    fetched_urls: set[str] = set()

    for query in _company_queries(company_name):
        hits = await search_web(http_client, query, max_results=4)
        if not hits:
            continue
        block_lines = [f"Requête: {query}"]
        for hit in hits:
            block_lines.append(f"• {hit.title} — {hit.snippet}")
            sources.append(hit.url)
            if (
                hit.url not in fetched_urls
                and len(fetched_urls) < settings.web_research_fetch_pages
                and _should_fetch(hit.url)
            ):
                page_text = await fetch_page_text(http_client, hit.url)
                if len(page_text) > 120:
                    fetched_urls.add(hit.url)
                    block_lines.append(f"  Extrait ({_domain(hit.url)}): {page_text[:900]}")
        sections.append("\n".join(block_lines))

    corpus = "\n\n".join(sections)
    return WebResearchBundle(corpus=corpus, sources=sources[:12], snippets=sections)


async def research_executive_online(
    http_client: httpx.AsyncClient,
    full_name: str,
    company_name: str,
) -> str:
    if not settings.web_research_enabled or not full_name.strip():
        return ""

    parts: list[str] = []
    for query in _executive_queries(full_name, company_name):
        hits = await search_web(http_client, query, max_results=3)
        if not hits:
            continue
        lines = [f"Requête: {query}"]
        for hit in hits[:2]:
            lines.append(f"• {hit.title} — {hit.snippet}")
            if _should_fetch(hit.url) and "linkedin.com" not in hit.url.lower():
                page = await fetch_page_text(http_client, hit.url, max_chars=1200)
                if len(page) > 80:
                    lines.append(f"  Extrait: {page[:700]}")
        parts.append("\n".join(lines))
    return "\n\n".join(parts)[:4500]
