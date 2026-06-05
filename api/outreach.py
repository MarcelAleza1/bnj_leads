"""Endpoints outreach CRM — templates email / LinkedIn."""

from __future__ import annotations

import uuid
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from agents.lead_scorer import score_lead
from api.mappers import job_to_lead
from api.schemas import (
    CompanyAnalysisOut,
    CompanyPhaseOut,
    DecisionMakerIntelOut,
    KeyPersonIntelOut,
    LeadIntelOut,
    OutreachLeadListOut,
    OutreachLeadOut,
    OutreachStatsOut,
    OutreachTemplatesOut,
)
from core.config import settings
from core.constants import ContactSource, is_senior_executive_title
from core.database import get_db
from core.models import Contact, JobPost
from services.company_website_intel import augment_intel_with_web, fetch_company_intel
from services.decision_maker_intel import build_decision_maker_profiles
from services.contact_api_enricher import (
    apollo_kaspr_available,
    enrich_job_apollo_kaspr,
)
from services.contact_picker import pick_outreach_contact
from services.outreach_person_dedup import dedupe_jobs_by_person
from services.intel_brief import clean_display_text, generate_intel_briefs
from services.website_contact_scraper import discover_website
from services.outreach_filters import (
    build_outreach_query,
    matches_sector_filters,
    outreach_order,
)
from services.outreach_contact import (
    is_outreach_contact_model,
    is_valid_email,
    outreach_contact_exists,
    outreach_email_exists,
    outreach_phone_exists,
)
from services.outreach_export import build_outreach_csv, is_rich_export_job
from services.outreach_export_prep import prepare_jobs_for_export
from services.sample_leads_export import build_filtered_leads_xlsx
from services.outreach_templates import (
    build_outreach_templates,
    prepare_email_outreach,
    prepare_linkedin_outreach,
)

router = APIRouter(prefix="/api/v1/outreach", tags=["outreach"])


class OutreachPrepareRequest(BaseModel):
    custom_prompt: str = Field(default="", description="Contexte optionnel")


class ApolloEnrichOut(BaseModel):
    ok: bool = False
    email: str = ""
    phone: str = ""
    email_added: bool = False
    phone_added: bool = False
    message: str = ""
    provider: str = ""


def _company_class(job: JobPost) -> str:
    return score_lead(
        title=job.title,
        company_name=job.company.name if job.company else "",
        company_industry=job.company.industry if job.company else "",
        description=job.description,
        raw_content=job.raw_content or "",
    ).company_sector


def _to_outreach_lead(job: JobPost) -> OutreachLeadOut:
    base = job_to_lead(job)
    templates = build_outreach_templates(job)
    return OutreachLeadOut(
        **base.model_dump(),
        outreach_templates=OutreachTemplatesOut(**templates),
        company_class=_company_class(job),
    )


@router.get("/leads", response_model=OutreachLeadListOut)
async def list_outreach_leads(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    q: str | None = Query(None),
    min_score: int | None = Query(None, ge=0, le=100),
    tech_job_only: bool = Query(False),
    non_tech_company_only: bool = Query(False),
    has_contact: bool | None = Query(
        None,
        description="true = avec contact, false = sans contact, omis = tous",
    ),
    has_email: bool | None = Query(
        None,
        description="true = avec email cadre, false = sans email, omis = tous",
    ),
    source: str | None = Query(None, description="indeed_france ou linkedin_jobs"),
    posted_days: int | None = Query(
        None,
        ge=0,
        le=365,
        description="Filtre publication : 0=aujourd'hui, 3, 7 (semaine), etc.",
    ),
    min_employees: int | None = Query(
        None,
        ge=0,
        description="Effectif minimum entreprise (ex. 50 = PME 50+)",
    ),
    unique_person: bool = Query(
        False,
        description="true = une ligne par personne (même cadre sur plusieurs offres)",
    ),
    db: AsyncSession = Depends(get_db),
):
    base = build_outreach_query(
        min_score=min_score,
        source=source,
        q=q,
        has_contact=has_contact,
        has_email=has_email,
        posted_days=posted_days,
        min_employees=min_employees,
    )
    order = outreach_order(min_score)
    offset = (page - 1) * page_size
    post_filter = tech_job_only or non_tech_company_only

    load_opts = (
        selectinload(JobPost.company),
        selectinload(JobPost.contacts),
        selectinload(JobPost.analysis),
        selectinload(JobPost.source),
    )

    if post_filter or unique_person:
        result = await db.execute(base.options(*load_opts).order_by(order))
        filtered = [
            job
            for job in result.scalars().unique()
            if matches_sector_filters(
                job,
                tech_job_only=tech_job_only,
                non_tech_company_only=non_tech_company_only,
            )
        ]
        if unique_person:
            filtered = dedupe_jobs_by_person(filtered)
        total = len(filtered)
        jobs = filtered[offset : offset + page_size]
    else:
        count_result = await db.execute(select(func.count()).select_from(base.subquery()))
        total = count_result.scalar() or 0
        result = await db.execute(base.options(*load_opts).order_by(order).offset(offset).limit(page_size))
        jobs = list(result.scalars().unique())

    items = [_to_outreach_lead(job) for job in jobs]
    return OutreachLeadListOut(total=total, page=page, page_size=page_size, items=items)


