import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger, Boolean, DateTime, ForeignKey, Integer, JSON, Numeric,
    String, Text, UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.constants import (
    CompanySize, EmploymentType, JobStatus, NotificationChannel,
    NotificationStatus, PriorityLevel, RecommendationStatus,
    SearchRunStatus, SourceCategory, SourceType,
)
from core.database import Base


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


# ─────────────────────────────────────────────────────────────────────────────
#  Source
# ─────────────────────────────────────────────────────────────────────────────

class Source(Base):
    __tablename__ = "sources"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    source_type: Mapped[str] = mapped_column(String(50), nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False)
    base_url: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    scraping_config: Mapped[dict] = mapped_column(JSON, default=dict)
    scrape_interval_hours: Mapped[int] = mapped_column(Integer, default=24)
    last_scraped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    job_posts: Mapped[list["JobPost"]] = relationship(back_populates="source")
    search_runs: Mapped[list["SearchRun"]] = relationship(back_populates="source")


# ─────────────────────────────────────────────────────────────────────────────
#  Company
# ─────────────────────────────────────────────────────────────────────────────

class Company(Base):
    __tablename__ = "companies"
    __table_args__ = (
        UniqueConstraint("normalized_name", name="uq_company_normalized_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(300), nullable=False)
    website: Mapped[str] = mapped_column(String(500), default="")
    linkedin_url: Mapped[str] = mapped_column(String(500), default="")
    domain: Mapped[str] = mapped_column(String(200), default="")

    employee_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    company_size: Mapped[str] = mapped_column(String(20), default=CompanySize.UNKNOWN)
    industry: Mapped[str] = mapped_column(String(200), default="")
    city: Mapped[str] = mapped_column(String(100), default="")
    region: Mapped[str] = mapped_column(String(100), default="")
    country: Mapped[str] = mapped_column(String(100), default="France")
    siret: Mapped[str] = mapped_column(String(20), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    intel_data: Mapped[dict] = mapped_column(JSON, default=dict)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    job_posts: Mapped[list["JobPost"]] = relationship(back_populates="company")
    contacts: Mapped[list["Contact"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )


# ─────────────────────────────────────────────────────────────────────────────
#  JobPost
# ─────────────────────────────────────────────────────────────────────────────

class JobPost(Base):
    __tablename__ = "job_posts"
    __table_args__ = (
        UniqueConstraint("source_id", "external_id", name="uq_job_post_source_external"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    external_id: Mapped[str] = mapped_column(String(500), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sources.id"), nullable=False)
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("companies.id", ondelete="SET NULL"), nullable=True
    )

    title: Mapped[str] = mapped_column(String(1000), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    employment_type: Mapped[str] = mapped_column(String(50), default=EmploymentType.OTHER)
    status: Mapped[str] = mapped_column(String(50), default=JobStatus.OPEN)

    location: Mapped[str] = mapped_column(String(300), default="")
    region: Mapped[str] = mapped_column(String(100), default="")
    remote_policy: Mapped[str] = mapped_column(String(100), default="")

    skills: Mapped[list] = mapped_column(JSON, default=list)
    seniority_level: Mapped[str] = mapped_column(String(100), default="")

    salary_min: Mapped[Decimal | None] = mapped_column(Numeric(15, 2), nullable=True)
    salary_max: Mapped[Decimal | None] = mapped_column(Numeric(15, 2), nullable=True)
    salary_currency: Mapped[str] = mapped_column(String(10), default="EUR")

    recruiter_name: Mapped[str] = mapped_column(String(200), default="")
    recruiter_title: Mapped[str] = mapped_column(String(200), default="")

    url: Mapped[str] = mapped_column(String(2000), nullable=False)
    raw_content: Mapped[str] = mapped_column(Text, default="")

    posted_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    application_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    is_processed: Mapped[bool] = mapped_column(Boolean, default=False)
    is_notified: Mapped[bool] = mapped_column(Boolean, default=False)

    source: Mapped["Source"] = relationship(back_populates="job_posts")
    company: Mapped["Company | None"] = relationship(back_populates="job_posts")
    analysis: Mapped["JobAnalysis | None"] = relationship(
        back_populates="job_post", uselist=False, cascade="all, delete-orphan"
    )
    contacts: Mapped[list["Contact"]] = relationship(
        back_populates="job_post", cascade="all, delete-orphan"
    )
    recommendations: Mapped[list["Recommendation"]] = relationship(
        back_populates="job_post", cascade="all, delete-orphan"
    )
    notification_logs: Mapped[list["NotificationLog"]] = relationship(
        back_populates="job_post", cascade="all, delete-orphan"
    )


# ─────────────────────────────────────────────────────────────────────────────
#  Contact
# ─────────────────────────────────────────────────────────────────────────────

class Contact(Base):
    __tablename__ = "contacts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    job_post_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("job_posts.id", ondelete="SET NULL"), nullable=True
    )

    full_name: Mapped[str] = mapped_column(String(200), default="")
    job_title: Mapped[str] = mapped_column(String(200), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    phone: Mapped[str] = mapped_column(String(50), default="")
    linkedin_url: Mapped[str] = mapped_column(String(500), default="")

    is_recruiter: Mapped[bool] = mapped_column(Boolean, default=False)
    is_decision_maker: Mapped[bool] = mapped_column(Boolean, default=False)
    confidence_score: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(50), default="OTHER")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    company: Mapped["Company"] = relationship(back_populates="contacts")
    job_post: Mapped["JobPost | None"] = relationship(back_populates="contacts")


# ─────────────────────────────────────────────────────────────────────────────
#  JobAnalysis
# ─────────────────────────────────────────────────────────────────────────────

class JobAnalysis(Base):
    __tablename__ = "job_analyses"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    job_post_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job_posts.id", ondelete="CASCADE"), unique=True, nullable=False
    )

    summary: Mapped[str] = mapped_column(Text, default="")
    key_skills: Mapped[list] = mapped_column(JSON, default=list)
    seniority_level: Mapped[str] = mapped_column(String(100), default="")
    company_size_estimate: Mapped[str] = mapped_column(String(20), default=CompanySize.UNKNOWN)
    decision_maker_titles: Mapped[list] = mapped_column(JSON, default=list)
    industry: Mapped[str] = mapped_column(String(200), default="")

    lead_score: Mapped[int] = mapped_column(Integer, default=0)
    priority_level: Mapped[str] = mapped_column(String(20), default=PriorityLevel.MEDIUM)
    outreach_tips: Mapped[str] = mapped_column(Text, default="")
    red_flags: Mapped[list] = mapped_column(JSON, default=list)

    analyzed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    model_used: Mapped[str] = mapped_column(String(100), default="")
    tokens_used: Mapped[int] = mapped_column(Integer, default=0)

    job_post: Mapped["JobPost"] = relationship(back_populates="analysis")


# ─────────────────────────────────────────────────────────────────────────────
#  SearchProfile — critères de veille (remplace Organization)
# ─────────────────────────────────────────────────────────────────────────────

class SearchProfile(Base):
    __tablename__ = "search_profiles"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")

    target_industries: Mapped[list] = mapped_column(JSON, default=list)
    target_company_sizes: Mapped[list] = mapped_column(JSON, default=list)
    target_job_titles: Mapped[list] = mapped_column(JSON, default=list)
    target_regions: Mapped[list] = mapped_column(JSON, default=list)

    contact_email: Mapped[str] = mapped_column(String(200), default="")
    website: Mapped[str] = mapped_column(String(500), default="")

    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    notify_on_match: Mapped[bool] = mapped_column(Boolean, default=False)
    notification_email: Mapped[str] = mapped_column(String(200), default="")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    recommendations: Mapped[list["Recommendation"]] = relationship(back_populates="search_profile")


# ─────────────────────────────────────────────────────────────────────────────
#  Recommendation
# ─────────────────────────────────────────────────────────────────────────────

class Recommendation(Base):
    __tablename__ = "recommendations"
    __table_args__ = (
        UniqueConstraint("job_post_id", "search_profile_id", name="uq_recommendation"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    job_post_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job_posts.id", ondelete="CASCADE"), nullable=False
    )
    search_profile_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("search_profiles.id", ondelete="CASCADE"), nullable=False
    )

    match_score: Mapped[int] = mapped_column(Integer, nullable=False)
    match_reasoning: Mapped[str] = mapped_column(Text, default="")
    matching_criteria: Mapped[list] = mapped_column(JSON, default=list)

    status: Mapped[str] = mapped_column(String(20), default=RecommendationStatus.PENDING)
    recommended_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    job_post: Mapped["JobPost"] = relationship(back_populates="recommendations")
    search_profile: Mapped["SearchProfile"] = relationship(back_populates="recommendations")


# ─────────────────────────────────────────────────────────────────────────────
#  SearchRun
# ─────────────────────────────────────────────────────────────────────────────

class SearchRun(Base):
    __tablename__ = "search_runs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sources.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default=SearchRunStatus.RUNNING)

    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Numeric(10, 2), nullable=True)

    jobs_found: Mapped[int] = mapped_column(Integer, default=0)
    new_jobs: Mapped[int] = mapped_column(Integer, default=0)
    contacts_found: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str] = mapped_column(Text, default="")

    source: Mapped["Source"] = relationship(back_populates="search_runs")


# ─────────────────────────────────────────────────────────────────────────────
#  NotificationLog
# ─────────────────────────────────────────────────────────────────────────────

class NotificationLog(Base):
    __tablename__ = "notification_logs"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    job_post_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job_posts.id", ondelete="CASCADE"), nullable=False
    )
    channel: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default=NotificationStatus.PENDING)
    recipient: Mapped[str] = mapped_column(String(200), default="")
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    job_post: Mapped["JobPost"] = relationship(back_populates="notification_logs")
