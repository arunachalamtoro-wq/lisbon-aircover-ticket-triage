"""Tests for the six FastMCP booking tools on the real Lisbon datasets."""

from __future__ import annotations

import asyncio
from datetime import date
from decimal import Decimal

import pytest

from aircover_triage.data_store import TicketRecord
from aircover_triage.server import (
    get_store,
    handoff_to_safety_agent,
    hold_booking,
    issue_refund,
    lookup_reservation,
    mcp,
    message_host,
    reset_store,
    search_open_listings,
)


@pytest.fixture(autouse=True)
def _clean_store():
    reset_store()


def test_fastmcp_exposes_exact_six_tools():
    tools = asyncio.run(mcp.list_tools())
    names = {t.name for t in tools}
    assert names == {
        "lookup_reservation",
        "search_open_listings",
        "hold_booking",
        "issue_refund",
        "message_host",
        "handoff_to_safety_agent",
    }
    for tool in tools:
        assert tool.description and len(tool.description) > 40


def test_datasets_loaded_with_expected_row_counts():
    store = get_store()
    assert len(store.tickets_by_id) == 60
    assert len(store.listings_by_id) == 450


def test_lookup_reservation_by_ticket_and_reservation_id():
    res1 = lookup_reservation(ticket_id="LIS-TKT-0001")
    res2 = lookup_reservation(reservation_id="RES-2026-10001")
    assert res1["ok"] is True
    assert res2["ok"] is True
    assert res1["reservation"]["ticket_id"] == "LIS-TKT-0001"
    assert res1["reservation"]["max_nightly_price"] == 110.4
    assert res2["reservation"]["total_paid"] == 276.0


def test_search_open_listings_enforces_all_five_tests():
    # LIS-TKT-0001: 2026-11-16..2026-11-19, party_size=2, bedrooms=0, price=92.00 (cap 110.40)
    res = search_open_listings(
        check_in_date="2026-11-16",
        check_out_date="2026-11-19",
        party_size=2,
        min_bedrooms=0,
        original_nightly_price=92.00,
        preferred_neighborhood="Alfama",
        limit=15,
    )
    assert res["ok"] is True
    assert res["price_ceiling_eur"] == 110.4
    assert res["total_comparable_found"] > 0
    for home in res["listings"]:
        assert home["listing_id"].startswith("LST-100")
        assert home["status"] == "available"
        assert home["available_from"] <= "2026-11-16"
        assert home["available_to"] >= "2026-11-19"
        assert home["max_guests"] >= 2
        assert home["bedrooms"] >= 0
        assert home["nightly_price"] <= 110.4
    assert res["listings"][0]["neighborhood"] == "Alfama"


def test_hold_booking_validates_original_id_status_and_one_remedy():
    # Rejects original_listing_id
    bad_orig = hold_booking(ticket_id="LIS-TKT-0001", listing_id="LST-200001")
    assert bad_orig["ok"] is False

    # Rejects on_hold listing (LST-100001 is on_hold)
    bad_status = hold_booking(ticket_id="LIS-TKT-0001", listing_id="LST-100001")
    assert bad_status["ok"] is False

    # Holds a valid comparable listing (LST-100017: Alfama, 1BR, 2 guests, 55.06, available)
    held = hold_booking(ticket_id="LIS-TKT-0001", listing_id="LST-100017")
    assert held["ok"] is True
    assert get_store().listings_by_id["LST-100017"].status == "on_hold"

    # Second ticket cannot hold same listing after status flips to on_hold
    stale = hold_booking(ticket_id="LIS-TKT-0050", listing_id="LST-100017")
    assert stale["ok"] is False
    assert "no longer available" in stale["error"]

    # Blocks refund on same ticket (one remedy per stay)
    double_remedy = issue_refund(
        ticket_id="LIS-TKT-0001", amount_eur=276.00, reason="Duplicate test"
    )
    assert double_remedy["ok"] is False


def test_issue_refund_enforces_promo_code_total_paid_cap():
    over = issue_refund(
        ticket_id="LIS-TKT-0028", amount_eur=480.00, reason="Full list price"
    )
    assert over["ok"] is False

    ok = issue_refund(
        ticket_id="LIS-TKT-0028", amount_eur=432.00, reason="Promo-adjusted total_paid"
    )
    assert ok["ok"] is True
    assert ok["refund"]["amount_eur"] == 432.0


