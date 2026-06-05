"""Tests contact picker."""

from core.constants import is_senior_executive_title
from services.contact_picker import pick_outreach_contact


class FakeContact:
    def __init__(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, k, v)


def test_is_senior_executive_title():
    assert is_senior_executive_title("Directeur Marketing")
    assert is_senior_executive_title("Head of Sales")
    assert not is_senior_executive_title("Stagiaire marketing")


def test_pick_prefers_email_senior():
    contacts = [
        FakeContact(
            full_name="Jean DG",
            job_title="Directeur Général",
            email="",
            linkedin_url="",
            phone="",
            is_decision_maker=True,
            is_recruiter=False,
            confidence_score=50,
        ),
        FakeContact(
            full_name="Marie Ops",
            job_title="Directrice des Opérations",
            email="marie@acme.fr",
            linkedin_url="",
            phone="",
            is_decision_maker=True,
            is_recruiter=False,
            confidence_score=60,
        ),
    ]
    best = pick_outreach_contact(contacts)
    assert best is not None
    assert best.full_name == "Marie Ops"


def test_pick_skips_placeholder_even_with_email():
    contacts = [
        FakeContact(
            full_name="[À identifier] — Acme",
            job_title="DRH",
            email="rh@acme.fr",
            linkedin_url="",
            phone="",
            is_decision_maker=True,
            is_recruiter=False,
            confidence_score=80,
        ),
    ]
    assert pick_outreach_contact(contacts) is None
