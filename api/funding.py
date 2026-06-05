"""API levées de fonds — endpoints dédiés (séparés de l'outreach)."""

from __future__ import annotations

import uuid

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from api.funding_schemas import (
    FundingDetailOut,
    FundingLeadListOut,
    FundingLeadOut,
    FundingResearchOut,
    FundingRoundOut,
    FundingStatsOut,
)
from core.config import settings
from core.database import get_db
from core.models import JobPost
from services.funding_export import build_funding_csv
from services.funding_intel import fetch_company_funding, rounds_from_intel_data
from services.outreach_filters import build_outreach_query, matches_sector_filters, outreach_order

router = APIRouter(prefix="/api/v1/funding", tags=["funding"])


def _intel(job: JobPost) -> dict:
    return (job.company.intel_data or {}) if job.company else {}


def _to_funding_lead(job: JobPost) -> FundingLeadOut:
    intel = _intel(job)
    rounds = rounds_from_intel_data(intel)
    return FundingLeadOut(
        job_id=job.id,
        job_title=job.title or "",
        company_name=job.company.name if job.company else "",
        company_website=job.company.website if job.company else "",
        location=job.location or "",
        lead_score=job.analysis.lead_score if job.analysis else None,
        funding_summary=str(intel.get("funding_summary") or ""),
        recent_funding=bool(intel.get("recent_funding")),
        last_funding_label=str(intel.get("last_funding_label") or ""),
        rounds_count=len(rounds),
        researched_at=str(intel.get("updated_at") or ""),
    )


def _to_funding_detail(job: JobPost) -> FundingDetailOut:
    intel = _intel(job)
    rounds = rounds_from_intel_data(intel)
    return FundingDetailOut(
        job_id=job.id,
        job_title=job.title or "",
        company_name=job.company.name if job.company else "",
        company_website=job.company.website if job.company else "",
        funding_summary=str(intel.get("funding_summary") or ""),
        recent_funding=bool(intel.get("recent_funding")),
        last_funding_label=str(intel.get("last_funding_label") or ""),
        rounds=[
            FundingRoundOut(
                year=r.year,
                round_type=r.round_type,
                amount=r.amount,
                investors=r.investors,
                source_url=r.source_url,
                notes=r.notes,
            )
            for r in rounds
        ],
        sources=list(intel.get("funding_sources") or []),
        researched_at=str(intel.get("updated_at") or ""),
    )


async def _load_job(job_id: uuid.UUID, db: AsyncSession) -> JobPost:
    result = await db.execute(
        select(JobPost)
        .where(JobPost.id == job_id)
        .options(
            selectinload(JobPost.company),
            selectinload(JobPost.analysis),
        )
    )
    job = result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job post not found")
    if not job.company:
        raise HTTPException(status_code=400, detail="Offre sans entreprise associée")
    return job


def _filter_funding_jobs(
    jobs: list[JobPost],
    *,
    recent_only: bool = False,
    has_data: bool | None = None,
) -> list[JobPost]:
    filtered: list[JobPost] = []
    for job in jobs:
        if not job.company:
            continue
        intel = _intel(job)
        rounds = intel.get("funding_rounds") or []
        if has_data is True and not rounds and not intel.get("funding_summary"):
            continue
        if has_data is False and (rounds or intel.get("funding_summary")):
            continue
        if recent_only and not intel.get("recent_funding"):
            continue
        filtered.append(job)
    return filtered


