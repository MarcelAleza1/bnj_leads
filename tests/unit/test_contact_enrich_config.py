"""Tests mode enrichissement contacts."""

from core.config import Settings


def test_contact_apis_disabled_by_default():
    s = Settings(
        contact_enrich_use_apis=False,
        hunter_api_key="hk_test",
        apollo_api_key="ap_test",
    )
    assert s.contact_uses_paid_apis is False


def test_contact_apis_enabled_when_flag_on():
    s = Settings(
        contact_enrich_use_apis=True,
        hunter_api_key="hk_test",
    )
    assert s.contact_uses_paid_apis is True