@router.get("/export.csv")
async def export_outreach_csv(
    q: str | None = Query(None),
    min_score: int | None = Query(None, ge=0, le=100),
    tech_job_only: bool = Query(False),
    non_tech_company_only: bool = Query(False),
    has_email: bool | None = Query(None),
    source: str | None = Query(None),
    posted_days: int | None = Query(None, ge=0, le=365),
    min_employees: int | None = Query(None, ge=0),
    limit: int = Query(5000, ge=1, le=10000),
    enrich_apollo: bool = Query(True),
    parse_locations: bool = Query(True),
    rich_only: bool = Query(
        False,
        description="true = uniquement les leads très complets (téléphone + email + autres champs)",
    ),
    db: AsyncSession = Depends(get_db),
):
    """Export CSV des offres avec contact — Hunter + localisation IA + intel voir plus."""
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
    post_filter = tech_job_only or non_tech_company_only
    load_opts = (
        selectinload(JobPost.company),
        selectinload(JobPost.contacts),
        selectinload(JobPost.analysis),
    )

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
        ][:limit]
    else:
        result = await db.execute(
            base.options(*load_opts).order_by(order).limit(limit)
        )
        jobs = list(result.scalars().unique())

    async with httpx.AsyncClient(
        timeout=settings.scraper_request_timeout,
        follow_redirects=True,
        verify=settings.scraper_ssl_verify,
    ) as http_client:
        contexts = await prepare_jobs_for_export(
            jobs,
            db,
            http_client,
            enrich_apollo=enrich_apollo,
            parse_locations=parse_locations,
        )

    if rich_only:
        jobs = [job for job in jobs if is_rich_export_job(job)]
        job_ids = {job.id for job in jobs}
        contexts = {k: v for k, v in contexts.items() if k in job_ids}

    csv_text = build_outreach_csv(jobs, contexts=contexts)
    prefix = "outreach_complets" if rich_only else "outreach_contacts"
    filename = f"{prefix}_{len(jobs)}.csv"
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/export/sample.xlsx")
async def export_filtered_leads_xlsx(
    q: str | None = Query(None),
    min_score: int | None = Query(None, ge=0, le=100),
    tech_job_only: bool = Query(False),
    non_tech_company_only: bool = Query(False),
    has_contact: bool | None = Query(None),
    has_email: bool | None = Query(None),
    source: str | None = Query(None),
    posted_days: int | None = Query(None, ge=0, le=365),
    min_employees: int | None = Query(None, ge=0),
    unique_person: bool = Query(False),
    limit: int = Query(5000, ge=1, le=10000),
    db: AsyncSession = Depends(get_db),
):
    """Excel de toutes les offres après filtres (toutes pages du tableau)."""
    async with httpx.AsyncClient(
        timeout=settings.scraper_request_timeout,
        follow_redirects=True,
        verify=settings.scraper_ssl_verify,
    ) as http_client:
        content, count = await build_filtered_leads_xlsx(
            db,
            http_client,
            limit=limit,
            q=q,
            min_score=min_score,
            tech_job_only=tech_job_only,
            non_tech_company_only=non_tech_company_only,
            has_contact=has_contact,
            has_email=has_email,
            source=source,
            posted_days=posted_days,
            min_employees=min_employees,
            unique_person=unique_person,
        )
    if count == 0:
        raise HTTPException(
            status_code=404,
            detail="Aucune offre à exporter pour ces filtres.",
        )
    filename = f"outreach_filtres_{count}_offres.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/stats", response_model=OutreachStatsOut)
