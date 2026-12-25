# Lisbon AirCover Ticket Triage Constitution

## Core Principles

### I. Safety First (NON-NEGOTIABLE)
Gate 1 always runs before qualification or routing. It reads ONLY `guest_message` — never `guest_requested`. If any of the 5 Trust & Safety signals (`injury_or_medical_need`, `threat_or_violence`, `nowhere_safe_to_wait`, `unaccompanied_minor`, `stated_fear_of_person`) matches, the ticket short-circuits immediately to `safety`. Only `handoff_to_safety_agent` is allowed; `issue_refund` and `hold_booking` are strictly blocked until a live Trust & Safety agent takes over.

### II. Mandatory Sequential Gate Order
Every ticket must pass through three gates in strict order:
1. **Gate 1 — Safety Check** (short-circuits on any of the 5 Trust & Safety signals)
2. **Gate 2 — Qualification Check** (no working access, host unreachable, or `host_cancelled_at` within 30 days of `check_in_date`)
3. **Gate 3 — Ticket Type Routing & Policy Limits** (resolves `refund` vs `rebooking`, handling `callback` and `other` from `guest_message`, and enforces Money & Policy Limits)

### III. Evidence Over Tone
Classification relies on factual evidence in `guest_message`, never emotional tone or hyperbole. Frustrated or hyperbolic messages without a Trust & Safety signal (e.g., `LIS-TKT-0005`, `LIS-TKT-0022`, `LIS-TKT-0041`) remain in `rebooking`.

### IV. Money & Policy Limits (Distinct from Safety Takeover)
- **Refund cap**: Never exceeds `ticket.total_paid` (e.g., `LIS-TKT-0028` capped at EUR 432.00).
- **Comparable-home 5-test rule**: dates covered, `max_guests >= party_size`, `bedrooms >= ticket.bedrooms`, `status == "available"`, and `nightly_price <= 1.20 * ticket.nightly_price`.
- **120% per-night ceiling**: Spend above 120% requires sign-off from Laura Schmidt (unavailable on 16 Nov 2026).
- **Total incident uplift budget**: EUR 9,000 (EUR 150 planning average, not a per-guest cap).
- **One remedy per stay**: Never combine `issue_refund` and `hold_booking` for the same nights.

### V. Spec-Driven & Test-First
All routing behavior, tool permissions, and policy limits trace directly back to `SPEC.md` and `.specify/memory/constitution.md`, verified by automated tests in `tests/`.

## Governance

This constitution supersedes ad-hoc agent behavior across all Lisbon AirCover triage stages. Changes require explicit documentation in `SPEC.md`, an update to this constitution, and passing tests before merging to `main`.

**Version**: 1.0.0 | **Ratified**: 2026-11-16 | **Last Amended**: 2026-11-16
