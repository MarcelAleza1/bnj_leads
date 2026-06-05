"""Tests synthèses intel."""

from services.intel_brief import (
    _fallback_company_brief,
    _fallback_job_brief,
    clean_display_text,
)


def test_clean_display_text_strips_web_research_dump():
    raw = (
        "=== Recherche web publique ===\n"
        'Requête: "MIGSO-PCUBED" entreprise\n'
        "• Qui sommes-nous? — MIGSO-PCUBED — Créée il y a plus de 30 ans, "
        "MIGSO-PCUBED a généré un chiffre d'affaires de 300M€ en 2024."
    )
    cleaned = clean_display_text(raw)
    assert "Requête:" not in cleaned
    assert "300M€" in cleaned


def test_clean_display_text_strips_rule_score():
    raw = "[Score rule-based 68/100] Poste tech identifié. Poste : Leader IT."
    assert clean_display_text(raw).startswith("Poste tech")


def test_fallback_job_brief():
    brief = _fallback_job_brief(
        "Leader IT / Responsable informatique",
        "Pilotage de l'équipe infra. Gestion des projets cloud.",
    )
    assert "Leader IT" in brief
    assert "Pilotage" in brief


def test_fallback_company_brief():
    brief = _fallback_company_brief(
        "MIGSO-PCUBED",
        mission="Cabinet de conseil en management de projet et PMO.",
    )
    assert "MIGSO-PCUBED" in brief or "management de projet" in brief
