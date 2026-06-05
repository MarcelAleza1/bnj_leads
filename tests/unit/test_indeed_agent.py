"""Unit tests for IndeedFranceAgent."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from agents.search.recruitment.indeed_france_agent import IndeedFranceAgent


SAMPLE_HTML = """
<html><body>
<div class="job_seen_beacon" data-jk="abc123">
  <h2 class="jobTitle"><a data-jk="abc123" href="/viewjob?jk=abc123">Directeur Commercial H/F</a></h2>
  <span class="companyName">Acme France</span>
  <div class="companyLocation">Paris (75)</div>
  <div class="job-snippet">Piloter la stratégie commerciale B2B.</div>
</div>
</body></html>
"""


class TestIndeedFranceAgent:

    async def test_parse_search_results(self):
        agent = IndeedFranceAgent()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.text = SAMPLE_HTML
        mock_response.raise_for_status = MagicMock()

        with patch.object(agent, "get", new_callable=AsyncMock, return_value=mock_response):
            async with agent:
                jobs = await agent._search_query("directeur")

        assert len(jobs) == 1
        assert jobs[0].title == "Directeur Commercial H/F"
        assert jobs[0].company_name == "Acme France"
        assert jobs[0].external_id == "indeed_abc123"

    def test_normalize_company_name(self):
        assert IndeedFranceAgent.normalize_company_name("Acme France SAS") == "acme france sas"

    def test_extract_email(self):
        text = "Contact: jean.dupont@acme.fr pour candidater"
        assert IndeedFranceAgent.extract_email(text) == "jean.dupont@acme.fr"

    async def test_health_check_uses_base_url(self):
        agent = IndeedFranceAgent()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.raise_for_status = MagicMock()

        with patch.object(agent, "get", new_callable=AsyncMock, return_value=mock_response):
            ok = await agent.health_check()
        assert ok is True
