"""Filtres partagés pour l'endpoint outreach."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload
from sqlalchemy.sql.selectable import Select

from agents.lead_scorer import score_lead
from core.constants import CompanySize
from core.models import Company, JobAnalysis, JobPost, Source
from services.outreach_contact import outreach_contact_exists, outreach_email_exists

PARIS = ZoneInfo("Europe/Paris")

COMPANY_SIZE_50_PLUS: tuple[str, ...] = (
    CompanySize.MEDIUM.value,
    CompanySize.LARGE.value,
    CompanySize.ENTERPRISE.value,
    CompanySize.CORPORATE.value,
)


def publication_cutoff(posted_days: int) -> datetime:
    """Début de fenêtre calendaire (Europe/Paris), converti en UTC."""
    now_paris = datetime.now(PARIS)
    if posted_days == 0:
        lower_paris = now_paris.replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        lower_paris = now_paris - timedelta(days=posted_days)
    return lower_paris.astimezone(timezone.utc)


def build_outreach_query(
    *,
    min_score: int | None,
    source: str | None,
    q: str | None,
    has_contact: bool | None,
    has_email: bool | None,
    posted_days: int | None,
    min_employees: int | None,
) -> Select:
    base = select(JobPost).options(
        selectinload(JobPost.company),
        selectinload(JobPost.contacts),
        selectinload(JobPost.analysis),
        selectinload(JobPost.source),
    )

    if min_score is not None:
        base = base.join(JobAnalysis, JobPost.id == JobAnalysis.job_post_id).where(
            JobAnalysis.lead_score >= min_score
        )

    if source:
        base = base.join(Source, JobPost.source_id == Source.id).where(Source.slug == source)

    company_joined = False
    if min_employees is not None or q:
        base = base.join(Company, JobPost.company_id == Company.id)
        company_joined = True

    if min_employees is not None:
        base = base.where(
            or_(
                Company.employee_count >= min_employees,
                (
                    Company.employee_count.is_(None)
                    & Company.company_size.in_(COMPANY_SIZE_50_PLUS)
                ),
            )
        )

    if q:
        if not company_joined:
            base = base.join(Company, JobPost.company_id == Company.id, isouter=True)
        like = f"%{q}%"
        base = base.where(
            JobPost.title.ilike(like)
            | JobPost.location.ilike(like)
            | Company.name.ilike(like)
        )

    if has_contact is True:
        base = base.where(outreach_contact_exists())
    elif has_contact is False:
        base = base.where(~outreach_contact_exists())

    if has_email is True:
        base = base.where(outreach_email_exists())
    elif has_email is False:
        base = base.where(~outreach_email_exists())

    if posted_days is not None:
        lower = publication_cutoff(posted_days)
        base = base.where(
            func.coalesce(JobPost.posted_date, JobPost.first_seen_at) >= lower
        )

    return base


def matches_sector_filters(
    job: JobPost,
    *,
    tech_job_only: bool,
    non_tech_company_only: bool,
) -> bool:
    if not tech_job_only and not non_tech_company_only:
        return True
    score = score_lead(
        title=job.title,
        company_name=job.company.name if job.company else "",
        company_industry=job.company.industry if job.company else "",
        description=job.description,
        raw_content=job.raw_content or "",
    )
    if tech_job_only and not score.is_tech_job:
        return False
    if non_tech_company_only and score.company_sector != "non_tech":
        return False
    return True


def outreach_order(min_score: int | None):
    if min_score is not None:
        return JobAnalysis.lead_score.desc()
    return JobPost.first_seen_at.desc()
