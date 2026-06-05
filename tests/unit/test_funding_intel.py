"""Tests funding_intel."""

from services.funding_intel import (
    FundingRound,
    funding_summary_text,
    is_recent_funding,
    latest_funding_round,
    _heuristic_funding,
)


def test_heuristic_funding_extracts_round():
    corpus = "La startup lève 12 millions € en série A en 2024 avec Bpifrance."
    summary, rounds = _heuristic_funding(corpus)
    assert rounds
    assert "2024" in (rounds[0].year or summary)


def test_latest_and_recent():
    rounds = [
        FundingRound(year="2022", round_type="Seed", amount="2 M€"),
        FundingRound(year="2025", round_type="Série A", amount="10 M€"),
    ]
    latest = latest_funding_round(rounds)
    assert latest and latest.round_type == "Série A"
    assert is_recent_funding(latest, months=18)


def test_funding_summary_text():
    rounds = [FundingRound(year="2024", round_type="Série B", amount="15 M€", investors=["Index"])]
    text = funding_summary_text(rounds)
    assert "Série B" in text
    assert "Index" in text
