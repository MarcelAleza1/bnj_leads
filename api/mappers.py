"""Mappers SQLAlchemy → schémas API."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from agents.lead_scorer import score_lead
from api.schemas import AnalysisOut, CompanyOut, ContactOut, JobLeadOut
from core.models import Company, Contact, JobPost


def is_senior_contact(c: ContactOut) -> bool:
    from core.constants import is_senior_executive_title

    return c.is_decision_maker or is_senior_executive_title(c.job_title)


def contact_out(c: Contact | dict[str, Any], contact_id: uuid.UUID | None = None) -> ContactOut:
    if isinstance(c, dict):
        return ContactOut(
            id=contact_id,
            full_name=c.get("full_name") or c.get("name", ""),
            job_title=c.get("job_title") or c.get("title", ""),
            email=c.get("email", ""),
            phone=c.get("phone", ""),
            linkedin_url=c.get("linkedin_url") or c.get("linkedin", ""),
            is_recruiter=c.get("is_recruiter", False),
            is_decision_maker=c.get("is_decision_maker", False),
            confidence_score=c.get("confidence_score", 0),
            source=c.get("source", ""),
        )
    return ContactOut(
        id=c.id,
        full_name=c.full_name,
        job_title=c.job_title,
        email=c.email,
        phone=c.phone,
        linkedin_url=c.linkedin_url,
        is_recruiter=c.is_recruiter,
        is_decision_maker=c.is_decision_maker,
        confidence_score=c.confidence_score,
        source=c.source,
    )


def company_out(c: Company | dict[str, Any] | None) -> CompanyOut | None:
    if not c:
        return None
    if isinstance(c, dict):
        return CompanyOut(
            name=c.get("name", ""),
            website=c.get("website", ""),
            linkedin_url=c.get("linkedin_url", ""),
            domain=c.get("domain", ""),
            industry=c.get("industry", ""),
            employee_count=c.get("employee_count"),
        )
    return CompanyOut(
        id=c.id,
        name=c.name,
        website=c.website,
        linkedin_url=c.linkedin_url,
        domain=c.domain,
        company_size=c.company_size,
        industry=c.industry,
        city=c.city,
        region=c.region,
        country=c.country,
        employee_count=c.employee_count,
    )


def analysis_out(data: dict[str, Any] | None) -> AnalysisOut | None:
    if not data:
        return None
    return AnalysisOut(
        summary=data.get("summary", ""),
        key_skills=data.get("key_skills") or [],
        seniority_level=data.get("seniority_level", ""),
        company_size_estimate=data.get("company_size_estimate", ""),
        decision_maker_titles=data.get("decision_maker_titles") or [],
        industry=data.get("industry", ""),
        lead_score=data.get("lead_score", 0),
        priority_level=data.get("priority_level", ""),
        outreach_tips=data.get("outreach_tips", ""),
        red_flags=data.get("red_flags") or [],
        is_tech_job=data.get("is_tech_job", False),
        is_tech_company=data.get("is_tech_company", False),
        company_sector=data.get("company_sector", ""),
        score_reason=data.get("score_reason", ""),
    )


def analysis_from_model(job: JobPost) -> AnalysisOut | None:
    if not job.analysis:
        return None
    a = job.analysis
    score = score_lead(
        title=job.title,
        company_name=job.company.name if job.company else "",
        company_industry=job.company.industry if job.company else "",
        description=job.description,
        raw_content=job.raw_content or "",
    )
    return AnalysisOut(
        summary=a.summary,
        key_skills=a.key_skills or [],
        seniority_level=a.seniority_level,
        company_size_estimate=a.company_size_estimate,
        decision_maker_titles=a.decision_maker_titles or [],
        industry=a.industry,
        lead_score=a.lead_score,
        priority_level=a.priority_level,
        outreach_tips=a.outreach_tips,
        red_flags=a.red_flags or [],
        is_tech_job=score.is_tech_job,
        is_tech_company=score.is_tech_company,
        company_sector=score.company_sector,
        score_reason=score.score_reason,
    )


def lead_from_dict(raw: dict[str, Any]) -> JobLeadOut:
    contacts = [contact_out(c) for c in raw.get("contacts", [])]
    decision_makers = [contact_out(c) for c in raw.get("decision_makers", [])]
    recruiters = [contact_out(c) for c in raw.get("recruiters", [])]

    posted = raw.get("posted_date")
    posted_dt = None
    if posted:
        try:
            posted_dt = datetime.fromisoformat(posted)
        except (TypeError, ValueError):
            posted_dt = None

    salary_min = raw.get("salary_min")
    salary_max = raw.get("salary_max")

    return JobLeadOut(
        title=raw.get("title", ""),
        description=raw.get("description", ""),
        employment_type=raw.get("employment_type", ""),
        location=raw.get("location", ""),
        region=raw.get("region", ""),
        url=raw.get("url", ""),
        source=raw.get("source", ""),
        salary_min=Decimal(str(salary_min)) if salary_min is not None else None,
        salary_max=Decimal(str(salary_max)) if salary_max is not None else None,
        salary_currency=raw.get("salary_currency", "EUR"),
        recruiter_name=raw.get("recruiter_name", ""),
        recruiter_title=raw.get("recruiter_title", ""),
        posted_date=posted_dt,
        company=company_out(raw.get("company")),
        contacts=contacts,
        decision_makers=decision_makers or [c for c in contacts if c.is_decision_maker],
        recruiters=recruiters or [c for c in contacts if c.is_recruiter],
        analysis=analysis_out(raw.get("analysis")),
    )


from services.contact_picker import sort_contacts_for_outreach
from services.location_parser import format_location
from services.outreach_contact import consolidate_job_contacts


def job_to_lead(job: JobPost) -> JobLeadOut:
    raw_contacts = list(job.contacts or [])
    consolidate_job_contacts(raw_contacts)
    sorted_models = sort_contacts_for_outreach(raw_contacts)
    contacts = [contact_out(c) for c in sorted_models]
    decision_makers = [c for c in contacts if c.is_decision_maker or is_senior_contact(c)]
    if not decision_makers:
        decision_makers = [c for c in contacts if c.email or c.linkedin_url or c.phone]
    recruiters = [c for c in contacts if c.is_recruiter]
    source_slug = job.source.slug if job.source else ""

    return JobLeadOut(
        id=job.id,
        title=job.title,
        description=job.description,
        employment_type=job.employment_type,
        location=format_location(job.location or ""),
        region=job.region,
        url=job.url,
        source=source_slug,
        salary_min=job.salary_min,
        salary_max=job.salary_max,
        salary_currency=job.salary_currency,
        recruiter_name=job.recruiter_name,
        recruiter_title=job.recruiter_title,
        posted_date=job.posted_date,
        first_seen_at=job.first_seen_at,
        company=company_out(job.company),
        contacts=contacts,
        decision_makers=decision_makers,
        recruiters=recruiters,
        analysis=analysis_from_model(job),
    )
