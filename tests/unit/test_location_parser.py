"""Tests location_parser."""

from services.location_parser import parse_location_heuristic


def test_strip_linkedin_location_noise():
    raw = "Paris et périphérie Soyez un des premiers candidats il y a 1 jour"
    info = parse_location_heuristic(raw)
    assert info.city == "Paris et périphérie"
    assert "candidat" not in info.clean_location.lower()
    assert "il y a" not in info.clean_location.lower()


def test_strip_location_noise_helper():
    from services.location_parser import strip_location_noise

    assert strip_location_noise("Lyon il y a 3 jours") == "Lyon"


def test_parse_messy_indeed_location():
    raw = "MNDTélétravail partiel à 73800 Sainte-Hélène-du-Lac"
    info = parse_location_heuristic(raw)
    assert info.postal_code == "73800"
    assert "Sainte-Hélène" in info.city
    assert "partiel" in info.remote_policy.lower()
    assert "73800" in info.clean_location


def test_parse_paris_with_dept():
    info = parse_location_heuristic("Paris (75)")
    assert "Paris" in info.city


def test_parse_lyon_france():
    info = parse_location_heuristic("Lyon, France")
    assert info.city == "Lyon"
