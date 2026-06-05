"""
Analyzer Agent — Uses an LLM to analyze job posts and identify decision makers.
"""

from core.config import settings
from core.constants import CompanySize, PriorityLevel
from core.exceptions import AnalysisError
from core.llm import llm_client
from core.logging_config import get_logger
from core.schemas import JobAnalysisCreate, JobPostRead

log = get_logger(__name__)

ANALYSIS_TOOL = {
    "type": "function",
    "function": {
        "name": "save_job_analysis",
        "description": "Save the structured analysis of a French job posting for B2B lead generation",
        "parameters": {
            "type": "object",
            "properties": {
                "summary": {
                    "type": "string",
                    "description": "Résumé en 3-5 phrases du poste, de l'entreprise et du contexte de recrutement",
                },
                "key_skills": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Compétences clés requises pour le poste",
                },
                "seniority_level": {
                    "type": "string",
                    "description": "Niveau: Junior, Confirmé, Senior, Directeur, C-Level",
                },
                "company_size_estimate": {
                    "type": "string",
                    "enum": ["1-10", "11-50", "51-200", "201-500", "501-1000", "1000+", "UNKNOWN"],
                    "description": "Estimation de la taille de l'entreprise",
                },
                "decision_maker_titles": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Titres des décisionnaires probables à contacter (DRH, DG, Directeur Commercial...)",
                },
                "industry": {
                    "type": "string",
                    "description": "Secteur d'activité de l'entreprise",
                },
                "lead_score": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 100,
                    "description": "Score 0-100: qualité du lead B2B (poste décisionnaire, entreprise identifiable, signaux d'achat)",
                },
                "priority_level": {
                    "type": "string",
                    "enum": ["HIGH", "MEDIUM", "LOW"],
                },
                "outreach_tips": {
                    "type": "string",
                    "description": "2-3 conseils concrets en français pour contacter le décisionnaire",
                },
                "red_flags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Signaux d'alerte: cabinet de recrutement, poste pourvu, entreprise floue...",
                },
            },
            "required": [
                "summary", "key_skills", "seniority_level", "company_size_estimate",
                "decision_maker_titles", "industry", "lead_score", "priority_level",
                "outreach_tips", "red_flags",
            ],
        },
    },
}


class AnalyzerAgent:
    """AI-powered job post analyzer for French decision-maker leads."""

    async def analyze(self, job_post: JobPostRead) -> JobAnalysisCreate:
        prompt = self._build_prompt(job_post)

        try:
            analysis_data, tokens_used = await llm_client.call_with_tool(
                messages=[{"role": "user", "content": prompt}],
                tool=ANALYSIS_TOOL,
                system=self._system_prompt(),
                max_tokens=settings.llm_max_tokens,
            )

            log.info(
                "analyzer.done",
                job_post_id=str(job_post.id),
                score=analysis_data.get("lead_score"),
                tokens=tokens_used,
                model=llm_client.model,
            )

            size_raw = analysis_data.get("company_size_estimate", "UNKNOWN")
            try:
                company_size = CompanySize(size_raw)
            except ValueError:
                company_size = CompanySize.UNKNOWN

            return JobAnalysisCreate(
                job_post_id=job_post.id,
                summary=analysis_data["summary"],
                key_skills=analysis_data["key_skills"],
                seniority_level=analysis_data["seniority_level"],
                company_size_estimate=company_size,
                decision_maker_titles=analysis_data["decision_maker_titles"],
                industry=analysis_data["industry"],
                lead_score=analysis_data["lead_score"],
                priority_level=PriorityLevel(analysis_data["priority_level"]),
                outreach_tips=analysis_data["outreach_tips"],
                red_flags=analysis_data["red_flags"],
                model_used=llm_client.model,
                tokens_used=tokens_used,
            )

        except AnalysisError:
            raise
        except ValueError as e:
            raise AnalysisError(str(e)) from e
        except Exception as e:
            raise AnalysisError(f"Analysis error ({llm_client.model}): {e}") from e

    def _system_prompt(self) -> str:
        return """Tu es un expert en prospection B2B et recrutement en France.
        Tu analyses des offres d'emploi pour identifier des leads commerciaux de qualité:
        entreprises qui recrutent des profils décisionnaires ou stratégiques.

        Ta mission:
        1. Comprendre le poste et le contexte de l'entreprise
        2. Estimer la taille de l'entreprise (PME, ETI, grand groupe)
        3. Identifier les titres de décisionnaires à contacter (pas le candidat, mais qui décide de l'achat/recrutement)
        4. Évaluer la qualité du lead pour une approche commerciale

        Scoring lead (0-100):
        - 80-100: Poste direction/C-level, entreprise identifiable, signaux forts de recrutement actif
        - 60-79: Poste senior/manager, entreprise claire, bon potentiel
        - 40-59: Poste intermédiaire ou entreprise peu identifiable
        - 0-39: Cabinet de recrutement, poste junior, ou lead peu actionnable

        Réponds toujours en français."""

    def _build_prompt(self, job: JobPostRead) -> str:
        company_name = job.company.name if job.company else "Non précisé"
        company_size = job.company.company_size if job.company else "UNKNOWN"
        company_industry = job.company.industry if job.company else "—"
        location = job.location or "—"
        salary_str = "Non spécifié"
        if job.salary_min and job.salary_max:
            salary_str = f"{job.salary_currency} {job.salary_min:,.0f} – {job.salary_max:,.0f}"
        elif job.salary_max:
            salary_str = f"Jusqu'à {job.salary_currency} {job.salary_max:,.0f}"

        recruiter = ""
        if job.recruiter_name:
            recruiter = f"- **Recruteur mentionné**: {job.recruiter_name} ({job.recruiter_title or '—'})"

        return f"""Analyse cette offre d'emploi française pour identifier des décisionnaires à contacter:

## Poste
- **Titre**: {job.title}
- **Entreprise**: {company_name}
- **Taille estimée**: {company_size}
- **Secteur**: {company_industry}
- **Localisation**: {location}
- **Type**: {job.employment_type}
- **Salaire**: {salary_str}
{recruiter}
- **URL**: {job.url}

## Description
{job.description[:4000] if job.description else "Non disponible"}

## Contenu brut
{job.raw_content[:2000] if job.raw_content else "Non disponible"}

---
Contexte: Nous cherchons des décisionnaires français (DG, DRH, Directeurs...) dans des entreprises qui recrutent activement.
Analyse ce poste et appelle l'outil save_job_analysis avec tes conclusions."""


analyzer_agent = AnalyzerAgent()
