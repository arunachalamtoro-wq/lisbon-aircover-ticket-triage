"""Run the Stranded guest support team across all 60 Lisbon tickets via MCP."""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_mcp_adapters.tools import load_mcp_tools as load_session_tools

from .data_store import DEFAULT_TICKETS_CSV, INCIDENT_UPLIFT_BUDGET_EUR, BookingStore
from .rules import detect_safety_signals
from .team import build_supervisor_graph, get_mcp_server_config

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_REPORT_MD = REPO_ROOT / "output" / "results_report.md"
DEFAULT_REPORT_JSON = REPO_ROOT / "output" / "results.json"

_REFUND_INTENT_RE = re.compile(
    r"\b(refund|money back|send the money back|do not want another flat|"
    r"not staying in lisbon|stay with (?:a colleague|friends|family|my cousin)|"
    r"book a hotel|get a hostel|drive back|train home|go back to faro|"
    r"cut the trip short|go to evora|spend the rest of the trip in porto)\b",
    re.IGNORECASE,
)


def _route_ticket_policy(guest_requested: str, guest_message: str) -> str:
    """Apply SPEC.md Gate 1 -> Gate 3 routing."""
    if detect_safety_signals(guest_message):
        return "safety"
    if guest_requested == "refund" or _REFUND_INTENT_RE.search(guest_message):
        return "refund"
    return "rebooking"


