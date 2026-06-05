"""Unit tests for Pydantic schemas validation."""

import pytest
from pydantic import ValidationError

from core.constants import EmploymentType
from core.schemas import JobPostCreate


class TestJobPostCreate:

    def test_valid_job_post(self):
        job = JobPostCreate(
            external_id="test-001",
            source_slug="indeed_france",
            title="Directeur Commercial H/F",
            company_name="Acme SAS",
            url="https://fr.indeed.com/viewjob?jk=001",
        )
        assert job.title == "Directeur Commercial H/F"
        assert job.employment_type == EmploymentType.OTHER
        assert job.salary_currency == "EUR"

    def test_url_must_start_with_http(self):
        with pytest.raises(ValidationError, match="URL must start with http"):
            JobPostCreate(
                external_id="test",
                source_slug="indeed_france",
                title="Test",
                url="ftp://invalid.com",
            )

    def test_title_cannot_be_empty(self):
        with pytest.raises(ValidationError, match="Title cannot be empty"):
            JobPostCreate(
                external_id="test",
                source_slug="indeed_france",
                title="   ",
                url="https://example.com",
            )

    def test_default_values(self):
        job = JobPostCreate(
            external_id="test",
            source_slug="linkedin_jobs",
            title="CEO H/F",
            url="https://linkedin.com/jobs/view/123",
        )
        assert job.skills == []
        assert job.contacts == []
        assert job.company_name == ""
