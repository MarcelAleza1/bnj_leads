"""Export CSV des leads outreach avec contact — localisation IA + intel voir plus."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from typing import Any

from core.models import JobPost
from services.contact_picker import pick_outreach_contact
from services.intel_brief import clean_display_text
from services.location_parser import LocationInfo, parse_location_heuristic
from services.outreach_contact import consolidate_job_contacts, is_valid_email
from services.phone_utils import (
    is_french_mobile_06_07,
    pick_preferred_phone,
    prefer_mobile_in_field,
)
from services.website_contact_scraper import sanitize_contact_name

CSV_HEADERS = [
    "first name",
    "last name",
    "persona",
    "email",
    "phone number",
    "mobile phone number",
    "decision maker linkedin url",
    "company name",
    "website url",
    "linkedin company",
    "description linkedin",
    "number of employees",
    "activity",
    "description",
    "localisation",
    "city",
    "postal code",
    "remote policy",
    "headquarters",
    "job brief",
    "company brief",
    "lead score",
    "year of creation",
]

_MOBILE_RE = re.compile(
    r"(?:\+32[\s.-]*0?[67]\d|\+32\s?[467]\d|\+33\s?[67]\d|\+1\s?\d|0[67]\d{8}|0[67](?:[\s.-]?\d{2}){4})",
    re.I,
)
_FOUNDED_RE = re.compile(
    r"(?:créée?|fondée?|founded|since|depuis)\s*(?:en\s*)?(?P<year>(19|20)\d{2})",
    re.I,
)
_YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")


@dataclass
class ExportRowContext:
    location: LocationInfo | None = None
    job_brief: str = ""
    company_brief: str = ""


def split_first_last_name(full_name: str) -> tuple[str, str]:
    clean = sanitize_contact_name((full_name or "").strip())
    parts = [p for p in clean.split() if p]
    if len(parts) >= 2:
        return parts[0], " ".join(parts[1:])
    if parts:
        return parts[0], ""
    return "", ""


def infer_persona(job_title: str) -> str:
    t = (job_title or "").lower()
    if any(k in t for k in ("ceo", "pdg", "président", "president", "founder", "fondateur", "dg")):
        return "CEO"
    if any(k in t for k in ("drh", " rh", "rh ", "hr", "recrutement", "talent", "people", "ressources humaines")):
        return "HR"
    if any(k in t for k in ("dsi", "cto", "it", "informatique", "tech", "digital", "data")):
        return "IT"
    if any(k in t for k in ("daf", "cfo", "finance", "financier")):
        return "Finance"
    if any(k in t for k in ("directeur", "directrice", "director", "head of", "vp", "chief")):
        return "Director"
    if any(k in t for k in ("commercial", "sales", "marketing")):
        return "Sales/Marketing"
    short = re.split(r"[|·,;]", job_title or "")[0].strip()
    return short[:60] if short else ""


def split_phone_numbers(phone: str) -> tuple[str, str]:
    """Retourne (fixe, mobile) — mobile 06/07 prioritaire."""
    raw = prefer_mobile_in_field(phone) if phone else ""
    if not raw:
        return "", ""
    if is_french_mobile_06_07(raw) or _MOBILE_RE.search(raw.replace(" ", "")) or _MOBILE_RE.search(raw):
        return "", raw
    return raw, ""


def extract_founded_year(text: str) -> str:
    if not text:
        return ""
    match = _FOUNDED_RE.search(text)
    if match:
        return match.group("year")
    for match in _YEAR_RE.finditer(text):
        year = int(match.group(0))
        if 1900 <= year <= 2030:
            return str(year)
    return ""


def _company_phone(job: JobPost) -> str:
    for c in job.contacts or []:
        title = (c.job_title or "").lower()
        name = (c.full_name or "").lower()
        if "standard" in name or "téléphone général" in title or "telephone general" in title:
            return (c.phone or "").strip()
    return ""


def _first_sentence(text: str, *, max_len: int = 220) -> str:
    clean = clean_display_text(text)
    if not clean:
        return ""
    match = re.search(r"^(.{15,220}?[.!?])(?:\s|$)", clean)
    if match:
        return match.group(1).strip()
    if len(clean) <= max_len:
        return clean
    cut = clean[:max_len].rsplit(" ", 1)[0]
    return f"{cut}…" if cut else clean[:max_len]


def build_export_context(job: JobPost) -> ExportRowContext:
    """Construit le contexte « voir plus » à partir des données persistées."""
    company = job.company
    analysis = job.analysis
    company_desc = clean_display_text((company.description if company else "") or "")
    company_name = (company.name if company else "") or ""

    job_brief = ""
    if analysis and (analysis.summary or "").strip():
        job_brief = _first_sentence(analysis.summary)
    if not job_brief:
        title = (job.title or "").strip()
        excerpt = _first_sentence(job.description or "")
        job_brief = f"{title} — {excerpt}" if title and excerpt else title or excerpt

    company_brief = _first_sentence(company_desc)
    if not company_brief and company_name:
        industry = (company.industry if company else "") or ""
        if analysis and analysis.industry and not industry:
            industry = analysis.industry
        company_brief = (
            f"{company_name} est active dans le secteur {industry}."
            if industry
            else company_name
        )

    return ExportRowContext(
        location=parse_location_heuristic(job.location or ""),
        job_brief=job_brief[:400],
        company_brief=company_brief[:400],
    )


def export_row_completeness(job: JobPost, contact) -> int:
    """Score heuristique : plus c'est haut, plus la ligne export est riche."""
    score = 0
    first, last = split_first_last_name(getattr(contact, "full_name", "") or "")
    if first:
        score += 1
    if last:
        score += 1
    if is_valid_email(getattr(contact, "email", "") or ""):
        score += 2
    if (getattr(contact, "linkedin_url", "") or "").strip():
        score += 1
    landline, mobile = split_phone_numbers(getattr(contact, "phone", "") or "")
    if landline or mobile or _company_phone(job):
        score += 2
    company = job.company
    if company and (company.website or "").strip():
        score += 1
    if company and company.employee_count:
        score += 1
    if job.analysis and job.analysis.lead_score:
        score += 1
    ctx = build_export_context(job)
    if ctx.job_brief:
        score += 1
    if ctx.company_brief:
        score += 1
    return score


