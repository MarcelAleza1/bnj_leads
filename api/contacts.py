"""API contacts — personnes uniques avec coordonnées."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from agents.lead_scorer import score_lead
from api.mappers import contact_out, company_out
from api.schemas import PersonLeadListOut, PersonLeadOut, PersonStatsOut
from core.database import get_db
from core.models import JobPost
from services.contact_picker import pick_outreach_contact
from services.person_leads import contact_coordinates, fetch_person_leads, person_lead_stats, summarize_jobs_by_person
from services.outreach_filters import build_outreach_query, matches_sector_filters, outreach_order
from sqlalchemy.orm import selectinload


router = APIRouter(prefix="/api/v1/contacts", tags=["contacts"])


def _to_person_lead(row) -> PersonLeadOut:
    job: JobPost = row.job
    contact = pick_outreach_contact(list(job.contacts or []))
    email, phone, linkedin = contact_coordinates(job)
    company = job.company
    analysis = job.analysis
    sector = score_lead(
        title=job.title,
        company_name=company.name if company else "",
        company_industry=company.industry if company else "",
        description=job.description,
        raw_content=job.raw_content or "",
    ).company_sector

    return PersonLeadOut(
        job_id=job.id,
        person_key=row.person_key or "",
        offers_count=row.offers_count,
        contact=contact_out(contact) if contact else None,
        email=email,
        phone=phone,
        linkedin_url=linkedin,
        company=company_out(company),
        job_title=job.title,
        job_url=job.url,
        job_location=job.location or "",
        lead_score=analysis.lead_score if analysis else None,
        company_class=sector,
        posted_date=job.posted_date or job.first_seen_at,
    )


@router.get("/persons", response_model=PersonLeadListOut)
async def list_person_leads(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    q: str | None = Query(None),
    min_score: int | None = Query(None, ge=0, le=100),
    tech_job_only: bool = Query(False),
    non_tech_company_only: bool = Query(False),
    has_email: bool | None = Query(None),
    source: str | None = Query(None),
    posted_days: int | None = Query(None, ge=0, le=365),
    min_employees: int | None = Query(None, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """Cadres uniques avec contact (une ligne par personne, depuis la base)."""
    rows, total = await fetch_person_leads(
        db,
        page=page,
        page_size=page_size,
        q=q,
        min_score=min_score,
        tech_job_only=tech_job_only,
        non_tech_company_only=non_tech_company_only,
        has_email=has_email,
        source=source,
        posted_days=posted_days,
        min_employees=min_employees,
    )
    return PersonLeadListOut(
        total=total,
        page=page,
        page_size=page_size,
        items=[_to_person_lead(r) for r in rows],
    )


@router.get("/persons/stats", response_model=PersonStatsOut)
async def person_leads_stats(
    q: str | None = Query(None),
    min_score: int | None = Query(None, ge=0, le=100),
    tech_job_only: bool = Query(False),
    non_tech_company_only: bool = Query(False),
    has_email: bool | None = Query(None),
    source: str | None = Query(None),
    posted_days: int | None = Query(None, ge=0, le=365),
    min_employees: int | None = Query(None, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """Statistiques globales des personnes avec contact."""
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
    result = await db.execute(
        base.options(
            selectinload(JobPost.company),
            selectinload(JobPost.contacts),
            selectinload(JobPost.analysis),
        ).order_by(order)
    )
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
    coords = person_lead_stats(rows)
    multi = sum(1 for r in rows if r.offers_count > 1)
    return PersonStatsOut(
        total_persons=len(rows),
        total_offers=len(jobs),
        multi_offer_persons=multi,
        with_email=coords["with_email"],
        with_phone=coords["with_phone"],
        with_linkedin=coords["with_linkedin"],
    )
