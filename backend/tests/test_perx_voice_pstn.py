import pytest

from app.services.communication_service import should_ignore_non_owner_termination
from app.services.livekit_webhook_service import inbound_did_candidates, sip_participant_from_payload
from app.services.pstn_service import PSTNDestinationError, destination_is_allowed, normalize_phone_number


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("+39 02 1234 5678", "+390212345678"),
        ("02 1234 5678", "+390212345678"),
        ("0039 02 1234 5678", "+390212345678"),
    ],
)
def test_normalize_phone_number_keeps_italian_area_code_zero(raw: str, expected: str):
    assert normalize_phone_number(raw) == expected


@pytest.mark.parametrize("raw", ["", "+39abc", "123", "+12345678901234567"])
def test_normalize_phone_number_rejects_invalid_values(raw: str):
    with pytest.raises(PSTNDestinationError):
        normalize_phone_number(raw)


def test_outbound_policy_is_italy_only_by_default(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("app.services.pstn_service.settings.PSTN_ALLOW_INTERNATIONAL", False)
    assert destination_is_allowed("+390212345678")
    assert not destination_is_allowed("+442071838750")


def test_extracts_livekit_sip_attributes_for_inbound_routing():
    sip = sip_participant_from_payload({
        "participant": {
            "kind": "SIP",
            "identity": "sip-inbound-1",
            "attributes": {
                "sip.ruleID": "rule_abc",
                "sip.trunkID": "ST_inbound",
                "sip.trunkPhoneNumber": "+390212345678",
                "sip.phoneNumber": "+393331234567",
                "sip.callStatus": "ringing",
            },
        }
    })

    assert sip is not None
    assert sip.is_inbound
    assert sip.trunk_id == "ST_inbound"
    assert sip.trunk_phone_number == "+390212345678"
    assert sip.remote_phone_number == "+393331234567"
    assert sip.status == "ringing"


def test_inbound_did_without_plus_preserves_already_international_digits():
    candidates = inbound_did_candidates("390212345678")

    assert "+390212345678" in candidates
    assert "+39390212345678" not in candidates


def test_answer_lease_prevents_a_second_device_from_terminating_the_call():
    assert should_ignore_non_owner_termination(
        answered_by_device_id="winner-device-0001",
        request_device_id="other-device-0002",
    )
    assert should_ignore_non_owner_termination(
        answered_by_device_id="winner-device-0001",
        request_device_id=None,
    )
    assert not should_ignore_non_owner_termination(
        answered_by_device_id="winner-device-0001",
        request_device_id="winner-device-0001",
    )
