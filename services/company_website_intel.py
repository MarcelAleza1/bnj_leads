"""Intelligence entreprise depuis le site web — mission, profil IA et personnes clés."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin

import httpx

from core.config import settings
from core.llm import llm_client
from core.logging_config import get_logger
from services.website_contact_scraper import (
    _CRAWL_PATHS,
    _extract_executives_from_text,
    _extract_linkedin_profiles,
    _format_linkedin_name,
    _linkedin_near_name,
    sanitize_contact_name,
    _normalize_site,
    _page_emails,
    _shorten_executive_title,
    strip_html,
)
from services.decision_maker_intel import extract_bio_excerpt

log = get_logger(__name__)

_ABOUT_HINTS = (
    "/about",
    "/a-propos",
    "/qui-sommes-nous",
    "/about-us",
    "/notre-entreprise",
    "/entreprise",
    "/fr/a-propos",
    "/fr/qui-sommes-nous",
)

_HISTORY_HINTS = (
    "/histoire",
    "/history",
    "/notre-histoire",
    "/timeline",
    "/chiffres-cles",
    "/key-figures",
)

_CLIENT_HINTS = (
    "/clients",
    "/client",
    "/nos-clients",
    "/references",
    "/reference",
    "/realisations",
    "/fr/clients",
)

_EXTRA_INTEL_PATHS = (
    "/clients",
    "/client",
    "/nos-clients",
    "/references",
    "/reference",
    "/realisations",
    "/histoire",
    "/history",
    "/notre-histoire",
    "/timeline",
    "/chiffres-cles",
    "/key-figures",
    "/fr/clients",
    "/fr/histoire",
)

_INTEL_CRAWL_PATHS = tuple(dict.fromkeys(_CRAWL_PATHS + _EXTRA_INTEL_PATHS))

_MISSION_KEYWORDS = re.compile(
    r"\b(mission|vision|activit|nous sommes|notre entreprise|notre métier|"
    r"spécialis|expert|fondée|créée|leader|accompagn|proposons|"
    r"developp|concev|fourniss)\b",
    re.IGNORECASE,
)

_EMPLOYEE_RE = re.compile(
    r"(?:plus\s+d[e']|environ|~|approx\.?|nous\s+sommes)?\s*"
    r"(\d[\d\s\.\,]{0,7})\s+"
    r"(?:collaborateurs?|salariés?|employés?|employees?|people|team\s+members?)",
    re.IGNORECASE,
)

_FOUNDED_RE = re.compile(
    r"(?:fondée?|créée?|created|established|since|depuis)\s+(?:en|in|le|la)?\s*(\d{4})",
    re.IGNORECASE,
)

_PHASE_RE = re.compile(
    r"(?P<year>(?:19|20)\d{2})\s*[-–—|:]\s*(?P<title>[^\n\.]{4,80})",
    re.UNICODE,
)

_COMPANY_PROFILE_TOOL = {
    "type": "function",
    "function": {
        "name": "save_company_profile",
        "description": "Profil structuré d'une entreprise à partir du contenu de son site web",
        "parameters": {
            "type": "object",
            "properties": {
                "mission_summary": {
                    "type": "string",
                    "description": "4-6 phrases : activité, mission, secteur (pas l'offre d'emploi)",
                },
                "employee_count": {
                    "type": ["integer", "null"],
                    "description": "Nombre de collaborateurs si connu, sinon null",
                },
                "employee_count_label": {
                    "type": "string",
                    "description": "Libellé effectif ex: ~150 collaborateurs",
                },
                "founded_year": {
                    "type": ["integer", "null"],
                    "description": "Année de création si connue",
                },
                "founded_label": {
                    "type": "string",
                    "description": "Date de création ex: 1998 ou mars 2010",
                },
                "industry": {"type": "string", "description": "Secteur / industrie"},
                "sector": {"type": "string", "description": "Segment d'activité précis"},
                "headquarters": {"type": "string", "description": "Siège / ville principale"},
                "clients": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Clients, références ou secteurs clients mentionnés",
                },
                "key_phases": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "year": {"type": "string"},
                            "title": {"type": "string"},
                            "description": {"type": "string"},
                        },
                        "required": ["year", "title", "description"],
                    },
                    "description": "Grandes étapes / jalons de l'entreprise",
                },
                "key_facts": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Autres informations clés (certifications, implantations, etc.)",
                },
                "major_projects": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Projets majeurs, réalisations, produits phares",
                },
                "leadership_team": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Dirigeants et bosses (format: Prénom Nom — fonction)",
                },
            },
            "required": [
                "mission_summary",
                "employee_count_label",
                "founded_label",
                "industry",
                "sector",
                "headquarters",
                "clients",
                "key_phases",
                "key_facts",
                "major_projects",
                "leadership_team",
            ],
        },
    },
}


@dataclass
class KeyPersonOut:
    full_name: str
    job_title: str
    linkedin_url: str = ""
    bio_excerpt: str = ""


@dataclass
class CompanyPhase:
    year: str = ""
    title: str = ""
    description: str = ""


@dataclass
class CompanyProfileAnalysis:
    employee_count: int | None = None
    employee_count_label: str = ""
    founded_year: int | None = None
    founded_label: str = ""
    industry: str = ""
    sector: str = ""
    headquarters: str = ""
    clients: list[str] = field(default_factory=list)
    major_projects: list[str] = field(default_factory=list)
    leadership_team: list[str] = field(default_factory=list)
    key_phases: list[CompanyPhase] = field(default_factory=list)
    key_facts: list[str] = field(default_factory=list)
    ai_narrative: str = ""


@dataclass
class CompanyIntelResult:
    website: str = ""
    mission_summary: str = ""
    about_excerpt: str = ""
    profile: CompanyProfileAnalysis = field(default_factory=CompanyProfileAnalysis)
    key_people: list[KeyPersonOut] = field(default_factory=list)
    source_pages: list[str] = field(default_factory=list)
    web_sources: list[str] = field(default_factory=list)
    corpus: str = ""
    page_emails: list[str] = field(default_factory=list)


def _is_about_path(path: str) -> bool:
    p = path.lower()
    return any(h in p for h in _ABOUT_HINTS) or p in ("/", "")


def _is_history_path(path: str) -> bool:
    return any(h in path.lower() for h in _HISTORY_HINTS)


def _is_client_path(path: str) -> bool:
    return any(h in path.lower() for h in _CLIENT_HINTS)


def _parse_count(raw: str) -> int | None:
    digits = re.sub(r"[^\d]", "", raw or "")
    if not digits:
        return None
    value = int(digits)
    return value if 1 <= value <= 500_000 else None


def _extract_mission_paragraphs(plain: str, *, limit: int = 4) -> list[str]:
    chunks: list[str] = []
    for block in re.split(r"\n{2,}|\.\s+(?=[A-ZÀ-Ü])", plain or ""):
        text = re.sub(r"\s+", " ", block).strip()
        if len(text) < 80 or len(text) > 1200:
            continue
        if _MISSION_KEYWORDS.search(text) or len(chunks) == 0:
            chunks.append(text)
        if len(chunks) >= limit:
            break
    return chunks


def _heuristic_mission(paragraphs: list[str], company_name: str = "") -> str:
    if not paragraphs:
        return ""
    merged = " ".join(paragraphs[:3])
    if company_name:
        merged = re.sub(
            rf"^{re.escape(company_name)}\s*[-–—|·]?\s*",
            "",
            merged,
            flags=re.IGNORECASE,
        ).strip()
    return merged[:1200]


def _heuristic_employee(text: str) -> tuple[int | None, str]:
    match = _EMPLOYEE_RE.search(text or "")
    if not match:
        return None, ""
    count = _parse_count(match.group(1))
    label = match.group(0).strip()
    if count and not label.lower().startswith(("plus", "environ", "~")):
        label = f"~{count:,} collaborateurs".replace(",", " ")
    return count, label[:120]


def _heuristic_founded(text: str) -> tuple[int | None, str]:
    match = _FOUNDED_RE.search(text or "")
    if not match:
        return None, ""
    year = int(match.group(1))
    if year < 1800 or year > 2030:
        return None, ""
    return year, str(year)


def _heuristic_phases(text: str, *, limit: int = 6) -> list[CompanyPhase]:
    phases: list[CompanyPhase] = []
    seen: set[str] = set()
    for match in _PHASE_RE.finditer(text or ""):
        year = match.group("year")
        title = match.group("title").strip()
        if year in seen or len(title) < 4:
            continue
        seen.add(year)
        phases.append(CompanyPhase(year=year, title=title[:80], description=title[:200]))
        if len(phases) >= limit:
            break
    return phases


def _heuristic_profile(corpus: str) -> CompanyProfileAnalysis:
    emp_count, emp_label = _heuristic_employee(corpus)
    founded_year, founded_label = _heuristic_founded(corpus)
    return CompanyProfileAnalysis(
        employee_count=emp_count,
        employee_count_label=emp_label,
        founded_year=founded_year,
        founded_label=founded_label,
        key_phases=_heuristic_phases(corpus),
    )


def _merge_profile(base: CompanyProfileAnalysis, patch: CompanyProfileAnalysis) -> CompanyProfileAnalysis:
    return CompanyProfileAnalysis(
        employee_count=patch.employee_count or base.employee_count,
        employee_count_label=patch.employee_count_label or base.employee_count_label,
        founded_year=patch.founded_year or base.founded_year,
        founded_label=patch.founded_label or base.founded_label,
        industry=patch.industry or base.industry,
        sector=patch.sector or base.sector,
        headquarters=patch.headquarters or base.headquarters,
        clients=patch.clients or base.clients,
        major_projects=patch.major_projects or base.major_projects,
        leadership_team=patch.leadership_team or base.leadership_team,
        key_phases=patch.key_phases or base.key_phases,
        key_facts=patch.key_facts or base.key_facts,
        ai_narrative=patch.ai_narrative or base.ai_narrative,
    )


def _profile_from_llm(data: dict) -> tuple[str, CompanyProfileAnalysis]:
    phases = [
        CompanyPhase(
            year=str(p.get("year", "")).strip(),
            title=str(p.get("title", "")).strip(),
            description=str(p.get("description", "")).strip(),
        )
        for p in (data.get("key_phases") or [])
        if isinstance(p, dict)
    ]
    emp_raw = data.get("employee_count")
    emp_count = int(emp_raw) if isinstance(emp_raw, int) and emp_raw > 0 else None
    founded_raw = data.get("founded_year")
    founded_year = int(founded_raw) if isinstance(founded_raw, int) else None

    profile = CompanyProfileAnalysis(
        employee_count=emp_count,
        employee_count_label=str(data.get("employee_count_label") or "").strip(),
        founded_year=founded_year,
        founded_label=str(data.get("founded_label") or "").strip(),
        industry=str(data.get("industry") or "").strip(),
        sector=str(data.get("sector") or "").strip(),
        headquarters=str(data.get("headquarters") or "").strip(),
        clients=[str(c).strip() for c in (data.get("clients") or []) if str(c).strip()][:20],
        major_projects=[str(p).strip() for p in (data.get("major_projects") or []) if str(p).strip()][:15],
        leadership_team=[str(l).strip() for l in (data.get("leadership_team") or []) if str(l).strip()][:12],
        key_phases=[p for p in phases if p.year or p.title][:8],
        key_facts=[str(f).strip() for f in (data.get("key_facts") or []) if str(f).strip()][:12],
    )
    mission = str(data.get("mission_summary") or "").strip()
    return mission, profile


async def _analyze_company_profile(
    corpus: str,
    company_name: str,
    *,
    fallback_mission: str = "",
) -> tuple[str, CompanyProfileAnalysis]:
    heuristic = _heuristic_profile(corpus)
    if not corpus.strip():
        mission = fallback_mission[:800]
        return mission, heuristic

    if not settings.llm_enabled:
        mission = fallback_mission[:800] if fallback_mission else corpus[:800]
        return mission, heuristic

    prompt = (
        f"Entreprise : {company_name or 'Non précisée'}\n\n"
        f"Sources (site web + recherche en ligne) :\n{corpus[:9000]}\n\n"
        "Analyse cette entreprise (pas l'offre d'emploi). "
        "Extrais : date de création, effectif, dirigeants/boss, projets majeurs, "
        "clients, grandes phases historiques. "
        "N'invente rien — laisse vide si absent. Réponds en français via l'outil."
    )
    try:
        data, _ = await llm_client.call_with_tool(
            messages=[{"role": "user", "content": prompt}],
            tool=_COMPANY_PROFILE_TOOL,
            system=(
                "Tu es analyste B2B. Tu structures le profil d'entreprises "
                "à partir de sources publiques (site, presse, annuaires). "
                "N'invente pas : laisse vide si absent."
            ),
            max_tokens=1600,
        )
        mission, profile = _profile_from_llm(data)
        profile = _merge_profile(heuristic, profile)
        profile.ai_narrative = await _generate_company_narrative(company_name, profile, mission)
        if not mission and fallback_mission:
            mission = fallback_mission[:800]
        return mission, profile
    except Exception as e:
        log.warning("company_intel.llm_profile_failed", error=str(e))
        from services.intel_brief import clean_display_text

        mission = (
            clean_display_text(fallback_mission)
            or clean_display_text(corpus[:600])
        )
        return mission, heuristic


async def _generate_company_narrative(
    company_name: str,
    profile: CompanyProfileAnalysis,
    mission: str,
) -> str:
    if not settings.llm_enabled:
        return mission[:600]
    bullets = []
    if profile.founded_label:
        bullets.append(f"Création : {profile.founded_label}")
    if profile.employee_count_label:
        bullets.append(f"Effectif : {profile.employee_count_label}")
    if profile.leadership_team:
        bullets.append("Direction : " + "; ".join(profile.leadership_team[:4]))
    if profile.major_projects:
        bullets.append("Projets : " + "; ".join(profile.major_projects[:4]))
    context = "\n".join(bullets) + f"\n\nMission : {mission[:500]}"
    text = await llm_client.complete_text(
        system=(
            "Tu rédiges des synthèses entreprise claires et agréables à lire, en français. "
            "Paragraphes courts, ton professionnel, pas de listes à puces sauf si utile."
        ),
        user=(
            f"Rédige une synthèse lisible (6-10 phrases) sur l'entreprise {company_name} "
            f"pour un commercial B2B.\n\nDonnées :\n{context}"
        ),
        max_tokens=700,
        temperature=0.35,
    )
    return text or mission[:600]


async def augment_intel_with_web(
    http_client: httpx.AsyncClient,
    intel: CompanyIntelResult,
    company_name: str,
) -> CompanyIntelResult:
    """Enrichit l'intel avec une recherche web publique."""
    from services.web_research import research_company_online

    web = await research_company_online(http_client, company_name)
    if not web.corpus:
        return intel

    combined = f"{intel.corpus}\n\n=== Recherche web publique ===\n{web.corpus}"
    mission, profile = await _analyze_company_profile(
        combined,
        company_name,
        fallback_mission=intel.about_excerpt or intel.mission_summary,
    )
    intel.corpus = combined
    intel.mission_summary = mission
    intel.profile = profile
    intel.web_sources = web.sources
    return intel


