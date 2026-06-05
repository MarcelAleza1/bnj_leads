"""Tests déduplication par personne."""

from core.models import Contact, Company, JobPost
from services.outreach_person_dedup import dedupe_jobs_by_person, job_person_key


def _job(company: str, name: str, email: str = "", linkedin: str = "") -> JobPost:
    co = Company(name=company)
    c = Contact(
        full_name=name,
        job_title="Directeur IT",
        email=email,
        linkedin_url=linkedin,
        is_decision_maker=True,
    )
    job = JobPost(title="Dev", company=co, contacts=[c])
    return job


def test_job_person_key_same_person():
    j1 = _job("Safran", "Glenn Jarrad", linkedin="https://linkedin.com/in/glenn")
    j2 = _job("Safran", "Glenn Jarrad", linkedin="https://linkedin.com/in/glenn")
    assert job_person_key(j1) == job_person_key(j2)


def test_dedupe_keeps_first_only():
    j1 = _job("Safran", "Glenn Jarrad", linkedin="https://linkedin.com/in/glenn")
    j2 = _job("Safran", "Glenn Jarrad", linkedin="https://linkedin.com/in/glenn")
    j3 = _job("Airbus", "Marie Dupont", email="marie@airbus.com")
    out = dedupe_jobs_by_person([j1, j2, j3])
    assert len(out) == 2
    assert out[0] is j1
    assert out[1] is j3
