"""
Indeed France job board scraper.

Scans public job listings for French decision-maker roles.
"""

import re
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import quote_plus, urljoin

from core.config import settings
from core.constants import ContactSource, SourceCategory, SourceType
from core.schemas import ContactCreate, JobPostCreate
from agents.search.base_search_agent import BaseSearchAgent


class IndeedFranceAgent(BaseSearchAgent):
    source_slug = "indeed_france"
    source_name = "Indeed France"
    source_category = SourceCategory.JOB_BOARD
    source_type = SourceType.NATIONAL
    base_url = "https://fr.indeed.com"

    async def _fetch_job_posts(self) -> list[JobPostCreate]:
        all_jobs: list[JobPostCreate] = []
        seen_ids: set[str] = set()

        for query in settings.recruitment_queries_list:
            try:
                jobs = await self._search_query(query)
            except Exception as e:
                self.log.warning("indeed.query_failed", query=query, error=str(e))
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
            start = page * 10
            url = (
                f"{self.base_url}/jobs?"
                f"q={quote_plus(query)}&"
                f"l={quote_plus(settings.recruitment_location)}&"
                f"fromage=14&start={start}"
            )
            soup = await self.get_soup(url)
            cards = soup.select(
                "div.job_seen_beacon, div.cardOutline, div.slider_container div.slider_item"
            )
            if not cards:
                cards = soup.select("div[data-jk]")

            if not cards:
                break

            for card in cards:
                job = self._parse_card(card, query)
                if job and job.external_id not in {j.external_id for j in jobs}:
                    jobs.append(job)
                    if len(jobs) >= settings.recruitment_max_results_per_query:
                        return jobs

        return jobs

    def _parse_card(self, card, query: str) -> JobPostCreate | None:
        try:
            job_id = card.get("data-jk", "")
            title_el = card.select_one("h2.jobTitle a, h2 a, a[data-jk]")
            if not title_el:
                return None

            if not job_id:
                job_id = title_el.get("data-jk", "") or title_el.get("id", "")

            title = self.clean_text(title_el.get_text())
            if not title:
                return None

            href = title_el.get("href", "")
            job_url = urljoin(self.base_url, href) if href else self.base_url
            if not job_id:
                job_id = re.sub(r"[^a-zA-Z0-9]", "", job_url)[-20:] or title[:30]

            company_el = card.select_one(
                "[data-testid='company-name'], span.companyName, .company_location ~ span"
            )
            company_name = self.clean_text(company_el.get_text()) if company_el else ""

            location_el = card.select_one(
                "[data-testid='text-location'], div.companyLocation, .company_location"
            )
            location = self.clean_text(location_el.get_text()) if location_el else ""

            salary_el = card.select_one(".salary-snippet, .metadata.salary-snippet-container")
            salary_min, salary_max = self._parse_salary(
                self.clean_text(salary_el.get_text()) if salary_el else ""
            )

            snippet_el = card.select_one(".job-snippet, .slider_sub_item")
            description = self.clean_text(snippet_el.get_text()) if snippet_el else ""

            date_el = card.select_one(
                "[data-testid='myJobsStateDate'], span.date, .date"
            )
            posted_date = None
            if date_el:
                posted_date = self.parse_relative_posted_date(
                    self.clean_text(date_el.get_text())
                )

            return JobPostCreate(
                external_id=f"indeed_{job_id}",
                source_slug=self.source_slug,
                title=title,
                description=description,
                company_name=company_name,
                location=location,
                region=self._guess_region(location),
                salary_min=salary_min,
                salary_max=salary_max,
                salary_currency="EUR",
                url=job_url,
                raw_content=f"Query: {query}\n{description}",
                posted_date=posted_date,
            )
        except Exception as e:
            self.log.warning("indeed.parse_card_failed", error=str(e))
            return None

    def _parse_salary(self, text: str) -> tuple[Decimal | None, Decimal | None]:
        if not text:
            return None, None
        numbers = re.findall(r"[\d\s]+", text.replace("\xa0", " "))
        values = []
        for n in numbers:
            try:
                values.append(Decimal(n.replace(" ", "").replace(",", ".")))
            except Exception:
                continue
        if len(values) >= 2:
            return min(values), max(values)
        if len(values) == 1:
            return values[0], values[0]
        return None, None

    def _guess_region(self, location: str) -> str:
        from core.constants import FRENCH_REGIONS
        loc_lower = location.lower()
        for region in FRENCH_REGIONS:
            if region.lower() in loc_lower:
                return region
        if any(city in loc_lower for city in ("paris", "lomé", "lyon", "marseille", "lille")):
            if "paris" in loc_lower:
                return "Île-de-France"
        return ""

    async def _enrich_job_detail(self, job: JobPostCreate) -> JobPostCreate:
        """Fetch full job page for description and recruiter info."""
        try:
            soup = await self.get_soup(job.url)
            desc_el = soup.select_one(
                "#jobDescriptionText, .jobsearch-JobComponent-description, .jobsearch-jobDescriptionText"
            )
            if desc_el:
                job.description = self.clean_text(desc_el.get_text())
                job.raw_content = job.description

            from services.company_enricher import parse_employee_text

            page_text = soup.get_text(" ", strip=True)
            parsed = parse_employee_text(page_text)
            if parsed:
                if parsed.employee_count and not job.employee_count:
                    job.employee_count = parsed.employee_count
                if parsed.company_size.value != "UNKNOWN":
                    job.company_size = parsed.company_size

            recruiter_el = soup.select_one(".jobsearch-InlineCompanyRating + div, .recruiter-name")
            if recruiter_el:
                job.recruiter_name = self.clean_text(recruiter_el.get_text())

            email = self.extract_email(job.description)
            phone = self.extract_phone(job.description)
            if email or phone or job.recruiter_name:
                job.contacts.append(ContactCreate(
                    full_name=job.recruiter_name,
                    job_title=job.recruiter_title or "Recruteur",
                    email=email,
                    phone=phone,
                    is_recruiter=True,
                    is_decision_maker=False,
                    confidence_score=70 if email else 40,
                    source=ContactSource.JOB_POST,
                ))
        except Exception as e:
            self.log.debug("indeed.enrich_failed", url=job.url, error=str(e))
        return job


if __name__ == "__main__":
    import asyncio
    asyncio.run(IndeedFranceAgent._run_standalone())
