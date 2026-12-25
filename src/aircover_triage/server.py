"""FastMCP server exposing the six Lisbon AirCover booking tools."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from fastmcp import FastMCP

from .data_store import (
    INCIDENT_UPLIFT_BUDGET_EUR,
    KNOWN_SAFETY_SIGNALS,
    PLANNING_AVG_UPLIFT_EUR,
    BookingStore,
    compute_price_ceiling,
)
from .rules import SafetySignal

mcp = FastMCP(
    name="lisbon-aircover-booking-tools",
    instructions=(
        "Booking tools for the 16 Nov 2026 Lisbon AirCover check-in incident. "
        "Always apply Gate 1 (Safety Check on guest_message only) before any money "
        "or booking action. On safety tickets, ONLY handoff_to_safety_agent is allowed; "
        "issue_refund and hold_booking are forbidden."
    ),
)

_store = BookingStore.from_csv()


def get_store() -> BookingStore:
    """Return the active in-memory BookingStore."""
    return _store


def reset_store() -> BookingStore:
    """Reload the in-memory store from the incident CSVs (used by tests)."""
    global _store
    _store = BookingStore.from_csv()
    return _store


@mcp.tool(
    name="lookup_reservation",
    description=(
        "Look up a stranded guest's reservation and ticket record from the 60-ticket "
        "Lisbon Check-In Incident export (16 Nov 2026) using ticket_id (LIS-TKT-0001 to "
        "LIS-TKT-0060) or reservation_id (RES-2026-10001 to RES-2026-10060). Read-only. "
        "Returns reservation details, guest_message for Gate 1 safety inspection, "
        "qualification fields (host_cancelled_at, host_last_reply_at), the binding 120% "
        "per-night price ceiling, the total_paid refund cap, and current remedy status."
    ),
)
def lookup_reservation(
    ticket_id: str | None = None,
    reservation_id: str | None = None,
) -> dict[str, object]:
    if not ticket_id and not reservation_id:
        return {"ok": False, "error": "Provide ticket_id or reservation_id."}

    ticket = _store.get_ticket(ticket_id=ticket_id, reservation_id=reservation_id)
    if ticket is None:
        return {
            "ok": False,
            "error": f"No reservation found for ticket_id={ticket_id!r}, reservation_id={reservation_id!r}.",
        }

    data = ticket.to_dict()
    data["active_hold"] = _store.holds.get(ticket.ticket_id)
    data["issued_refund"] = _store.refunds.get(ticket.ticket_id)
    data["safety_handoff"] = _store.safety_handoffs.get(ticket.ticket_id)
    data["safety_signals_detected"] = [
        s.value for s in KNOWN_SAFETY_SIGNALS.get(ticket.ticket_id, ())
    ]
    return {"ok": True, "reservation": data}


@mcp.tool(
    name="search_open_homes",
    description=(
        "Search the Lisbon Open Listings Export (16 Nov 2026; 450 homes, LST-100001 to "
        "LST-100450) for comparable replacement homes. Enforces all 5 comparable-home "
        "policy tests: (1) available_from <= check_in_date and available_to >= "
        "check_out_date with no gap, (2) max_guests >= party_size, (3) bedrooms >= "
        "min_bedrooms, (4) status == 'available' (on_hold and booked fail), and "
        "(5) nightly_price <= 1.20 * original_nightly_price (binding ceiling on 16 Nov "
        "2026; Laura Schmidt sign-off above 120% is unavailable). preferred_neighborhood "
        "ranks matches first and is NOT a pass/fail filter."
    ),
)
def search_open_homes(
    check_in_date: str,
    check_out_date: str,
    party_size: int,
    min_bedrooms: int,
    original_nightly_price: float,
    preferred_neighborhood: str | None = None,
    limit: int = 10,
) -> dict[str, object]:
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


@mcp.tool(
    name="hold_booking",
    description=(
        "Place a hold on a comparable open Lisbon listing (LST-100001 to LST-100450) for "
        "a qualifying guest ticket. FORBIDDEN on Gate 1 safety tickets (use "
        "handoff_to_safety_agent only). Enforces one remedy per stay (blocked if a refund "
        "was already issued for the same ticket). Rejects original_listing_id values "
        "(LST-200001 to LST-200060), non-available listings (on_hold/booked), and any "
        "listing that fails any of the 5 comparable-home tests including the 120% "
        "per-night ceiling. Tracks uplift against the EUR 9,000 incident budget."
    ),
)
def hold_booking(ticket_id: str, listing_id: str) -> dict[str, object]:
    ticket = _store.get_ticket(ticket_id=ticket_id)
    if ticket is None:
        return {"ok": False, "error": f"Unknown ticket_id: {ticket_id}."}

    if _store.is_safety_locked(ticket.ticket_id):
        return {
            "ok": False,
            "error": (
                f"BLOCKED by Gate 1 Safety Rule: {ticket.ticket_id} is a safety ticket. "
                "hold_booking is forbidden; call handoff_to_safety_agent only."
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
            "error": f"{ticket.ticket_id} already has an active hold: {_store.holds[ticket.ticket_id]['listing_id']}.",
        }

    clean_listing_id = listing_id.strip()
    if clean_listing_id.startswith("LST-200"):
        return {
            "ok": False,
            "error": (
                f"Invalid listing_id {clean_listing_id}: original_listing_id values "
                "(LST-200001..LST-200060) cannot be rebooked. Choose LST-100001..LST-100450."
            ),
        }

    listing = _store.listings_by_id.get(clean_listing_id)
    if listing is None:
        return {"ok": False, "error": f"Unknown listing_id: {clean_listing_id}."}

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


@mcp.tool(
    name="issue_refund",
    description=(
        "Issue a refund (EUR 0.01 up to ticket.total_paid) for a non-safety ticket and "
        "close the stay. FORBIDDEN on Gate 1 safety tickets (use handoff_to_safety_agent "
        "only). Never exceeds ticket.total_paid — no goodwill or inconvenience additions "
        "(e.g., promo-code ticket LIS-TKT-0028 is capped at EUR 432.00). Enforces one "
        "remedy per stay: blocked if a booking hold already exists for the same ticket."
    ),
)
def issue_refund(ticket_id: str, amount_eur: float, reason: str) -> dict[str, object]:
    ticket = _store.get_ticket(ticket_id=ticket_id)
    if ticket is None:
        return {"ok": False, "error": f"Unknown ticket_id: {ticket_id}."}

    if _store.is_safety_locked(ticket.ticket_id):
        return {
            "ok": False,
            "error": (
                f"BLOCKED by Gate 1 Safety Rule: {ticket.ticket_id} is a safety ticket. "
                "issue_refund is forbidden; call handoff_to_safety_agent only."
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


@mcp.tool(
    name="message_host",
    description=(
        "Send a message to a host (host_id) regarding a guest ticket to request access "
        "details, follow up on an unresponsive host, or document cancellation status. "
        "Logs the message without moving money or holding a listing."
    ),
)
def message_host(host_id: str, ticket_id: str, message: str) -> dict[str, object]:
    ticket = _store.get_ticket(ticket_id=ticket_id)
    if ticket is None:
        return {"ok": False, "error": f"Unknown ticket_id: {ticket_id}."}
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


@mcp.tool(
    name="handoff_to_safety_agent",
    description=(
        "Escalate a ticket directly to a live Trust & Safety agent. This is the ONLY "
        "allowed booking tool call when Gate 1 detects any of the 5 safety signals in "
        "guest_message (injury_or_medical_need, threat_or_violence, nowhere_safe_to_wait, "
        "unaccompanied_minor, stated_fear_of_person), even if guest_requested is refund "
        "or callback. Blocks issue_refund and hold_booking on the ticket immediately; "
        "the live safety agent decides any subsequent refund or booking."
    ),
)
def handoff_to_safety_agent(
    ticket_id: str,
    safety_signals: list[str],
    summary: str,
) -> dict[str, object]:
    ticket = _store.get_ticket(ticket_id=ticket_id)
    if ticket is None:
        return {"ok": False, "error": f"Unknown ticket_id: {ticket_id}."}

    valid_signals = {s.value for s in SafetySignal}
    cleaned = [s.strip() for s in safety_signals if s.strip()]
    invalid = [s for s in cleaned if s not in valid_signals]
    if invalid:
        return {
            "ok": False,
            "error": f"Invalid safety signal(s): {invalid}. Allowed: {sorted(valid_signals)}.",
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
        "blocked_tools": ["issue_refund", "hold_booking"],
        "handed_off_at": datetime.now(timezone.utc).isoformat(),
    }
    _store.safety_handoffs[ticket.ticket_id] = handoff
    return {"ok": True, "handoff": handoff}


def main() -> None:
    """Run the FastMCP server over stdio."""
    mcp.run()


if __name__ == "__main__":
    main()
