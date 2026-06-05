"""Critères partagés : qu'est-ce qu'un contact outreach exploitable ?"""

from __future__ import annotations

from sqlalchemy import and_, exists, or_
from sqlalchemy.sql import ColumnElement

from core.constants import is_senior_executive_title
from core.models import Contact, JobPost
from services.phone_utils import is_french_mobile_06_07, pick_preferred_phone

_INVALID_EMAIL_SUFFIXES = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".webp",
    ".css",
    ".js",
)
_GENERIC_NAMES = frozenset(
    {
        "contact",
        "contact entreprise",
        "contact site web",
        "standard entreprise",
        "téléphone général",
        "telephone general",
        "profil linkedin",
        "profil linkedin (site web)",
    }
)


def is_valid_email(email: str | None) -> bool:
    if not email or "@" not in email:
        return False
    lower = email.strip().lower()
    if any(lower.endswith(s) for s in _INVALID_EMAIL_SUFFIXES):
        return False
    local, _, domain = lower.partition("@")
    return len(local) >= 1 and "." in domain and len(domain) >= 4


def is_placeholder_name(name: str | None) -> bool:
    return bool(name and name.strip().startswith("[À identifier]"))


def is_generic_name(name: str | None) -> bool:
    if not name:
        return True
    cleaned = name.strip().lower()
    if cleaned in _GENERIC_NAMES:
        return True
    return cleaned.startswith(("contact ", "standard "))


def has_coordinates(*, email: str = "", linkedin_url: str = "", phone: str = "") -> bool:
    return bool(
        (email and is_valid_email(email))
        or (linkedin_url and linkedin_url.strip())
        or (phone and phone.strip())
    )


def is_outreach_contact(
    *,
    full_name: str = "",
    job_title: str = "",
    email: str = "",
    linkedin_url: str = "",
    phone: str = "",
    is_decision_maker: bool = False,
) -> bool:
    """
    Contact cadre exploitable : coordonnées valides + nom réel ou titre cadre.
    """
    name = (full_name or "").strip()
    title = (job_title or "").strip()

    if is_placeholder_name(name):
        return False
    if is_generic_name(name):
        return False
    if not has_coordinates(email=email, linkedin_url=linkedin_url, phone=phone):
        return False
    if is_decision_maker or is_senior_executive_title(title):
        return True
    if len(name.split()) >= 2:
        return True
    return bool(name and len(name) >= 3 and name[0].isupper())


def is_outreach_contact_model(contact) -> bool:
    return is_outreach_contact(
        full_name=getattr(contact, "full_name", "") or "",
        job_title=getattr(contact, "job_title", "") or "",
        email=getattr(contact, "email", "") or "",
        linkedin_url=getattr(contact, "linkedin_url", "") or "",
        phone=getattr(contact, "phone", "") or "",
        is_decision_maker=bool(getattr(contact, "is_decision_maker", False)),
    )


def is_enrichable_contact_model(contact) -> bool:
    """Cadre nommé enrichissable via Apollo/Kaspr (coordonnées optionnelles)."""
    if is_outreach_contact_model(contact):
        return True
    name = (getattr(contact, "full_name", "") or "").strip()
    title = (getattr(contact, "job_title", "") or "").strip()
    if is_placeholder_name(name) or is_generic_name(name):
        return False
    if not (
        getattr(contact, "is_decision_maker", False)
        or is_senior_executive_title(title)
    ):
        return False
    return len(name.split()) >= 2 or (len(name) >= 3 and name[0].isupper())


def job_has_outreach_contact(contacts: list) -> bool:
    return any(is_outreach_contact_model(c) for c in contacts)


