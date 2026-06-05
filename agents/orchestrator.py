"""Backward-compatible alias — use agents.job_pipeline instead."""

from agents.job_pipeline import (
    JobPipeline,
    _analysis_to_read,
    _company_to_read,
    _contact_to_read,
    _model_to_read,
    _profile_to_read,
    job_pipeline,
)


class OrchestratorAgent:
    """Alias de JobPipeline pour compatibilité."""

    async def run_full_scan(self, source_slug: str | None = None):
        return await job_pipeline.run(source_slug)


orchestrator = OrchestratorAgent()

__all__ = [
    "JobPipeline",
    "OrchestratorAgent",
    "job_pipeline",
    "orchestrator",
    "_model_to_read",
    "_company_to_read",
    "_contact_to_read",
    "_analysis_to_read",
    "_profile_to_read",
]
