"""
LinkedIn Jobs scraper (guest API).

Uses LinkedIn's public jobs-guest endpoint — no authentication required.
Limited to publicly visible job listings in France.
"""

import re
from datetime import datetime, timezone
from urllib.parse import quote_plus

from bs4 import BeautifulSoup

from core.config import settings
from core.constants import SourceCategory, SourceType
from core.schemas import JobPostCreate
from agents.search.base_search_agent import BaseSearchAgent


class LinkedInJobsAgent(BaseSearchAgent):
    source_slug = "linkedin_jobs"
    source_name = "LinkedIn Jobs France"
    source_category = SourceCategory.SOCIAL
    source_type = SourceType.NATIONAL
    base_url = "https://www.linkedin.com/jobs"

    GUEST_API = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"

    async def _fetch_job_posts(self) -> list[JobPostCreate]:
        all_jobs: list[JobPostCreate] = []
        seen_ids: set[str] = set()

        for query in settings.recruitment_queries_list:
            try:
                jobs = await self._search_query(query)
            except Exception as e:
                self.log.warning("linkedin.query_failed", query=query, error=str(e))
                continue
            for job in jobs:
                if job.external_id not in seen_ids:
                    seen_ids.add(job.external_id)
                    all_jobs.append(job)

        return all_jobs

    async def _search_query(self, query: str) -> list[JobPostCreate]:
        jobs: list[JobPostCreate] = []
        max_pages = settings.recruitment_max_pages

        for page in range(max_pages):
            start = page * 25
            url = (
                f"{self.GUEST_API}?"
                f"keywords={quote_plus(query)}&"
                f"location={quote_plus(settings.recruitment_location)}&"
                f"start={start}&"
                f"f_TPR=r604800"  # last 7 days
            )
            resp = await self.get(url)
            soup = BeautifulSoup(resp.text, "lxml")
            cards = soup.select(
                "li.base-card, li.jobs-search-results__list-item, "
                "div.base-card, li[data-entity-urn]"
            )
            if not cards:
                cards = [
                    li for li in soup.select("li")
                    if li.select_one(".base-search-card__title, h3.base-search-card__title")
                ]

            if not cards:
                break

            page_count = 0
            for card in cards:
                job = self._parse_card(card, query)
                if job:
                    jobs.append(job)
                    page_count += 1
                    if len(jobs) >= settings.recruitment_max_results_per_query:
                        return jobs

            if page_count == 0:
                break

        return jobs

    def _parse_card(self, card, query: str) -> JobPostCreate | None:
        try:
            title_el = card.select_one(".base-search-card__title, h3.base-search-card__title")
            if not title_el:
                return None

            title = self.clean_text(title_el.get_text())
            if not title:
                return None

            link_el = card.select_one("a.base-card__full-link, a[href*='/jobs/view/']")
            href = link_el.get("href", "") if link_el else ""
            job_url = href.split("?")[0] if href else self.base_url

            job_id_match = re.search(r"(\d{8,})", job_url)
            job_id = job_id_match.group(1) if job_id_match else re.sub(r"[^a-z0-9]", "", title)[:30]

            company_el = card.select_one(
                ".base-search-card__subtitle, h4.base-search-card__subtitle"
            )
            company_name = self.clean_text(company_el.get_text()) if company_el else ""
            company_link_el = card.select_one("a[href*='/company/']")
            company_linkedin = ""
            if company_link_el:
                href = company_link_el.get("href", "")
                if href:
                    company_linkedin = href.split("?")[0]
                    if company_linkedin.startswith("/"):
                        company_linkedin = f"https://www.linkedin.com{company_linkedin}"

            location_el = card.select_one(".job-search-card__location, .base-search-card__metadata")
            location = self.clean_text(location_el.get_text()) if location_el else ""

            snippet_el = card.select_one(".base-search-card__snippet")
            description = self.clean_text(snippet_el.get_text()) if snippet_el else ""

            datetime_el = card.select_one("time")
            posted_date = datetime.now(timezone.utc)
            if datetime_el and datetime_el.get("datetime"):
                try:
                    posted_date = datetime.fromisoformat(
                        datetime_el["datetime"].replace("Z", "+00:00")
                    )
                except ValueError:
                    pass

            employment_type = self._guess_employment_type(description + " " + title)

            return JobPostCreate(
                external_id=f"linkedin_{job_id}",
                source_slug=self.source_slug,
                title=title,
                description=description,
                company_name=company_name,
                company_linkedin=company_linkedin,
                location=location,
                region=self._guess_region(location),
                employment_type=employment_type,
                url=job_url,
                raw_content=f"Query: {query}\n{description}",
                posted_date=posted_date,
            )
        except Exception as e:
            self.log.warning("linkedin.parse_card_failed", error=str(e))
            return None

    def _guess_employment_type(self, text: str):
        from core.constants import EmploymentType
        text_lower = text.lower()
        if "cdi" in text_lower:
            return EmploymentType.CDI
        if "cdd" in text_lower:
            return EmploymentType.CDD
        if "freelance" in text_lower or "indépendant" in text_lower:
            return EmploymentType.FREELANCE
        if "stage" in text_lower:
            return EmploymentType.STAGE
        if "alternance" in text_lower:
            return EmploymentType.INTERIM
        if "télétravail" in text_lower or "remote" in text_lower:
            return EmploymentType.REMOTE
        return EmploymentType.OTHER

    def _guess_region(self, location: str) -> str:
        from core.constants import FRENCH_REGIONS
        loc_lower = location.lower()
        for region in FRENCH_REGIONS:
            if region.lower() in loc_lower:
                return region
        if "paris" in loc_lower or "île-de-france" in loc_lower:
            return "Île-de-France"
        return ""


if __name__ == "__main__":
    import asyncio
    asyncio.run(LinkedInJobsAgent._run_standalone())
