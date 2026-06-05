"""
Rule-based lead scoring — postes tech vs secteur de l'entreprise.

Score élevé  : poste tech dans une entreprise non-tech (transformation digitale)
Score bas    : poste tech dans une entreprise déjà tech (ESN, SaaS, éditeur…)
Score moyen  : poste non-tech ou secteur entreprise indéterminé
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from core.constants import PriorityLevel
from core.schemas import CompanyRead, JobPostCreate, JobPostRead

TECH_JOB_KEYWORDS: tuple[str, ...] = (
    "développeur",
    "developpeur",
    "dev ",
    " dev",
    "software",
    "data engineer",
    "data scientist",
    "devops",
    "dev ops",
    "sre",
    "site reliability",
    "ingénieur logiciel",
    "ingenieur logiciel",
    "ingénieur informatique",
    "ingenieur informatique",
    "architecte technique",
    "architecte logiciel",
    "architecte cloud",
    "full stack",
    "fullstack",
    "full-stack",
    "backend",
    "back-end",
    "frontend",
    "front-end",
    "cloud engineer",
    "ingénieur cloud",
    "cybersécurité",
    "cybersecurite",
    "cyber security",
    "administrateur système",
    "administrateur systeme",
    "admin sys",
    "administrateur réseau",
    "administrateur reseau",
    "directeur technique",
    "directeur des systèmes",
    "directeur des systemes",
    "directeur si",
    "dsi",
    "cto",
    "lead tech",
    "tech lead",
    "chef de projet it",
    "chef de projet informatique",
    "responsable it",
    "responsable informatique",
    "responsable si",
    "product owner",
    "scrum master",
    "machine learning",
    "deep learning",
    "intelligence artificielle",
    " ingénieur data",
    " ingenieur data",
    "platform engineer",
    "qa engineer",
    "testeur logiciel",
    "consultant sap",
    "consultant erp",
    "blockchain",
    "web developer",
    "mobile developer",
    "ios developer",
    "android developer",
    "python",
    " java ",
    "react",
    "kubernetes",
    "aws ",
    "azure ",
)

TECH_COMPANY_KEYWORDS: tuple[str, ...] = (
    "saas",
    "software",
    "ssii",
    "esn",
    "esn ",
    "éditeur logiciel",
    "editeur logiciel",
    "tech",
    "digital",
    "informatique",
    "it services",
    "cloud",
    "cyber",
    "data science",
    "intelligence artificielle",
    "fintech",
    "insurtech",
    "healthtech",
    "proptech",
    "startup tech",
    "e-commerce tech",
    "gaming",
    "jeux vidéo",
    "jeux video",
    "semiconductor",
    "telecom",
    "télécom",
)

KNOWN_TECH_COMPANIES: tuple[str, ...] = (
    "capgemini",
    "sopra steria",
    "atos",
    "accenture",
    "alten",
    "altran",
    "astek",
    "wavestone",
    "devoteam",
    "sword",
    "groupe sql",
    "microsoft",
    "google",
    "amazon",
    "meta",
    "apple",
    "criteo",
    "datadog",
    "alan",
    "doctolib",
    "blablacar",
    "ovh",
    "scaleway",
    "dassault systèmes",
    "dassault systemes",
    "worldline",
    "ibm",
    "oracle",
    "salesforce",
    "palantir",
    "contentsquare",
    "malt",
    "station f",
)

NON_TECH_COMPANY_KEYWORDS: tuple[str, ...] = (
    "grande distribution",
    "distribution",
    "retail",
    "supermarché",
    "supermarche",
    "hypermarché",
    "automobile",
    "assurance vie",
    "mutuelle",
    "banque ",
    "crédit agricole",
    "credit agricole",
    "bnp paribas",
    "industrie",
    "manufacturing",
    "agroalimentaire",
    "bâtiment",
    "batiment",
    "construction",
    "immobilier",
    "hôtellerie",
    "hotellerie",
    "restauration",
    "hôpital",
    "hopital",
    "clinique",
    "collectivité",
    "mairie",
    "transport",
    "logistique",
    "énergie",
    "energie",
    "pétrole",
    "petrole",
    "chimie",
    "textile",
    "luxury",
    "luxe",
    "cosmétique",
    "cosmetique",
    "pharmacie",
    "optique",
)


@dataclass(frozen=True)
class LeadScoreResult:
    is_tech_job: bool
    is_tech_company: bool
    company_sector: str
    lead_score: int
    priority_level: PriorityLevel
    score_reason: str
    summary: str
    industry: str
    decision_maker_titles: list[str]
    outreach_tips: str
    red_flags: list[str]


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().strip())


def _contains_keyword(text: str, keywords: tuple[str, ...]) -> bool:
    normalized = _normalize(text)
    return any(kw in normalized for kw in keywords)


def _count_keyword_hits(text: str, keywords: tuple[str, ...]) -> int:
    normalized = _normalize(text)
    return sum(1 for kw in keywords if kw in normalized)


def is_tech_job(title: str, description: str = "", raw_content: str = "") -> bool:
    blob = " ".join((title, description, raw_content))
    return _contains_keyword(blob, TECH_JOB_KEYWORDS)


def classify_company_sector(
    company_name: str = "",
    industry: str = "",
    description: str = "",
) -> tuple[bool, str]:
    """
    Returns (is_tech_company, sector_label).
    sector_label: 'tech' | 'non_tech' | 'unknown'
    """
    blob = " ".join((company_name, industry, description[:1500]))

    tech_hits = _count_keyword_hits(blob, TECH_COMPANY_KEYWORDS)
    tech_hits += sum(1 for name in KNOWN_TECH_COMPANIES if name in _normalize(company_name))

    non_tech_hits = _count_keyword_hits(blob, NON_TECH_COMPANY_KEYWORDS)

    if tech_hits > 0 and tech_hits >= non_tech_hits:
        return True, "tech"
    if non_tech_hits > 0 and non_tech_hits > tech_hits:
        return False, "non_tech"
    if tech_hits > 0:
        return True, "tech"
    return False, "unknown"


def score_lead(
    *,
    title: str,
    company_name: str = "",
    company_industry: str = "",
    description: str = "",
    raw_content: str = "",
) -> LeadScoreResult:
    tech_job = is_tech_job(title, description, raw_content)
    tech_company, sector = classify_company_sector(
        company_name=company_name,
        industry=company_industry,
        description=description,
    )

    if tech_job and sector == "non_tech":
        score = 90
        priority = PriorityLevel.HIGH
        reason = (
            "Poste tech dans une entreprise non-tech — "
            "fort potentiel (transformation digitale, recrutement externe)."
        )
        tips = (
            "Cibler le DSI ou le DRH : l'entreprise recrute du tech sans être un acteur IT natif."
        )
        dm_titles = ["DSI", "Directeur des Systèmes d'Information", "DRH"]
    elif tech_job and sector == "tech":
        score = 30
        priority = PriorityLevel.LOW
        reason = (
            "Poste tech dans une entreprise déjà tech (ESN, SaaS, éditeur…) — "
            "lead moins prioritaire."
        )
        tips = "Prioriser les entreprises hors secteur tech pour ce type de poste."
        dm_titles = ["DRH", "Directeur Technique"]
    elif tech_job and sector == "unknown":
        score = 68
        priority = PriorityLevel.MEDIUM
        reason = (
            "Poste tech identifié, secteur entreprise non déterminé — "
            "à qualifier manuellement."
        )
        tips = "Vérifier le site web de l'entreprise pour confirmer qu'elle n'est pas tech."
        dm_titles = ["DSI", "DRH", "Directeur Technique"]
    else:
        score = 42
        priority = PriorityLevel.LOW
        reason = "Poste non-tech ou hors périmètre tech — score réduit."
        tips = "Filtrer sur les postes tech pour maximiser la pertinence."
        dm_titles = ["DRH", "Directeur Général"]

    industry_label = company_industry or (
        "Technologie / IT" if tech_company else ("Hors tech" if sector == "non_tech" else "")
    )

    summary = (
        f"[Score rule-based {score}/100] {reason} "
        f"Poste : {title.strip()[:120]}. "
        f"Entreprise : {company_name or 'Non précisée'}."
    )

    red_flags: list[str] = []
    if tech_job and tech_company:
        red_flags.append("Entreprise déjà positionnée sur le secteur tech")

    return LeadScoreResult(
        is_tech_job=tech_job,
        is_tech_company=tech_company,
        company_sector=sector,
        lead_score=score,
        priority_level=priority,
        score_reason=reason,
        summary=summary,
        industry=industry_label,
        decision_maker_titles=dm_titles,
        outreach_tips=tips,
        red_flags=red_flags,
    )


def score_job_post(job: JobPostRead) -> LeadScoreResult:
    company_name = job.company.name if job.company else ""
    company_industry = job.company.industry if job.company else ""
    return score_lead(
        title=job.title,
        company_name=company_name,
        company_industry=company_industry,
        description=job.description,
        raw_content=job.raw_content,
    )


def score_job_create(job: JobPostCreate) -> LeadScoreResult:
    return score_lead(
        title=job.title,
        company_name=job.company_name,
        company_industry=job.company_industry,
        description=job.description,
        raw_content=job.raw_content,
    )


def to_analysis_dict(
    result: LeadScoreResult,
    *,
    company_size: str = "UNKNOWN",
    employee_count: int | None = None,
) -> dict:
    """Format compatible avec l'API et JobAnalysis."""
    size_label = company_size
    if size_label == "UNKNOWN" and employee_count:
        from core.constants import CompanySize
        from services.company_enricher import company_size_from_count

        size_label = company_size_from_count(employee_count).value
    return {
        "summary": result.summary,
        "key_skills": [],
        "seniority_level": "",
        "company_size_estimate": size_label,
        "decision_maker_titles": result.decision_maker_titles,
        "industry": result.industry,
        "lead_score": result.lead_score,
        "priority_level": result.priority_level.value,
        "outreach_tips": result.outreach_tips,
        "red_flags": result.red_flags,
        "is_tech_job": result.is_tech_job,
        "is_tech_company": result.is_tech_company,
        "company_sector": result.company_sector,
        "score_reason": result.score_reason,
    }


def merge_with_llm_analysis(rule: dict, llm: dict) -> dict:
    """Conserve le contenu IA mais applique le score rule-based tech/non-tech."""
    merged = {**llm}
    merged["lead_score"] = rule["lead_score"]
    merged["priority_level"] = rule["priority_level"]
    merged["is_tech_job"] = rule["is_tech_job"]
    merged["is_tech_company"] = rule["is_tech_company"]
    merged["company_sector"] = rule["company_sector"]
    merged["score_reason"] = rule["score_reason"]
    if rule.get("red_flags"):
        merged["red_flags"] = list(dict.fromkeys(rule["red_flags"] + llm.get("red_flags", [])))
    merged["outreach_tips"] = f"{rule['outreach_tips']}\n\n{llm.get('outreach_tips', '')}".strip()
    merged["summary"] = f"{rule['score_reason']}\n\n{llm.get('summary', '')}".strip()
    if not merged.get("industry"):
        merged["industry"] = rule.get("industry", "")
    if (
        rule.get("company_size_estimate")
        and rule["company_size_estimate"] != "UNKNOWN"
        and merged.get("company_size_estimate", "UNKNOWN") == "UNKNOWN"
    ):
        merged["company_size_estimate"] = rule["company_size_estimate"]
    return merged
