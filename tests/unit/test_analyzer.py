"""Unit tests for AnalyzerAgent."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from agents.analyzer import AnalyzerAgent
from core.constants import PriorityLevel
from core.exceptions import AnalysisError


def _make_litellm_response(arguments: dict, prompt_tokens=1000, completion_tokens=500):
    mock_tool_call = MagicMock()
    mock_tool_call.function.arguments = json.dumps(arguments)
    mock_choice = MagicMock()
    mock_choice.message.tool_calls = [mock_tool_call]
    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    mock_response.usage.prompt_tokens = prompt_tokens
    mock_response.usage.completion_tokens = completion_tokens
    mock_response.model = "anthropic/claude-sonnet-4-6"
    return mock_response


class TestAnalyzerAgent:

    async def test_analyze_returns_valid_analysis(self, sample_job_post, mock_llm_analysis):
        agent = AnalyzerAgent()
        result = await agent.analyze(sample_job_post)

        assert result.job_post_id == sample_job_post.id
        assert result.summary == "Lead test."
        assert result.lead_score == 80
        assert result.priority_level == PriorityLevel.HIGH
        assert "DRH" in result.decision_maker_titles

    async def test_analyze_handles_api_error(self, sample_job_post):
        with patch("litellm.acompletion", new_callable=AsyncMock, side_effect=Exception("API error")), patch(
            "groq.AsyncGroq", side_effect=Exception("API error")
        ):
            agent = AnalyzerAgent()
            with pytest.raises(AnalysisError):
                await agent.analyze(sample_job_post)

    async def test_analyze_handles_missing_tool_use(self, sample_job_post):
        mock_choice = MagicMock()
        mock_choice.message.tool_calls = []
        mock_response = MagicMock()
        mock_response.choices = [mock_choice]
        mock_response.usage.prompt_tokens = 100
        mock_response.usage.completion_tokens = 50
        mock_response.model = "anthropic/claude-sonnet-4-6"

        with patch("litellm.acompletion", new_callable=AsyncMock, return_value=mock_response), patch(
            "groq.AsyncGroq"
        ) as mock_groq:
            groq_client = AsyncMock()
            groq_client.chat.completions.create = AsyncMock(return_value=mock_response)
            mock_groq.return_value = groq_client
            agent = AnalyzerAgent()
            with pytest.raises(AnalysisError, match="did not call"):
                await agent.analyze(sample_job_post)

    def test_system_prompt_is_in_french(self):
        agent = AnalyzerAgent()
        prompt = agent._system_prompt()
        assert "france" in prompt.lower() or "français" in prompt.lower()

    def test_build_prompt_includes_job_data(self, sample_job_post):
        agent = AnalyzerAgent()
        prompt = agent._build_prompt(sample_job_post)
        assert sample_job_post.title in prompt
        assert sample_job_post.company.name in prompt
