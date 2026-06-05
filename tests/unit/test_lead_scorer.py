import pytest

from agents.lead_scorer import (
    classify_company_sector,
    is_tech_job,
    merge_with_llm_analysis,
    score_lead,
    to_analysis_dict,
)
from core.constants import PriorityLevel


class TestIsTechJob:
    def test_developer_title(self):
        assert is_tech_job("Développeur Python H/F")

    def test_non_tech_title(self):
        assert not is_tech_job("Directeur Commercial")


class TestCompanySector:
    def test_tech_company(self):
        is_tech, sector = classify_company_sector(company_name="Capgemini")
        assert is_tech is True
        assert sector == "tech"

    def test_non_tech_company(self):
        is_tech, sector = classify_company_sector(
            company_name="Carrefour",
            description="Grande distribution alimentaire",
        )
        assert is_tech is False
        assert sector == "non_tech"

    def test_unknown_sector(self):
        is_tech, sector = classify_company_sector(company_name="Acme SAS")
        assert is_tech is False
        assert sector == "unknown"


class TestScoreLead:
    def test_tech_job_non_tech_company_high_score(self):
        result = score_lead(
            title="Développeur Full Stack",
            company_name="Carrefour",
            description="Grande distribution, recrutement digital",
        )
        assert result.is_tech_job is True
        assert result.is_tech_company is False
        assert result.lead_score >= 85
        assert result.priority_level == PriorityLevel.HIGH

    def test_tech_job_tech_company_low_score(self):
        result = score_lead(
            title="Ingénieur DevOps",
            company_name="Capgemini",
        )
        assert result.is_tech_job is True
        assert result.is_tech_company is True
        assert result.lead_score <= 40
        assert result.priority_level == PriorityLevel.LOW

    def test_non_tech_job_low_score(self):
        result = score_lead(
            title="Directeur Commercial",
            company_name="Renault",
            description="Industrie automobile",
        )
        assert result.is_tech_job is False
        assert result.lead_score <= 50

    def test_to_analysis_dict_includes_metadata(self):
        result = score_lead(title="Data Engineer", company_name="BNP Paribas")
        data = to_analysis_dict(result)
        assert data["is_tech_job"] is True
        assert "score_reason" in data
        assert data["lead_score"] == result.lead_score

    def test_merge_with_llm_overrides_score(self):
        rule = to_analysis_dict(
            score_lead(title="Développeur Java", company_name="Carrefour")
        )
        llm = {
            "summary": "Résumé IA",
            "key_skills": ["Java"],
            "lead_score": 95,
            "priority_level": "HIGH",
            "outreach_tips": "Conseil IA",
            "red_flags": [],
        }
        merged = merge_with_llm_analysis(rule, llm)
        assert merged["lead_score"] == rule["lead_score"]
        assert merged["is_tech_job"] is True
        assert "Résumé IA" in merged["summary"]