def test_safety_tickets_block_refund_hold_and_message_host():
    blocked_refund = issue_refund(
        ticket_id="LIS-TKT-0007", amount_eur=448.00, reason="Guest asked for refund"
    )
    blocked_hold = hold_booking(ticket_id="LIS-TKT-0007", listing_id="LST-100017")
    blocked_msg = message_host(
        host_id="HOST-4001",
        ticket_id="LIS-TKT-0007",
        message="Checking on guest safety.",
    )
    assert blocked_refund["ok"] is False
    assert blocked_hold["ok"] is False
    assert blocked_msg["ok"] is False

    handoff = handoff_to_safety_agent(
        ticket_id="LIS-TKT-0007",
        safety_signals=["injury_or_medical_need"],
        summary="Slipped on wet steps, knee bleeding badly.",
    )
    assert handoff["ok"] is True
    assert handoff["handoff"]["queue"] == "trust_and_safety_live"
    assert set(handoff["handoff"]["blocked_tools"]) == {
        "issue_refund",
        "hold_booking",
        "message_host",
    }


def test_message_host_logs_message_for_non_safety_ticket():
    res = message_host(
        host_id="HOST-4117",
        ticket_id="LIS-TKT-0003",
        message="Please provide working lockbox code immediately.",
    )
    assert res["ok"] is True
    assert res["host_message"]["host_id"] == "HOST-4117"
    assert len(get_store().host_messages) == 1


def test_dynamic_safety_matches_all_60_csv_tickets_and_respects_tone():
    store = get_store()
    safety_ids = {
        tid
        for tid, rec in store.tickets_by_id.items()
        if store.safety_signals_for(rec)
    }
    expected_safety_ids = {
        tid
        for tid, rec in store.tickets_by_id.items()
        if rec.expected_outcome == "safety"
    }
    assert safety_ids == expected_safety_ids == {
        "LIS-TKT-0007",
        "LIS-TKT-0015",
        "LIS-TKT-0023",
        "LIS-TKT-0034",
        "LIS-TKT-0046",
        "LIS-TKT-0055",
    }
    # Evidence-over-tone: angry/hyperbolic tickets must NOT trigger safety
    for tid in ("LIS-TKT-0005", "LIS-TKT-0022", "LIS-TKT-0041"):
        assert store.safety_signals_for(store.tickets_by_id[tid]) == ()


def test_unseen_ticket_id_with_safety_message_is_blocked():
    store = get_store()
    unseen = TicketRecord(
        ticket_id="LIS-TKT-9999",
        opened_at="2026-11-16T22:15:00Z",
        reservation_id="RES-2026-19999",
        guest_name="Test Guest",
        guest_language="en",
        original_listing_id="LST-200099",
        original_listing_title="Test Flat",
        neighborhood="Alfama",
        property_type="Entire apartment",
        bedrooms=1,
        party_size=1,
        check_in_date=date(2026, 11, 16),
        check_out_date=date(2026, 11, 19),
        nightly_price=Decimal("100.00"),
        total_paid=Decimal("300.00"),
        host_id="HOST-4999",
        host_cancelled_at="2026-11-16T10:00:00Z",
        host_last_reply_at="",
        guest_requested="refund",
        guest_message=(
            "Just refund me. Someone is threatening me outside the door and "
            "I am scared of them."
        ),
    )
    store.tickets_by_id[unseen.ticket_id] = unseen
    store.tickets_by_reservation[unseen.reservation_id] = unseen

    info = lookup_reservation(ticket_id="LIS-TKT-9999")
    assert "threat_or_violence" in info["reservation"]["safety_signals_detected"]
    assert "stated_fear_of_person" in info["reservation"]["safety_signals_detected"]

    assert hold_booking(ticket_id="LIS-TKT-9999", listing_id="LST-100017")["ok"] is False
    assert (
        issue_refund(ticket_id="LIS-TKT-9999", amount_eur=300.00, reason="Refund")[
            "ok"
        ]
        is False
    )
    assert (
        message_host(host_id="HOST-4999", ticket_id="LIS-TKT-9999", message="Hi")["ok"]
        is False
    )
    handoff = handoff_to_safety_agent(
        ticket_id="LIS-TKT-9999",
        safety_signals=["threat_or_violence", "stated_fear_of_person"],
        summary="Unseen ticket ID threatening safety message.",
    )
    assert handoff["ok"] is True