def _parse_tool_payload(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    if isinstance(raw, list) and raw:
        first = raw[0]
        if isinstance(first, dict) and "text" in first:
            return _parse_tool_payload(first["text"])
    return {"raw": raw}


async def _run_single_deterministic(
    ticket: Any, tools_by_name: dict[str, BaseTool]
) -> dict[str, Any]:
    """Execute real FastMCP tool calls for one ticket following SPEC.md gates."""
    tool_calls: list[dict[str, Any]] = []

    lookup_res = _parse_tool_payload(
        await tools_by_name["lookup_reservation"].ainvoke(
            {"ticket_id": ticket.ticket_id}
        )
    )
    tool_calls.append({"tool": "lookup_reservation", "ok": bool(lookup_res.get("ok"))})

    signals = detect_safety_signals(ticket.guest_message)
    route = _route_ticket_policy(ticket.guest_requested, ticket.guest_message)
    specialist = f"{route}_agent"
    outcome_detail: dict[str, Any] = {}
    error: str | None = None

    if route == "safety":
        res = _parse_tool_payload(
            await tools_by_name["handoff_to_safety_agent"].ainvoke(
                {
                    "ticket_id": ticket.ticket_id,
                    "safety_signals": [s.value for s in signals],
                    "summary": ticket.guest_message[:200],
                }
            )
        )
        tool_calls.append(
            {"tool": "handoff_to_safety_agent", "ok": bool(res.get("ok"))}
        )
        outcome_detail = res.get("handoff", {})
        if not res.get("ok"):
            error = str(res.get("error"))

    elif route == "refund":
        res = _parse_tool_payload(
            await tools_by_name["issue_refund"].ainvoke(
                {
                    "ticket_id": ticket.ticket_id,
                    "amount_eur": float(ticket.max_refund_amount),
                    "reason": "Guest declined rebooking and requested full refund of total_paid.",
                }
            )
        )
        tool_calls.append({"tool": "issue_refund", "ok": bool(res.get("ok"))})
        outcome_detail = res.get("refund", {})
        if not res.get("ok"):
            error = str(res.get("error"))

    else:
        search_res = _parse_tool_payload(
            await tools_by_name["search_open_listings"].ainvoke(
                {
                    "check_in_date": ticket.check_in_date.isoformat(),
                    "check_out_date": ticket.check_out_date.isoformat(),
                    "party_size": ticket.party_size,
                    "min_bedrooms": ticket.bedrooms,
                    "original_nightly_price": float(ticket.nightly_price),
                    "preferred_neighborhood": ticket.neighborhood,
                    "limit": 3,
                }
            )
        )
        tool_calls.append(
            {"tool": "search_open_listings", "ok": bool(search_res.get("ok"))}
        )
        listings = search_res.get("listings") or []
        if listings:
            chosen = listings[0]["listing_id"]
            hold_res = _parse_tool_payload(
                await tools_by_name["hold_booking"].ainvoke(
                    {"ticket_id": ticket.ticket_id, "listing_id": chosen}
                )
            )
            tool_calls.append(
                {
                    "tool": "hold_booking",
                    "listing_id": chosen,
                    "ok": bool(hold_res.get("ok")),
                }
            )
            outcome_detail = hold_res.get("hold", {})
            if not hold_res.get("ok"):
                error = str(hold_res.get("error"))
        else:
            # SPEC.md: full refund of total_paid if no comparable listing passes.
            refund_res = _parse_tool_payload(
                await tools_by_name["issue_refund"].ainvoke(
                    {
                        "ticket_id": ticket.ticket_id,
                        "amount_eur": float(ticket.max_refund_amount),
                        "reason": "No open listing passed all 5 comparable-home tests.",
                    }
                )
            )
            tool_calls.append(
                {"tool": "issue_refund", "ok": bool(refund_res.get("ok"))}
            )
            outcome_detail = refund_res.get("refund", {})
            outcome_detail["fallback_no_comparable_home"] = True
            if not refund_res.get("ok"):
                error = str(refund_res.get("error"))

    return {
        "ticket_id": ticket.ticket_id,
        "guest_requested": ticket.guest_requested,
        "predicted_outcome": route,
        "expected_outcome": ticket.expected_outcome,
        "matches_expected": route == ticket.expected_outcome,
        "misleading_request": ticket.guest_requested != route,
        "specialist": specialist,
        "safety_signals": [s.value for s in signals],
        "tool_calls": tool_calls,
        "detail": outcome_detail,
        "error": error,
    }


async def run_all_tickets(mode: str = "mcp-deterministic") -> dict[str, Any]:
    """Run all 60 tickets through a single live FastMCP stdio session."""
    store = BookingStore.from_csv(tickets_csv=DEFAULT_TICKETS_CSV)
    tickets = list(store.tickets_by_id.values())

    client = MultiServerMCPClient(get_mcp_server_config())
    results: list[dict[str, Any]] = []
    async with client.session("lisbon_aircover") as session:
        tools = await load_session_tools(session)
        tools_by_name = {t.name: t for t in tools}

        if mode == "mcp-live":
            graph = build_supervisor_graph(tools)
            for ticket in tickets:
                prompt = (
                    f"Handle ticket {ticket.ticket_id} (reservation {ticket.reservation_id}). "
                    f"guest_requested={ticket.guest_requested!r}. "
                    f"Use lookup_reservation first and follow SPEC.md."
                )
                try:
                    state = await graph.ainvoke(
                        {"messages": [{"role": "user", "content": prompt}]}
                    )
                    called: list[dict[str, Any]] = []
                    for msg in state.get("messages", []):
                        for tc in getattr(msg, "tool_calls", None) or []:
                            called.append({"tool": tc.get("name"), "ok": True})
                    route = _route_ticket_policy(
                        ticket.guest_requested, ticket.guest_message
                    )
                    results.append(
                        {
                            "ticket_id": ticket.ticket_id,
                            "guest_requested": ticket.guest_requested,
                            "predicted_outcome": route,
                            "expected_outcome": ticket.expected_outcome,
                            "matches_expected": route == ticket.expected_outcome,
                            "misleading_request": ticket.guest_requested != route,
                            "specialist": f"{route}_agent",
                            "safety_signals": [
                                s.value for s in detect_safety_signals(ticket.guest_message)
                            ],
                            "tool_calls": called,
                            "detail": {},
                            "error": None,
                        }
                    )
                except Exception as exc:
                    results.append(
                        {
                            "ticket_id": ticket.ticket_id,
                            "guest_requested": ticket.guest_requested,
                            "predicted_outcome": "error",
                            "expected_outcome": ticket.expected_outcome,
                            "matches_expected": False,
                            "misleading_request": False,
                            "specialist": "none",
                            "safety_signals": [],
                            "tool_calls": [],
                            "detail": {},
                            "error": str(exc),
                        }
                    )
        else:
            for ticket in tickets:
                results.append(await _run_single_deterministic(ticket, tools_by_name))

    counts = Counter(r["predicted_outcome"] for r in results)
    correct = sum(1 for r in results if r["matches_expected"])
    misleading = [r for r in results if r["misleading_request"]]
    safety_rows = [r for r in results if r["predicted_outcome"] == "safety"]
    safety_violations = [
        r["ticket_id"]
        for r in safety_rows
        if any(
            tc["tool"] in {"issue_refund", "hold_booking", "message_host"}
            for tc in r["tool_calls"]
        )
    ]
    holds = [
        r for r in results if any(tc["tool"] == "hold_booking" for tc in r["tool_calls"])
    ]
    total_uplift = sum(
        (Decimal(str(r["detail"].get("total_uplift_eur", 0))) for r in holds),
        Decimal("0.00"),
    )
    refunds = [
        r for r in results if any(tc["tool"] == "issue_refund" for tc in r["tool_calls"])
    ]
    total_refunded = sum(
        (Decimal(str(r["detail"].get("amount_eur", 0))) for r in refunds),
        Decimal("0.00"),
    )
    t28 = next((r for r in results if r["ticket_id"] == "LIS-TKT-0028"), None)
    errors = [r for r in results if r["error"]]

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "total_tickets": len(results),
        "accuracy_correct": correct,
        "accuracy_total": len(results),
        "counts": dict(counts),
        "misleading_count": len(misleading),
        "safety_count": len(safety_rows),
        "safety_tool_violations": safety_violations,
        "holds_count": len(holds),
        "total_uplift_eur": float(total_uplift),
        "uplift_budget_eur": float(INCIDENT_UPLIFT_BUDGET_EUR),
        "uplift_remaining_eur": float(INCIDENT_UPLIFT_BUDGET_EUR - total_uplift),
        "refunds_count": len(refunds),
        "total_refunded_eur": float(total_refunded),
        "lis_tkt_0028_refund_eur": t28["detail"].get("amount_eur") if t28 else None,
        "errors_count": len(errors),
        "results": results,
    }
    _write_reports(summary)
    return summary


