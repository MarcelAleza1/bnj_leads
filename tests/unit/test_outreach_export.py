"""Tests export CSV outreach."""

from types import SimpleNamespace

from services.outreach_export import (
    export_row_completeness,
    infer_persona,
    is_rich_export_job,
    split_first_last_name,
    split_phone_numbers,
)


def test_split_first_last_name():
    assert split_first_last_name("Alice Mathieu") == ("Alice", "Mathieu")
    assert split_first_last_name("Jean") == ("Jean", "")


def test_infer_persona():
    assert infer_persona("CEO & Founder") == "CEO"
    assert infer_persona("DRH — recrutement") == "HR"
    assert infer_persona("DSI / Directeur IT") == "IT"


def test_split_phone_numbers_mobile():
    fixed, mobile = split_phone_numbers("+32 476 12 34 56")
    assert mobile
    assert not fixed


def test_is_rich_export_job_requires_phone_and_email():
    contact = SimpleNamespace(
        full_name="Marie Martin",
        job_title="DRH",
        email="marie@acme.fr",
        phone="+33 1 23 45 67 89",
        linkedin_url="https://linkedin.com/in/marie",
        is_decision_maker=True,
    )
    company = SimpleNamespace(
        name="Acme",
        website="https://acme.fr",
        employee_count=120,
        industry="IT",
        description="Acme fondée en 2010.",
        city="Paris",
        linkedin_url="",
    )
    analysis = SimpleNamespace(summary="Poste senior.", lead_score=85, industry="IT")
    job = SimpleNamespace(
        contacts=[contact],
        company=company,
        analysis=analysis,
        title="Dev Python",
        description="Mission long terme.",
        location="Paris",
        remote_policy="",
    )
    assert is_rich_export_job(job)
    assert export_row_completeness(job, contact) >= 6

    job_no_phone = SimpleNamespace(
        contacts=[
            SimpleNamespace(
                full_name="Marie Martin",
                job_title="DRH",
                email="marie@acme.fr",
                phone="",
                linkedin_url="https://linkedin.com/in/marie",
            )
        ],
        company=company,
        analysis=analysis,
        title="Dev Python",
        description="Mission long terme.",
        location="Paris",
        remote_policy="",
    )
    assert not is_rich_export_job(job_no_phone)
