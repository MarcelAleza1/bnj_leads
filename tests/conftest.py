"""
Shared pytest fixtures for all tests.
"""

import asyncio
import uuid
from datetime import datetime, timezone
from typing import AsyncGenerator

import pytest
import pytest_asyncio
from sqlalchemy.dialects import sqlite as sqlite_dialect
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from unittest.mock import AsyncMock, MagicMock, patch

sqlite_dialect.base.SQLiteTypeCompiler.visit_JSONB = (
    sqlite_dialect.base.SQLiteTypeCompiler.visit_JSON
)

from core.constants import (
    CompanySize, EmploymentType, JobStatus, PriorityLevel,
    SourceCategory, SourceType,
)
from core.database import Base
from core.models import Company, JobPost, SearchProfile, Source
from core.schemas import JobAnalysisRead, JobPostCreate, JobPostRead, SearchProfileRead

TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(scope="function")
async def db_engine():
    engine = create_async_engine(TEST_DATABASE_URL, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture(scope="function")
async def db_session(db_engine) -> AsyncGenerator[AsyncSession, None]:
    session_factory = async_sessionmaker(db_engine, expire_on_commit=False)
    async with session_factory() as session:
        yield session


@pytest.fixture
def sample_source() -> Source:
    return Source(
        id=uuid.uuid4(),
        name="Indeed France Test",
        slug="indeed_france",
        source_type=SourceType.NATIONAL.value,
        category=SourceCategory.JOB_BOARD.value,
        base_url="https://fr.indeed.com",
        is_active=True,
    )


@pytest.fixture
def sample_company() -> Company:
    return Company(
        id=uuid.uuid4(),
        name="Acme France SAS",
        normalized_name="acme france sas",
        website="https://acme.fr",
        domain="acme.fr",
        company_size=CompanySize.MEDIUM.value,
        industry="Technologie",
        city="Paris",
        region="Île-de-France",
        country="France",
    )


@pytest.fixture
def sample_job_post(sample_company) -> JobPostRead:
    from core.schemas import CompanyRead
    return JobPostRead(
        id=uuid.uuid4(),
        external_id="indeed_test_001",
        source_id=uuid.uuid4(),
        company_id=sample_company.id,
        title="Directeur Commercial H/F",
        description="Nous recherchons un Directeur Commercial pour piloter notre équipe B2B.",
        employment_type=EmploymentType.CDI.value,
        status=JobStatus.OPEN.value,
        location="Paris, Île-de-France",
        region="Île-de-France",
        remote_policy="",
        skills=["Management", "B2B", "Négociation"],
        seniority_level="Directeur",
        salary_min=None,
        salary_max=None,
        salary_currency="EUR",
        recruiter_name="Marie Dupont",
        recruiter_title="DRH",
        url="https://fr.indeed.com/viewjob?jk=test001",
        raw_content="Directeur Commercial — Acme France",
        posted_date=datetime.now(timezone.utc),
        application_deadline=None,
        first_seen_at=datetime.now(timezone.utc),
        is_processed=False,
        is_notified=False,
        company=CompanyRead(
            id=sample_company.id,
            name=sample_company.name,
            normalized_name=sample_company.normalized_name,
            website=sample_company.website,
            domain=sample_company.domain,
            company_size=CompanySize.MEDIUM,
            industry=sample_company.industry,
            city=sample_company.city,
            region=sample_company.region,
            country=sample_company.country,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        ),
    )


@pytest.fixture
def sample_analysis(sample_job_post) -> JobAnalysisRead:
    return JobAnalysisRead(
        id=uuid.uuid4(),
        job_post_id=sample_job_post.id,
        summary="Poste de direction commerciale dans une ETI tech parisienne.",
        key_skills=["Management", "B2B"],
        seniority_level="Directeur",
        company_size_estimate=CompanySize.MEDIUM,
        decision_maker_titles=["Directeur Général", "DRH"],
        industry="Technologie",
        lead_score=82,
        priority_level=PriorityLevel.HIGH,
        outreach_tips="Contacter le DRH en mentionnant le recrutement en cours.",
        red_flags=[],
        analyzed_at=datetime.now(timezone.utc),
        model_used="anthropic/claude-sonnet-4-6",
        tokens_used=1800,
    )


@pytest.fixture
def sample_search_profile() -> SearchProfileRead:
    return SearchProfileRead(
        id=uuid.uuid4(),
        name="Veille Direction France",
        description="Postes direction en France",
        target_industries=["Technologie", "Conseil & Services B2B"],
        target_company_sizes=["51-200", "201-500"],
        target_job_titles=["Directeur Commercial", "CEO", "DRH"],
        target_regions=["Île-de-France"],
        is_active=True,
        notify_on_match=True,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )


@pytest.fixture
def sample_job_post_create() -> JobPostCreate:
    return JobPostCreate(
        external_id="indeed_test_123",
        source_slug="indeed_france",
        title="Directeur RH H/F",
        description="Poste de direction RH.",
        company_name="Test Corp",
        location="Lyon, France",
        url="https://fr.indeed.com/viewjob?jk=123",
    )


def _make_litellm_response(arguments: dict, prompt_tokens: int = 1000, completion_tokens: int = 500):
    import json
    mock_tool_call = MagicMock()
    mock_tool_call.function.arguments = json.dumps(arguments)
    mock_choice = MagicMock()
    mock_choice.message.tool_calls = [mock_tool_call]
    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    mock_response.usage.prompt_tokens = prompt_tokens
    mock_response.usage.completion_tokens = completion_tokens
    mock_response.model = "anthropic/claude-sonnet-4-6"
    return mock_response


@pytest.fixture
def mock_llm_analysis():
    response = _make_litellm_response({
        "summary": "Lead test.",
        "key_skills": ["Management"],
        "seniority_level": "Directeur",
        "company_size_estimate": "51-200",
        "decision_maker_titles": ["DRH", "Directeur Général"],
        "industry": "Technologie",
        "lead_score": 80,
        "priority_level": "HIGH",
        "outreach_tips": "Contacter le DRH.",
        "red_flags": [],
    })
    with patch("litellm.acompletion", new_callable=AsyncMock, return_value=response), patch(
        "groq.AsyncGroq"
    ) as mock_groq:
        groq_client = AsyncMock()
        groq_client.chat.completions.create = AsyncMock(return_value=response)
        mock_groq.return_value = groq_client
        yield mock


@pytest.fixture
def mock_llm_recommendation(sample_search_profile):
    response = _make_litellm_response({
        "recommendations": [{
            "profile_name": sample_search_profile.name,
            "match_score": 88,
            "match_reasoning": "Correspondance sectorielle forte.",
            "matching_criteria": ["Technologie", "Directeur"],
        }]
    })
    with patch("litellm.acompletion", new_callable=AsyncMock, return_value=response), patch(
        "groq.AsyncGroq"
    ) as mock_groq:
        groq_client = AsyncMock()
        groq_client.chat.completions.create = AsyncMock(return_value=response)
        mock_groq.return_value = groq_client
        yield mock
