"""Enrichissement contact — Apollo puis Kaspr (offres avec contact existant)."""

from __future__ import annotations

from typing import Any

import httpx

from core.models import JobPost
from services.apollo_enricher import (
    apollo_available,
    contact_needs_apollo,
    enrich_job_via_apollo,
)
from services.contact_picker import pick_enrichable_contact, pick_outreach_contact
from services.hunter_client import hunter_available
from services.hunter_enricher import enrich_job_via_hunter
from services.kaspr_client import kaspr_available
from services.kaspr_enricher import enrich_job_via_kaspr
from services.outreach_contact import is_valid_email


def apollo_kaspr_available() -> bool:
    return apollo_available() or kaspr_available()


def contact_api_available() -> bool:
    return hunter_available() or apollo_kaspr_available()


def contact_needs_api_enrich(contact) -> bool:
    return contact_needs_apollo(contact)


async def enrich_job_apollo_kaspr(
    http_client: httpx.AsyncClient,
    job: JobPost,
    *,
    fields: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Apollo en priorité, Kaspr si Apollo ne complète pas email/téléphone."""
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
        "provider": "",
    }

    if not apollo_kaspr_available():
        result["message"] = "Configurez APOLLO_API_KEY ou KASPER_API_KEY"
        result["skipped"] = True
        return result

    contact = pick_enrichable_contact(list(job.contacts or []))
    if not contact:
        result["message"] = "Aucun contact cadre sur cette offre"
        result["skipped"] = True
        return result

    providers: list[str] = []

    if apollo_available():
        apollo_result = await enrich_job_via_apollo(http_client, job, fields=fields)
        if apollo_result.get("updated"):
            providers.append("apollo")
        result.update(
            {
                "updated": apollo_result.get("updated") or result["updated"],
                "email_added": apollo_result.get("email_added") or result["email_added"],
                "phone_added": apollo_result.get("phone_added") or result["phone_added"],
                "email": apollo_result.get("email") or "",
                "phone": apollo_result.get("phone") or "",
                "message": apollo_result.get("message") or "",
                "skipped": apollo_result.get("skipped", False),
            }
        )

    contact = pick_enrichable_contact(list(job.contacts or []))
    if not contact:
        result["provider"] = "+".join(providers)
        return result

    still_needs = (want_email and not is_valid_email(contact.email or "")) or (
        want_phone and not (contact.phone or "").strip()
    )

    if still_needs and kaspr_available():
        kaspr_result = await enrich_job_via_kaspr(http_client, job, fields=fields)
        if kaspr_result.get("updated"):
            providers.append("kaspr")
        if kaspr_result.get("email_added"):
            result["email_added"] = True
            result["updated"] = True
        if kaspr_result.get("phone_added"):
            result["phone_added"] = True
            result["updated"] = True
        result["email"] = kaspr_result.get("email") or result["email"]
        result["phone"] = kaspr_result.get("phone") or result["phone"]
        if kaspr_result.get("message") and not result.get("updated"):
            result["message"] = kaspr_result["message"]
        elif kaspr_result.get("updated"):
            result["message"] = "Email/tél. complétés via Kaspr"

    if contact and is_valid_email(contact.email or ""):
        result["ok"] = True
    elif result.get("updated"):
        result["ok"] = True
    elif result.get("skipped"):
        result["ok"] = True

    if providers:
        result["provider"] = "+".join(providers)
    elif apollo_available() and not result.get("message"):
        result["message"] = "Apollo n'a pas trouvé de coordonnées"
    elif not kaspr_available() and not apollo_available():
        result["message"] = "Configurez APOLLO_API_KEY ou KASPER_API_KEY"

    return result


async def enrich_job_contact_api(
    http_client: httpx.AsyncClient,
    job: JobPost,
    *,
    fields: frozenset[str] | None = None,
    use_apollo_kaspr: bool = False,
) -> dict[str, Any]:
    """Par défaut Apollo+Kaspr ; Hunter si use_apollo_kaspr=False et clé Hunter."""
    if use_apollo_kaspr or not hunter_available():
        return await enrich_job_apollo_kaspr(http_client, job, fields=fields)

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
        "provider": "",
    }

    if want_email:
        result = await enrich_job_via_hunter(http_client, job, fields=fields)
        if result.get("updated"):
            result["provider"] = "hunter"
            contact = pick_outreach_contact(list(job.contacts or []))
            if (
                want_phone
                and contact
                and not (contact.phone or "").strip()
                and apollo_available()
            ):
                phone_result = await enrich_job_via_apollo(
                    http_client, job, fields=frozenset({"phone"})
                )
                if phone_result.get("phone_added"):
                    result["phone_added"] = True
                    result["phone"] = phone_result.get("phone") or ""
                    result["message"] = "Email (Hunter) + téléphone (Apollo)"
            return result
        if result.get("skipped") and not want_phone:
            return result

    if apollo_available() and (want_phone or want_email):
        apollo_result = await enrich_job_via_apollo(http_client, job, fields=fields)
        apollo_result["provider"] = "apollo"
        return apollo_result

    return await enrich_job_apollo_kaspr(http_client, job, fields=fields)
