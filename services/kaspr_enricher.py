"""Enrichissement email + téléphone via Kaspr (secours Apollo)."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from core.constants import ContactSource
from core.logging_config import get_logger
from core.models import JobPost
from services.contact_picker import pick_enrichable_contact
from services.kaspr_client import enrich_person, kaspr_available
from services.outreach_contact import is_outreach_contact_model, is_valid_email
from services.phone_utils import pick_preferred_phone
from services.website_contact_scraper import sanitize_contact_name

log = get_logger(__name__)

_KASPR_SEM = asyncio.Semaphore(3)


def _pick_email(data: dict[str, Any]) -> str:
    emails = data.get("emails") or []
    for entry in emails:
        if isinstance(entry, dict):
            email = (entry.get("email") or "").strip()
            if email and is_valid_email(email):
                return email
    direct = (data.get("email") or "").strip()
    return direct if is_valid_email(direct) else ""


def _pick_phone(data: dict[str, Any]) -> str:
    candidates: list[str] = []
    for entry in data.get("phones") or []:
        if isinstance(entry, dict):
            phone = (entry.get("phone") or entry.get("number") or "").strip()
            if phone:
                candidates.append(phone)
    direct = (data.get("phone") or data.get("mobilePhone") or "").strip()
    if direct:
        candidates.append(direct)
    return pick_preferred_phone(*candidates)


async def enrich_job_via_kaspr(
    http_client: httpx.AsyncClient,
    job: JobPost,
    *,
    fields: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Enrichit le contact outreach via Kaspr (LinkedIn prioritaire)."""
    want_email = fields is None or "email" in fields
    want_phone = fields is None or "phone" in fields
    result: dict[str, Any] = {
        "job_id": str(job.id),
        "ok": False,
        "updated": False,
        "email_added": False,
        "phone_added": False,
        "skipped": False,
        "email": "",
        "phone": "",
        "message": "",
    }

    if not kaspr_available():
        result["message"] = "KASPER_API_KEY non configurée"
        result["skipped"] = True
        return result

    contact = pick_enrichable_contact(list(job.contacts or []))
    if not contact or not is_outreach_contact_model(contact):
        result["message"] = "Aucun contact cadre sur cette offre"
        result["skipped"] = True
        return result

    has_email = is_valid_email(contact.email or "")
    has_phone = bool((contact.phone or "").strip())
    needs = (want_email and not has_email) or (want_phone and not has_phone)
    if not needs:
        result["ok"] = True
        result["email"] = contact.email or ""
        result["phone"] = contact.phone or ""
        result["message"] = "Coordonnées déjà présentes"
        result["skipped"] = True
        return result

    company = job.company
    company_name = (company.name if company else "") or ""
    linkedin = (contact.linkedin_url or "").strip()
    name = sanitize_contact_name(contact.full_name or "")

    if not linkedin and (not name or name.lower().startswith("profil linkedin")):
        result["message"] = "Kaspr nécessite un profil LinkedIn ou un nom complet"
        return result

    async with _KASPR_SEM:
        data = await enrich_person(
            http_client,
            linkedin_url=linkedin,
            full_name=name,
            company_name=company_name,
        )

    if not data:
        result["message"] = "Aucun résultat Kaspr pour ce contact"
        return result

    hit_email = _pick_email(data) if want_email else ""
    hit_phone = _pick_phone(data) if want_phone else ""

    if want_email and hit_email and not is_valid_email(contact.email or ""):
        contact.email = hit_email
        result["email_added"] = True
        result["updated"] = True
    if want_phone and hit_phone:
        best = pick_preferred_phone(contact.phone or "", hit_phone)
        if best and best != (contact.phone or "").strip():
            contact.phone = best
            result["phone_added"] = True
            result["updated"] = True

    if result["updated"]:
        contact.source = ContactSource.KASPR.value
        contact.confidence_score = max(contact.confidence_score or 0, 75)
        log.info(
            "kaspr.enriched",
            job_id=str(job.id),
            name=(contact.full_name or "")[:40],
            email=bool(contact.email),
            phone=bool(contact.phone),
        )

    result["ok"] = bool(result["updated"] or has_email or has_phone)
    result["email"] = contact.email or ""
    result["phone"] = contact.phone or ""
    if not result["updated"] and not result["message"]:
        result["message"] = "Kaspr n'a pas trouvé cette coordonnée"
    return result
