"""Integration tests for database operations."""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from core.constants import EmploymentType, JobStatus, SourceCategory, SourceType
from core.models import Company, JobPost, Source


@pytest.mark.asyncio
class TestDatabaseOperations:

    async def test_create_source(self, db_session):
        source = Source(
            id=uuid.uuid4(),
            name="Indeed France",
            slug="indeed_france",
            source_type=SourceType.NATIONAL.value,
            category=SourceCategory.JOB_BOARD.value,
            base_url="https://fr.indeed.com",
            is_active=True,
        )
        db_session.add(source)
        await db_session.flush()

        result = await db_session.execute(select(Source).where(Source.slug == "indeed_france"))
        fetched = result.scalar_one_or_none()
        assert fetched is not None
        assert fetched.name == "Indeed France"

    async def test_create_job_post_with_company(self, db_session, sample_source):
        db_session.add(sample_source)
        await db_session.flush()

        company = Company(
            id=uuid.uuid4(),
            name="Acme France",
            normalized_name="acme france",
            industry="Technologie",
            country="France",
        )
        db_session.add(company)
        await db_session.flush()

        job = JobPost(
            id=uuid.uuid4(),
            external_id="indeed_abc123",
            source_id=sample_source.id,
            company_id=company.id,
            title="Directeur Commercial H/F",
            url="https://fr.indeed.com/viewjob?jk=abc123",
            employment_type=EmploymentType.CDI.value,
            status=JobStatus.OPEN.value,
            location="Paris",
            skills=["Management", "B2B"],
        )
        db_session.add(job)
        await db_session.flush()

        result = await db_session.execute(
            select(JobPost).where(JobPost.external_id == "indeed_abc123")
        )
        fetched = result.scalar_one_or_none()
        assert fetched is not None
        assert fetched.title == "Directeur Commercial H/F"
        assert "Management" in fetched.skills

    async def test_duplicate_job_post_raises(self, db_session, sample_source):
        db_session.add(sample_source)
        await db_session.flush()

        job1 = JobPost(
            id=uuid.uuid4(),
            external_id="duplicate_001",
            source_id=sample_source.id,
            title="Job 1",
            url="https://example.com/1",
        )
        job2 = JobPost(
            id=uuid.uuid4(),
            external_id="duplicate_001",
            source_id=sample_source.id,
            title="Job 2",
            url="https://example.com/2",
        )
        db_session.add(job1)
        db_session.add(job2)

        with pytest.raises(IntegrityError):
            await db_session.flush()

    async def test_company_unique_normalized_name(self, db_session):
        c1 = Company(id=uuid.uuid4(), name="Acme", normalized_name="acme")
        c2 = Company(id=uuid.uuid4(), name="ACME SAS", normalized_name="acme")
        db_session.add(c1)
        db_session.add(c2)

        with pytest.raises(IntegrityError):
            await db_session.flush()
