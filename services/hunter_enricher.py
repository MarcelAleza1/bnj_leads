"""Enrichissement email via Hunter.io pour contacts cadre existants."""

from __future__ import annotations

import asyncio
import re
from typing import Any

import httpx

from core.constants import ContactSource
from core.logging_config import get_logger
from core.models import Contact, JobPost
from services.apollo_client import score_contact_title
from services.contact_picker import pick_outreach_contact
from services.hunter_client import (
    domain_from_website,
    domain_search,
    email_finder,
    hunter_available,
)
from services.outreach_contact import consolidate_job_contacts, is_outreach_contact_model, is_valid_email
from services.website_contact_scraper import sanitize_contact_name

log = get_logger(__name__)

_HUNTER_SEM = asyncio.Semaphore(5)


def contact_needs_hunter(contact: Contact) -> bool:
    if not is_outreach_contact_model(contact):
        return False
    has_email = is_valid_email(getattr(contact, "email", "") or "")
    return not has_email


def _split_name(full_name: str) -> tuple[str, str]:
    clean = sanitize_contact_name((full_name or "").strip())
    if not clean or clean.lower().startswith("profil linkedin"):
        return "", ""
    parts = [p for p in clean.split() if p]
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], " ".join(parts[1:])


def _name_overlap(a: str, b: str) -> bool:
    pa = {p.lower() for p in sanitize_contact_name(a).split() if len(p) > 1}
    pb = {p.lower() for p in sanitize_contact_name(b).split() if len(p) > 1}
    return bool(pa & pb)


def _normalize_hit(data: dict[str, Any]) -> dict[str, str]:
    if not data:
        return {}
    first = (data.get("first_name") or "").strip()
    last = (data.get("last_name") or "").strip()
    full = f"{first} {last}".strip() or (data.get("name") or "").strip()
    email = (data.get("email") or data.get("value") or "").strip()
    return {
        "email": email,
        "phone": (data.get("phone_number") or "").strip(),
        "linkedin_url": (data.get("linkedin_url") or data.get("linkedin") or "").strip(),
        "full_name": full,
        "job_title": (data.get("position") or data.get("position_raw") or "").strip(),
        "score": str(data.get("score") or data.get("confidence") or ""),
    }


def _pick_domain_search_hit(
    emails: list[dict[str, Any]],
    *,
    contact: Contact,
) -> dict[str, str]:
    name = sanitize_contact_name(contact.full_name or "")
    title = (contact.job_title or "").strip()
    best: dict[str, Any] | None = None
    best_score = -1
    for entry in emails:
        entry_name = f"{entry.get('first_name', '')} {entry.get('last_name', '')}".strip()
        entry_title = (entry.get("position") or entry.get("position_raw") or "").strip()
        score = int(entry.get("confidence") or 0)
        score += score_contact_title(entry_title)
        if name and entry_name and _name_overlap(name, entry_name):
            score += 50
        elif name and entry_name:
            continue
        elif title and entry_title and score_contact_title(entry_title) >= 20:
            score += 15
        if score > best_score:
            best_score = score
            best = entry
    return _normalize_hit(best or {})


async def _hunter_lookup(
    http_client: httpx.AsyncClient,
    *,
    contact: Contact,
    company_name: str,
    domain: str,
) -> dict[str, str]:
    first, last = _split_name(contact.full_name or "")
    linkedin = (contact.linkedin_url or "").strip()

    if first or linkedin:
        hit = _normalize_hit(
            await email_finder(
                http_client,
                domain=domain,
                company=company_name,
                first_name=first,
                last_name=last,
                linkedin_url=linkedin,
            )
        )
        if hit.get("email"):
            return hit

    for seniority in ("executive", "senior", ""):
        emails = await domain_search(
            http_client,
            domain=domain,
            company=company_name,
            seniority=seniority,
            limit=15,
        )
        hit = _pick_domain_search_hit(emails, contact=contact)
        if hit.get("email"):
            return hit

    return {}


async def enrich_job_via_hunter(
    http_client: httpx.AsyncClient,
    job: JobPost,
    *,
    fields: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Enrichit l'email du contact outreach via Hunter."""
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
        "provider": "hunter",
    }
    if not hunter_available():
        result["message"] = "HUNTER_API_KEY non configurée"
        result["skipped"] = True
        return result

    job_contacts = list(job.contacts or [])
    consolidate_job_contacts(job_contacts)
    contact = pick_outreach_contact(job_contacts)
    if not contact:
        result["message"] = "Aucun contact cadre sur cette offre"
        result["skipped"] = True
        return result

    has_email = is_valid_email(contact.email or "")
    has_phone = bool((contact.phone or "").strip())
    needs_email = want_email and not has_email
    needs_phone = want_phone and not has_phone

    if not needs_email and not needs_phone:
        result["ok"] = True
        result["email"] = contact.email or ""
        result["phone"] = contact.phone or ""
        result["message"] = "Coordonnées déjà présentes"
        result["skipped"] = True
        return result

    if not needs_email and needs_phone:
        result["skipped"] = True
        result["message"] = "Hunter ne fournit pas le téléphone"
        result["email"] = contact.email or ""
        result["phone"] = contact.phone or ""
        return result

    company = job.company
    company_name = (company.name if company else "") or ""
    website = (company.website if company else "") or ""
    domain = domain_from_website(website)
    if not domain and company and getattr(company, "domain", ""):
        domain = (company.domain or "").strip()

    async with _HUNTER_SEM:
        hit = await _hunter_lookup(
            http_client,
            contact=contact,
            company_name=company_name,
            domain=domain,
        )

    if not hit.get("email"):
        result["message"] = "Aucun email Hunter pour ce contact"
        return result

    contact.email = hit["email"]
    result["email_added"] = True
    result["updated"] = True
    if hit.get("linkedin_url") and not (contact.linkedin_url or "").strip():
        contact.linkedin_url = hit["linkedin_url"]
    if hit.get("phone") and not (contact.phone or "").strip():
        contact.phone = hit["phone"]
        result["phone_added"] = True
    contact.source = ContactSource.HUNTER.value
    score = 75
    if hit.get("score"):
        try:
            score = max(score, min(int(re.sub(r"\D", "", hit["score"]) or 0), 99))
        except ValueError:
            pass
    contact.confidence_score = max(contact.confidence_score or 0, score)
    log.info(
        "hunter.enriched",
        job_id=str(job.id),
        name=(contact.full_name or "")[:40],
        email=contact.email,
    )
    result["ok"] = True
    result["email"] = contact.email
    result["phone"] = contact.phone or ""
    return result
