"""Tests liste personnes."""

from unittest.mock import MagicMock

from core.models import Contact, Company, JobPost
from services.person_leads import summarize_jobs_by_person


def _job(company: str, name: str, title: str = "Directeur IT") -> JobPost:
    co = Company(name=company)
    c = Contact(full_name=name, job_title=title, is_decision_maker=True, email="a@b.com")
    return JobPost(title="Dev", company=co, contacts=[c], url="https://example.com/j")


def test_summarize_counts_offers_per_person():
    j1 = _job("Safran", "Glenn Jarrad")
    j2 = _job("Safran", "Glenn Jarrad")
    j3 = _job("Airbus", "Marie Dupont")
    rows = summarize_jobs_by_person([j1, j2, j3])
    assert len(rows) == 2
    assert rows[0].offers_count == 2
    assert rows[1].offers_count == 1
