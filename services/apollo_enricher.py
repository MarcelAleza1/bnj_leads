"""Enrichissement email + téléphone via Apollo pour contacts existants."""

from __future__ import annotations

import asyncio
import re
from typing import Any

import httpx

from core.config import settings
from core.constants import ContactSource
from core.logging_config import get_logger
from core.models import Contact, JobPost
from services.apollo_client import (
    match_person,
    resolve_organization,
    reveal_person,
    score_contact_title,
    search_people,
)
from services.contact_picker import pick_enrichable_contact
from services.outreach_contact import is_enrichable_contact_model, is_valid_email
from services.phone_utils import pick_preferred_phone, prefer_mobile_in_field
from services.website_contact_scraper import sanitize_contact_name

log = get_logger(__name__)

_APOLLO_SEM = asyncio.Semaphore(5)


def apollo_available() -> bool:
    return bool(settings.apollo_api_key)


def contact_needs_apollo(contact: Contact) -> bool:
    if not is_enrichable_contact_model(contact):
        return False
    has_email = is_valid_email(getattr(contact, "email", "") or "")
    has_phone = bool((getattr(contact, "phone", "") or "").strip())
    return not has_email or not has_phone


def _domain_from_website(website: str) -> str:
    site = (website or "").strip().lower()
    if not site:
        return ""
    site = re.sub(r"^https?://", "", site)
    site = site.split("/")[0].strip()
    if site.startswith("www."):
        site = site[4:]
    return site


def _pick_phone(person: dict[str, Any]) -> str:
    numbers = person.get("phone_numbers") or []
    candidates: list[str] = []
    for entry in numbers:
        num = (entry.get("sanitized_number") or entry.get("raw_number") or "").strip()
        if num:
            candidates.append(num)
    fallback = (person.get("sanitized_phone") or person.get("mobile_phone") or "").strip()
    if fallback:
        candidates.append(fallback)
    return pick_preferred_phone(*candidates)


def _normalize_apollo_hit(data: dict[str, Any]) -> dict[str, str]:
    if not data:
        return {}
    phone = data.get("phone") or _pick_phone(data)
    return {
        "email": (data.get("email") or "").strip(),
        "phone": phone,
        "linkedin_url": (data.get("linkedin_url") or "").strip(),
        "full_name": (data.get("name") or "").strip(),
        "job_title": (data.get("title") or "").strip(),
    }


def _name_overlap(a: str, b: str) -> bool:
    pa = {p.lower() for p in sanitize_contact_name(a).split() if len(p) > 1}
    pb = {p.lower() for p in sanitize_contact_name(b).split() if len(p) > 1}
    return bool(pa & pb)


async def _apollo_lookup(
    http_client: httpx.AsyncClient,
    *,
    contact: Contact,
    company_name: str,
    domain: str,
    org_id: str,
) -> dict[str, str]:
    name = sanitize_contact_name(contact.full_name or "")
    linkedin = (contact.linkedin_url or "").strip()
    title = (contact.job_title or "").strip()

    if linkedin or (name and not name.lower().startswith("profil linkedin")):
        hit = _normalize_apollo_hit(
            await reveal_person(
                http_client,
                full_name=name,
                organization_name=company_name,
                domain=domain,
                linkedin_url=linkedin,
                title=title,
            )
        )
        if hit.get("email") or hit.get("phone"):
            return hit

    people = await search_people(
        http_client,
        company_name=company_name,
        domain=domain,
        org_id=org_id,
        titles=[title] if title else None,
    )
    best_id = ""
    best_score = -1
    for person in people:
        pname = person.get("name") or ""
        ptitle = person.get("title") or ""
        score = score_contact_title(ptitle)
        if name and _name_overlap(name, pname):
            score += 40
        elif name and pname:
            continue
        if score > best_score:
            best_score = score
            best_id = person.get("id") or ""

    if best_id:
        return _normalize_apollo_hit(await match_person(http_client, best_id))

    if people:
        first_id = people[0].get("id") or ""
        if first_id:
            return _normalize_apollo_hit(await match_person(http_client, first_id))

    return {}


async def enrich_job_via_apollo(
    http_client: httpx.AsyncClient,
    job: JobPost,
    *,
    fields: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Enrichit le meilleur contact outreach d'une offre. Retourne stats locales."""
    want_email = fields is None or "email" in fields
    want_phone = fields is None or "phone" in fields
    result = {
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
    if not apollo_available():
        result["message"] = "APOLLO_API_KEY non configurée"
        result["skipped"] = True
        return result

    contact = pick_enrichable_contact(list(job.contacts or []))
    if not contact:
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
    website = (company.website if company else "") or ""
    domain = _domain_from_website(website)

    async with _APOLLO_SEM:
        org = await resolve_organization(http_client, company_name, domain_hint=domain)
        domain = org.get("domain") or domain
        org_id = org.get("org_id") or ""
        hit = await _apollo_lookup(
            http_client,
            contact=contact,
            company_name=company_name,
            domain=domain,
            org_id=org_id,
        )

    if not hit:
        result["message"] = "Aucun résultat Apollo pour ce contact"
        return result

    if want_email and hit.get("email") and not is_valid_email(contact.email or ""):
        contact.email = hit["email"]
        result["email_added"] = True
        result["updated"] = True
    if want_phone and hit.get("phone"):
        best = pick_preferred_phone(contact.phone or "", hit["phone"])
        if best and best != (contact.phone or "").strip():
            contact.phone = best
            result["phone_added"] = True
            result["updated"] = True
    if hit.get("linkedin_url") and not (contact.linkedin_url or "").strip():
        contact.linkedin_url = hit["linkedin_url"]
        result["updated"] = True
    if result["updated"]:
        contact.source = ContactSource.APOLLO.value
        contact.confidence_score = max(contact.confidence_score or 0, 80)
        log.info(
            "apollo.enriched",
            job_id=str(job.id),
            name=contact.full_name[:40],
            email=bool(contact.email),
            phone=bool(contact.phone),
        )
    result["ok"] = bool(result["updated"] or has_email or has_phone)
    result["email"] = contact.email or ""
    result["phone"] = contact.phone or ""
    if not result["updated"] and not result["message"]:
        result["message"] = "Apollo n'a pas trouvé cette coordonnée"
    return result
