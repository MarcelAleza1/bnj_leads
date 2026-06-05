"""Profils décisionnaires — bio, préférences, réseau proche, coordonnées."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from core.config import settings
from core.constants import is_senior_executive_title
from core.llm import llm_client
from core.logging_config import get_logger
from services.outreach_contact import is_outreach_contact_model, is_valid_email
from services.website_contact_scraper import _guess_email_for_name, sanitize_contact_name

log = get_logger(__name__)

_DECISION_MAKER_TOOL = {
    "type": "function",
    "function": {
        "name": "save_decision_maker_profiles",
        "description": "Profils enrichis des décisionnaires à partir de sources publiques",
        "parameters": {
            "type": "object",
            "properties": {
                "profiles": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "full_name": {"type": "string"},
                            "bio_summary": {
                                "type": "string",
                                "description": "2-3 phrases sur le parcours et le rôle",
                            },
                            "preferences": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "Centres d'intérêt pro, valeurs, sujets sensibles (inférés)",
                            },
                            "close_contacts": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": (
                                    "Entourage proche : collègues, associés, mentors, amis pro "
                                    "mentionnés publiquement (format: Prénom Nom — lien)"
                                ),
                            },
                            "network_mentions": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": (
                                    "Relations citées dans des sources publiques uniquement "
                                    "(famille, cousins, amis) — laisser vide si non mentionné"
                                ),
                            },
                            "outreach_tip": {
                                "type": "string",
                                "description": "Conseil personnalisé pour approcher cette personne",
                            },
                        },
                        "required": [
                            "full_name",
                            "bio_summary",
                            "preferences",
                            "close_contacts",
                            "network_mentions",
                            "outreach_tip",
                        ],
                    },
                }
            },
            "required": ["profiles"],
        },
    },
}


@dataclass
class DecisionMakerIntel:
    full_name: str
    job_title: str = ""
    email: str = ""
    linkedin_url: str = ""
    bio_summary: str = ""
    bio_excerpt: str = ""
    preferences: list[str] = field(default_factory=list)
    close_contacts: list[str] = field(default_factory=list)
    network_mentions: list[str] = field(default_factory=list)
    outreach_tip: str = ""
    readable_profile: str = ""
    confidence: int = 50


def extract_bio_excerpt(plain: str, name: str, title: str = "", *, max_len: int = 450) -> str:
    """Extrait un paragraphe biographique autour du nom sur une page équipe."""
    text = re.sub(r"\s+", " ", plain or "").strip()
    if not text or not name:
        return ""

    title_bit = re.escape(title[:50]) if title else ""
    patterns: list[str] = []
    if title_bit:
        patterns.append(
            rf"{re.escape(name)}\s*[,–—|·]?\s*{title_bit}\s*[\.:\-]?\s*(?P<bio>.{{60,{max_len}}})"
        )
    patterns.append(rf"{re.escape(name)}\s+(?P<bio>.{{60,{max_len}}})")

    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if not match:
            continue
        bio = match.group("bio").strip()
        bio = re.split(
            r"\b(?:CEO|CTO|CFO|Directeur|Directrice|President|Président|Founder|Fondateur)\b",
            bio,
            maxsplit=1,
        )[0].strip()
        if len(bio) >= 50:
            return bio[:max_len]
    return ""


def _name_key(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip().lower())


def _names_overlap(a: str, b: str) -> bool:
    pa = [p for p in _name_key(a).split() if len(p) > 2]
    pb = [p for p in _name_key(b).split() if len(p) > 2]
    if len(pa) < 2 or len(pb) < 2:
        return _name_key(a) == _name_key(b)
    return pa[0] == pb[0] and pa[-1] == pb[-1]


def _merge_coordinates(
    name: str,
    *,
    email: str = "",
    linkedin: str = "",
    contacts: list,
) -> tuple[str, str]:
    best_email = email if is_valid_email(email) else ""
    best_linkedin = (linkedin or "").strip()

    for contact in contacts:
        cname = getattr(contact, "full_name", "") or ""
        if not _names_overlap(name, cname):
            continue
        c_email = getattr(contact, "email", "") or ""
        c_linkedin = getattr(contact, "linkedin_url", "") or ""
        if not best_email and is_valid_email(c_email):
            best_email = c_email
        if not best_linkedin and c_linkedin:
            best_linkedin = c_linkedin

    return best_email, best_linkedin


def _default_close_contacts(name: str, peers: list[tuple[str, str]], *, limit: int = 4) -> list[str]:
    result: list[str] = []
    for peer_name, peer_title in peers:
        if _names_overlap(name, peer_name):
            continue
        if (peer_title or "").strip().lower() == "profil linkedin":
            continue
        label = f"{sanitize_contact_name(peer_name)} — {peer_title}" if peer_title else sanitize_contact_name(peer_name)
        result.append(label)
        if len(result) >= limit:
            break
    return result


def _confidence_score(*, email: str, linkedin: str, bio: str, is_senior: bool) -> int:
    score = 40
    if email:
        score += 25
    if linkedin:
        score += 20
    if bio:
        score += 10
    if is_senior:
        score += 10
    return min(score, 95)


def _heuristic_profile(
    *,
    name: str,
    title: str,
    bio_excerpt: str,
) -> DecisionMakerIntel:
    bio = bio_excerpt[:300] if bio_excerpt else ""
    return DecisionMakerIntel(
        full_name=name,
        job_title=title,
        bio_summary=bio,
        bio_excerpt=bio_excerpt,
        outreach_tip="",
        preferences=[],
    )


async def _llm_enrich_profiles(
    candidates: list[DecisionMakerIntel],
    *,
    company_name: str,
    job_title: str,
    corpus: str,
    web_by_name: dict[str, str] | None = None,
) -> dict[str, DecisionMakerIntel]:
    if not settings.llm_enabled or not candidates:
        return {}

    web_by_name = web_by_name or {}
    people_block = "\n".join(
        f"- {p.full_name} ({p.job_title or 'fonction inconnue'})"
        f"{': ' + p.bio_excerpt[:220] if p.bio_excerpt else ''}"
        f"\n  Web: {web_by_name.get(_name_key(p.full_name), '')[:500]}"
        for p in candidates[:6]
    )
    prompt = (
        f"Entreprise : {company_name or 'Non précisée'}\n"
        f"Offre d'emploi visée : {job_title or 'Non précisée'}\n\n"
        f"Décisionnaires identifiés :\n{people_block}\n\n"
        f"Contexte site + web :\n{corpus[:5000]}\n\n"
        "Structure chaque profil à partir des sources publiques UNIQUEMENT. "
        "network_mentions = cousins/amis/famille SEULEMENT si explicitement cités "
        "dans les extraits (sinon []). Ne devine pas de vie privée."
    )
    try:
        data, _ = await llm_client.call_with_tool(
            messages=[{"role": "user", "content": prompt}],
            tool=_DECISION_MAKER_TOOL,
            system=(
                "Tu aides à la prospection B2B en structurant des profils publics "
                "de décisionnaires français. Reste factuel et prudent."
            ),
            max_tokens=1800,
        )
    except Exception as e:
        log.warning("decision_maker_intel.llm_failed", error=str(e))
        return {}

    by_name: dict[str, DecisionMakerIntel] = {}
    for raw in data.get("profiles") or []:
        if not isinstance(raw, dict):
            continue
        name = sanitize_contact_name(str(raw.get("full_name") or "").strip())
        if not name:
            continue
        by_name[_name_key(name)] = DecisionMakerIntel(
            full_name=name,
            bio_summary=str(raw.get("bio_summary") or "").strip(),
            preferences=[str(x).strip() for x in (raw.get("preferences") or []) if str(x).strip()][:8],
            close_contacts=[str(x).strip() for x in (raw.get("close_contacts") or []) if str(x).strip()][:8],
            network_mentions=[
                str(x).strip() for x in (raw.get("network_mentions") or []) if str(x).strip()
            ][:6],
            outreach_tip=str(raw.get("outreach_tip") or "").strip(),
        )
    return by_name


async def _generate_readable_profile(person: DecisionMakerIntel, company_name: str) -> str:
    if not settings.llm_enabled:
        return person.bio_summary
    parts = [
        f"Nom : {person.full_name}",
        f"Fonction : {person.job_title}",
        f"Bio : {person.bio_summary}",
    ]
    if person.preferences:
        parts.append("Préférences : " + ", ".join(person.preferences))
    if person.close_contacts:
        parts.append("Entourage pro : " + "; ".join(person.close_contacts[:4]))
    if person.network_mentions:
        parts.append("Réseau cité : " + "; ".join(person.network_mentions))
    text = await llm_client.complete_text(
        system=(
            "Tu rédiges des fiches décisionnaire B2B en français, claires et agréables à lire. "
            "Ton professionnel, paragraphes courts."
        ),
        user=(
            f"Rédige une fiche lisible (4-7 phrases) pour approcher {person.full_name} "
            f"chez {company_name}.\n\n" + "\n".join(parts)
        ),
        max_tokens=500,
        temperature=0.35,
    )
    return text or person.bio_summary


async def build_decision_maker_profiles(
    *,
    key_people: list,
    job_contacts: list,
    company_name: str = "",
    job_title: str = "",
    corpus: str = "",
    page_emails: list[str] | None = None,
    http_client=None,
) -> list[DecisionMakerIntel]:
    """Fusionne site web, contacts DB et analyse IA."""
    page_emails = page_emails or []
    peers: list[tuple[str, str]] = []
    raw_map: dict[str, DecisionMakerIntel] = {}

    for person in key_people:
        name = sanitize_contact_name(getattr(person, "full_name", "") or "")
        title = getattr(person, "job_title", "") or ""
        if not name or len(name.split()) < 2:
            continue
        bio = getattr(person, "bio_excerpt", "") or ""
        linkedin = getattr(person, "linkedin_url", "") or ""
        email, linkedin = _merge_coordinates(name, email="", linkedin=linkedin, contacts=job_contacts)
        if not email and page_emails:
            guessed = _guess_email_for_name(name, page_emails)
            if guessed:
                email = guessed
        peers.append((name, title))
        profile = _heuristic_profile(name=name, title=title, bio_excerpt=bio)
        profile.email = email
        profile.linkedin_url = linkedin
        raw_map[_name_key(name)] = profile

    for contact in job_contacts:
        if not is_outreach_contact_model(contact):
            continue
        name = sanitize_contact_name(getattr(contact, "full_name", "") or "")
        if not name or _name_key(name) in raw_map:
            continue
        if not (
            getattr(contact, "is_decision_maker", False)
            or is_senior_executive_title(getattr(contact, "job_title", "") or "")
        ):
            continue
        title = getattr(contact, "job_title", "") or ""
        email = getattr(contact, "email", "") or ""
        linkedin = getattr(contact, "linkedin_url", "") or ""
        peers.append((name, title))
        raw_map[_name_key(name)] = DecisionMakerIntel(
            full_name=name,
            job_title=title,
            email=email if is_valid_email(email) else "",
            linkedin_url=linkedin,
        )

    for profile in raw_map.values():
        profile.close_contacts = _default_close_contacts(profile.full_name, peers)
        profile.confidence = _confidence_score(
            email=profile.email,
            linkedin=profile.linkedin_url,
            bio=profile.bio_excerpt or profile.bio_summary,
            is_senior=is_senior_executive_title(profile.job_title),
        )

    candidates = list(raw_map.values())
    web_by_name: dict[str, str] = {}
    if http_client and settings.web_research_enabled:
        from services.web_research import research_executive_online

        for person in candidates[:4]:
            web_text = await research_executive_online(http_client, person.full_name, company_name)
            if web_text:
                web_by_name[_name_key(person.full_name)] = web_text

    llm_map = await _llm_enrich_profiles(
        candidates,
        company_name=company_name,
        job_title=job_title,
        corpus=corpus,
        web_by_name=web_by_name,
    )

    merged: list[DecisionMakerIntel] = []
    for key, base in raw_map.items():
        llm = llm_map.get(key)
        if llm:
            base.bio_summary = llm.bio_summary or base.bio_summary or base.bio_excerpt[:300]
            base.preferences = llm.preferences or base.preferences
            base.close_contacts = llm.close_contacts or base.close_contacts
            base.network_mentions = llm.network_mentions or base.network_mentions
            base.outreach_tip = llm.outreach_tip or base.outreach_tip
        elif not base.bio_summary and base.bio_excerpt:
            base.bio_summary = base.bio_excerpt[:300]
        merged.append(base)

    merged.sort(
        key=lambda p: (
            0 if p.email or p.linkedin_url else 1,
            -p.confidence,
            p.full_name,
        )
    )
    for person in merged[:5]:
        person.readable_profile = await _generate_readable_profile(person, company_name)
    return merged[:10]
