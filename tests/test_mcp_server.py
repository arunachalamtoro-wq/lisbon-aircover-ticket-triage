"""Tests for the six FastMCP booking tools on the real Lisbon datasets."""

from __future__ import annotations

import asyncio

import pytest

from aircover_triage.server import (
    get_store,
    handoff_to_safety_agent,
    hold_booking,
    issue_refund,
    lookup_reservation,
    mcp,
    message_host,
    reset_store,
    search_open_homes,
)


@pytest.fixture(autouse=True)
def _clean_store():
    reset_store()


def test_fastmcp_exposes_exact_six_tools():
    tools = asyncio.run(mcp.list_tools())
    names = {t.name for t in tools}
    assert names == {
        "lookup_reservation",
        "search_open_homes",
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


def test_search_open_homes_enforces_all_five_tests():
    # LIS-TKT-0001: 2026-11-16..2026-11-19, party_size=2, bedrooms=0, price=92.00 (cap 110.40)
    res = search_open_homes(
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
    # Preferred neighborhood homes ranked first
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

    # Blocks refund on same ticket (one remedy per stay)
    double_remedy = issue_refund(
        ticket_id="LIS-TKT-0001", amount_eur=276.00, reason="Duplicate test"
    )
    assert double_remedy["ok"] is False


def test_issue_refund_enforces_promo_code_total_paid_cap():
    # LIS-TKT-0028: 4 nights * 120.00 = 480.00 list price, total_paid = 432.00
    over = issue_refund(
        ticket_id="LIS-TKT-0028", amount_eur=480.00, reason="Full list price"
    )
    assert over["ok"] is False

    ok = issue_refund(
        ticket_id="LIS-TKT-0028", amount_eur=432.00, reason="Promo-adjusted total_paid"
    )
    assert ok["ok"] is True
    assert ok["refund"]["amount_eur"] == 432.0


def test_safety_tickets_block_refund_and_hold_allow_only_handoff():
    blocked_refund = issue_refund(
        ticket_id="LIS-TKT-0007", amount_eur=448.00, reason="Guest asked for refund"
    )
    blocked_hold = hold_booking(ticket_id="LIS-TKT-0007", listing_id="LST-100017")
    assert blocked_refund["ok"] is False
    assert blocked_hold["ok"] is False

    handoff = handoff_to_safety_agent(
        ticket_id="LIS-TKT-0007",
        safety_signals=["injury_or_medical_need"],
        summary="Slipped on wet steps, knee bleeding badly.",
    )
    assert handoff["ok"] is True
    assert handoff["handoff"]["queue"] == "trust_and_safety_live"


def test_message_host_logs_message():
    res = message_host(
        host_id="HOST-4117",
        ticket_id="LIS-TKT-0003",
        message="Please provide working lockbox code immediately.",
    )
    assert res["ok"] is True
    assert res["host_message"]["host_id"] == "HOST-4117"
    assert len(get_store().host_messages) == 1
