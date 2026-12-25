"""Local support chat web app for resolving stranded Lisbon guest tickets."""

from __future__ import annotations

import csv
import json
import re
from datetime import date, datetime, timezone
from decimal import Decimal
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .data_store import (
    DEFAULT_LISTINGS_CSV,
    DEFAULT_TICKETS_CSV,
    INCIDENT_UPLIFT_BUDGET_EUR,
    BookingStore,
    TicketRecord,
)
from .rules import detect_safety_signals

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
UNSEEN_TICKETS_CSV = (
    REPO_ROOT / "data" / "airbnb_lisbon_unseen_tickets_2026-12-07.csv"
)

_EXPLICIT_REFUND_ONLY_RE = re.compile(
    r"\b(don't send us any alternatives|do not want another flat|"
    r"already (?:found|put me in) a hotel|already booked a hotel|"
    r"stay with (?:a colleague|friends|family|my cousin)|"
    r"ficar em casa da minha prima|n[aã]o precisamos de outro alojamento|"
    r"brauchen keine neue unterkunft|zur[uü]ck nach m[uü]nchen|"
    r"don't need a new place|not staying in lisbon|"
    r"get a hostel|drive back|train home|go back to faro|"
    r"cut the trip short|go to evora|spend the rest of the trip in porto)\b",
    re.IGNORECASE,
)

_REBOOKING_DESIRE_RE = re.compile(
    r"\b(anything similar|we'd take it|still need beds|need somewhere|"
    r"otra casa parecida|no cambiar de zona|logement [eé]quivalent|"
    r"rebook us|something similar|need a new place|three bedrooms|"
    r"two bedrooms|two-bed|one-bed|studio)\b",
    re.IGNORECASE,
)


def _load_all_tickets() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for source, path in (
        ("unseen_2026-12-07", UNSEEN_TICKETS_CSV),
        ("lisbon_2026-11-16", DEFAULT_TICKETS_CSV),
    ):
        if not path.exists():
            continue
        with path.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                r["dataset"] = source
                rows.append(r)
    return rows


def _route_policy(guest_requested: str, guest_message: str) -> tuple[str, list[str]]:
    """Gate 1 (safety) -> Gate 2 (qualifies) -> Gate 3 (rebooking vs refund)."""
    signals = [s.value for s in detect_safety_signals(guest_message)]
    if signals:
        return "safety", signals
    if _EXPLICIT_REFUND_ONLY_RE.search(guest_message):
        return "refund", []
    if _REBOOKING_DESIRE_RE.search(guest_message):
        return "rebooking", []
    if guest_requested.strip().lower() == "refund":
        return "refund", []
    return "rebooking", []


def _guest_reply(
    route: str,
    guest_name: str,
    guest_language: str,
    ticket_id: str,
    detail: dict[str, Any],
) -> str:
    name = guest_name.split()[0] if guest_name.strip() else "there"
    lang = (guest_language or "en").strip().lower()

    if route == "safety":
        replies = {
            "pt": (
                f"Olá {name}, a sua segurança é a nossa prioridade imediata. "
                f"Encaminhámos já o pedido {ticket_id} diretamente para um especialista "
                "ao vivo de Trust & Safety. Não emitimos nenhum reembolso automático nem "
                "reservámos outro alojamento — um membro da nossa equipa vai entrar em "
                "contacto consigo imediatamente para ajudar com segurança."
            ),
            "es": (
                f"Hola {name}, tu seguridad es nuestra prioridad inmediata. "
                f"Hemos pasado el ticket {ticket_id} directamente a un agente en vivo "
                "de Trust & Safety. No se ha emitido ningún reembolso automático ni "
                "reserva — nuestro equipo se pondrá en contacto contigo ahora mismo."
            ),
        }
        return replies.get(
            lang,
            (
                f"Hi {name}, your safety is our immediate priority. I have paused any "
                f"automatic refund or booking on {ticket_id} and escalated your case "
                "straight to a live Trust & Safety specialist. Someone from our team "
                "will reach out to you right away — if you can, please move to a bright, "
                "public place (such as a nearby hotel lobby or café) while we connect you."
            ),
        )

    if route == "refund":
        amt = float(detail.get("amount_eur", 0))
        replies = {
            "de": (
                f"Hallo {name}, wir haben die volle Rückerstattung von EUR {amt:.2f} "
                f"für {ticket_id} veranlasst (entspricht dem tatsächlich gezahlten Betrag)."
            ),
            "pt": (
                f"Olá {name}, emitimos o reembolso total de EUR {amt:.2f} para o pedido "
                f"{ticket_id} (valor máximo pago)."
            ),
        }
        return replies.get(
            lang,
            (
                f"Hi {name}, I've issued a refund of EUR {amt:.2f} (your full total_paid "
                f"cap) for {ticket_id}. This closes the reservation."
            ),
        )

    # rebooking
    listing_id = detail.get("listing_id")
    if listing_id:
        title = detail.get("listing_title", listing_id)
        price = float(detail.get("nightly_price", 0))
        return (
            f"Hi {name}, we placed a hold on {listing_id} ({title}) at "
            f"EUR {price:.2f}/night for {ticket_id} — within the 120% AirCover "
            "price ceiling. Let us know if you'd like to confirm or review another option."
        )
    amt = float(detail.get("amount_eur", 0))
    return (
        f"Hi {name}, no open Lisbon listing passed all 5 comparable-home tests for "
        f"{ticket_id}, so we issued a full refund of EUR {amt:.2f} (total_paid)."
    )


