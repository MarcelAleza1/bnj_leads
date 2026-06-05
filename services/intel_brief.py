"""Synthèses courtes pour l'intel lead — une phrase poste, une phrase entreprise."""

from __future__ import annotations

import re

from core.config import settings
from core.llm import llm_client
from core.logging_config import get_logger

log = get_logger(__name__)

_RESEARCH_MARKER = re.compile(r"===\s*Recherche web publique\s*===", re.I)
_RULE_SCORE = re.compile(r"\[Score rule-based[^\]]*\]\s*", re.I)


def clean_display_text(text: str) -> str:
    """Retire dumps de recherche web et textes techniques illisibles."""
    text = (text or "").strip()
    if not text:
        return ""

    if _RESEARCH_MARKER.search(text):
        for line in text.splitlines():
            line = line.strip()
            if not line.startswith("•"):
                continue
            body = line.lstrip("• ").strip()
            if "—" in body:
                snippet = body.split("—")[-1].strip()
                if len(snippet) >= 40:
                    return _normalize_space(snippet)[:320]
        text = _RESEARCH_MARKER.sub("", text)

    text = _RULE_SCORE.sub("", text)
    text = re.sub(r"Requête:\s*[^\n]+\n?", "", text, flags=re.I)
    text = re.sub(r"^•\s*", "", text, flags=re.M)
    text = _normalize_space(text)
    if "Requête:" in text[:100] or text.startswith("==="):
        return ""
    return text[:400]


def _normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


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


def _parse_brief_response(text: str) -> tuple[str, str]:
    job_brief = ""
    company_brief = ""
    for line in (text or "").splitlines():
        line = line.strip()
        if line.upper().startswith("POSTE:"):
            job_brief = line.split(":", 1)[1].strip()
        elif line.upper().startswith("ENTREPRISE:"):
            company_brief = line.split(":", 1)[1].strip()
    return job_brief, company_brief


def _fallback_job_brief(job_title: str, job_description: str) -> str:
    title = (job_title or "").strip()
    excerpt = _first_sentence(job_description or "")
    if title and excerpt:
        return f"{title} — {excerpt}"
    return title or excerpt


def _fallback_company_brief(
    company_name: str,
    *,
    mission: str = "",
    about: str = "",
    industry: str = "",
    sector: str = "",
) -> str:
    snippet = _first_sentence(mission) or _first_sentence(about)
    if snippet:
        return snippet
    label = (sector or industry or "").strip()
    name = (company_name or "Cette entreprise").strip()
    if label:
        return f"{name} est active dans le secteur {label}."
    return f"{name} — activité à préciser."


async def generate_intel_briefs(
    *,
    job_title: str,
    job_description: str,
    company_name: str,
    mission_summary: str = "",
    about_excerpt: str = "",
    industry: str = "",
    sector: str = "",
    ai_narrative: str = "",
    key_facts: list[str] | None = None,
    funding_summary: str = "",
) -> tuple[str, str]:
    """Retourne (phrase poste, phrase entreprise)."""
    clean_mission = clean_display_text(mission_summary)
    clean_about = clean_display_text(about_excerpt)
    clean_narrative = clean_display_text(ai_narrative)

    company_context = _normalize_space(
        " ".join(
            part
            for part in [
                clean_mission,
                clean_about,
                clean_narrative,
                f"Secteur: {industry}" if industry else "",
                f"Segment: {sector}" if sector else "",
                f"Levée de fonds: {funding_summary}" if funding_summary else "",
                "; ".join((key_facts or [])[:3]),
            ]
            if part
        )
    )[:900]

    if settings.llm_enabled and (job_title or company_context or job_description):
        try:
            text = await llm_client.complete_text(
                system=(
                    "Tu rédiges des synthèses B2B en français. "
                    "Une seule phrase claire par ligne, sans liste, sans score, sans citation web brute."
                ),
                user=(
                    f"Entreprise : {company_name or 'Non précisée'}\n"
                    f"Poste : {job_title or 'Non précisé'}\n"
                    f"Description du poste :\n{(job_description or '')[:700]}\n\n"
                    f"Contexte entreprise :\n{company_context or 'Non disponible'}\n\n"
                    "Réponds EXACTEMENT sur 2 lignes :\n"
                    "POSTE: <une phrase simple sur le rôle et les missions principales>\n"
                    "ENTREPRISE: <une phrase simple sur l'activité de l'entreprise>"
                ),
                max_tokens=200,
                temperature=0.2,
            )
            job_brief, company_brief = _parse_brief_response(text)
            if job_brief and company_brief:
                return job_brief, company_brief
        except Exception as e:
            log.warning("intel_brief.llm_failed", error=str(e))

    return (
        _fallback_job_brief(job_title, job_description),
        _fallback_company_brief(
            company_name,
            mission=clean_mission,
            about=clean_about,
            industry=industry,
            sector=sector,
        ),
    )