async def fetch_company_intel(
    http_client: httpx.AsyncClient,
    website: str,
    *,
    company_name: str = "",
    max_pages: int = 18,
) -> CompanyIntelResult:
    """Scrape le site entreprise : profil IA + dirigeants."""
    base = _normalize_site(website)
    if not base:
        return CompanyIntelResult()

    about_paragraphs: list[str] = []
    corpus_sections: list[str] = []
    page_emails: list[str] = []
    people: dict[str, KeyPersonOut] = {}
    source_pages: list[str] = []
    pages_fetched = 0

    for path in _INTEL_CRAWL_PATHS:
        if pages_fetched >= max_pages:
            break
        page_url = urljoin(base + "/", path.lstrip("/"))
        try:
            resp = await http_client.get(page_url, follow_redirects=True)
            if resp.status_code >= 400:
                continue
            html = resp.text or ""
            if len(html) < 100:
                continue
            pages_fetched += 1
            source_pages.append(page_url)
            plain = strip_html(html)
            for em in _page_emails(html, plain):
                if em not in page_emails:
                    page_emails.append(em)
            snippet = re.sub(r"\s+", " ", plain).strip()[:2200]
            if snippet:
                corpus_sections.append(f"--- {path or '/'} ---\n{snippet}")

            if _is_about_path(path) or _is_history_path(path):
                about_paragraphs.extend(_extract_mission_paragraphs(plain))

            for name, title in _extract_executives_from_text(plain):
                key = name.lower()
                linkedin = _linkedin_near_name(html, name)
                short_title = _shorten_executive_title(title, company_name)
                bio = extract_bio_excerpt(plain, name, short_title)
                if key in people:
                    if bio and not people[key].bio_excerpt:
                        people[key].bio_excerpt = bio
                    if linkedin and not people[key].linkedin_url:
                        people[key].linkedin_url = linkedin
                    continue
                people[key] = KeyPersonOut(
                    full_name=name,
                    job_title=short_title,
                    linkedin_url=linkedin,
                    bio_excerpt=bio,
                )

            for linkedin in _extract_linkedin_profiles(html):
                slug = sanitize_contact_name(
                    _format_linkedin_name(linkedin.rstrip("/").split("/")[-1])
                )
                if slug.lower() in people:
                    if not people[slug.lower()].linkedin_url:
                        people[slug.lower()].linkedin_url = linkedin
                    continue
                if len(slug.split()) >= 2:
                    people[slug.lower()] = KeyPersonOut(
                        full_name=slug,
                        job_title="Profil LinkedIn",
                        linkedin_url=linkedin,
                    )
        except Exception as e:
            log.debug("company_intel.page_failed", url=page_url, error=str(e))

    raw_mission = _heuristic_mission(about_paragraphs, company_name)
    corpus = "\n\n".join(corpus_sections)
    mission, profile = await _analyze_company_profile(
        corpus,
        company_name,
        fallback_mission=raw_mission,
    )

    key_people = sorted(
        people.values(),
        key=lambda p: (0 if p.linkedin_url else 1, p.full_name),
    )[:15]

    return CompanyIntelResult(
        website=base,
        mission_summary=mission,
        about_excerpt=raw_mission,
        profile=profile,
        key_people=key_people,
        source_pages=source_pages[:10],
        corpus=corpus,
        page_emails=page_emails,
    )
