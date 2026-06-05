"""Schémas de réponse API REST."""

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class ContactOut(BaseModel):
    id: uuid.UUID | None = None
    full_name: str
    job_title: str
    email: str
    phone: str
    linkedin_url: str
    is_recruiter: bool
    is_decision_maker: bool
    confidence_score: int
    source: str


class CompanyOut(BaseModel):
    id: uuid.UUID | None = None
    name: str
    website: str = ""
    linkedin_url: str = ""
    domain: str = ""
    company_size: str = ""
    industry: str = ""
    city: str = ""
    region: str = ""
    country: str = "France"
    employee_count: int | None = None


class AnalysisOut(BaseModel):
    summary: str
    key_skills: list[str] = Field(default_factory=list)
    seniority_level: str = ""
    company_size_estimate: str = ""
    decision_maker_titles: list[str] = Field(default_factory=list)
    industry: str = ""
    lead_score: int = 0
    priority_level: str = ""
    outreach_tips: str = ""
    red_flags: list[str] = Field(default_factory=list)
    is_tech_job: bool = False
    is_tech_company: bool = False
    company_sector: str = ""
    score_reason: str = ""


class JobLeadOut(BaseModel):
    id: uuid.UUID | None = None
    title: str
    description: str = ""
    employment_type: str = ""
    location: str = ""
    region: str = ""
    url: str
    source: str = ""
    salary_min: Decimal | None = None
    salary_max: Decimal | None = None
    salary_currency: str = "EUR"
    recruiter_name: str = ""
    recruiter_title: str = ""
    posted_date: datetime | None = None
    first_seen_at: datetime | None = None
    company: CompanyOut | None = None
    contacts: list[ContactOut] = Field(default_factory=list)
    decision_makers: list[ContactOut] = Field(default_factory=list)
    recruiters: list[ContactOut] = Field(default_factory=list)
    analysis: AnalysisOut | None = None


class JobLeadListOut(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[JobLeadOut]


class OutreachTemplatesOut(BaseModel):
    email_subject: str
    email_message: str
    linkedin_message: str


class OutreachLeadOut(JobLeadOut):
    outreach_templates: OutreachTemplatesOut
    company_class: str = "unknown"


class OutreachLeadListOut(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[OutreachLeadOut]


class OutreachStatsOut(BaseModel):
    total: int
    with_contact: int
    with_email: int = 0
    with_phone: int = 0


class PersonLeadOut(BaseModel):
    job_id: uuid.UUID
    person_key: str = ""
    offers_count: int = 1
    contact: ContactOut | None = None
    email: str = ""
    phone: str = ""
    linkedin_url: str = ""
    company: CompanyOut | None = None
    job_title: str = ""
    job_url: str = ""
    job_location: str = ""
    lead_score: int | None = None
    company_class: str = "unknown"
    posted_date: datetime | None = None


class PersonLeadListOut(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[PersonLeadOut]


class PersonStatsOut(BaseModel):
    total_persons: int
    total_offers: int = 0
    multi_offer_persons: int = 0
    with_email: int = 0
    with_phone: int = 0
    with_linkedin: int = 0


class KeyPersonIntelOut(BaseModel):
    full_name: str
    job_title: str
    linkedin_url: str = ""


class CompanyPhaseOut(BaseModel):
    year: str = ""
    title: str = ""
    description: str = ""


class CompanyAnalysisOut(BaseModel):
    employee_count: int | None = None
    employee_count_label: str = ""
    founded_year: int | None = None
    founded_label: str = ""
    industry: str = ""
    sector: str = ""
    headquarters: str = ""
    clients: list[str] = Field(default_factory=list)
    major_projects: list[str] = Field(default_factory=list)
    leadership_team: list[str] = Field(default_factory=list)
    key_phases: list[CompanyPhaseOut] = Field(default_factory=list)
    key_facts: list[str] = Field(default_factory=list)
    ai_narrative: str = ""


class DecisionMakerIntelOut(BaseModel):
    full_name: str
    job_title: str = ""
    email: str = ""
    linkedin_url: str = ""
    bio_summary: str = ""
    preferences: list[str] = Field(default_factory=list)
    close_contacts: list[str] = Field(default_factory=list)
    network_mentions: list[str] = Field(default_factory=list)
    outreach_tip: str = ""
    readable_profile: str = ""
    confidence: int = 0


class LeadIntelOut(BaseModel):
    job_title: str
    job_description: str = ""
    company_name: str = ""
    website: str = ""
    mission_summary: str = ""
    about_excerpt: str = ""
    analysis_summary: str = ""
    job_brief: str = ""
    company_brief: str = ""
    lead_score: int | None = None
    decision_maker_titles: list[str] = Field(default_factory=list)
    company_analysis: CompanyAnalysisOut = Field(default_factory=CompanyAnalysisOut)
    decision_makers: list[DecisionMakerIntelOut] = Field(default_factory=list)
    key_people: list[KeyPersonIntelOut] = Field(default_factory=list)
    source_pages: list[str] = Field(default_factory=list)
    web_sources: list[str] = Field(default_factory=list)
    intel_narrative: str = ""


class SearchRequest(BaseModel):
    """Lance une recherche d'offres + décisionnaires."""

    source: str | None = Field(
        default=None,
        description="indeed_france ou linkedin_jobs (toutes les sources si omis)",
    )
    save: bool = Field(
        default=True,
        description=(
            "true (defaut) = sauvegarde en base SQLite. "
            "false = reponse immediate sans persistance."
        ),
    )


class SearchStatsOut(BaseModel):
    jobs_found: int = 0
    new_jobs: int = 0
    recruiters_found: int = 0
    decision_makers_found: int = 0
    emails_found: int = 0
    contacts_found: int = 0
    analyzed: int = 0
    sources_scanned: int = 0
    errors: int = 0


class SearchResponse(BaseModel):
    """Résultat d'une recherche synchrone via API."""

    saved: bool
    stats: SearchStatsOut
    leads: list[JobLeadOut]


class ScanRequest(BaseModel):
    source: str | None = Field(default=None, description="indeed_france ou linkedin_jobs")


class ScanStatusOut(BaseModel):
    status: str
    started_at: str | None = None
    completed_at: str | None = None
    stats: dict = Field(default_factory=dict)
    messages: list[str] = Field(default_factory=list)
    error: str | None = None
