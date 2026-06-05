"""Tests scraper site web sans API."""

from services.website_contact_scraper import (
    extract_emails,
    extract_mailto_emails,
    is_valid_email,
    sanitize_contact_name,
    strip_html,
    _extract_executives_from_text,
    _format_linkedin_name,
    _guess_email_for_name,
    _shorten_executive_title,
)


def test_rejects_image_emails():
    assert not is_valid_email("logo-footer@2x.png")
    assert not is_valid_email("ASTEK-Logo-Footer-12_140x@2x.png")


def test_accepts_business_email():
    assert is_valid_email("contact@armorlux.com")
    assert "contact@armorlux.com" in extract_emails(
        "Écrivez-nous : contact@armorlux.com ou appelez-nous"
    )


def test_extract_executive_name_title():
    text = (
        "Notre équipe · Jean Dupont, Directeur Général · "
        "Marie Martin — Directrice des Ressources Humaines"
    )
    people = _extract_executives_from_text(text)
    names = {p[0] for p in people}
    assert "Jean Dupont" in names


def test_strip_html_removes_tags():
    html = "<p>Contact : <a href='mailto:rh@acme.fr'>rh@acme.fr</a></p>"
    plain = strip_html(html)
    assert "rh@acme.fr" in plain
    assert "<a" not in plain


def test_extract_mailto():
    html = '<a href="mailto:jean.dupont@acme.fr?subject=Hello">Email</a>'
    assert "jean.dupont@acme.fr" in extract_mailto_emails(html)


def test_guess_email_for_executive():
    emails = ["contact@acme.fr", "jean.dupont@acme.fr", "info@other.com"]
    assert _guess_email_for_name("Jean Dupont", emails) == "jean.dupont@acme.fr"


def test_format_linkedin_name_decodes_slug():
    assert _format_linkedin_name("b%C3%A9r%C3%A9nice-kouassi") == "Bérénice Kouassi"


def test_format_linkedin_name_strips_id_prefix():
    assert _format_linkedin_name("56b33651-alice-mathieu") == "Alice Mathieu"


def test_format_linkedin_name_strips_id_suffix():
    assert _format_linkedin_name("herve-collet-59907a66") == "Herve Collet"
    assert _format_linkedin_name("glenn-jarrad-323653") == "Glenn Jarrad"


def test_sanitize_contact_name_strips_id_prefix():
    assert sanitize_contact_name("56b33651 Alice Mathieu") == "Alice Mathieu"
    assert sanitize_contact_name("Alice Mathieu") == "Alice Mathieu"


def test_sanitize_contact_name_strips_id_suffix():
    assert sanitize_contact_name("Hervé Collet 59907a66") == "Hervé Collet"
    assert sanitize_contact_name("Glenn Jarrad 323653") == "Glenn Jarrad"
    assert sanitize_contact_name("Hervé Collet 59907a66 — Profil LinkedIn") == "Hervé Collet — Profil LinkedIn"


def test_shorten_executive_title():
    raw = (
        "Lavauzelle Co\n"
        "Founder and CEO Notre boussole : l'impact Depuis le premier sprint"
    )
    assert _shorten_executive_title(raw, "Lavauzelle Co") == "Founder and CEO"
