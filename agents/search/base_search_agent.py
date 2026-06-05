"""
Base class for all recruitment search agents.

Every search agent must:
  1. Inherit from BaseSearchAgent
  2. Set `source_slug`, `source_name`, `source_category`, `source_type`, `base_url`
  3. Implement the `_fetch_job_posts()` method
  4. Run independently: python -m agents.search.recruitment.indeed_france_agent
"""

import asyncio
import re
import time
import unicodedata
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from bs4 import BeautifulSoup
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from core.config import settings
from core.constants import SourceCategory, SourceType
from core.exceptions import RateLimitError, ScrapingError, SourceUnavailableError
from core.logging_config import get_logger
from core.schemas import JobPostCreate

log = get_logger(__name__)


class BaseSearchAgent(ABC):
    """Abstract base for all job board search agents."""

    source_slug: str = ""
    source_name: str = ""
    source_category: SourceCategory = SourceCategory.OTHER
    source_type: SourceType = SourceType.NATIONAL
    base_url: str = ""

    def __init__(self) -> None:
        if not self.source_slug:
            raise NotImplementedError("source_slug must be defined")
        self._client: httpx.AsyncClient | None = None
        self.log = get_logger(self.source_slug)

    async def __aenter__(self) -> "BaseSearchAgent":
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
            "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
            "Referer": self.base_url,
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "same-origin",
        }
        proxy = settings.proxy_config
        proxy_url = list(proxy.values())[0] if proxy else None
        self._client = httpx.AsyncClient(
            headers=headers,
            timeout=httpx.Timeout(settings.scraper_request_timeout),
            follow_redirects=True,
            http2=settings.scraper_http2,
            proxy=proxy_url,
            verify=settings.scraper_ssl_verify,
        )
        return self

    async def __aexit__(self, *args: Any) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
        reraise=True,
    )
    async def get(self, url: str, **kwargs: Any) -> httpx.Response:
        if not self._client:
            raise ScrapingError("HTTP client not initialized. Use 'async with agent:'")
        try:
            response = await self._client.get(url, **kwargs)
            if response.status_code == 429:
                retry_after = int(response.headers.get("Retry-After", 60))
                self.log.warning("rate_limit", url=url, retry_after=retry_after)
                raise RateLimitError(f"Rate limited by {url}", {"retry_after": retry_after})
            if response.status_code in (503, 502, 504):
                raise SourceUnavailableError(f"Source unavailable: {url} ({response.status_code})")
            response.raise_for_status()
            await asyncio.sleep(settings.scraper_rate_limit_delay)
            return response
        except (RateLimitError, SourceUnavailableError):
            raise
        except httpx.HTTPStatusError as e:
            raise ScrapingError(f"HTTP {e.response.status_code} from {url}") from e

    async def get_json(self, url: str, **kwargs: Any) -> dict | list:
        resp = await self.get(url, **kwargs)
        return resp.json()

    async def get_soup(self, url: str, **kwargs: Any) -> BeautifulSoup:
        resp = await self.get(url, **kwargs)
        return BeautifulSoup(resp.text, "lxml")

    async def post_json(self, url: str, json: dict, **kwargs: Any) -> dict | list:
        if not self._client:
            raise ScrapingError("HTTP client not initialized")
        resp = await self._client.post(url, json=json, **kwargs)
        resp.raise_for_status()
        await asyncio.sleep(settings.scraper_rate_limit_delay)
        return resp.json()

    @abstractmethod
    async def _fetch_job_posts(self) -> list[JobPostCreate]:
        """Fetch and return raw job posts from this source."""

    async def search(self, since: datetime | None = None) -> list[JobPostCreate]:
        start = time.monotonic()
        self.log.info("agent.search_start", source=self.source_slug)
        try:
            async with self:
                results = await self._fetch_job_posts()
            if since:
                results = [
                    r for r in results
                    if not r.posted_date or r.posted_date >= since
                ]
            elapsed = time.monotonic() - start
            self.log.info(
                "agent.search_done",
                source=self.source_slug,
                count=len(results),
                elapsed_s=round(elapsed, 2),
            )
            return results
        except Exception as e:
            elapsed = time.monotonic() - start
            self.log.error(
                "agent.search_failed",
                source=self.source_slug,
                error=str(e),
                elapsed_s=round(elapsed, 2),
            )
            raise

    async def health_check(self) -> bool:
        try:
            async with self:
                resp = await self.get(self.base_url)
                return resp.status_code < 400
        except Exception:
            return False

    @staticmethod
    def clean_text(text: str | None) -> str:
        if not text:
            return ""
        text = re.sub(r"\s+", " ", text)
        return text.strip()

    @staticmethod
    def normalize_company_name(name: str) -> str:
        name = name.strip().lower()
        name = unicodedata.normalize("NFKD", name)
        name = "".join(c for c in name if not unicodedata.combining(c))
        name = re.sub(r"[^a-z0-9\s]", "", name)
        return re.sub(r"\s+", " ", name).strip()

    @staticmethod
    def extract_email(text: str) -> str:
        match = re.search(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", text or "")
        return match.group(0) if match else ""

    @staticmethod
    def extract_phone(text: str) -> str:
        patterns = [
            r"(?:\+33|0)[1-9](?:[\s.-]?\d{2}){4}",
            r"\+33\s?[1-9](?:\s?\d{2}){4}",
        ]
        for pattern in patterns:
            match = re.search(pattern, text or "")
            if match:
                return match.group(0).strip()
        return ""

    @staticmethod
    def parse_relative_posted_date(text: str) -> datetime | None:
        """Dates relatives FR/EN sur les cartes d'offres (Il y a 2 jours, etc.)."""
        if not text:
            return None
        t = text.lower()
        now = datetime.now(timezone.utc)
        if any(k in t for k in ("aujourd", "today", "heure", "hour", "minute")):
            return now
        if "hier" in t or "yesterday" in t:
            return now - timedelta(days=1)
        m = re.search(r"(\d+)\s*(?:jour|jours|day|days)", t)
        if m:
            return now - timedelta(days=int(m.group(1)))
        m = re.search(r"(\d+)\s*(?:semaine|semaines|week|weeks)", t)
        if m:
            return now - timedelta(weeks=int(m.group(1)))
        return None

    @staticmethod
    def guess_domain(company_name: str, website: str = "") -> str:
        if website:
            match = re.search(r"(?:https?://)?(?:www\.)?([^/\s]+)", website)
            if match:
                return match.group(1).lower()
        slug = re.sub(r"[^a-z0-9]", "", company_name.lower())
        if slug:
            return f"{slug}.fr"
        return ""

    @classmethod
    async def _run_standalone(cls) -> None:
        import json
        from rich.console import Console
        from rich.table import Table

        console = Console()
        agent = cls()
        console.print(f"\n[bold]Testing agent:[/bold] {agent.source_name}")
        console.print(f"[dim]Base URL:[/dim] {agent.base_url}\n")

        try:
            results = await agent.search()
            if not results:
                console.print("[yellow]No results found[/yellow]")
                return

            table = Table(title=f"{agent.source_name} — {len(results)} results")
            table.add_column("Title", style="bold", max_width=50)
            table.add_column("Company", style="cyan", max_width=25)
            table.add_column("Location", style="green")
            table.add_column("Recruiter", style="yellow")

            for r in results[:10]:
                table.add_row(
                    r.title[:50],
                    r.company_name[:25] or "—",
                    r.location[:20] or "—",
                    r.recruiter_name[:20] or "—",
                )

            console.print(table)
            if len(results) > 10:
                console.print(f"[dim]... and {len(results) - 10} more[/dim]")

        except Exception as e:
            console.print(f"[red]ERROR:[/red] {e}")
            raise
