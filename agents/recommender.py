"""
Recommender Agent — Matches job leads with search profiles (veille criteria).
"""

from core.exceptions import RecommendationError
from core.llm import llm_client
from core.logging_config import get_logger
from core.schemas import (
    JobAnalysisRead,
    JobPostRead,
    RecommendationCreate,
    SearchProfileRead,
)

log = get_logger(__name__)

RECOMMENDATION_TOOL = {
    "type": "function",
    "function": {
        "name": "save_recommendations",
        "description": "Save matching search profiles for this job lead",
        "parameters": {
            "type": "object",
            "properties": {
                "recommendations": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "profile_name": {
                                "type": "string",
                                "description": "Exact name of the search profile",
                            },
                            "match_score": {
                                "type": "integer",
                                "minimum": 0,
                                "maximum": 100,
                            },
                            "match_reasoning": {
                                "type": "string",
                                "description": "2-3 phrases en français expliquant la correspondance",
                            },
                            "matching_criteria": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "Critères correspondants: secteur, taille, région, titre...",
                            },
                        },
                        "required": ["profile_name", "match_score", "match_reasoning", "matching_criteria"],
                    },
                }
            },
            "required": ["recommendations"],
        },
    },
}


class RecommenderAgent:
    """Matches job leads with configured search profiles."""

    async def recommend(
        self,
        job_post: JobPostRead,
        analysis: JobAnalysisRead,
        profiles: list[SearchProfileRead],
    ) -> list[RecommendationCreate]:
        if not profiles:
            return []

        prompt = self._build_prompt(job_post, analysis, profiles)

        try:
            result, _tokens = await llm_client.call_with_tool(
                messages=[{"role": "user", "content": prompt}],
                tool=RECOMMENDATION_TOOL,
                system=self._system_prompt(),
                max_tokens=4096,
            )

            raw_recs = result.get("recommendations", [])
            profile_by_name = {p.name: p for p in profiles}
            results = []

            for rec in raw_recs[:10]:
                name = rec.get("profile_name", "")
                profile = profile_by_name.get(name) or next(
                    (p for p in profiles if name.lower() in p.name.lower()),
                    None,
                )
                if not profile:
                    log.warning("recommender.profile_not_found", name=name)
                    continue
                if rec["match_score"] < 45:
                    continue
                results.append(RecommendationCreate(
                    job_post_id=job_post.id,
                    search_profile_id=profile.id,
                    match_score=rec["match_score"],
                    match_reasoning=rec["match_reasoning"],
                    matching_criteria=rec.get("matching_criteria", []),
                ))

            log.info(
                "recommender.done",
                job_post_id=str(job_post.id),
                matched=len(results),
            )
            return results

        except RecommendationError:
            raise
        except ValueError as e:
            raise RecommendationError(str(e)) from e
        except Exception as e:
            raise RecommendationError(f"Recommendation error ({llm_client.model}): {e}") from e

    def _system_prompt(self) -> str:
        return """Tu es un expert en qualification de leads B2B en France.
        Tu fais correspondre des offres d'emploi avec des profils de veille configurés.
        Évalue: secteur, taille entreprise, région, type de poste, niveau de séniorité.
        Score >= 45 pour recommander. Réponds en français."""

    def _build_prompt(
        self,
        job: JobPostRead,
        analysis: JobAnalysisRead,
        profiles: list[SearchProfileRead],
    ) -> str:
        company_name = job.company.name if job.company else "—"
        profiles_text = []
        for p in profiles:
            profiles_text.append(
                f"- **{p.name}**\n"
                f"  Secteurs: {', '.join(p.target_industries[:5]) or '—'}\n"
                f"  Tailles: {', '.join(p.target_company_sizes[:3]) or '—'}\n"
                f"  Titres: {', '.join(p.target_job_titles[:5]) or '—'}\n"
                f"  Régions: {', '.join(p.target_regions[:3]) or '—'}"
            )

        return f"""Matche ce lead recrutement avec nos profils de veille:

## LEAD
- **Poste**: {job.title}
- **Entreprise**: {company_name}
- **Localisation**: {job.location}
- **Résumé**: {analysis.summary[:400]}
- **Secteur**: {analysis.industry}
- **Taille estimée**: {analysis.company_size_estimate}
- **Décisionnaires cibles**: {', '.join(analysis.decision_maker_titles[:4])}
- **Score lead**: {analysis.lead_score}/100

## PROFILS DE VEILLE ({len(profiles)})

{chr(10).join(profiles_text)}

---
Retourne uniquement les profils avec score >= 45, ordonnés par score décroissant."""


recommender_agent = RecommenderAgent()
