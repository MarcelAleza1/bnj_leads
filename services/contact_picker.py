"""Sélection du meilleur contact cadre pour l'outreach."""

from __future__ import annotations

from core.models import Contact
from services.outreach_contact import is_enrichable_contact_model, is_outreach_contact_model
from services.phone_utils import is_be_fr_mobile_32_06_07, is_french_mobile_06_07


def _contact_score(contact: Contact) -> int:
    score = getattr(contact, "confidence_score", 0) or 0
    if getattr(contact, "email", ""):
        score += 50
    if getattr(contact, "linkedin_url", ""):
        score += 35
    if getattr(contact, "phone", ""):
        score += 10
        phone = getattr(contact, "phone", "") or ""
        if is_be_fr_mobile_32_06_07(phone):
            score += 25
        elif is_french_mobile_06_07(phone):
            score += 15
    if getattr(contact, "is_decision_maker", False):
        score += 25
    name = getattr(contact, "full_name", "") or ""
    if name.startswith("[À identifier]"):
        score -= 30
    return score


def pick_outreach_contact(contacts: list[Contact]) -> Contact | None:
    """Meilleur contact cadre avec coordonnées exploitables."""
    if not contacts:
        return None
    pool = [c for c in contacts if is_outreach_contact_model(c)]
    if not pool:
        return None
    return max(pool, key=_contact_score)


def pick_enrichable_contact(contacts: list[Contact]) -> Contact | None:
    """Meilleur contact cadre pour Apollo/Kaspr (nom + titre suffisent)."""
    if not contacts:
        return None
    pool = [c for c in contacts if is_enrichable_contact_model(c)]
    if not pool:
        return None
    return max(pool, key=_contact_score)


def sort_contacts_for_outreach(contacts: list[Contact]) -> list[Contact]:
    pool = [c for c in contacts if is_outreach_contact_model(c)]
    return sorted(pool or contacts, key=_contact_score, reverse=True)
