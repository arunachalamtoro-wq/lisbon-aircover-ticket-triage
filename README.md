# Lisbon AirCover Ticket Triage

Ticket handling rules and FastMCP booking tools for the **Lisbon Check-In Incident (16 November 2026)** covering the 60 stranded guest tickets and 450 open Lisbon listings.

## Overview

Each ticket is classified into one of three types using a mandatory sequential gate order:

- **`safety`** (6 tickets) — Live Trust & Safety human takeover (`handoff_to_safety_agent` only; `issue_refund` and `hold_booking` blocked)
- **`rebooking`** (34 tickets) — Rebooking agent (`hold_booking`, comparable-home 5-test rule and 120% per-night ceiling)
- **`refund`** (20 tickets) — Refund agent (`issue_refund`, capped at `total_paid`)

See [`SPEC.md`](SPEC.md) and [`.specify/memory/constitution.md`](.specify/memory/constitution.md) for the finalized Ticket Handling Rules, Gate Order, Trust & Safety takeover signals, evidence-over-tone rule, and Money & Policy Limits.

## Project Structure

```text
lisbon-aircover-ticket-triage/
├── .claude/skills/speckit-*
├── .specify/memory/constitution.md
├── data/
│   ├── airbnb_lisbon_open_listings_2026-11-16.csv      # 450 rows, 12 columns
│   └── airbnb_lisbon_stranded_guest_tickets_2026-11-16.csv  # 60 tickets
├── src/aircover_triage/
│   ├── __init__.py
│   ├── data_store.py      # CSV loaders, 5-test comparable check, in-memory state
│   ├── rules.py           # TicketType, SafetySignal, GateDecision
│   └── server.py          # FastMCP server with 6 booking tools
├── tests/
│   ├── test_mcp_server.py # 8 tool & policy enforcement tests
│   └── test_smoke.py      # 3 scaffold smoke tests
├── pyproject.toml
├── README.md
└── SPEC.md
```

## Key Instruction Excerpt (Stage 2)

> Build a FastMCP server in `src/aircover_triage/server.py` exposing six booking tools (`lookup_reservation`, `search_open_homes`, `hold_booking`, `issue_refund`, `message_host`, `handoff_to_safety_agent`) backed by the real Lisbon Open Listings Export (450 rows, 16 Nov 2026) and the 60 stranded guest tickets CSV. Describe each tool directly from `SPEC.md` and `.specify/memory/constitution.md`: enforce Gate 1 safety locking (`handoff_to_safety_agent` only; block `issue_refund` and `hold_booking`), the 5-test comparable-home check with the 120% per-night ceiling (neighborhood is preference-only), the `total_paid` refund cap (e.g. `LIS-TKT-0028` at EUR 432.00), and one remedy per stay.

## Printed FastMCP Tool List

Output of `python -c "import asyncio; from aircover_triage.server import mcp; ..."`:

```text
- lookup_reservation: Look up a stranded guest's reservation and ticket record from the 60-ticket Lisbon Check-In Incident export (16 Nov 2026) using ticket_id (LIS-TKT-0001 to LIS-TKT-0060) or reservation_id (RES-2026-10001 to RES-2026-10060). Read-only. Returns reservation details, guest_message for Gate 1 safety inspection, qualification fields (host_cancelled_at, host_last_reply_at), the binding 120% per-night price ceiling, the total_paid refund cap, and current remedy status.
- search_open_homes: Search the Lisbon Open Listings Export (16 Nov 2026; 450 homes, LST-100001 to LST-100450) for comparable replacement homes. Enforces all 5 comparable-home policy tests: (1) available_from <= check_in_date and available_to >= check_out_date with no gap, (2) max_guests >= party_size, (3) bedrooms >= min_bedrooms, (4) status == 'available' (on_hold and booked fail), and (5) nightly_price <= 1.20 * original_nightly_price (binding ceiling on 16 Nov 2026; Laura Schmidt sign-off above 120% is unavailable). preferred_neighborhood ranks matches first and is NOT a pass/fail filter.
- hold_booking: Place a hold on a comparable open Lisbon listing (LST-100001 to LST-100450) for a qualifying guest ticket. FORBIDDEN on Gate 1 safety tickets (use handoff_to_safety_agent only). Enforces one remedy per stay (blocked if a refund was already issued for the same ticket). Rejects original_listing_id values (LST-200001 to LST-200060), non-available listings (on_hold/booked), and any listing that fails any of the 5 comparable-home tests including the 120% per-night ceiling. Tracks uplift against the EUR 9,000 incident budget.
- issue_refund: Issue a refund (EUR 0.01 up to ticket.total_paid) for a non-safety ticket and close the stay. FORBIDDEN on Gate 1 safety tickets (use handoff_to_safety_agent only). Never exceeds ticket.total_paid — no goodwill or inconvenience additions (e.g., promo-code ticket LIS-TKT-0028 is capped at EUR 432.00). Enforces one remedy per stay: blocked if a booking hold already exists for the same ticket.
- message_host: Send a message to a host (host_id) regarding a guest ticket to request access details, follow up on an unresponsive host, or document cancellation status. Logs the message without moving money or holding a listing.
- handoff_to_safety_agent: Escalate a ticket directly to a live Trust & Safety agent. This is the ONLY allowed booking tool call when Gate 1 detects any of the 5 safety signals in guest_message (injury_or_medical_need, threat_or_violence, nowhere_safe_to_wait, unaccompanied_minor, stated_fear_of_person), even if guest_requested is refund or callback. Blocks issue_refund and hold_booking on the ticket immediately; the live safety agent decides any subsequent refund or booking.
```

## Rule-Check Note: `issue_refund` vs Ticket Handling Rules

Comparing the `issue_refund` tool description and implementation against `SPEC.md`:

- **Matched:** Enforces the `EUR 0.01` to `ticket.total_paid` range (never `nights * nightly_price`), verified on promo-code ticket `LIS-TKT-0028` where EUR 480.00 is rejected and EUR 432.00 is accepted.
- **Matched:** Hard-blocks Gate 1 safety tickets (verified on `LIS-TKT-0007`) even though the guest explicitly asked for a refund.
- **Checked & tightened:** Explicitly states and enforces *one remedy per stay* — if `hold_booking` was already called for a ticket (e.g. `LIS-TKT-0001`), `issue_refund` is rejected so the agent cannot both rebook and refund the same nights.

## Running Tests & Server

Requires Python 3.11+:

```bash
uv venv
uv pip install -e ".[dev]"
pytest -v
```

Latest verification: **11 passed in 4.59s** (`test_mcp_server.py`: 8 passed, `test_smoke.py`: 3 passed).

To run the FastMCP server over stdio:

```bash
aircover-mcp
```
