"""
Registry of all recruitment search agents.
"""

from agents.search.base_search_agent import BaseSearchAgent

_agents: list[type[BaseSearchAgent]] | None = None


def _load_all_agents() -> list[type[BaseSearchAgent]]:
    from agents.search.recruitment.indeed_france_agent import IndeedFranceAgent
    from agents.search.recruitment.linkedin_jobs_agent import LinkedInJobsAgent

    return [
        IndeedFranceAgent,
        LinkedInJobsAgent,
    ]


def get_all_agents() -> list[type[BaseSearchAgent]]:
    global _agents
    if _agents is None:
        _agents = _load_all_agents()
    return _agents


def get_agent_by_slug(slug: str) -> type[BaseSearchAgent] | None:
    for agent_cls in get_all_agents():
        if agent_cls.source_slug == slug:
            return agent_cls
    return None


def get_agents_by_category(category: str) -> list[type[BaseSearchAgent]]:
    return [a for a in get_all_agents() if a.source_category.value == category]


def list_all_slugs() -> list[str]:
    return [a.source_slug for a in get_all_agents()]