def is_rich_export_job(job: JobPost, *, min_score: int = 6) -> bool:
    """
    Lead « complet » pour export : téléphone obligatoire + plusieurs champs remplis
    (nom, email, LinkedIn, site, effectif, synthèses…).
    """
    contacts = list(job.contacts or [])
    consolidate_job_contacts(contacts)
    contact = pick_outreach_contact(contacts)
    if not contact:
        return False
    landline, mobile = split_phone_numbers(getattr(contact, "phone", "") or "")
    if not (landline or mobile or _company_phone(job)):
        return False
    return export_row_completeness(job, contact) >= min_score


def pick_export_contact(job: JobPost):
    contacts = list(job.contacts or [])
    consolidate_job_contacts(contacts)
    return pick_outreach_contact(contacts)


def lead_to_csv_row(
    job: JobPost,
    ctx: ExportRowContext | None = None,
) -> list[str] | None:
    contact = pick_export_contact(job)
    if not contact:
        return None

    row_ctx = ctx or build_export_context(job)
    loc = row_ctx.location or parse_location_heuristic(job.location or "")

    company = job.company
    first, last = split_first_last_name(contact.full_name)
    persona = infer_persona(contact.job_title)
    preferred = pick_preferred_phone(contact.phone or "")
    landline, mobile = split_phone_numbers(preferred)
    if not mobile and landline and _MOBILE_RE.search(landline):
        mobile, landline = landline, ""

    company_desc = clean_display_text((company.description if company else "") or "")
    activity = (company.industry if company else "") or ""
    if job.analysis and job.analysis.industry and not activity:
        activity = job.analysis.industry

    headquarters = (company.city if company else "") or ""
    if loc.city and not headquarters:
        headquarters = loc.city

    localisation = loc.clean_location or (job.location or "").strip()
    city = loc.city or (company.city if company else "") or ""
    postal = loc.postal_code or ""
    remote = loc.remote_policy or (job.remote_policy or "").strip()

    lead_score = ""
    if job.analysis and job.analysis.lead_score:
        lead_score = str(job.analysis.lead_score)

    return [
        first,
        last,
        persona,
        (contact.email or "").strip(),
        landline or _company_phone(job),
        mobile,
        (contact.linkedin_url or "").strip(),
        (company.name if company else "") or "",
        (company.website if company else "") or "",
        (company.linkedin_url if company else "") or "",
        company_desc[:2000],
        str(company.employee_count) if company and company.employee_count else "",
        activity,
        company_desc[:4000],
        localisation,
        city,
        postal,
        remote,
        headquarters,
        row_ctx.job_brief,
        row_ctx.company_brief,
        lead_score,
        extract_founded_year(company_desc),
    ]


def build_outreach_csv(
    jobs: list[JobPost],
    contexts: dict[Any, ExportRowContext] | None = None,
) -> str:
    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer, quoting=csv.QUOTE_ALL, lineterminator="\n")
    writer.writerow(CSV_HEADERS)
    for job in jobs:
        ctx = (contexts or {}).get(job.id)
        row = lead_to_csv_row(job, ctx=ctx)
        if row:
            writer.writerow(row)
    return buffer.getvalue()
