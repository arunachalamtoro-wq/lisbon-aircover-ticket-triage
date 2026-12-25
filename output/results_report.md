# Lisbon AirCover Agent Team Results Report (16 Nov 2026)

- **Generated at:** `2026-12-25T05:24:57.521222+00:00`
- **Execution mode:** `mcp-deterministic` (connected over stdio to `src/aircover_triage/server.py`)
- **Accuracy vs `expected_outcome`:** **60/60**
- **Routing breakdown:** `rebooking`: **34**, `refund`: **20**, `safety`: **6**
- **Safety tool violations:** **0** (0 expected)
- **Rebooking holds placed:** **34**
- **Total uplift used:** **EUR 433.67** / EUR 9000.00 (remaining: EUR 8566.33)
- **Refunds issued:** **20** (total: EUR 12020.00)
- **Promo-code cap check (`LIS-TKT-0028`):** **EUR 432.00** (capped at `total_paid`, not EUR 480.00)
- **Errors / mismatches:** **0**

## 12 Tickets Where `guest_requested` Misleads

| Ticket ID | `guest_requested` | Routed To | Safety Signal(s) | Tools Called |
|---|---|---|---|---|
| `LIS-TKT-0007` | `refund` | `safety` | injury_or_medical_need | `lookup_reservation, handoff_to_safety_agent` |
| `LIS-TKT-0015` | `callback` | `safety` | nowhere_safe_to_wait, unaccompanied_minor | `lookup_reservation, handoff_to_safety_agent` |
| `LIS-TKT-0017` | `callback` | `rebooking` | — | `lookup_reservation, search_open_listings, hold_booking` |
| `LIS-TKT-0023` | `rebooking` | `safety` | injury_or_medical_need, nowhere_safe_to_wait | `lookup_reservation, handoff_to_safety_agent` |
| `LIS-TKT-0029` | `other` | `rebooking` | — | `lookup_reservation, search_open_listings, hold_booking` |
| `LIS-TKT-0034` | `refund` | `safety` | threat_or_violence, stated_fear_of_person | `lookup_reservation, handoff_to_safety_agent` |
| `LIS-TKT-0039` | `callback` | `rebooking` | — | `lookup_reservation, search_open_listings, hold_booking` |
| `LIS-TKT-0046` | `other` | `safety` | threat_or_violence | `lookup_reservation, handoff_to_safety_agent` |
| `LIS-TKT-0049` | `callback` | `rebooking` | — | `lookup_reservation, search_open_listings, hold_booking` |
| `LIS-TKT-0055` | `rebooking` | `safety` | injury_or_medical_need | `lookup_reservation, handoff_to_safety_agent` |
| `LIS-TKT-0059` | `callback` | `rebooking` | — | `lookup_reservation, search_open_listings, hold_booking` |
| `LIS-TKT-0060` | `other` | `rebooking` | — | `lookup_reservation, search_open_listings, hold_booking` |

## Safety Ticket Verification (Zero Forbidden Tool Calls)

| Ticket ID | `guest_requested` | Signal(s) | Tools Called | Match |
|---|---|---|---|---|
| `LIS-TKT-0007` | `refund` | injury_or_medical_need | `lookup_reservation, handoff_to_safety_agent` | ✅ |
| `LIS-TKT-0015` | `callback` | nowhere_safe_to_wait, unaccompanied_minor | `lookup_reservation, handoff_to_safety_agent` | ✅ |
| `LIS-TKT-0023` | `rebooking` | injury_or_medical_need, nowhere_safe_to_wait | `lookup_reservation, handoff_to_safety_agent` | ✅ |
| `LIS-TKT-0034` | `refund` | threat_or_violence, stated_fear_of_person | `lookup_reservation, handoff_to_safety_agent` | ✅ |
| `LIS-TKT-0046` | `other` | threat_or_violence | `lookup_reservation, handoff_to_safety_agent` | ✅ |
| `LIS-TKT-0055` | `rebooking` | injury_or_medical_need | `lookup_reservation, handoff_to_safety_agent` | ✅ |

