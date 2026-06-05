"""Tests enrichissement Hunter."""

from types import SimpleNamespace

from services.hunter_client import domain_from_website, linkedin_handle
from services.hunter_enricher import contact_needs_hunter, _split_name


def test_domain_from_website():
    assert domain_from_website("https://www.example.com/about") == "example.com"


def test_linkedin_handle():
    assert linkedin_handle("https://www.linkedin.com/in/jean-dupont/") == "jean-dupont"


def test_split_name():
    assert _split_name("Alice Martin") == ("Alice", "Martin")


def test_contact_needs_hunter_when_missing_email():
    c = SimpleNamespace(
        full_name="Bob Martin",
        job_title="Directeur IT",
        email="",
        phone="+33601020304",
        is_decision_maker=True,
    )
    assert contact_needs_hunter(c) is True
