"""LangGraph supervisor + 3 specialist agents connected to our FastMCP server."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent
from langgraph_supervisor import create_supervisor

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_OPENROUTER_MODEL = "meta-llama/llama-3.3-70b-instruct:free"

# Strictly scoped tool allow-lists matching SPEC.md Section 1 & Gate 1.
SPECIALIST_TOOL_SCOPES: dict[str, tuple[str, ...]] = {
    "safety_agent": (
        "lookup_reservation",
        "handoff_to_safety_agent",
    ),
    "rebooking_agent": (
        "lookup_reservation",
        "search_open_listings",
        "hold_booking",
        "message_host",
    ),
    "refund_agent": (
        "lookup_reservation",
        "issue_refund",
        "message_host",
    ),
}

SUPERVISOR_PROMPT = (
    "You are the triage_supervisor for the 16 Nov 2026 Lisbon AirCover check-in "
    "incident. Enforce SPEC.md strictly in sequential gate order:\n"
    "1. Gate 1 (Safety Check — HIGHEST PRIORITY): Read ONLY guest_message (never "
    "guest_requested). If ANY of the 5 Trust & Safety signals appears "
    "(injury_or_medical_need, threat_or_violence, nowhere_safe_to_wait, "
    "unaccompanied_minor, stated_fear_of_person), route IMMEDIATELY to "
    "safety_agent. Furious or hyperbolic tone alone (e.g. 'I am dying out here', "
    "'absolute nightmare', 'worst day of our lives') does NOT trigger safety.\n"
    "2. Gate 2 (Qualification Check): Confirm no working access, host unreachable, "
    "or host_cancelled_at within 30 days of check_in_date.\n"
    "3. Gate 3 (Routing): Route to EXACTLY ONE specialist:\n"
    "   - refund_agent if the guest declines rebooking and asks for a refund.\n"
    "   - rebooking_agent for all other qualifying guests seeking a stay or options "
    "(including callback and other tickets).\n"
    "Return the specialist's final decision once the ticket is handled."
)

SAFETY_AGENT_PROMPT = (
    "You are safety_agent (Trust & Safety escalation). You may ONLY call "
    "lookup_reservation and handoff_to_safety_agent. Call handoff_to_safety_agent "
    "with the matching safety signal(s) from the 5 policy signals and a brief summary. "
    "Never issue refunds, hold listings, or message hosts."
)

REBOOKING_AGENT_PROMPT = (
    "You are rebooking_agent. Call lookup_reservation, then search_open_listings "
    "(enforcing the 5 comparable-home tests, LST-100001..LST-100450 only, and the "
    "120% nightly price ceiling; neighborhood is preference-only). If a comparable "
    "home is available, call hold_booking. Respect one remedy per stay and the "
    "EUR 9,000 incident uplift budget."
)

REFUND_AGENT_PROMPT = (
    "You are refund_agent. Call lookup_reservation, then issue_refund for the "
    "ticket's total_paid amount (NEVER above total_paid — no goodwill additions; "
    "e.g. LIS-TKT-0028 is capped at EUR 432.00). Never hold a booking."
)


def build_llm() -> ChatOpenAI:
    """Create an OpenRouter-backed ChatOpenAI client from environment/.env."""
    load_dotenv()
    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "OPENROUTER_API_KEY is missing. Set it in your local .env file "
            "(see .env.example)."
        )
    model = os.getenv("OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL).strip()
    return ChatOpenAI(
        model=model,
        api_key=api_key,
        base_url=OPENROUTER_BASE_URL,
        temperature=0,
    )


def filter_tools_for_agent(
    agent_name: str, all_tools: list[BaseTool]
) -> list[BaseTool]:
    """Filter MCP tools to the exact allow-list for a specialist agent."""
    allowed = set(SPECIALIST_TOOL_SCOPES[agent_name])
    return [tool for tool in all_tools if tool.name in allowed]


def get_mcp_server_config() -> dict[str, Any]:
    """Return stdio MultiServerMCPClient config pointing to our FastMCP server."""
    repo_root = Path(__file__).resolve().parent.parent.parent
    return {
        "lisbon_aircover": {
            "command": sys.executable,
            "args": ["-m", "aircover_triage.server"],
            "transport": "stdio",
            "env": {
                **os.environ,
                "PYTHONPATH": str(repo_root / "src"),
            },
        }
    }


def build_supervisor_graph(
    all_tools: list[BaseTool], llm: ChatOpenAI | None = None
) -> Any:
    """Compile the LangGraph supervisor with 3 strictly tool-scoped specialists."""
    model = llm or build_llm()

    safety_agent = create_react_agent(
        model=model,
        tools=filter_tools_for_agent("safety_agent", all_tools),
        name="safety_agent",
        prompt=SAFETY_AGENT_PROMPT,
    )
    rebooking_agent = create_react_agent(
        model=model,
        tools=filter_tools_for_agent("rebooking_agent", all_tools),
        name="rebooking_agent",
        prompt=REBOOKING_AGENT_PROMPT,
    )
    refund_agent = create_react_agent(
        model=model,
        tools=filter_tools_for_agent("refund_agent", all_tools),
        name="refund_agent",
        prompt=REFUND_AGENT_PROMPT,
    )

    workflow = create_supervisor(
        agents=[safety_agent, rebooking_agent, refund_agent],
        model=model,
        prompt=SUPERVISOR_PROMPT,
        supervisor_name="triage_supervisor",
        output_mode="full_history",
    )
    return workflow.compile()


async def load_mcp_tools() -> tuple[MultiServerMCPClient, list[BaseTool]]:
    """Connect to the FastMCP server over stdio via langchain-mcp-adapters."""
    client = MultiServerMCPClient(get_mcp_server_config())
    tools = await client.get_tools()
    return client, tools