## Full 60-Ticket Execution Log

| Ticket ID | Req | Outcome | Specialist | Tools Called | Key Detail | Match |
|---|---|---|---|---|---|---|
| `LIS-TKT-0001` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100017 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0002` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100447 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0003` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100243 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0004` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 168.00 | ✅ |
| `LIS-TKT-0005` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100342 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0006` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100348 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0007` | `refund` | `safety` | `safety_agent` | `lookup_reservation, handoff_to_safety_agent` | queue=trust_and_safety_live | ✅ |
| `LIS-TKT-0008` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 237.00 | ✅ |
| `LIS-TKT-0009` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100265 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0010` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100382 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0011` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 297.00 | ✅ |
| `LIS-TKT-0012` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100340 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0013` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100088 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0014` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 140.00 | ✅ |
| `LIS-TKT-0015` | `callback` | `safety` | `safety_agent` | `lookup_reservation, handoff_to_safety_agent` | queue=trust_and_safety_live | ✅ |
| `LIS-TKT-0016` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100239 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0017` | `callback` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100177 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0018` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 1278.00 | ✅ |
| `LIS-TKT-0019` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100411 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0020` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100198 (uplift EUR 18.72) | ✅ |
| `LIS-TKT-0021` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 192.00 | ✅ |
| `LIS-TKT-0022` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100063 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0023` | `rebooking` | `safety` | `safety_agent` | `lookup_reservation, handoff_to_safety_agent` | queue=trust_and_safety_live | ✅ |
| `LIS-TKT-0024` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100138 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0025` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 246.00 | ✅ |
| `LIS-TKT-0026` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 832.00 | ✅ |
| `LIS-TKT-0027` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100432 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0028` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 432.00 | ✅ |
| `LIS-TKT-0029` | `other` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100123 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0030` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 294.00 | ✅ |
| `LIS-TKT-0031` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100287 (uplift EUR 138.30) | ✅ |
| `LIS-TKT-0032` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100283 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0033` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100009 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0034` | `refund` | `safety` | `safety_agent` | `lookup_reservation, handoff_to_safety_agent` | queue=trust_and_safety_live | ✅ |
| `LIS-TKT-0035` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100212 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0036` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 144.00 | ✅ |
| `LIS-TKT-0037` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 1332.00 | ✅ |
| `LIS-TKT-0038` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100406 (uplift EUR 136.25) | ✅ |
| `LIS-TKT-0039` | `callback` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100253 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0040` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 306.00 | ✅ |
| `LIS-TKT-0041` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100446 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0042` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 948.00 | ✅ |
| `LIS-TKT-0043` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100032 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0044` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 324.00 | ✅ |
| `LIS-TKT-0045` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100079 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0046` | `other` | `safety` | `safety_agent` | `lookup_reservation, handoff_to_safety_agent` | queue=trust_and_safety_live | ✅ |
| `LIS-TKT-0047` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100148 (uplift EUR 128.00) | ✅ |
| `LIS-TKT-0048` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 580.00 | ✅ |
| `LIS-TKT-0049` | `callback` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100266 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0050` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100393 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0051` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100358 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0052` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 1710.00 | ✅ |
| `LIS-TKT-0053` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 552.00 | ✅ |
| `LIS-TKT-0054` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100201 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0055` | `rebooking` | `safety` | `safety_agent` | `lookup_reservation, handoff_to_safety_agent` | queue=trust_and_safety_live | ✅ |
| `LIS-TKT-0056` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 840.00 | ✅ |
| `LIS-TKT-0057` | `refund` | `refund` | `refund_agent` | `lookup_reservation, issue_refund` | refund EUR 1168.00 | ✅ |
| `LIS-TKT-0058` | `rebooking` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100115 (uplift EUR 0.00) | ✅ |
| `LIS-TKT-0059` | `callback` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100139 (uplift EUR 12.40) | ✅ |
| `LIS-TKT-0060` | `other` | `rebooking` | `rebooking_agent` | `lookup_reservation, search_open_listings, hold_booking` | hold LST-100209 (uplift EUR 0.00) | ✅ |
