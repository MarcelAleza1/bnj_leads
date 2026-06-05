"""Déduplication des offres par personne (même cadre, plusieurs postes)."""

from __future__ import annotations

from core.models import JobPost
from services.contact_picker import pick_outreach_contact
from services.outreach_contact import is_generic_name, is_placeholder_name
from services.website_contact_scraper import sanitize_contact_name


def job_person_key(job: JobPost) -> str | None:
    """Clé entreprise + personne (alignée sur le frontend companyPersonKey)."""
    company = (job.company.name if job.company else "").strip().lower()
    if not company:
        return None
    contact = pick_outreach_contact(list(job.contacts or []))
    if not contact:
        return None
    name = sanitize_contact_name(contact.full_name or "").strip().lower()
    if not name or is_placeholder_name(name) or is_generic_name(name):
        return None
    li = (contact.linkedin_url or "").strip().lower()
    em = (contact.email or "").strip().lower()
    fingerprint = li or em or name
    return f"{company}|{name}|{fingerprint}"


def dedupe_jobs_by_person(jobs: list[JobPost]) -> list[JobPost]:
    """Garde la première offre par personne (ordre d'entrée = tri score déjà appliqué)."""
    seen: set[str] = set()
    out: list[JobPost] = []
    for job in jobs:
        key = job_person_key(job)
        if not key:
            out.append(job)
            continue
        if key in seen:
            continue
        seen.add(key)
        out.append(job)
    return out
