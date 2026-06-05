"""
Contact Enricher — recruteur, décisionnaires, emails et téléphones.

Stratégies (mode par défaut — site web uniquement) :
  1. Extraction depuis l'annonce (recruteur, email, téléphone, LinkedIn)
  2. Découverte du site entreprise (probe domaines + DuckDuckGo)
  3. Scraping site — emails, téléphones, noms de cadres, LinkedIn
  4. (Hunter / Apollo désactivés — site web uniquement)
"""

import re
from dataclasses import dataclass, field

from core.constants import ContactSource, is_senior_executive_title
from core.logging_config import get_logger
from core.schemas import CompanyRead, ContactCreate, JobPostRead
from services.domain_resolver import resolve_company_domain
from services.website_contact_scraper import discover_website, scrape_company_contacts

log = get_logger(__name__)


def _text(value) -> str:
    return value if isinstance(value, str) and value else ""

_RECRUITER_PATTERNS = (
    r"(?:recruteur(?:e)?|recruteuse|chargé(?:e)? de recrutement|"
    r"talent acquisition|consultant(?:e)? rh|rh)\s*:\s*"
    r"([A-ZÀ-Ü][a-zà-ü]+(?:\s+[A-ZÀ-Ü][a-zà-ü'-]+)+)",
    r"([A-ZÀ-Ü][a-zà-ü]+(?:\s+[A-ZÀ-Ü][a-zà-ü'-]+)+)\s*[-–—]\s*"
    r"(?:recruteur|recruteuse|rh|talent acquisition)",
)


@dataclass
class EnrichmentResult:
    contacts: list[ContactCreate] = field(default_factory=list)
    domain: str = ""
    website: str = ""
    org_id: str = ""


class ContactEnricher:
    """Enrichit les leads avec recruteurs et décisionnaires."""

    async def enrich(
        self,
        job: JobPostRead,
        company: CompanyRead | None,
        http_client=None,
        *,
        target_titles: list[str] | None = None,
    ) -> list[ContactCreate]:
        return (
            await self.enrich_with_meta(job, company, http_client, target_titles=target_titles)
        ).contacts

    async def enrich_with_meta(
        self,
        job: JobPostRead,
        company: CompanyRead | None,
        http_client=None,
        *,
        target_titles: list[str] | None = None,
    ) -> EnrichmentResult:
        contacts: list[ContactCreate] = []
        seen_emails: set[str] = set()
        seen_keys: set[tuple[str, str]] = set()
        titles = self._normalize_titles(target_titles)
        company_name = (company.name if company else "") or (
            job.company.name if job.company else ""
        )

        # 1. Annonce
        self._append_unique(contacts, self._extract_from_text(job), seen_emails, seen_keys)

        domain, website = "", ""
        if http_client:
            domain, website = await resolve_company_domain(http_client, job, company)

        site = website or (company.website if company else "") or (
            job.company.website if job.company else ""
        )
        if not site and http_client and company_name:
            site, found_domain = await discover_website(http_client, company_name, site)
            if found_domain and not domain:
                domain = found_domain

        if site and http_client:
            web = await scrape_company_contacts(
                http_client, site, target_titles=titles or None
            )
            self._append_unique(contacts, web, seen_emails, seen_keys)
            if site and not website:
                website = site

        has_real = any(self._is_real_contact(c) for c in contacts)

        log.info(
            "enricher.done",
            job_id=str(job.id),
            company=company_name[:40],
            website=website[:60] if website else "",
            domain=domain,
            mode="website",
            contacts=len(contacts),
            emails=sum(1 for c in contacts if c.email),
            linkedin=sum(1 for c in contacts if c.linkedin_url),
            phones=sum(1 for c in contacts if c.phone),
        )
        return EnrichmentResult(
            contacts=contacts, domain=domain, website=website, org_id=""
        )

    @staticmethod
    def _is_real_contact(contact: ContactCreate) -> bool:
        if contact.email or contact.linkedin_url or contact.phone:
            return True
        if contact.full_name.startswith("[À identifier]"):
            return False
        if contact.full_name.startswith(("Contact entreprise", "Contact site", "Standard")):
            return bool(contact.email or contact.phone)
        name = contact.full_name.strip()
        if len(name.split()) >= 2 and (
            contact.is_decision_maker or is_senior_executive_title(contact.job_title)
        ):
            return True
        return bool(name)

    @staticmethod
    def _normalize_titles(target_titles: list[str] | None) -> list[str]:
        if not target_titles:
            return []
        seen: set[str] = set()
        result: list[str] = []
        for title in target_titles:
            clean = title.strip()
            key = clean.lower()
            if clean and key not in seen:
                seen.add(key)
                result.append(clean)
        return result[:8]

    @staticmethod
    def _append_unique(
        contacts: list[ContactCreate],
        new_contacts: list[ContactCreate],
        seen_emails: set[str],
        seen_keys: set[tuple[str, str]],
    ) -> None:
        for c in new_contacts:
            key = (c.full_name.lower().strip(), c.job_title.lower().strip())
            if c.email:
                if c.email in seen_emails:
                    continue
                seen_emails.add(c.email)
            elif key in seen_keys and key != ("", ""):
                continue
            seen_keys.add(key)
            contacts.append(c)

    def _extract_from_text(self, job: JobPostRead) -> list[ContactCreate]:
        from agents.search.base_search_agent import BaseSearchAgent

        text = f"{job.description}\n{job.raw_content}"
        contacts: list[ContactCreate] = []

        email = BaseSearchAgent.extract_email(text)
        phone = BaseSearchAgent.extract_phone(text)

        if job.recruiter_name or email or phone:
            contacts.append(ContactCreate(
                full_name=job.recruiter_name,
                job_title=job.recruiter_title or "Recruteur / Chargé de recrutement",
                email=email,
                phone=phone,
                is_recruiter=True,
                is_decision_maker=False,
                confidence_score=80 if email else 50,
                source=ContactSource.JOB_POST,
            ))

        for pattern in _RECRUITER_PATTERNS:
            match = re.search(pattern, text, re.IGNORECASE)
            if match and not job.recruiter_name:
                contacts.append(ContactCreate(
                    full_name=match.group(1).strip(),
                    job_title="Recruteur",
                    email=email,
                    phone=phone,
                    is_recruiter=True,
                    is_decision_maker=False,
                    confidence_score=55,
                    source=ContactSource.JOB_POST,
                ))
                break

        linkedin_match = re.search(
            r"https?://(?:[\w.]+)?linkedin\.com/in/[\w\-_%]+/?",
            text,
            re.IGNORECASE,
        )
        if linkedin_match:
            contacts.append(ContactCreate(
                full_name=job.recruiter_name or "Profil LinkedIn",
                job_title=job.recruiter_title or "Recruteur",
                email=email,
                phone=phone,
                linkedin_url=linkedin_match.group(0),
                is_recruiter=True,
                is_decision_maker=False,
                confidence_score=60,
                source=ContactSource.LINKEDIN,
            ))

        return contacts


contact_enricher = ContactEnricher()
