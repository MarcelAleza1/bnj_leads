"""Schémas API levées de fonds — séparés de l'outreach."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class FundingRoundOut(BaseModel):
    year: str = ""
    round_type: str = ""
    amount: str = ""
    investors: list[str] = Field(default_factory=list)
    source_url: str = ""
    notes: str = ""


class FundingLeadOut(BaseModel):
    job_id: uuid.UUID
    job_title: str = ""
    company_name: str = ""
    company_website: str = ""
    location: str = ""
    lead_score: int | None = None
    funding_summary: str = ""
    recent_funding: bool = False
    last_funding_label: str = ""
    rounds_count: int = 0
    researched_at: str = ""


class FundingLeadListOut(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[FundingLeadOut]


class FundingDetailOut(BaseModel):
    job_id: uuid.UUID
    job_title: str = ""
    company_name: str = ""
    company_website: str = ""
    funding_summary: str = ""
    recent_funding: bool = False
    last_funding_label: str = ""
    rounds: list[FundingRoundOut] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    researched_at: str = ""


class FundingStatsOut(BaseModel):
    total_companies: int = 0
    with_funding_data: int = 0
    with_recent_funding: int = 0


class FundingResearchOut(BaseModel):
    ok: bool = False
    message: str = ""
    detail: FundingDetailOut | None = None