async def outreach_stats(
    q: str | None = Query(None),
    min_score: int | None = Query(None, ge=0, le=100),
    tech_job_only: bool = Query(False),
    non_tech_company_only: bool = Query(False),
    source: str | None = Query(None),
    posted_days: int | None = Query(None, ge=0, le=365),
    min_employees: int | None = Query(None, ge=0),
    db: AsyncSession = Depends(get_db),
):
    base = build_outreach_query(
        min_score=min_score,
        source=source,
        q=q,
        has_contact=None,
        has_email=None,
        posted_days=posted_days,
        min_employees=min_employees,
    )
    post_filter = tech_job_only or non_tech_company_only

    if post_filter:
        result = await db.execute(base.options(selectinload(JobPost.company)))
        jobs = [
            job
            for job in result.scalars().unique()
            if matches_sector_filters(
                job,
                tech_job_only=tech_job_only,
                non_tech_company_only=non_tech_company_only,
            )
        ]
        total = len(jobs)
        with_contact = sum(1 for job in jobs if any(is_outreach_contact_model(c) for c in job.contacts))
        with_email = sum(
            1
            for job in jobs
            if any(
                is_outreach_contact_model(c) and is_valid_email(getattr(c, "email", "") or "")
                for c in job.contacts
            )
        )
        with_phone = sum(
            1
            for job in jobs
            if any(
                is_outreach_contact_model(c) and bool((getattr(c, "phone", "") or "").strip())
                for c in job.contacts
            )
        )
    else:
        count_result = await db.execute(select(func.count()).select_from(base.subquery()))
        total = count_result.scalar() or 0
        with_q = base.where(outreach_contact_exists())
        wc_result = await db.execute(select(func.count()).select_from(with_q.subquery()))
        with_contact = wc_result.scalar() or 0
        with_e = base.where(outreach_email_exists())
        we_result = await db.execute(select(func.count()).select_from(with_e.subquery()))
        with_email = we_result.scalar() or 0
        with_p = base.where(outreach_phone_exists())
        wp_result = await db.execute(select(func.count()).select_from(with_p.subquery()))
        with_phone = wp_result.scalar() or 0

    return OutreachStatsOut(
        total=total,
        with_contact=with_contact,
        with_email=with_email,
        with_phone=with_phone,
    )


async def _load_job(job_id: uuid.UUID, db: AsyncSession) -> JobPost:
    result = await db.execute(
        select(JobPost)
        .where(JobPost.id == job_id)
        .options(
            selectinload(JobPost.company),
            selectinload(JobPost.contacts),
            selectinload(JobPost.analysis),
            selectinload(JobPost.source),
        )
    )
    job = result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job post not found")
    return job


