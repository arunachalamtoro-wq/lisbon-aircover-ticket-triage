"""Stub enums and dataclasses for ticket types, safety signals, and gate decisions."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum


class TicketType(str, Enum):
    REBOOKING = "rebooking"
    REFUND = "refund"
    SAFETY = "safety"


class SafetySignal(str, Enum):
    INJURY_OR_MEDICAL_NEED = "injury_or_medical_need"
    THREAT_OR_VIOLENCE = "threat_or_violence"
    NOWHERE_SAFE_TO_WAIT = "nowhere_safe_to_wait"
    UNACCOMPANIED_MINOR = "unaccompanied_minor"
    STATED_FEAR_OF_PERSON = "stated_fear_of_person"


@dataclass(frozen=True)
class GateDecision:
    """Result of passing a ticket through Gate 1 -> Gate 2 -> Gate 3."""

    ticket_id: str
    ticket_type: TicketType
    allowed_tools: tuple[str, ...]
    blocked_tools: tuple[str, ...]
    triggered_safety_signals: tuple[SafetySignal, ...] = ()
    qualified: bool = True
    max_refund_amount: Decimal | None = None
    max_nightly_price: Decimal | None = None
    reason: str = ""