@router.get("/leads", response_model=FundingLeadListOut)
async def list_funding_leads(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    q: str | None = Query(None),
    recent_only: bool = Query(False),
    has_data: bool | None = Query(None),
    min_score: int | None = Query(None, ge=0, le=100),
    tech_job_only: bool = Query(False),
    non_tech_company_only: bool = Query(False),
    posted_days: int | None = Query(None, ge=0, le=365),
    db: AsyncSession = Depends(get_db),
):
    """Liste les entreprises/offres avec données de levée de fonds."""
    base = build_outreach_query(
        min_score=min_score,
        source=None,
        q=q,
        has_contact=None,
        has_email=None,
        posted_days=posted_days,
        min_employees=None,
    )
    order = outreach_order(min_score)
    load_opts = (
        selectinload(JobPost.company),
        selectinload(JobPost.analysis),
    )
    post_filter = tech_job_only or non_tech_company_only

    if post_filter:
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
    else:
        result = await db.execute(base.options(*load_opts).order_by(order))
        jobs = list(result.scalars().unique())

    filtered = _filter_funding_jobs(jobs, recent_only=recent_only, has_data=has_data)

    total = len(filtered)
    offset = (page - 1) * page_size
    page_jobs = filtered[offset : offset + page_size]
    return FundingLeadListOut(
        total=total,
        page=page,
        page_size=page_size,
        items=[_to_funding_lead(j) for j in page_jobs],
    )


@router.get("/stats", response_model=FundingStatsOut)
async def funding_stats(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(JobPost)
        .where(JobPost.company_id.isnot(None))
        .options(selectinload(JobPost.company))
        .limit(3000)
    )
    jobs = list(result.scalars().unique())
    with_data = 0
    with_recent = 0
    companies: set = set()
    for job in jobs:
        if not job.company:
            continue
        companies.add(job.company_id)
        intel = _intel(job)
        if intel.get("funding_rounds") or intel.get("funding_summary"):
            with_data += 1
        if intel.get("recent_funding"):
            with_recent += 1
    return FundingStatsOut(
        total_companies=len(companies),
        with_funding_data=with_data,
        with_recent_funding=with_recent,
    )


@router.get("/leads/{job_id}", response_model=FundingDetailOut)
async def get_funding_detail(job_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Données de levée persistées pour une offre."""
    job = await _load_job(job_id, db)
    return _to_funding_detail(job)


@router.post("/leads/{job_id}/research", response_model=FundingResearchOut)
async def research_funding(job_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Recherche web + IA des levées de fonds pour l'entreprise."""
    job = await _load_job(job_id, db)
    company_name = job.company.name if job.company else ""

    async with httpx.AsyncClient(
        timeout=settings.scraper_request_timeout,
        follow_redirects=True,
        verify=settings.scraper_ssl_verify,
    ) as http_client:
        funding_data = await fetch_company_funding(http_client, company_name)

    if not funding_data:
        return FundingResearchOut(
            ok=False,
            message="Aucune levée de fonds trouvée pour cette entreprise",
            detail=_to_funding_detail(job),
        )

    merged = dict(job.company.intel_data or {})
    merged.update(funding_data)
    job.company.intel_data = merged
    await db.commit()
    await db.refresh(job, attribute_names=["company"])

    return FundingResearchOut(
        ok=True,
        message="Levées de fonds mises à jour",
        detail=_to_funding_detail(job),
    )


@router.get("/export.csv")
async def export_funding_csv(
    q: str | None = Query(None),
    recent_only: bool = Query(False),
    has_data: bool | None = Query(None),
    min_score: int | None = Query(None, ge=0, le=100),
    tech_job_only: bool = Query(False),
    non_tech_company_only: bool = Query(False),
    posted_days: int | None = Query(None, ge=0, le=365),
    limit: int = Query(2000, ge=1, le=5000),
    db: AsyncSession = Depends(get_db),
):
    """Export CSV des levées de fonds."""
    base = build_outreach_query(
        min_score=min_score,
        source=None,
        q=q,
        has_contact=None,
        has_email=None,
        posted_days=posted_days,
        min_employees=None,
    )
    order = outreach_order(min_score)
    load_opts = (selectinload(JobPost.company), selectinload(JobPost.analysis))
    post_filter = tech_job_only or non_tech_company_only

    if post_filter:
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
    else:
        result = await db.execute(base.options(*load_opts).order_by(order))
        jobs = list(result.scalars().unique())

    filtered = _filter_funding_jobs(jobs, recent_only=recent_only, has_data=has_data)[:limit]
    csv_text = build_funding_csv(filtered)
    filename = f"funding_leads_{len(filtered)}.csv"
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
