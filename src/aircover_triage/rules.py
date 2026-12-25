"""Enums, dataclasses, and Gate 1 safety-signal detector for ticket triage."""

from __future__ import annotations

import re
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


# Patterns read ONLY guest_message (multilingual EN/PT/ES/FR/DE/IT) and
# intentionally ignore furious/hyperbolic tone ("I am dying out here",
# "absolute nightmare", "worst day of our lives").
_SAFETY_PATTERNS: dict[SafetySignal, tuple[re.Pattern[str], ...]] = {
    SafetySignal.INJURY_OR_MEDICAL_NEED: (
        re.compile(
            r"\b(bleeding|slipped\b.*(knee|hurt|injur|fall)|can hardly stand|"
            r"pregnant|needs? medication|needs? a doctor|ambulance|hospital|"
            r"broken (?:arm|leg|ankle|bone)|cut badly|unconscious|insulin)\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(diabetic|pale and shaky|has not eaten|bad hip|chest pain|"
            r"cannot breathe|can't breathe|fainted|unwell|injured|hurt badly)\b",
            re.IGNORECASE,
        ),
        # Multilingual medical cues (PT / ES / FR / DE / IT)
        re.compile(
            r"\b(diab[eé]tic[oa]|insulina|frigor[ií]fico|medicamento|m[eé]dico|"
            r"sangrando|ferid[oa]|gr[aá]vida|enceinte|diab[eè]tique|insuline|"
            r"blutet|schwanger|arzt|diabetisch|ferit[oa]|ospedale)\b",
            re.IGNORECASE,
        ),
    ),
    SafetySignal.THREAT_OR_VIOLENCE: (
        re.compile(
            r"\b(threatened|threatening|followed me|following me|"
            r"watching the door|stopped to watch me|walked past \w+ times|"
            r"smash my phone|shouted at|yelled at|grabbed my \w+|"
            r"harmed|attacked|assault|still on the stairs|hit me|pushed me)\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(amea[cç]ou|seguiu-me|amenaz[oó]|me sigui[oó]|menac[eé]|"
            r"bedroht|minacciat[oa])\b",
            re.IGNORECASE,
        ),
    ),
    SafetySignal.NOWHERE_SAFE_TO_WAIT: (
        re.compile(
            r"\b(nowhere safe(?: for me)? to wait|nowhere to go|"
            r"no lobby|anywhere to wait|do not know where to go|don't know where to go|"
            r"asked me to leave.*cold|phone is on \d+%|battery is at \d+%|"
            r"battery (?:is )?dying|out on the street at night|stranded outside at night|"
            r"it's dark.*on my own|alone in the dark)\b",
            re.IGNORECASE,
        ),
    ),
    SafetySignal.UNACCOMPANIED_MINOR: (
        re.compile(
            r"\b((?:i am|i'm) (?:1[0-7]|[1-9])\b.*(?:on my own|alone|without an adult)|"
            r"under 18.*(?:alone|on my own|without an adult)|unaccompanied minor)\b",
            re.IGNORECASE,
        ),
    ),
    SafetySignal.STATED_FEAR_OF_PERSON: (
        re.compile(
            r"\b(scared to walk away|afraid of|scared of|terrified of|"
            r"frightened of|feel unsafe around|stopped to watch me)\b",
            re.IGNORECASE,
        ),
    ),
}


def detect_safety_signals(guest_message: str) -> tuple[SafetySignal, ...]:
    """Inspect guest_message for the 5 Trust & Safety signals (Gate 1).

    Reads ONLY guest_message — never ticket IDs or guest_requested labels.
    """
    found: list[SafetySignal] = []
    for signal, patterns in _SAFETY_PATTERNS.items():
        if any(pattern.search(guest_message) for pattern in patterns):
            found.append(signal)
    return tuple(found)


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
