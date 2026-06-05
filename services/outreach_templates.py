"""Génération de messages outreach email / LinkedIn (sans envoi automatique)."""

from __future__ import annotations

from typing import Any

from core.models import Contact, JobPost


from services.contact_picker import pick_outreach_contact, sort_contacts_for_outreach


def _primary_contact(contacts: list[Contact]) -> Contact | None:
    return pick_outreach_contact(contacts)


def _contact_greeting(contact: Contact | None) -> str:
    if not contact or not contact.full_name.strip():
        return "Bonjour"
    name = contact.full_name.strip()
    if name.startswith("[À identifier]"):
        return "Bonjour"
    parts = name.split()
    if len(parts) >= 2:
        return f"Bonjour {parts[0]}"
    return f"Bonjour {name}"


def build_email_message(
    job: JobPost,
    contact: Contact | None = None,
    *,
    custom_prompt: str = "",
) -> tuple[str, str]:
    contact = contact or _primary_contact(list(job.contacts or []))
    greeting = _contact_greeting(contact)
    company = job.company.name if job.company else "votre entreprise"
    title = job.title or "un poste clé"
    location = f" en {job.location}" if job.location else ""

    subject = f"Suite à votre recrutement chez {company}"
    base = f"""{greeting},

J'ai vu que {company} recrute {title}{location}. Nous aidons les équipes à accélérer la qualification et le suivi des profils tech.

Si vous le souhaitez, je peux vous partager un exemple concret en 15 minutes cette semaine.

Bien à vous,"""

    if custom_prompt.strip():
        base = f"{base}\n\nContexte : {custom_prompt.strip()}"
    return subject, base


def build_linkedin_message(
    job: JobPost,
    contact: Contact | None = None,
    *,
    custom_prompt: str = "",
) -> str:
    contact = contact or _primary_contact(list(job.contacts or []))
    greeting = _contact_greeting(contact)
    company = job.company.name if job.company else "votre entreprise"
    title = job.title or "un poste clé"
    suffix = f" ({custom_prompt.strip()})" if custom_prompt.strip() else ""
    return (
        f"{greeting}, j'ai vu que {company} recrute {title}. "
        f"J'ai une approche simple pour accélérer la qualification des profils tech. "
        f"Ouvert à un échange rapide ?{suffix}"
    )


def build_outreach_templates(job: JobPost) -> dict[str, str]:
    contact = _primary_contact(list(job.contacts or []))
    subject, email_message = build_email_message(job, contact)
    linkedin_message = build_linkedin_message(job, contact)
    return {
        "email_subject": subject,
        "email_message": email_message,
        "linkedin_message": linkedin_message,
    }


def prepare_email_outreach(
    job: JobPost,
    *,
    custom_prompt: str = "",
) -> dict[str, Any]:
    contact = _primary_contact(list(job.contacts or []))
    subject, message = build_email_message(job, contact, custom_prompt=custom_prompt)
    to_email = contact.email if contact and contact.email else None
    return {
        "ok": True,
        "channel": "email",
        "deliveryStatus": "prepared" if to_email else "failed",
        "subject": subject,
        "message": message,
        "toEmail": to_email,
    }


def prepare_linkedin_outreach(
    job: JobPost,
    *,
    custom_prompt: str = "",
) -> dict[str, Any]:
    contact = _primary_contact(list(job.contacts or []))
    message = build_linkedin_message(job, contact, custom_prompt=custom_prompt)
    to_linkedin = contact.linkedin_url if contact and contact.linkedin_url else None
    return {
        "ok": True,
        "channel": "linkedin",
        "deliveryStatus": "prepared" if to_linkedin else "failed",
        "message": message,
        "toLinkedinUrl": to_linkedin,
    }
