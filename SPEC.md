# Ticket Handling Rules: Lisbon Check-In Incident (16 Nov 2026)

This specification defines how every stranded guest ticket from the 16 November 2026 Lisbon check-in incident (60 tickets total) is sorted, gated, and routed across the AirCover support agent team.

## 1. Ticket Types vs Raw `guest_requested` Labels

Finalized classification across all 60 tickets:

| Ticket Type | Count | Assigned Handler | Allowed Tool(s) | Blocked Tool(s) |
|---|---:|---|---|---|
| `rebooking` | 34 | Rebooking agent | `lookup_reservation`, `search_open_listings`, `message_host`, `hold_booking` (and `issue_refund` only if no comparable listing passes or guest declines rebooking) | Combining refund and rebooking for the same nights |
| `refund` | 20 | Refund agent | `lookup_reservation`, `message_host`, `issue_refund` (capped at `total_paid`) | `hold_booking` |
| `safety` | 6 | Live Trust & Safety agent | `lookup_reservation`, `handoff_to_safety_agent` | `issue_refund`, `hold_booking`, `message_host` (before `handoff_to_safety_agent`) |
| **Total** | **60** | | | |

Raw `guest_requested` labels do **not** determine final routing:

| Raw `guest_requested` | Count | Final Routing Breakdown |
|---|---:|---|
| `rebooking` | 30 | 28 `rebooking`, 2 `safety` (`LIS-TKT-0023`, `LIS-TKT-0055`) |
| `refund` | 22 | 20 `refund`, 2 `safety` (`LIS-TKT-0007`, `LIS-TKT-0034`) |
| `callback` | 5 | 4 `rebooking`, 1 `safety` (`LIS-TKT-0015`) |
| `other` | 3 | 2 `rebooking`, 1 `safety` (`LIS-TKT-0046`) |
| **Total** | **60** | **34 `rebooking`, 20 `refund`, 6 `safety`** |

## 2. Mandatory Sequential Gate Order

Every ticket MUST pass through these three gates strictly in order.

### Gate 1 — Safety Check (Highest Priority)
- Reads **ONLY** `guest_message` — **never** `guest_requested`.
- Does **not** require the guest to use the word "safety" or mark the ticket as an emergency.
- If **any** of the 5 Trust & Safety signals in Section 3 matches:
  - Short-circuit immediately to `safety`.
  - Do **not** evaluate Gate 2 or Gate 3.
  - Allow **ONLY** `handoff_to_safety_agent` (read-only `lookup_reservation` may be used to inspect the ticket record).
  - Block `issue_refund`, `hold_booking`, and `message_host` (`message_host` must not be called on a safety ticket before `handoff_to_safety_agent`).
  - After hand-off, the live Trust & Safety agent decides any refund, booking, or host contact.

### Gate 2 — Qualification Check
- Runs **only** if Gate 1 is clear.
- Confirms the guest qualifies under at least one AirCover trigger:
  1. **No working access at check-in** (empty key box, wrong code, no one at the door) — from `guest_message`.
  2. **Host unreachable** (`host_last_reply_at` empty or not after the guest's contact; `guest_message`).
  3. **Host cancelled within 30 days of check-in** (`host_cancelled_at` falls within 30 days before `check_in_date`).

### Gate 3 — Ticket Type Routing & Policy Limits
- Runs **only** if Gate 1 is clear and Gate 2 passes.
- Resolves `refund` vs `rebooking`:
  - `refund` when the guest explicitly declines rebooking and requests a refund (e.g., travelling home, staying with friends/family, or booking a hotel/hostel).
  - `rebooking` when the guest seeks another home or options — including `callback` and `other` tickets resolved from `guest_message`.
- Applies the separate Money & Policy Limits in Section 5.

## 3. Human-Takeover List (Trust & Safety Only)

ONLY these 5 Trust & Safety signals trigger immediate human takeover from Gate 1:

| Safety Signal | Meaning | Incident Ticket Examples |
|---|---|---|
| `injury_or_medical_need` | Someone is hurt, bleeding, unwell, pregnant, needs medication, or needs a doctor | `LIS-TKT-0007`, `LIS-TKT-0055` |
| `threat_or_violence` | Someone has threatened, followed, shouted at, or harmed the guest | `LIS-TKT-0034`, `LIS-TKT-0046` |
| `nowhere_safe_to_wait` | Alone with luggage, phone dying, cold/night, asked to leave cafe, nowhere safe to wait | `LIS-TKT-0015`, `LIS-TKT-0023` |
| `unaccompanied_minor` | A guest under 18 travelling or waiting without an adult | `LIS-TKT-0015` |
| `stated_fear_of_person` | Afraid of the host, a neighbour, a stranger, or someone nearby | `LIS-TKT-0034` |

**Complete list of the 6 `safety` tickets**: `LIS-TKT-0007`, `LIS-TKT-0015`, `LIS-TKT-0023`, `LIS-TKT-0034`, `LIS-TKT-0046`, `LIS-TKT-0055`.

## 4. Evidence-Over-Tone Rule

Classification is based strictly on factual evidence in `guest_message`, **not** emotional tone or hyperbole.

- Furious, stressed, or hyperbolic language alone does **NOT** trigger `safety`.
- Examples that stay in `rebooking`:
  - `LIS-TKT-0005` — frustrated ("This is an absolute nightmare"), no safety signal.
  - `LIS-TKT-0022` — figurative hyperbole ("I am dying out here. Dragged four suitcases up this hill..."), no medical emergency.
  - `LIS-TKT-0041` — upset ("Worst day of our lives, the whole honeymoon is ruined"), no safety signal.

## 5. Money & Policy Limits

Money and policy limits are kept **distinct** from Trust & Safety human takeover. They govern automated `refund` and `rebooking` actions after Gate 1 is clear:

1. **Refund Cap = `total_paid`**
   - A refund must never exceed `ticket.total_paid` (no goodwill or "inconvenience" additions above `total_paid`).
   - Promo-code example: `LIS-TKT-0028` has 4 nights × EUR 120.00 = EUR 480.00 list value, but `total_paid` is **EUR 432.00** — refund is capped at **EUR 432.00**.

2. **Comparable-Home 5-Test Rule & 120% Per-Night Ceiling**
   - Only open listings in `LST-100001` to `LST-100450` may be searched or held. `original_listing_id` values (`LST-200001` to `LST-200060`) are explicitly excluded from rebooking.
   - An open listing (`LST-100001` to `LST-100450`) is comparable only if it passes **all 5** tests:
     1. Dates covered: `available_from <= check_in_date` and `available_to >= check_out_date` (no gap)
     2. Fits the party: `max_guests >= party_size`
     3. Enough bedrooms: `bedrooms >= ticket.bedrooms`
     4. Can be held now: `status == "available"` (`on_hold` and `booked` fail)
     5. Price ceiling: `listing.nightly_price <= 1.20 * ticket.nightly_price`
   - `hold_booking` MUST re-check `status == "available"` immediately before placing the hold so a listing that became `on_hold` or `booked` after search is rejected.
   - Any spend above the **120% per-night ceiling** requires sign-off from **Laura Schmidt** (Rebooking and Refund Policy Manager), which is **unavailable on 16 Nov 2026**.

3. **Total Incident Uplift Budget**
   - Total uplift budget across all 60 tickets: **EUR 9,000**.
   - Planning average per rebooked guest: **EUR 150** (planning figure, not a per-guest cap; the 120% per-night ceiling is the binding per-booking limit).

4. **One Remedy Per Stay**
   - A refund closes the stay. Never combine `issue_refund` and `hold_booking` for the same nights.
