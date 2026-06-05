"""Liste des personnes (cadres) avec contact — une ligne par personne."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.models import JobPost
from services.outreach_contact import is_valid_email
from services.outreach_filters import build_outreach_query, matches_sector_filters, outreach_order
from services.outreach_person_dedup import job_person_key
from services.phone_utils import pick_preferred_phone
from services.contact_picker import pick_outreach_contact


@dataclass
class PersonLeadRow:
    job: JobPost
    offers_count: int
    person_key: str | None


def summarize_jobs_by_person(jobs: list[JobPost]) -> list[PersonLeadRow]:
    """Une entrée par personne, avec le nombre d'offres associées."""
    counts: dict[str, int] = {}
    for job in jobs:
        key = job_person_key(job)
        if key:
            counts[key] = counts.get(key, 0) + 1

    seen: set[str] = set()
    rows: list[PersonLeadRow] = []
    for job in jobs:
        key = job_person_key(job)
        if not key:
            rows.append(PersonLeadRow(job=job, offers_count=1, person_key=None))
            continue
        if key in seen:
            continue
        seen.add(key)
        rows.append(PersonLeadRow(job=job, offers_count=counts[key], person_key=key))
    return rows


async def fetch_person_leads(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    q: str | None = None,
    min_score: int | None = None,
    tech_job_only: bool = False,
    non_tech_company_only: bool = False,
    has_email: bool | None = None,
    source: str | None = None,
    posted_days: int | None = None,
    min_employees: int | None = None,
) -> tuple[list[PersonLeadRow], int]:
    """Offres avec contact cadre, dédupliquées par personne."""
    base = build_outreach_query(
        min_score=min_score,
        source=source,
        q=q,
        has_contact=True,
        has_email=has_email,
        posted_days=posted_days,
        min_employees=min_employees,
    )
    order = outreach_order(min_score)
    load_opts = (
        selectinload(JobPost.company),
        selectinload(JobPost.contacts),
        selectinload(JobPost.analysis),
        selectinload(JobPost.source),
    )

    result = await db.execute(base.options(*load_opts).order_by(order))
    jobs = [
        job
        for job in result.scalars().unique()
        if matches_sector_filters(
            job,
            tech_job_only=tech_job_only,
            non_tech_company_only=non_tech_company_only,
        )
    ]
    rows = summarize_jobs_by_person(jobs)
    total = len(rows)
    offset = (page - 1) * page_size
    return rows[offset : offset + page_size], total


def contact_coordinates(job: JobPost) -> tuple[str, str, str]:
    """Email, téléphone (06/07 prioritaire), LinkedIn du contact cadre."""
    contact = pick_outreach_contact(list(job.contacts or []))
    if not contact:
        return "", "", ""
    email = (contact.email or "").strip() if is_valid_email(contact.email or "") else ""
    phone = pick_preferred_phone(contact.phone or "")
    linkedin = (contact.linkedin_url or "").strip()
    if not email:
        for c in job.contacts or []:
            if is_valid_email(getattr(c, "email", "") or ""):
                email = (c.email or "").strip()
                break
    if not phone:
        for c in job.contacts or []:
            p = pick_preferred_phone(getattr(c, "phone", "") or "")
            if p:
                phone = p
                break
    if not linkedin:
        for c in job.contacts or []:
            li = (getattr(c, "linkedin_url", "") or "").strip()
            if li:
                linkedin = li
                break
    return email, phone, linkedin


def person_lead_stats(rows: list[PersonLeadRow]) -> dict[str, int]:
    with_email = with_phone = with_linkedin = 0
    for row in rows:
        email, phone, linkedin = contact_coordinates(row.job)
        if email:
            with_email += 1
        if phone:
            with_phone += 1
        if linkedin:
            with_linkedin += 1
    return {
        "with_email": with_email,
        "with_phone": with_phone,
        "with_linkedin": with_linkedin,
    }
