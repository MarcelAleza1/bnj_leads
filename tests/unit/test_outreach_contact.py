"""Tests critères contact outreach."""

from services.outreach_contact import (
    consolidate_job_contacts,
    is_enrichable_contact_model,
    is_outreach_contact,
    is_outreach_contact_model,
    is_valid_email,
    job_has_outreach_contact,
)


class FakeContact:
    def __init__(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, k, v)


def test_rejects_invalid_email():
    assert not is_valid_email("logo@2x.png")
    assert is_valid_email("marie@acme.fr")


def test_rejects_placeholder():
    assert not is_outreach_contact(
        full_name="[À identifier] — Acme",
        job_title="DRH",
        email="rh@acme.fr",
    )


def test_rejects_generic_contact_without_senior_title():
    assert not is_outreach_contact(
        full_name="Contact",
        job_title="Contact site web",
        email="info@studiometa.fr",
    )


def test_accepts_named_senior_with_email():
    assert is_outreach_contact(
        full_name="William Wasson",
        job_title="Director of Delivery",
        email="william@scalian.com",
        is_decision_maker=True,
    )


def test_enrichable_named_senior_without_coordinates():
    contact = FakeContact(
        full_name="Marie Martin",
        job_title="DRH",
        email="",
        linkedin_url="",
        phone="",
        is_decision_maker=True,
    )
    assert not is_outreach_contact_model(contact)
    assert is_enrichable_contact_model(contact)


def test_accepts_senior_title_with_linkedin_only():
    assert is_outreach_contact(
        full_name="Jean Dupont",
        job_title="Directeur Général",
        linkedin_url="https://linkedin.com/in/jean-dupont",
    )


def test_job_has_outreach_contact():
    contacts = [
        FakeContact(
            full_name="Contact",
            job_title="Site",
            email="info@test.fr",
            linkedin_url="",
            phone="",
            is_decision_maker=False,
        ),
        FakeContact(
            full_name="Marie Martin",
            job_title="DRH",
            email="marie@test.fr",
            linkedin_url="",
            phone="",
            is_decision_maker=True,
        ),
    ]
    assert job_has_outreach_contact(contacts)


def test_consolidate_generic_email_onto_senior():
    contacts = [
        FakeContact(
            full_name="Contact entreprise",
            job_title="Contact site web",
            email="hello@step.com",
            linkedin_url="",
            phone="",
            is_decision_maker=False,
        ),
        FakeContact(
            full_name="Donald Co",
            job_title="Founder",
            email="",
            linkedin_url="",
            phone="",
            is_decision_maker=True,
        ),
    ]
    assert consolidate_job_contacts(contacts)
    assert contacts[1].email == "hello@step.com"
    assert is_outreach_contact_model(contacts[1])
