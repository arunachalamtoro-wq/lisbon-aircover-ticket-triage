"""Tests verifying specialist tool scoping and team module configuration."""

from __future__ import annotations

from langchain_core.tools import tool

from aircover_triage.team import (
    SPECIALIST_TOOL_SCOPES,
    filter_tools_for_agent,
    get_mcp_server_config,
)


def _fake_tools():
    @tool
    def lookup_reservation(ticket_id: str) -> str:
        """Lookup stub."""
        return ticket_id

    @tool
    def search_open_listings(party_size: int) -> str:
        """Search stub."""
        return str(party_size)

    @tool
    def hold_booking(ticket_id: str, listing_id: str) -> str:
        """Hold stub."""
        return f"{ticket_id}:{listing_id}"

    @tool
    def issue_refund(ticket_id: str, amount_eur: float) -> str:
        """Refund stub."""
        return f"{ticket_id}:{amount_eur}"

    @tool
    def message_host(host_id: str, message: str) -> str:
        """Message stub."""
        return f"{host_id}:{message}"

    @tool
    def handoff_to_safety_agent(ticket_id: str) -> str:
        """Handoff stub."""
        return ticket_id

    return [
        lookup_reservation,
        search_open_listings,
        hold_booking,
        issue_refund,
        message_host,
        handoff_to_safety_agent,
    ]


def test_safety_agent_only_gets_lookup_and_handoff():
    scoped = {t.name for t in filter_tools_for_agent("safety_agent", _fake_tools())}
    assert scoped == {"lookup_reservation", "handoff_to_safety_agent"}
    assert "issue_refund" not in scoped
    assert "hold_booking" not in scoped
    assert "message_host" not in scoped


def test_refund_agent_never_gets_hold_booking():
    scoped = {t.name for t in filter_tools_for_agent("refund_agent", _fake_tools())}
    assert scoped == {"lookup_reservation", "issue_refund", "message_host"}
    assert "hold_booking" not in scoped


def test_rebooking_agent_gets_search_hold_lookup_and_message_host():
    scoped = {t.name for t in filter_tools_for_agent("rebooking_agent", _fake_tools())}
    assert scoped == {
        "lookup_reservation",
        "search_open_listings",
        "hold_booking",
        "message_host",
    }


def test_mcp_server_config_uses_stdio_fastmcp_server():
    cfg = get_mcp_server_config()
    assert "lisbon_aircover" in cfg
    assert cfg["lisbon_aircover"]["transport"] == "stdio"
    assert cfg["lisbon_aircover"]["args"] == ["-m", "aircover_triage.server"]
    assert set(SPECIALIST_TOOL_SCOPES) == {
        "safety_agent",
        "rebooking_agent",
        "refund_agent",
    }
