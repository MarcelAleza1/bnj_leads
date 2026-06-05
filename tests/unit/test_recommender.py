"""Unit tests for RecommenderAgent."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from agents.recommender import RecommenderAgent
from core.exceptions import RecommendationError


def _make_litellm_response(arguments: dict):
    mock_tool_call = MagicMock()
    mock_tool_call.function.arguments = json.dumps(arguments)
    mock_choice = MagicMock()
    mock_choice.message.tool_calls = [mock_tool_call]
    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    mock_response.usage.prompt_tokens = 500
    mock_response.usage.completion_tokens = 200
    mock_response.model = "anthropic/claude-sonnet-4-6"
    return mock_response


class TestRecommenderAgent:

    async def test_recommend_returns_matches(
        self, sample_job_post, sample_analysis, sample_search_profile
    ):
        response = _make_litellm_response({
            "recommendations": [{
                "profile_name": sample_search_profile.name,
                "match_score": 88,
                "match_reasoning": "Correspondance sectorielle forte.",
                "matching_criteria": ["Technologie"],
            }]
        })
        with patch("litellm.acompletion", new_callable=AsyncMock, return_value=response):
            agent = RecommenderAgent()
            results = await agent.recommend(
                job_post=sample_job_post,
                analysis=sample_analysis,
                profiles=[sample_search_profile],
            )

        assert len(results) == 1
        assert results[0].match_score == 88
        assert results[0].search_profile_id == sample_search_profile.id

    async def test_recommend_returns_empty_when_no_profiles(
        self, sample_job_post, sample_analysis
    ):
        agent = RecommenderAgent()
        results = await agent.recommend(
            job_post=sample_job_post,
            analysis=sample_analysis,
            profiles=[],
        )
        assert results == []

    async def test_recommend_handles_unknown_profile(
        self, sample_job_post, sample_analysis, sample_search_profile
    ):
        response = _make_litellm_response({
            "recommendations": [{
                "profile_name": "Profil inexistant",
                "match_score": 80,
                "match_reasoning": "...",
                "matching_criteria": [],
            }]
        })
        with patch("litellm.acompletion", new_callable=AsyncMock, return_value=response):
            agent = RecommenderAgent()
            results = await agent.recommend(
                job_post=sample_job_post,
                analysis=sample_analysis,
                profiles=[sample_search_profile],
            )
        assert results == []

    async def test_recommend_handles_api_error(
        self, sample_job_post, sample_analysis, sample_search_profile
    ):
        with patch("litellm.acompletion", new_callable=AsyncMock, side_effect=Exception("API error")):
            agent = RecommenderAgent()
            with pytest.raises(RecommendationError):
                await agent.recommend(
                    job_post=sample_job_post,
                    analysis=sample_analysis,
                    profiles=[sample_search_profile],
                )
