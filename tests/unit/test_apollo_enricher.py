"""Tests enrichissement Apollo."""

from types import SimpleNamespace

from services.apollo_enricher import contact_needs_apollo, _domain_from_website


def test_contact_needs_apollo_when_missing_email():
    c = SimpleNamespace(
        full_name="Jean Dupont",
        job_title="DSI",
        email="",
        phone="+33601020304",
        linkedin_url="https://linkedin.com/in/jean",
        is_decision_maker=True,
    )
    assert contact_needs_apollo(c) is True


def test_contact_needs_apollo_when_complete():
    c = SimpleNamespace(
        full_name="Jean Dupont",
        job_title="DSI",
        email="jean@acme.fr",
        phone="+33601020304",
        linkedin_url="",
        is_decision_maker=True,
    )
    assert contact_needs_apollo(c) is False


def test_domain_from_website():
    assert _domain_from_website("https://www.acme.com/about") == "acme.com"
