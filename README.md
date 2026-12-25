# Lisbon AirCover Ticket Triage

Ticket handling rules and Python triage scaffold for the **Lisbon Check-In Incident (16 November 2026)** covering 60 stranded guest tickets.

## Overview

Each ticket is classified into one of three types using a mandatory sequential gate order:

- **`safety`** (6 tickets) — Live Trust & Safety human takeover (`handoff_to_safety_agent` only; `issue_refund` and `hold_booking` blocked)
- **`rebooking`** (34 tickets) — Rebooking agent (`hold_booking`, comparable-home 5-test rule and 120% per-night ceiling)
- **`refund`** (20 tickets) — Refund agent (`issue_refund`, capped at `total_paid`)

See [`SPEC.md`](SPEC.md) for the full finalized Ticket Handling Rules, Gate Order, Trust & Safety takeover signals, evidence-over-tone rule, and Money & Policy Limits.

## Project Structure

```text
lisbon-aircover-ticket-triage/
├── .gitignore
├── README.md
├── SPEC.md
├── pyproject.toml
├── src/
│   └── aircover_triage/
│       ├── __init__.py
│       └── rules.py
└── tests/
    └── test_smoke.py
```

## Running Tests

Requires Python 3.11+ and `pytest`:

```bash
pip install -e ".[dev]"
pytest
```