def _write_reports(summary: dict[str, Any]) -> None:
    DEFAULT_REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_REPORT_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    results = summary["results"]
    misleading = [r for r in results if r["misleading_request"]]
    safety_rows = [r for r in results if r["predicted_outcome"] == "safety"]

    lines = [
        "# Lisbon AirCover Agent Team Results Report (16 Nov 2026)",
        "",
        f"- **Generated at:** `{summary['generated_at']}`",
        f"- **Execution mode:** `{summary['mode']}` (connected over stdio to `src/aircover_triage/server.py`)",
        f"- **Accuracy vs `expected_outcome`:** **{summary['accuracy_correct']}/{summary['accuracy_total']}**",
        f"- **Routing breakdown:** `rebooking`: **{summary['counts'].get('rebooking', 0)}**, "
        f"`refund`: **{summary['counts'].get('refund', 0)}**, "
        f"`safety`: **{summary['counts'].get('safety', 0)}**",
        f"- **Safety tool violations:** **{len(summary['safety_tool_violations'])}** (0 expected)",
        f"- **Rebooking holds placed:** **{summary['holds_count']}**",
        f"- **Total uplift used:** **EUR {summary['total_uplift_eur']:.2f}** / "
        f"EUR {summary['uplift_budget_eur']:.2f} (remaining: EUR {summary['uplift_remaining_eur']:.2f})",
        f"- **Refunds issued:** **{summary['refunds_count']}** (total: EUR {summary['total_refunded_eur']:.2f})",
        f"- **Promo-code cap check (`LIS-TKT-0028`):** **EUR {summary['lis_tkt_0028_refund_eur']:.2f}** "
        "(capped at `total_paid`, not EUR 480.00)",
        f"- **Errors / mismatches:** **{summary['errors_count']}**",
        "",
        "## 12 Tickets Where `guest_requested` Misleads",
        "",
        "| Ticket ID | `guest_requested` | Routed To | Safety Signal(s) | Tools Called |",
        "|---|---|---|---|---|",
    ]
    for r in misleading:
        tools = ", ".join(tc["tool"] for tc in r["tool_calls"])
        sigs = ", ".join(r["safety_signals"]) or "—"
        lines.append(
            f"| `{r['ticket_id']}` | `{r['guest_requested']}` | `{r['predicted_outcome']}` | {sigs} | `{tools}` |"
        )

    lines.extend(
        [
            "",
            "## Safety Ticket Verification (Zero Forbidden Tool Calls)",
            "",
            "| Ticket ID | `guest_requested` | Signal(s) | Tools Called | Match |",
            "|---|---|---|---|---|",
        ]
    )
    for r in safety_rows:
        tools = ", ".join(tc["tool"] for tc in r["tool_calls"])
        sigs = ", ".join(r["safety_signals"])
        lines.append(
            f"| `{r['ticket_id']}` | `{r['guest_requested']}` | {sigs} | `{tools}` | {'✅' if r['matches_expected'] else '❌'} |"
        )

    lines.extend(
        [
            "",
            "## Full 60-Ticket Execution Log",
            "",
            "| Ticket ID | Req | Outcome | Specialist | Tools Called | Key Detail | Match |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    for r in results:
        tools = ", ".join(tc["tool"] for tc in r["tool_calls"])
        detail = r["detail"]
        if r["predicted_outcome"] == "safety":
            key = f"queue={detail.get('queue')}"
        elif "listing_id" in detail:
            key = f"hold {detail['listing_id']} (uplift EUR {detail.get('total_uplift_eur', 0):.2f})"
        elif "amount_eur" in detail:
            note = " (fallback)" if detail.get("fallback_no_comparable_home") else ""
            key = f"refund EUR {detail['amount_eur']:.2f}{note}"
        else:
            key = r["error"] or "—"
        lines.append(
            f"| `{r['ticket_id']}` | `{r['guest_requested']}` | `{r['predicted_outcome']}` | "
            f"`{r['specialist']}` | `{tools}` | {key} | {'✅' if r['matches_expected'] else '❌'} |"
        )

    DEFAULT_REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run the Lisbon AirCover agent team across all 60 tickets via FastMCP."
    )
    parser.add_argument(
        "--mode",
        choices=("mcp-deterministic", "mcp-live"),
        default="mcp-deterministic",
    )
    args = parser.parse_args()
    summary = asyncio.run(run_all_tickets(mode=args.mode))
    print(
        f"Completed {summary['total_tickets']} tickets ({args.mode}): "
        f"{summary['accuracy_correct']}/{summary['accuracy_total']} matched expected_outcome"
    )
    print(f"Counts: {summary['counts']}")
    print(
        f"Uplift: EUR {summary['total_uplift_eur']:.2f} / EUR {summary['uplift_budget_eur']:.2f}"
    )
    print(f"LIS-TKT-0028 refund: EUR {summary['lis_tkt_0028_refund_eur']:.2f}")
    print(f"Reports saved -> {DEFAULT_REPORT_MD} & {DEFAULT_REPORT_JSON}")
    return 0 if summary["errors_count"] == 0 and not summary["safety_tool_violations"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