def consolidate_job_contacts(contacts: list) -> bool:
    """
    Copie email / téléphone / LinkedIn des lignes génériques (Contact entreprise…)
    vers le contact cadre nommé du même job.
    """
    if not contacts:
        return False

    seniors = [
        c
        for c in contacts
        if (
            getattr(c, "is_decision_maker", False)
            or is_senior_executive_title(getattr(c, "job_title", "") or "")
        )
        and not is_generic_name(getattr(c, "full_name", "") or "")
        and not is_placeholder_name(getattr(c, "full_name", "") or "")
    ]
    if not seniors:
        return False

    primary = max(
        seniors,
        key=lambda c: (
            bool(getattr(c, "is_decision_maker", False)),
            getattr(c, "confidence_score", 0) or 0,
            len((getattr(c, "full_name", "") or "").split()),
        ),
    )
    changed = False
    for c in contacts:
        if not is_generic_name(getattr(c, "full_name", "") or ""):
            continue
        email = (getattr(c, "email", "") or "").strip()
        if email and is_valid_email(email) and not is_valid_email(getattr(primary, "email", "") or ""):
            primary.email = email
            changed = True
        phone = (getattr(c, "phone", "") or "").strip()
        if phone:
            existing = (getattr(primary, "phone", "") or "").strip()
            best = pick_preferred_phone(existing, phone)
            if best and best != existing:
                primary.phone = best
                changed = True
        linkedin = (getattr(c, "linkedin_url", "") or "").strip()
        if linkedin and not (getattr(primary, "linkedin_url", "") or "").strip():
            primary.linkedin_url = linkedin
            changed = True
    return changed


def _valid_email_column() -> ColumnElement[bool]:
    return and_(
        Contact.email.isnot(None),
        Contact.email != "",
        ~Contact.email.ilike("%.png"),
        ~Contact.email.ilike("%.jpg"),
        ~Contact.email.ilike("%.jpeg"),
        ~Contact.email.ilike("%.gif"),
        ~Contact.email.ilike("%.svg"),
        ~Contact.email.ilike("%.webp"),
    )


def _has_coordinates_column() -> ColumnElement[bool]:
    return or_(
        _valid_email_column(),
        and_(Contact.linkedin_url.isnot(None), Contact.linkedin_url != ""),
        and_(Contact.phone.isnot(None), Contact.phone != ""),
    )


def _senior_or_named_column() -> ColumnElement[bool]:
    senior_title = or_(
        Contact.is_decision_maker.is_(True),
        Contact.job_title.ilike("%directeur%"),
        Contact.job_title.ilike("%directrice%"),
        Contact.job_title.ilike("%ceo%"),
        Contact.job_title.ilike("%pdg%"),
        Contact.job_title.ilike("%dsi%"),
        Contact.job_title.ilike("%drh%"),
        Contact.job_title.ilike("%daf%"),
        Contact.job_title.ilike("%president%"),
        Contact.job_title.ilike("%président%"),
        Contact.job_title.ilike("%head of%"),
        Contact.job_title.ilike("%chief%"),
        Contact.job_title.ilike("% vp%"),
        Contact.job_title.ilike("vp %"),
        and_(
            Contact.full_name.like("% %"),
            ~Contact.full_name.ilike("contact%"),
            ~Contact.full_name.ilike("standard%"),
            ~Contact.full_name.like("[À identifier]%"),
        ),
    )
    return senior_title


def outreach_contact_exists() -> ColumnElement[bool]:
    """Sous-requête EXISTS corrélée — contact cadre avec coordonnées."""
    return exists().where(
        Contact.job_post_id == JobPost.id,
        _has_coordinates_column(),
        ~Contact.full_name.like("[À identifier]%"),
        ~Contact.full_name.ilike("contact%"),
        ~Contact.full_name.ilike("standard%"),
        _senior_or_named_column(),
    )


def outreach_email_exists() -> ColumnElement[bool]:
    """Sous-requête EXISTS — contact cadre avec email valide."""
    return exists().where(
        Contact.job_post_id == JobPost.id,
        _valid_email_column(),
        ~Contact.full_name.like("[À identifier]%"),
        ~Contact.full_name.ilike("contact%"),
        ~Contact.full_name.ilike("standard%"),
        _senior_or_named_column(),
    )


def outreach_phone_exists() -> ColumnElement[bool]:
    """Sous-requête EXISTS — contact cadre avec téléphone."""
    return exists().where(
        Contact.job_post_id == JobPost.id,
        Contact.phone.isnot(None),
        Contact.phone != "",
        ~Contact.full_name.like("[À identifier]%"),
        ~Contact.full_name.ilike("contact%"),
        ~Contact.full_name.ilike("standard%"),
        _senior_or_named_column(),
    )
