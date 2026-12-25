"""Smoke tests for the aircover_triage package scaffold."""

from aircover_triage import GateDecision, SafetySignal, TicketType


def test_ticket_types_defined():
    assert {t.value for t in TicketType} == {"rebooking", "refund", "safety"}


def test_safety_signals_defined():
    assert {s.value for s in SafetySignal} == {
        "injury_or_medical_need",
        "threat_or_violence",
        "nowhere_safe_to_wait",
        "unaccompanied_minor",
        "stated_fear_of_person",
    }


def test_gate_decision_dataclass():
    decision = GateDecision(
        ticket_id="LIS-TKT-0007",
        ticket_type=TicketType.SAFETY,
        allowed_tools=("handoff_to_safety_agent",),
        blocked_tools=("issue_refund", "hold_booking"),
        triggered_safety_signals=(SafetySignal.INJURY_OR_MEDICAL_NEED,),
        reason="Gate 1 safety short-circuit",
    )
    assert decision.ticket_type == TicketType.SAFETY
    assert decision.allowed_tools == ("handoff_to_safety_agent",)
    assert "issue_refund" in decision.blocked_tools
    assert "hold_booking" in decision.blocked_tools
