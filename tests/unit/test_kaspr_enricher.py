"""Tests parsing réponse Kaspr."""

from services.kaspr_enricher import _pick_email, _pick_phone


def test_pick_email_from_list():
    data = {"emails": [{"email": "john@corp.com", "status": "verified"}]}
    assert _pick_email(data) == "john@corp.com"


def test_pick_phone_from_list():
    data = {"phones": [{"phone": "+33601020304", "type": "mobile"}]}
    assert _pick_phone(data) == "+33601020304"
