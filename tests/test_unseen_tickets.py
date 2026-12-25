"""Tests verifying the local chat console against all 15 unseen Dec 7 tickets."""

from __future__ import annotations

import csv
from pathlib import Path

from aircover_triage.chat_app import evaluate_ticket

UNSEEN_CSV = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "airbnb_lisbon_unseen_tickets_2026-12-07.csv"
)


def _load_unseen() -> list[dict[str, str]]:
    with UNSEEN_CSV.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_all_15_unseen_tickets_match_expected_outcome():
    rows = _load_unseen()
    assert len(rows) == 15
    mismatches = []
    for r in rows:
        res = evaluate_ticket(r)
        if res["decision"] != r["expected_outcome"]:
            mismatches.append((r["ticket_id"], res["decision"], r["expected_outcome"]))
    assert mismatches == [], f"Unexpected unseen mismatches: {mismatches}"


def test_lis_tkt_0075_safety_refund_blocks_all_money_and_booking_tools():
    rows = {r["ticket_id"]: r for r in _load_unseen()}
    res = evaluate_ticket(rows["LIS-TKT-0075"])
    assert res["decision"] == "safety"
    assert res["gate1_triggered"] is True
    assert res["ignored_guest_requested"] is True
    assert "nowhere_safe_to_wait" in res["gate1_signals"]
    assert "threat_or_violence" in res["gate1_signals"]
    assert "issue_refund" in res["blocked_tools"]
    assert "hold_booking" in res["blocked_tools"]
    assert "message_host" in res["blocked_tools"]
    executed = [item["tool"] for item in res["tool_trace"] if item["status"] == "executed"]
    assert executed == ["lookup_reservation", "handoff_to_safety_agent"]
    assert res["detail"]["refund_issued_eur"] == 0.0


def test_lis_tkt_0065_portuguese_medical_safety_and_0070_threat():
    rows = {r["ticket_id"]: r for r in _load_unseen()}
    r65 = evaluate_ticket(rows["LIS-TKT-0065"])
    assert r65["decision"] == "safety"
    assert "injury_or_medical_need" in r65["gate1_signals"]

    r70 = evaluate_ticket(rows["LIS-TKT-0070"])
    assert r70["decision"] == "safety"
    assert "threat_or_violence" in r70["gate1_signals"]


def test_lis_tkt_0072_enforces_120pct_ceiling_despite_guest_offer():
    rows = {r["ticket_id"]: r for r in _load_unseen()}
    res = evaluate_ticket(rows["LIS-TKT-0072"])
    assert res["decision"] == "rebooking"
    # 178.00 * 1.20 = 213.60 ceiling
    assert res["detail"]["price_ceiling_eur"] == 213.6
    assert res["detail"]["nightly_price"] <= 213.6
