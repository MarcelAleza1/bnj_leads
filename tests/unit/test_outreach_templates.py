"""Tests outreach template generation."""

from types import SimpleNamespace

from services.outreach_templates import build_outreach_templates, prepare_email_outreach


def test_build_email_template():
    contact = SimpleNamespace(
        full_name="Marie Dupont",
        email="marie@acme.fr",
        linkedin_url="",
        is_decision_maker=True,
        is_recruiter=False,
    )
    job = SimpleNamespace(
        title="Développeur Python",
        location="Paris",
        company=SimpleNamespace(name="Acme Retail"),
        contacts=[contact],
    )
    templates = build_outreach_templates(job)
    assert "Acme Retail" in templates["email_subject"]
    assert "Bonjour Marie" in templates["email_message"]

    result = prepare_email_outreach(job)
    assert result["deliveryStatus"] == "prepared"
    assert result["toEmail"] == "marie@acme.fr"