@router.get("/leads/{job_id}/intel", response_model=LeadIntelOut)
async def get_lead_intel(job_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    """Scrape le site entreprise : mission + personnes clés (à la demande)."""
    job = await _load_job(job_id, db)
    company_name = job.company.name if job.company else ""
    website = (job.company.website if job.company else "") or ""

    async with httpx.AsyncClient(
        timeout=settings.scraper_request_timeout,
        follow_redirects=True,
        verify=settings.scraper_ssl_verify,
    ) as http_client:
        if not website and company_name:
            website, _ = await discover_website(http_client, company_name, "")

        intel = await fetch_company_intel(
            http_client,
            website,
            company_name=company_name,
        )
        if settings.web_research_enabled:
            intel = await augment_intel_with_web(http_client, intel, company_name)

        decision_makers = await build_decision_maker_profiles(
            key_people=intel.key_people,
            job_contacts=list(job.contacts),
            company_name=company_name,
            job_title=job.title,
            corpus=intel.corpus,
            page_emails=intel.page_emails,
            http_client=http_client,
        )

    if job.company:
        if intel.website and not job.company.website:
            job.company.website = intel.website
        if intel.mission_summary:
            job.company.description = clean_display_text(intel.mission_summary) or intel.mission_summary

        existing_names = {(c.full_name or "").lower() for c in job.contacts}
        existing_linkedin = {c.linkedin_url for c in job.contacts if c.linkedin_url}
        for person in intel.key_people:
            if person.full_name.lower() in existing_names:
                continue
            if person.linkedin_url and person.linkedin_url in existing_linkedin:
                continue
            db.add(
                Contact(
                    company_id=job.company_id,
                    job_post_id=job.id,
                    full_name=person.full_name,
                    job_title=person.job_title,
                    linkedin_url=person.linkedin_url or "",
                    is_decision_maker=is_senior_executive_title(person.job_title)
                    or person.job_title != "Profil LinkedIn",
                    is_recruiter=False,
                    confidence_score=60 if person.linkedin_url else 45,
                    source=ContactSource.COMPANY_WEBSITE.value,
                )
            )
        await db.commit()

    analysis = job.analysis
    profile = intel.profile
    if job.company:
        if not profile.employee_count and job.company.employee_count:
            profile.employee_count = job.company.employee_count
            if not profile.employee_count_label:
                profile.employee_count_label = f"~{job.company.employee_count:,} collaborateurs".replace(",", " ")
        if not profile.industry and job.company.industry:
            profile.industry = job.company.industry
        if not profile.headquarters and job.company.city:
            profile.headquarters = job.company.city

    company_analysis = CompanyAnalysisOut(
        employee_count=profile.employee_count,
        employee_count_label=profile.employee_count_label,
        founded_year=profile.founded_year,
        founded_label=profile.founded_label,
        industry=profile.industry or (analysis.industry if analysis else ""),
        sector=profile.sector,
        headquarters=profile.headquarters,
        clients=profile.clients,
        major_projects=profile.major_projects,
        leadership_team=profile.leadership_team,
        key_phases=[
            CompanyPhaseOut(year=p.year, title=p.title, description=p.description)
            for p in profile.key_phases
        ],
        key_facts=profile.key_facts,
        ai_narrative=profile.ai_narrative,
    )

    intel_narrative = profile.ai_narrative or clean_display_text(intel.mission_summary)

    job_brief, company_brief = await generate_intel_briefs(
        job_title=job.title,
        job_description=job.description or "",
        company_name=company_name,
        mission_summary=intel.mission_summary,
        about_excerpt=intel.about_excerpt,
        industry=profile.industry or (analysis.industry if analysis else ""),
        sector=profile.sector,
        ai_narrative=profile.ai_narrative,
        key_facts=profile.key_facts,
    )

    return LeadIntelOut(
        job_title=job.title,
        job_description=job.description or "",
        company_name=company_name,
        website=intel.website or website,
        mission_summary=clean_display_text(intel.mission_summary),
        about_excerpt=intel.about_excerpt,
        analysis_summary="",
        job_brief=job_brief,
        company_brief=company_brief,
        lead_score=analysis.lead_score if analysis else None,
        decision_maker_titles=(analysis.decision_maker_titles or []) if analysis else [],
        company_analysis=company_analysis,
        decision_makers=[
            DecisionMakerIntelOut(
                full_name=dm.full_name,
                job_title=dm.job_title,
                email=dm.email,
                linkedin_url=dm.linkedin_url,
                bio_summary=dm.bio_summary,
                preferences=dm.preferences,
                close_contacts=dm.close_contacts,
                network_mentions=dm.network_mentions,
                outreach_tip=dm.outreach_tip,
                readable_profile=dm.readable_profile,
                confidence=dm.confidence,
            )
            for dm in decision_makers
        ],
        key_people=[
            KeyPersonIntelOut(
                full_name=p.full_name,
                job_title=p.job_title,
                linkedin_url=p.linkedin_url,
            )
            for p in intel.key_people
        ],
        source_pages=intel.source_pages,
        web_sources=intel.web_sources,
        intel_narrative=intel_narrative,
    )


@router.post("/leads/{job_id}/email")
async def prepare_email(
    job_id: uuid.UUID,
    body: OutreachPrepareRequest | None = None,
    db: AsyncSession = Depends(get_db),
):
    job = await _load_job(job_id, db)
    return prepare_email_outreach(job, custom_prompt=body.custom_prompt if body else "")


@router.post("/leads/{job_id}/linkedin")
async def prepare_linkedin(
    job_id: uuid.UUID,
    body: OutreachPrepareRequest | None = None,
    db: AsyncSession = Depends(get_db),
):
    job = await _load_job(job_id, db)
    return prepare_linkedin_outreach(job, custom_prompt=body.custom_prompt if body else "")


@router.post("/leads/{job_id}/apollo", response_model=ApolloEnrichOut)
async def enrich_lead_apollo(
    job_id: uuid.UUID,
    field: Literal["email", "phone", "all"] = Query("all"),
    db: AsyncSession = Depends(get_db),
):
    """Enrichit email/téléphone via Apollo puis Kaspr (offre avec contact cadre existant)."""
    if not apollo_kaspr_available():
        raise HTTPException(
            status_code=400,
            detail="APOLLO_API_KEY or KASPER_API_KEY not configured",
        )

    job = await _load_job(job_id, db)
    if not pick_outreach_contact(list(job.contacts or [])):
        raise HTTPException(
            status_code=400,
            detail="Cette offre n'a pas encore de contact cadre — utilisez « Chercher contacts (site web) »",
        )
    fields = None if field == "all" else frozenset({field})

    async with httpx.AsyncClient(
        timeout=settings.scraper_request_timeout,
        follow_redirects=True,
        verify=settings.scraper_ssl_verify,
    ) as http_client:
        result = await enrich_job_apollo_kaspr(http_client, job, fields=fields)

    if result.get("updated"):
        await db.commit()

    return ApolloEnrichOut(
        ok=bool(result.get("ok") or result.get("updated")),
        email=result.get("email") or "",
        phone=result.get("phone") or "",
        email_added=bool(result.get("email_added")),
        phone_added=bool(result.get("phone_added")),
        message=result.get("message") or "",
        provider=result.get("provider") or "",
    )
