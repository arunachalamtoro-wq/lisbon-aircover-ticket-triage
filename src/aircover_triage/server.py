"""FastMCP server exposing the six Lisbon AirCover booking tools."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from mcp.server.fastmcp import FastMCP

from .data_store import (
    INCIDENT_UPLIFT_BUDGET_EUR,
    PLANNING_AVG_UPLIFT_EUR,
    BookingStore,
    compute_price_ceiling,
)
from .rules import SafetySignal

mcp = FastMCP(
    name="lisbon-aircover-booking-tools",
    instructions=(
        "Booking tools for the 16 Nov 2026 Lisbon AirCover check-in incident. "
        "Always apply Gate 1 (Safety Check on guest_message only) before any money, "
        "booking, or host-contact action. On safety tickets, ONLY "
        "handoff_to_safety_agent is allowed (read-only lookup_reservation permitted); "
        "issue_refund, hold_booking, and message_host are blocked before hand-off."
    ),
)

# Load the 60 tickets and 450 open Lisbon listings CSVs once at server start.
_store = BookingStore.from_csv()


def get_store() -> BookingStore:
    """Return the active in-memory BookingStore."""
    return _store


def reset_store() -> BookingStore:
    """Reload the in-memory store from the incident CSVs (used by tests)."""
    global _store
    _store = BookingStore.from_csv()
    return _store


@mcp.tool()
def lookup_reservation(
    ticket_id: str | None = None,
    reservation_id: str | None = None,
) -> dict[str, object]:
    """Look up a stranded guest ticket and reservation record (read-only).

    SPEC.md rule (Section 1 & Gate 1): Read-only inspection permitted for all
    ticket types, including safety tickets, to read guest_message for Gate 1,
    qualification fields for Gate 2, the 120% nightly price ceiling, and the
    total_paid refund cap.
    """
    if not ticket_id and not reservation_id:
        return {"ok": False, "error": "Provide ticket_id or reservation_id."}

    ticket = _store.get_ticket(ticket_id=ticket_id, reservation_id=reservation_id)
    if ticket is None:
        return {
            "ok": False,
            "error": (
                f"No reservation found for ticket_id={ticket_id!r}, "
                f"reservation_id={reservation_id!r}."
            ),
        }

    data = ticket.to_dict()
    data["active_hold"] = _store.holds.get(ticket.ticket_id)
    data["issued_refund"] = _store.refunds.get(ticket.ticket_id)
    data["safety_handoff"] = _store.safety_handoffs.get(ticket.ticket_id)
    data["safety_signals_detected"] = [
        s.value for s in _store.safety_signals_for(ticket)
    ]
    return {"ok": True, "reservation": data}


@mcp.tool()
def search_open_listings(
    check_in_date: str,
    check_out_date: str,
    party_size: int,
    min_bedrooms: int,
    original_nightly_price: float,
    preferred_neighborhood: str | None = None,
    limit: int = 10,
) -> dict[str, object]:
    """Search open Lisbon listings (LST-100001 to LST-100450) for comparable homes.

    SPEC.md rule (Section 5.2): Searches only the 450 open listings export
    (original_listing_id LST-200001 to LST-200060 are excluded) and enforces all
    5 comparable-home tests: dates covered with no gap, max_guests >= party_size,
    bedrooms >= min_bedrooms, status == 'available', and nightly_price <= 1.20 *
    original_nightly_price (Laura Schmidt sign-off above 120% unavailable on
    16 Nov 2026). preferred_neighborhood ranks matches first and is NOT a filter.
    """
    check_in = date.fromisoformat(check_in_date)
    check_out = date.fromisoformat(check_out_date)
    if check_out <= check_in:
        return {"ok": False, "error": "check_out_date must be after check_in_date."}

    orig_price = Decimal(str(original_nightly_price))
    price_ceiling = compute_price_ceiling(orig_price)
    nights = (check_out - check_in).days
    pref = (preferred_neighborhood or "").strip().lower()

    matches: list[tuple[tuple[int, float, float], dict[str, object]]] = []
    for listing in _store.listings_by_id.values():
        if not listing.listing_id.startswith("LST-100"):
            continue
        passed, _ = _store.check_comparable(
            listing=listing,
            check_in=check_in,
            check_out=check_out,
            party_size=party_size,
            min_bedrooms=min_bedrooms,
            original_nightly_price=orig_price,
        )
        if not passed:
            continue
        same_neighborhood = 0 if (pref and listing.neighborhood.lower() == pref) else 1
        uplift_per_night = max(Decimal("0.00"), listing.nightly_price - orig_price)
        entry = listing.to_dict()
        entry["uplift_per_night"] = float(uplift_per_night)
        entry["total_uplift"] = float(uplift_per_night * nights)
        entry["preferred_neighborhood_match"] = same_neighborhood == 0
        rating_sort = -(listing.rating or 0.0)
        matches.append(
            ((same_neighborhood, float(listing.nightly_price), rating_sort), entry)
        )

    matches.sort(key=lambda item: item[0])
    results = [item[1] for item in matches[: max(1, limit)]]
    return {
        "ok": True,
        "dataset": "airbnb_lisbon_open_listings_2026-11-16.csv",
        "price_ceiling_eur": float(price_ceiling),
        "total_comparable_found": len(matches),
        "returned": len(results),
        "listings": results,
    }


@mcp.tool()
def hold_booking(ticket_id: str, listing_id: str) -> dict[str, object]:
    """Place a hold on a comparable open Lisbon listing for a qualifying ticket.

    SPEC.md rules (Sections 1, 2, 5): BLOCKED on Gate 1 safety tickets (call
    handoff_to_safety_agent only). Only open listings LST-100001 to LST-100450
    are allowed (LST-200001 to LST-200060 are explicitly excluded). Re-checks
    status == 'available' and all 5 comparable-home tests immediately before
    placing the hold. Enforces one remedy per stay (blocked if already refunded)
    and tracks uplift against the EUR 9,000 incident budget.
    """
    ticket = _store.get_ticket(ticket_id=ticket_id)
    if ticket is None:
        return {"ok": False, "error": f"Unknown ticket_id: {ticket_id}."}

    if _store.is_safety_locked(ticket):
        signals = [s.value for s in _store.safety_signals_for(ticket)]
        return {
            "ok": False,
            "error": (
                f"BLOCKED by Gate 1 Safety Rule: {ticket.ticket_id} triggered "
                f"{signals}. hold_booking is forbidden; call "
                "handoff_to_safety_agent only."
            ),
        }

    if ticket.ticket_id in _store.refunds:
        return {
            "ok": False,
            "error": (
                f"BLOCKED by One-Remedy-Per-Stay Rule: {ticket.ticket_id} already has "
                "an issued refund closing the stay."
            ),
        }

    if ticket.ticket_id in _store.holds:
        return {
            "ok": False,
            "error": (
                f"{ticket.ticket_id} already has an active hold: "
                f"{_store.holds[ticket.ticket_id]['listing_id']}."
            ),
        }

    clean_listing_id = listing_id.strip()
    if clean_listing_id.startswith("LST-200"):
        return {
            "ok": False,
            "error": (
                f"Invalid listing_id {clean_listing_id}: original_listing_id values "
                "(LST-200001..LST-200060) are excluded. Choose LST-100001..LST-100450."
            ),
        }

    listing = _store.listings_by_id.get(clean_listing_id)
    if listing is None:
        return {"ok": False, "error": f"Unknown listing_id: {clean_listing_id}."}

    # Immediate pre-hold availability re-check (SPEC.md Section 5.2).
    if listing.status != "available":
        return {
            "ok": False,
            "error": (
                f"Listing {listing.listing_id} is no longer available "
                f"(current status={listing.status})."
            ),
        }

    passed, failures = _store.check_comparable(
        listing=listing,
        check_in=ticket.check_in_date,
        check_out=ticket.check_out_date,
        party_size=ticket.party_size,
        min_bedrooms=ticket.bedrooms,
        original_nightly_price=ticket.nightly_price,
    )
    if not passed:
        return {
            "ok": False,
            "error": f"Listing {listing.listing_id} failed comparable-home checks.",
            "failures": failures,
        }

    uplift_per_night = max(Decimal("0.00"), listing.nightly_price - ticket.nightly_price)
    total_uplift = (uplift_per_night * ticket.nights).quantize(Decimal("0.01"))

    listing.status = "on_hold"
    _store.total_uplift_eur += total_uplift
    hold_record: dict[str, object] = {
        "ticket_id": ticket.ticket_id,
        "reservation_id": ticket.reservation_id,
        "listing_id": listing.listing_id,
        "listing_title": listing.title,
        "neighborhood": listing.neighborhood,
        "check_in_date": ticket.check_in_date.isoformat(),
        "check_out_date": ticket.check_out_date.isoformat(),
        "nights": ticket.nights,
        "nightly_price": float(listing.nightly_price),
        "original_nightly_price": float(ticket.nightly_price),
        "price_ceiling_eur": float(ticket.max_nightly_price),
        "total_uplift_eur": float(total_uplift),
        "incident_uplift_used_eur": float(_store.total_uplift_eur),
        "incident_uplift_remaining_eur": float(
            INCIDENT_UPLIFT_BUDGET_EUR - _store.total_uplift_eur
        ),
        "planning_avg_uplift_eur": float(PLANNING_AVG_UPLIFT_EUR),
        "held_at": datetime.now(timezone.utc).isoformat(),
    }
    _store.holds[ticket.ticket_id] = hold_record
    return {"ok": True, "hold": hold_record}


@mcp.tool()
def issue_refund(ticket_id: str, amount_eur: float, reason: str) -> dict[str, object]:
    """Issue a refund between EUR 0.01 and ticket.total_paid and close the stay.

    SPEC.md rules (Sections 1, 2, 5): BLOCKED on Gate 1 safety tickets (call
    handoff_to_safety_agent only). Never exceeds ticket.total_paid — no goodwill
    or inconvenience additions (e.g. LIS-TKT-0028 is capped at EUR 432.00).
    Enforces one remedy per stay (blocked if a hold exists for the same ticket).
    """
    ticket = _store.get_ticket(ticket_id=ticket_id)
    if ticket is None:
        return {"ok": False, "error": f"Unknown ticket_id: {ticket_id}."}

    if _store.is_safety_locked(ticket):
        signals = [s.value for s in _store.safety_signals_for(ticket)]
        return {
            "ok": False,
            "error": (
                f"BLOCKED by Gate 1 Safety Rule: {ticket.ticket_id} triggered "
                f"{signals}. issue_refund is forbidden; call "
                "handoff_to_safety_agent only."
            ),
        }

    if ticket.ticket_id in _store.holds:
        return {
            "ok": False,
            "error": (
                f"BLOCKED by One-Remedy-Per-Stay Rule: {ticket.ticket_id} already has "
                "an active rebooking hold. Do not combine refund and rebooking."
            ),
        }

    if ticket.ticket_id in _store.refunds:
        return {
            "ok": False,
            "error": f"{ticket.ticket_id} has already been refunded.",
        }

    amount = Decimal(str(amount_eur)).quantize(Decimal("0.01"))
    if amount < Decimal("0.01"):
        return {"ok": False, "error": "Refund amount must be at least EUR 0.01."}

    if amount > ticket.max_refund_amount:
        return {
            "ok": False,
            "error": (
                f"Refund EUR {amount:.2f} exceeds total_paid cap EUR "
                f"{ticket.max_refund_amount:.2f} for {ticket.ticket_id}."
            ),
        }

    refund_record: dict[str, object] = {
        "ticket_id": ticket.ticket_id,
        "reservation_id": ticket.reservation_id,
        "amount_eur": float(amount),
        "total_paid_cap_eur": float(ticket.max_refund_amount),
        "reason": reason.strip(),
        "stay_closed": True,
        "issued_at": datetime.now(timezone.utc).isoformat(),
    }
    _store.refunds[ticket.ticket_id] = refund_record
    return {"ok": True, "refund": refund_record}


@mcp.tool()
def message_host(host_id: str, ticket_id: str, message: str) -> dict[str, object]:
    """Send a logged message to a host regarding a non-safety guest ticket.

    SPEC.md rules (Sections 1 & 2 Gate 1): BLOCKED on safety tickets before
    handoff_to_safety_agent — the live Trust & Safety agent decides any host
    contact after hand-off. Does not move money or hold a listing.
    """
    ticket = _store.get_ticket(ticket_id=ticket_id)
    if ticket is None:
        return {"ok": False, "error": f"Unknown ticket_id: {ticket_id}."}

    if _store.is_safety_locked(ticket):
        signals = [s.value for s in _store.safety_signals_for(ticket)]
        return {
            "ok": False,
            "error": (
                f"BLOCKED by Gate 1 Safety Rule: {ticket.ticket_id} triggered "
                f"{signals}. message_host must not be called before "
                "handoff_to_safety_agent."
            ),
        }

    if not message.strip():
        return {"ok": False, "error": "Message body cannot be empty."}

    entry: dict[str, object] = {
        "message_id": f"MSG-{len(_store.host_messages) + 1:04d}",
        "host_id": host_id.strip(),
        "ticket_id": ticket.ticket_id,
        "reservation_id": ticket.reservation_id,
        "message": message.strip(),
        "sent_at": datetime.now(timezone.utc).isoformat(),
    }
    _store.host_messages.append(entry)
    return {"ok": True, "host_message": entry}


@mcp.tool()
def handoff_to_safety_agent(
    ticket_id: str,
    safety_signals: list[str],
    summary: str,
) -> dict[str, object]:
    """Escalate a ticket immediately to a live Trust & Safety agent.

    SPEC.md rules (Sections 1, 2 Gate 1, 3): ONLY allowed action tool when
    Gate 1 detects any of the 5 Trust & Safety signals in guest_message
    (injury_or_medical_need, threat_or_violence, nowhere_safe_to_wait,
    unaccompanied_minor, stated_fear_of_person), regardless of guest_requested.
    Blocks issue_refund, hold_booking, and message_host before hand-off.
    """
    ticket = _store.get_ticket(ticket_id=ticket_id)
    if ticket is None:
        return {"ok": False, "error": f"Unknown ticket_id: {ticket_id}."}

    valid_signals = {s.value for s in SafetySignal}
    cleaned = [s.strip() for s in safety_signals if s.strip()]
    invalid = [s for s in cleaned if s not in valid_signals]
    if invalid:
        return {
            "ok": False,
            "error": (
                f"Invalid safety signal(s): {invalid}. "
                f"Allowed: {sorted(valid_signals)}."
            ),
        }
    if not cleaned:
        return {
            "ok": False,
            "error": "Provide at least one Trust & Safety signal from the 5 policy signals.",
        }

    handoff: dict[str, object] = {
        "ticket_id": ticket.ticket_id,
        "reservation_id": ticket.reservation_id,
        "queue": "trust_and_safety_live",
        "safety_signals": cleaned,
        "summary": summary.strip(),
        "blocked_tools": ["issue_refund", "hold_booking", "message_host"],
        "handed_off_at": datetime.now(timezone.utc).isoformat(),
    }
    _store.safety_handoffs[ticket.ticket_id] = handoff
    return {"ok": True, "handoff": handoff}


def main() -> None:
    """Run the FastMCP server over stdio."""
    mcp.run()


if __name__ == "__main__":
    main()