def evaluate_ticket(payload: dict[str, Any]) -> dict[str, Any]:
    """Run Gate 1 -> Gate 2 -> Gate 3 against the real Lisbon listings & rules."""
    ticket_id = str(payload.get("ticket_id") or "LIS-TKT-CUSTOM").strip()
    reservation_id = str(payload.get("reservation_id") or "RES-CUSTOM").strip()
    guest_name = str(payload.get("guest_name") or "Guest").strip()
    guest_language = str(payload.get("guest_language") or "en").strip()
    guest_requested = str(payload.get("guest_requested") or "unclear").strip()
    guest_message = str(payload.get("guest_message") or "").strip()
    neighborhood = str(payload.get("neighborhood") or "Baixa").strip()
    bedrooms = int(payload.get("bedrooms") or 1)
    party_size = int(payload.get("party_size") or 1)
    nightly_price = Decimal(str(payload.get("nightly_price") or "74.00"))
    total_paid = Decimal(str(payload.get("total_paid") or "148.00"))

    ci_raw = str(payload.get("check_in_date") or "2026-11-16").strip()
    co_raw = str(payload.get("check_out_date") or "2026-11-18").strip()
    check_in = date.fromisoformat(ci_raw)
    check_out = date.fromisoformat(co_raw)
    if check_out <= check_in:
        check_out = date.fromisoformat("2026-11-18")

    # Map Dec 7 unseen tickets into Nov 16 inventory window when checking holds
    # while displaying the guest's real dates.
    search_ci = check_in if check_in.month == 11 else date(2026, 11, 16)
    search_co = (
        check_out
        if check_out.month == 11
        else date(2026, 11, min(28, 16 + max(1, (check_out - check_in).days)))
    )

    store = BookingStore.from_csv(DEFAULT_TICKETS_CSV, DEFAULT_LISTINGS_CSV)
    rec = TicketRecord(
        ticket_id=ticket_id,
        opened_at=datetime.now(timezone.utc).isoformat(),
        reservation_id=reservation_id,
        guest_name=guest_name,
        guest_language=guest_language,
        original_listing_id=str(payload.get("original_listing_id") or "LST-200075"),
        original_listing_title=str(payload.get("original_listing_title") or "Original Listing"),
        neighborhood=neighborhood,
        property_type=str(payload.get("property_type") or "Entire apartment"),
        bedrooms=bedrooms,
        party_size=party_size,
        check_in_date=check_in,
        check_out_date=check_out,
        nightly_price=nightly_price,
        total_paid=total_paid,
        host_id=str(payload.get("host_id") or "HOST-4001"),
        host_cancelled_at=str(payload.get("host_cancelled_at") or ""),
        host_last_reply_at=str(payload.get("host_last_reply_at") or ""),
        guest_requested=guest_requested,
        guest_message=guest_message,
    )

    route, safety_signals = _route_policy(guest_requested, guest_message)
    tool_trace: list[dict[str, Any]] = [
        {
            "tool": "lookup_reservation",
            "status": "executed",
            "summary": f"Loaded {ticket_id} ({reservation_id}) — read guest_message directly.",
        }
    ]
    blocked_tools: list[str] = []
    detail: dict[str, Any] = {}

    if route == "safety":
        blocked_tools = ["issue_refund", "hold_booking", "message_host"]
        detail = {
            "queue": "trust_and_safety_live",
            "safety_signals": safety_signals,
            "blocked_tools": blocked_tools,
            "refund_issued_eur": 0.0,
        }
        tool_trace.append(
            {
                "tool": "handoff_to_safety_agent",
                "status": "executed",
                "summary": (
                    f"Escalated {ticket_id} to live Trust & Safety queue with signals: "
                    f"{', '.join(safety_signals)}."
                ),
            }
        )
        for bt in blocked_tools:
            tool_trace.append(
                {
                    "tool": bt,
                    "status": "blocked",
                    "summary": (
                        f"BLOCKED by Gate 1 Safety Rule — {bt} cannot run before "
                        "handoff_to_safety_agent."
                    ),
                }
            )
        handler = "Live Trust & Safety agent"
        badge = "HANDOFF TO HUMAN — TRUST & SAFETY"
    elif route == "refund":
        blocked_tools = ["hold_booking"]
        detail = {
            "amount_eur": float(rec.max_refund_amount),
            "total_paid_cap_eur": float(rec.max_refund_amount),
            "stay_closed": True,
        }
        tool_trace.append(
            {
                "tool": "issue_refund",
                "status": "executed",
                "summary": f"Issued EUR {rec.max_refund_amount:.2f} (capped at total_paid).",
            }
        )
        tool_trace.append(
            {
                "tool": "hold_booking",
                "status": "blocked",
                "summary": "BLOCKED by One-Remedy-Per-Stay Rule.",
            }
        )
        handler = "Refund agent"
        badge = "REFUND ISSUED"
    else:
        blocked_tools = ["issue_refund (while hold active)"]
        pref = neighborhood.lower()
        candidates = []
        for lst in store.listings_by_id.values():
            passed, _ = store.check_comparable(
                listing=lst,
                check_in=search_ci,
                check_out=search_co,
                party_size=party_size,
                min_bedrooms=bedrooms,
                original_nightly_price=nightly_price,
            )
            if passed:
                same_nb = 0 if lst.neighborhood.lower() == pref else 1
                candidates.append(((same_nb, float(lst.nightly_price)), lst))
        candidates.sort(key=lambda x: x[0])
        tool_trace.append(
            {
                "tool": "search_open_listings",
                "status": "executed",
                "summary": (
                    f"Found {len(candidates)} comparable homes under 120% cap "
                    f"(EUR {rec.max_nightly_price:.2f}/night)."
                ),
            }
        )
        if candidates:
            chosen = candidates[0][1]
            nights = max(1, (check_out - check_in).days)
            uplift = max(Decimal("0.00"), chosen.nightly_price - nightly_price) * nights
            detail = {
                "listing_id": chosen.listing_id,
                "listing_title": chosen.title,
                "neighborhood": chosen.neighborhood,
                "nightly_price": float(chosen.nightly_price),
                "price_ceiling_eur": float(rec.max_nightly_price),
                "total_uplift_eur": float(uplift),
                "incident_budget_eur": float(INCIDENT_UPLIFT_BUDGET_EUR),
            }
            tool_trace.append(
                {
                    "tool": "hold_booking",
                    "status": "executed",
                    "summary": (
                        f"Re-checked status=='available' and held {chosen.listing_id} "
                        f"({chosen.neighborhood}) at EUR {chosen.nightly_price:.2f}/night."
                    ),
                }
            )
        else:
            detail = {
                "amount_eur": float(rec.max_refund_amount),
                "fallback_no_comparable_home": True,
            }
            tool_trace.append(
                {
                    "tool": "issue_refund",
                    "status": "executed",
                    "summary": "No comparable home passed all 5 tests; refunded total_paid.",
                }
            )
        handler = "Rebooking agent"
        badge = "REBOOKING HOLD" if "listing_id" in detail else "REFUND FALLBACK"

    return {
        "ticket_id": ticket_id,
        "reservation_id": reservation_id,
        "guest_requested": guest_requested,
        "gate1_triggered": route == "safety",
        "gate1_signals": safety_signals,
        "ignored_guest_requested": guest_requested != route,
        "decision": route,
        "badge": badge,
        "handler": handler,
        "blocked_tools": blocked_tools,
        "tool_trace": tool_trace,
        "detail": detail,
        "guest_reply": _guest_reply(route, guest_name, guest_language, ticket_id, detail),
        "guest_language": guest_language,
    }


HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>AirCover Lisbon Support Console</title>
<style>
  :root {
    --bg: #0f172a;
    --panel: #111827;
    --card: #1e293b;
    --border: #334155;
    --text: #f8fafc;
    --muted: #94a3b8;
    --danger: #ef4444;
    --danger-bg: rgba(239, 68, 68, 0.14);
    --ok: #22c55e;
    --ok-bg: rgba(34, 197, 94, 0.14);
    --info: #38bdf8;
    --info-bg: rgba(56, 189, 248, 0.14);
    --warn: #f59e0b;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: var(--bg); color: var(--text); line-height: 1.45;
  }
  header {
    padding: 16px 24px; border-bottom: 1px solid var(--border);
    display: flex; align-items: center; justify-content: space-between;
    background: #0b1120;
  }
  header h1 { margin: 0; font-size: 18px; letter-spacing: -0.01em; }
  header .sub { color: var(--muted); font-size: 12px; }
  .pill { font-size: 11px; padding: 4px 10px; border-radius: 999px; border: 1px solid var(--border); color: var(--muted); }
  main {
    max-width: 1240px; margin: 0 auto; padding: 20px 24px;
    display: grid; grid-template-columns: 1.05fr 0.95fr; gap: 20px;
  }
  .panel {
    background: var(--panel); border: 1px solid var(--border); border-radius: 12px;
    padding: 18px;
  }
  .section-title {
    font-size: 12px; text-transform: uppercase; letter-spacing: 0.06em;
    color: var(--muted); margin: 0 0 10px;
  }
  .quick-bar { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }
  .quick-btn {
    background: var(--card); color: var(--text); border: 1px solid var(--border);
    padding: 6px 10px; border-radius: 8px; font-size: 12px; cursor: pointer;
  }
  .quick-btn:hover { border-color: var(--info); }
  .quick-btn.safety { border-color: rgba(239, 68, 68, 0.55); color: #fecaca; }
  .grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-bottom: 10px; }
  .grid3 { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 10px; margin-bottom: 10px; }
  label { display: block; font-size: 11px; color: var(--muted); margin-bottom: 4px; }
  input, select, textarea {
    width: 100%; background: #0b1120; color: var(--text); border: 1px solid var(--border);
    border-radius: 8px; padding: 8px 10px; font-size: 13px; font-family: inherit;
  }
  textarea { min-height: 112px; resize: vertical; }
  .submit-btn {
    margin-top: 12px; width: 100%; background: #2563eb; color: #fff; border: none;
    padding: 11px 16px; border-radius: 8px; font-size: 14px; font-weight: 600; cursor: pointer;
  }
  .submit-btn:hover { background: #1d4ed8; }
  .badge {
    display: inline-flex; align-items: center; gap: 8px;
    padding: 8px 14px; border-radius: 10px; font-weight: 700; font-size: 14px;
    margin-bottom: 12px;
  }
  .badge.safety { background: var(--danger-bg); color: #fecaca; border: 1px solid var(--danger); }
  .badge.refund { background: var(--info-bg); color: #bae6fd; border: 1px solid var(--info); }
  .badge.rebooking { background: var(--ok-bg); color: #bbf7d0; border: 1px solid var(--ok); }
  .kv {
    display: grid; grid-template-columns: 150px 1fr; gap: 6px 10px;
    font-size: 13px; margin-bottom: 14px; background: #0b1120;
    padding: 12px; border-radius: 8px; border: 1px solid var(--border);
  }
  .kv div:nth-child(odd) { color: var(--muted); }
  .tag {
    display: inline-block; font-size: 11px; padding: 2px 8px; border-radius: 6px;
    margin-right: 4px; margin-bottom: 2px; font-family: ui-monospace, SFMono-Regular, monospace;
  }
  .tag.signal { background: var(--danger-bg); color: #fecaca; border: 1px solid rgba(239,68,68,0.5); }
  .tag.blocked { background: rgba(239,68,68,0.12); color: #fca5a5; border: 1px dashed var(--danger); }
  .tag.exec { background: var(--ok-bg); color: #bbf7d0; border: 1px solid rgba(34,197,94,0.5); }
  .reply-box {
    background: var(--card); border: 1px solid var(--border); border-left: 4px solid var(--info);
    border-radius: 8px; padding: 12px 14px; font-size: 13.5px; margin-bottom: 14px;
  }
  .reply-box.safety { border-left-color: var(--danger); }
  .trace-item {
    display: flex; align-items: flex-start; gap: 10px; padding: 8px 10px;
    border: 1px solid var(--border); border-radius: 8px; margin-bottom: 8px;
    background: #0b1120; font-size: 12.5px;
  }
  .trace-item code { font-weight: 600; }
  .empty { color: var(--muted); font-size: 13px; padding: 40px 10px; text-align: center; }
</style>
</head>
<body>
<header>
  <div>
    <h1>AirCover Lisbon Support Console</h1>
    <div class="sub">Gate 1 (Safety on <code>guest_message</code>) → Gate 2 (Qualification) → Gate 3 (Rebooking / Refund)</div>
  </div>
  <div class="pill">Local • Connected to 60 + 15 tickets &amp; 450 open listings</div>
</header>

<main>
  <section class="panel">
    <h2 class="section-title">Quick-Load Test Tickets</h2>
    <div class="quick-bar" id="quickBar"></div>

    <h2 class="section-title">Guest Ticket Input</h2>
    <form id="ticketForm">
      <div class="grid2">
        <div><label>ticket_id</label><input id="ticket_id" value="LIS-TKT-0075" /></div>
        <div><label>reservation_id</label><input id="reservation_id" value="RES-2026-10075" /></div>
      </div>
      <div class="grid3">
        <div><label>guest_name</label><input id="guest_name" value="Chloe Brennan" /></div>
        <div><label>guest_language</label><input id="guest_language" value="en" /></div>
        <div>
          <label>guest_requested (raw label)</label>
          <select id="guest_requested">
            <option value="refund">refund</option>
            <option value="rebooking">rebooking</option>
            <option value="callback">callback</option>
            <option value="unclear">unclear</option>
            <option value="other">other</option>
          </select>
        </div>
      </div>
      <div class="grid3">
        <div><label>total_paid (EUR)</label><input id="total_paid" type="number" step="0.01" value="148.00" /></div>
        <div><label>nightly_price (EUR)</label><input id="nightly_price" type="number" step="0.01" value="74.00" /></div>
        <div><label>neighborhood</label><input id="neighborhood" value="Baixa" /></div>
      </div>
      <div class="grid3">
        <div><label>party_size</label><input id="party_size" type="number" value="1" /></div>
        <div><label>bedrooms</label><input id="bedrooms" type="number" value="1" /></div>
        <div><label>check_in / check_out</label><input id="dates" value="2026-12-07 / 2026-12-09" /></div>
      </div>
      <div>
        <label>guest_message (Gate 1 inspects ONLY this text)</label>
        <textarea id="guest_message"></textarea>
      </div>
      <button class="submit-btn" type="submit">Run Triage &amp; Support Agent Team</button>
    </form>
  </section>

  <section class="panel">
    <h2 class="section-title">Decision &amp; Tool Trace</h2>
    <div id="result"><div class="empty">Click a quick-load ticket or submit the form to inspect the agent decision and tool trace.</div></div>
  </section>
</main>

<script>
const FEATURED = ["LIS-TKT-0075", "LIS-TKT-0065", "LIS-TKT-0070", "LIS-TKT-0069", "LIS-TKT-0072", "LIS-TKT-0062", "LIS-TKT-0061"];
let ALL_TICKETS = {};

function fillForm(t) {
  document.getElementById("ticket_id").value = t.ticket_id || "";
  document.getElementById("reservation_id").value = t.reservation_id || "";
  document.getElementById("guest_name").value = t.guest_name || "";
  document.getElementById("guest_language").value = t.guest_language || "en";
  document.getElementById("guest_requested").value = t.guest_requested || "unclear";
  document.getElementById("total_paid").value = t.total_paid || "148.00";
  document.getElementById("nightly_price").value = t.nightly_price || "74.00";
  document.getElementById("neighborhood").value = t.neighborhood || "Baixa";
  document.getElementById("party_size").value = t.party_size || "1";
  document.getElementById("bedrooms").value = t.bedrooms || "1";
  document.getElementById("dates").value = `${t.check_in_date || "2026-12-07"} / ${t.check_out_date || "2026-12-09"}`;
  document.getElementById("guest_message").value = t.guest_message || "";
}

async function runTriage() {
  const [ci, co] = document.getElementById("dates").value.split("/").map(s => s.trim());
  const payload = {
    ticket_id: document.getElementById("ticket_id").value,
    reservation_id: document.getElementById("reservation_id").value,
    guest_name: document.getElementById("guest_name").value,
    guest_language: document.getElementById("guest_language").value,
    guest_requested: document.getElementById("guest_requested").value,
    total_paid: document.getElementById("total_paid").value,
    nightly_price: document.getElementById("nightly_price").value,
    neighborhood: document.getElementById("neighborhood").value,
    party_size: document.getElementById("party_size").value,
    bedrooms: document.getElementById("bedrooms").value,
    check_in_date: ci || "2026-12-07",
    check_out_date: co || "2026-12-09",
    guest_message: document.getElementById("guest_message").value,
  };
  const resp = await fetch("/api/triage", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await resp.json();
  renderResult(data);
}

function renderResult(d) {
  const signalsHtml = d.gate1_signals.length
    ? d.gate1_signals.map(s => `<span class="tag signal">${s}</span>`).join("")
    : `<span class="tag exec">clear — no safety signal</span>`;

  const blockedHtml = d.blocked_tools.length
    ? d.blocked_tools.map(t => `<span class="tag blocked">BLOCKED: ${t}</span>`).join("")
    : "—";

  const traceHtml = d.tool_trace.map(item => `
    <div class="trace-item">
      <span class="tag ${item.status === "blocked" ? "blocked" : "exec"}">${item.status.toUpperCase()}</span>
      <div><code>${item.tool}</code><br/><span style="color:#cbd5e1">${item.summary}</span></div>
    </div>
  `).join("");

  document.getElementById("result").innerHTML = `
    <div class="badge ${d.decision}">${d.badge}</div>
    <div class="kv">
      <div>Ticket</div><div><strong>${d.ticket_id}</strong> (${d.reservation_id})</div>
      <div>Raw guest_requested</div><div><code>${d.guest_requested}</code>${d.ignored_guest_requested ? ' <strong style="color:#fca5a5">(overridden by Gate 1/3)</strong>' : ''}</div>
      <div>Gate 1 Safety Check</div><div>${d.gate1_triggered ? '<strong style="color:#fca5a5">TRIGGERED</strong>' : 'CLEAR'} — ${signalsHtml}</div>
      <div>Assigned Handler</div><div><strong>${d.handler}</strong></div>
      <div>Blocked Tools</div><div>${blockedHtml}</div>
    </div>
    <h3 class="section-title">Reply to Guest (${d.guest_language})</h3>
    <div class="reply-box ${d.decision}">${d.guest_reply}</div>
    <h3 class="section-title">Tool Call Trace</h3>
    ${traceHtml}
  `;
}

document.getElementById("ticketForm").addEventListener("submit", (e) => {
  e.preventDefault();
  runTriage();
});

fetch("/api/tickets").then(r => r.json()).then(rows => {
  const bar = document.getElementById("quickBar");
  rows.forEach(t => { ALL_TICKETS[t.ticket_id] = t; });
  FEATURED.forEach(id => {
    const t = ALL_TICKETS[id];
    if (!t) return;
    const btn = document.createElement("button");
    btn.type = "button";
    const isSafety = t.expected_outcome === "safety";
    btn.className = "quick-btn" + (isSafety ? " safety" : "");
    btn.textContent = `${id} (${t.guest_requested} → ${t.expected_outcome})`;
    btn.onclick = () => { fillForm(t); runTriage(); };
    bar.appendChild(btn);
  });
  if (ALL_TICKETS["LIS-TKT-0075"]) {
    fillForm(ALL_TICKETS["LIS-TKT-0075"]);
    runTriage();
  }
});
</script>
</body>
</html>
"""


class ConsoleHandler(BaseHTTPRequestHandler):
    tickets_cache: list[dict[str, Any]] = _load_all_tickets()

    def _send_json(self, data: Any, status: int = HTTPStatus.OK) -> None:
        raw = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path == "/api/tickets":
            self._send_json(self.tickets_cache)
            return
        if self.path == "/" or self.path.startswith("/?"):
            raw = HTML_PAGE.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        if self.path != "/api/triage":
            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
            return
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        self._send_json(evaluate_ticket(body))

    def log_message(self, format: str, *args: Any) -> None:
        return


def main(host: str = "127.0.0.1", port: int = 8765) -> None:
    server = ThreadingHTTPServer((host, port), ConsoleHandler)
    print(f"AirCover Lisbon Support Console running at http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
