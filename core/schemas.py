import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from core.constants import (
    CompanySize, ContactSource, EmploymentType, JobStatus,
    NotificationChannel, NotificationStatus, PriorityLevel,
    RecommendationStatus, SearchRunStatus, SourceCategory, SourceType,
)


class _Base(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


# ─────────────────────────────────────────────────────────────────────────────
#  Source
# ─────────────────────────────────────────────────────────────────────────────

class SourceCreate(_Base):
    name: str
    slug: str
    source_type: SourceType
    category: SourceCategory
    base_url: str
    description: str = ""
    is_active: bool = True
    scraping_config: dict = Field(default_factory=dict)
    scrape_interval_hours: int = 24


class SourceRead(SourceCreate):
    id: uuid.UUID
    last_scraped_at: datetime | None
    consecutive_failures: int
    created_at: datetime
    updated_at: datetime


# ─────────────────────────────────────────────────────────────────────────────
#  Company
# ─────────────────────────────────────────────────────────────────────────────

class CompanyCreate(_Base):
    name: str
    website: str = ""
    linkedin_url: str = ""
    domain: str = ""
    employee_count: int | None = None
    company_size: CompanySize = CompanySize.UNKNOWN
    industry: str = ""
    city: str = ""
    region: str = ""
    country: str = "France"
    siret: str = ""
    description: str = ""


class CompanyRead(CompanyCreate):
    id: uuid.UUID
    normalized_name: str
    created_at: datetime
    updated_at: datetime


# ─────────────────────────────────────────────────────────────────────────────
#  Contact
# ─────────────────────────────────────────────────────────────────────────────

class ContactCreate(_Base):
    company_id: uuid.UUID | None = None
    job_post_id: uuid.UUID | None = None
    full_name: str = ""
    job_title: str = ""
    email: str = ""
    phone: str = ""
    linkedin_url: str = ""
    is_recruiter: bool = False
    is_decision_maker: bool = False
    confidence_score: int = Field(default=0, ge=0, le=100)
    source: ContactSource = ContactSource.OTHER


class ContactRead(ContactCreate):
    id: uuid.UUID
    source: str = ""
    created_at: datetime
    updated_at: datetime


# ─────────────────────────────────────────────────────────────────────────────
#  JobPost
# ─────────────────────────────────────────────────────────────────────────────

class JobPostCreate(_Base):
    """Schema used by search agents to create new job posts."""
    external_id: str
    source_slug: str

    title: str
    description: str = ""
    company_name: str = ""
    employment_type: EmploymentType = EmploymentType.OTHER
    status: JobStatus = JobStatus.OPEN

    location: str = ""
    region: str = ""
    remote_policy: str = ""

    skills: list[str] = Field(default_factory=list)
    seniority_level: str = ""

    salary_min: Decimal | None = None
    salary_max: Decimal | None = None
    salary_currency: str = "EUR"

    recruiter_name: str = ""
    recruiter_title: str = ""

    url: str
    raw_content: str = ""

    posted_date: datetime | None = None
    application_deadline: datetime | None = None

    # Optional inline company data
    company_website: str = ""
    company_linkedin: str = ""
    company_size: CompanySize = CompanySize.UNKNOWN
    company_industry: str = ""
    company_siret: str = ""
    employee_count: int | None = None

    # Contacts discovered during scraping
    contacts: list[ContactCreate] = Field(default_factory=list)

    @field_validator("url")
    @classmethod
    def validate_url(cls, v: str) -> str:
        v = v.strip()
        if not v.startswith("http"):
            raise ValueError(f"URL must start with http: {v}")
        return v

    @field_validator("title")
    @classmethod
    def validate_title(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Title cannot be empty")
        return v.strip()


class JobPostRead(_Base):
    id: uuid.UUID
    external_id: str
    source_id: uuid.UUID
    company_id: uuid.UUID | None = None
    title: str
    description: str
    employment_type: str
    status: str
    location: str
    region: str
    remote_policy: str
    skills: list[str]
    seniority_level: str
    salary_min: Decimal | None
    salary_max: Decimal | None
    salary_currency: str
    recruiter_name: str
    recruiter_title: str
    url: str
    raw_content: str = ""
    posted_date: datetime | None
    application_deadline: datetime | None
    first_seen_at: datetime
    is_processed: bool
    is_notified: bool
    company: CompanyRead | None = None
    analysis: "JobAnalysisRead | None" = None
    contacts: list[ContactRead] = Field(default_factory=list)


# ─────────────────────────────────────────────────────────────────────────────
#  Analysis
# ─────────────────────────────────────────────────────────────────────────────

class JobAnalysisCreate(_Base):
    job_post_id: uuid.UUID
    summary: str
    key_skills: list[str] = Field(default_factory=list)
    seniority_level: str = ""
    company_size_estimate: CompanySize = CompanySize.UNKNOWN
    decision_maker_titles: list[str] = Field(default_factory=list)
    industry: str = ""
    lead_score: int = Field(ge=0, le=100)
    priority_level: PriorityLevel = PriorityLevel.MEDIUM
    outreach_tips: str = ""
    red_flags: list[str] = Field(default_factory=list)
    model_used: str = ""
    tokens_used: int = 0


class JobAnalysisRead(JobAnalysisCreate):
    id: uuid.UUID
    analyzed_at: datetime


# ─────────────────────────────────────────────────────────────────────────────
#  SearchProfile
# ─────────────────────────────────────────────────────────────────────────────

class SearchProfileCreate(_Base):
    name: str
    description: str = ""
    target_industries: list[str] = Field(default_factory=list)
    target_company_sizes: list[str] = Field(default_factory=list)
    target_job_titles: list[str] = Field(default_factory=list)
    target_regions: list[str] = Field(default_factory=list)
    contact_email: str = ""
    website: str = ""
    notify_on_match: bool = False
    notification_email: str = ""


class SearchProfileRead(SearchProfileCreate):
    id: uuid.UUID
    is_active: bool
    created_at: datetime
    updated_at: datetime


# ─────────────────────────────────────────────────────────────────────────────
#  Recommendation
# ─────────────────────────────────────────────────────────────────────────────

class RecommendationCreate(_Base):
    job_post_id: uuid.UUID
    search_profile_id: uuid.UUID
    match_score: int = Field(ge=0, le=100)
    match_reasoning: str
    matching_criteria: list[str] = Field(default_factory=list)


class RecommendationRead(RecommendationCreate):
    id: uuid.UUID
    status: str
    recommended_at: datetime
    notified_at: datetime | None


# ─────────────────────────────────────────────────────────────────────────────
#  SearchRun
# ─────────────────────────────────────────────────────────────────────────────

class SearchRunCreate(_Base):
    source_id: uuid.UUID


class SearchRunRead(SearchRunCreate):
    id: uuid.UUID
    status: str
    started_at: datetime
    completed_at: datetime | None
    duration_seconds: float | None
    jobs_found: int
    new_jobs: int
    contacts_found: int
    error_message: str


# ─────────────────────────────────────────────────────────────────────────────
#  Notification
# ─────────────────────────────────────────────────────────────────────────────

class NotificationPayload(_Base):
    """What the notifier sends for a single job lead."""
    job_post: JobPostRead
    analysis: JobAnalysisRead
    contacts: list[ContactRead] = Field(default_factory=list)
    recommendations: list["RecommendationWithProfile"] = Field(default_factory=list)


class RecommendationWithProfile(_Base):
    recommendation: RecommendationRead
    search_profile: SearchProfileRead


JobPostRead.model_rebuild()
NotificationPayload.model_rebuild()
