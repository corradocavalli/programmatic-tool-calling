"""Claude PTC (Programmatic Tool Calling) Educational Demo

Runs the same multi-tool task using both standard and PTC approaches,
then compares token usage, API calls, and context window impact.

Usage:
    uv run main.py
"""

import copy
import json
import os
import time
from dataclasses import dataclass, field
from typing import Any

from anthropic import Anthropic
from anthropic.types import (
    CodeExecutionToolResultBlock,
    ServerToolUseBlock,
    TextBlock,
    ToolUseBlock,
)
from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from tools import get_custom_budget, get_expenses, get_team_members

load_dotenv()

MODEL = "claude-sonnet-4-6"
console = Console()

PROMPT = (
    "Which engineering team members exceeded their quarterly travel budget in Q3 2026? "
    "For each person who exceeded their budget, show their name, total travel spending, "
    "their budget limit, and how much they went over."
)


@dataclass
class Metrics:
    """Track token usage and context entries for comparison."""

    total_input_tokens: int = 0
    total_output_tokens: int = 0
    api_calls: int = 0
    tool_calls: int = 0
    context_entries: int = 0  # Tool results that entered context window
    sandbox_entries: int = 0  # Tool results that stayed in sandbox (PTC only)
    elapsed_seconds: float = 0.0
    context_bytes: int = 0  # Approximate bytes of tool data in context


# ── Tool Definitions ─────────────────────────────────────────────────────────

TOOLS_BASE = [
    {
        "name": "get_team_members",
        "description": "Returns team members for a department. Returns JSON with department, members array [{id, name, role, level}], and count.",
        "input_schema": {
            "type": "object",
            "properties": {
                "department": {
                    "type": "string",
                    "description": "Department name (e.g., 'engineering')",
                }
            },
            "required": ["department"],
        },
    },
    {
        "name": "get_expenses",
        "description": "Returns expense line items for an employee in a quarter. Returns JSON with employee_id, quarter, expenses array [{expense_id, date, category, description, amount, status, receipt_url, approved_by, store_name, notes}], total_amount, and item_count.",
        "input_schema": {
            "type": "object",
            "properties": {
                "employee_id": {
                    "type": "string",
                    "description": "Employee ID (e.g., 'emp_001')",
                },
                "quarter": {"type": "string", "description": "Quarter (e.g., 'Q3')"},
            },
            "required": ["employee_id", "quarter"],
        },
    },
    {
        "name": "get_custom_budget",
        "description": "Get custom quarterly travel budget for an employee. Returns JSON with user_id, has_custom_budget, travel_budget, and reason.",
        "input_schema": {
            "type": "object",
            "properties": {"user_id": {"type": "string", "description": "Employee ID"}},
            "required": ["user_id"],
        },
    },
]

# Standard tools: no allowed_callers (defaults to direct invocation)
TOOLS_STANDARD = copy.deepcopy(TOOLS_BASE)

# PTC tools: add allowed_callers + code_execution tool
TOOLS_PTC = copy.deepcopy(TOOLS_BASE)
for tool in TOOLS_PTC:
    tool["allowed_callers"] = ["code_execution_20260120"]
TOOLS_PTC.insert(0, {"type": "code_execution_20260120", "name": "code_execution"})

# Map tool names to handler functions
TOOL_HANDLERS = {
    "get_team_members": get_team_members,
    "get_expenses": get_expenses,
    "get_custom_budget": get_custom_budget,
}


def execute_tool(name: str, params: dict[str, Any]) -> str:
    """Dispatch a tool call to its handler. Returns JSON string."""
    handler = TOOL_HANDLERS.get(name)
    if not handler:
        return json.dumps({"error": f"Unknown tool: {name}"})
    return handler(params)


# ── Standard Tool Calling ────────────────────────────────────────────────────


def run_standard(client: Anthropic) -> tuple[Metrics, str]:
    """Run the task using standard tool calling.

    In standard tool calling, EVERY tool result is added to the conversation
    messages and enters Claude's context window. With 8 employees each returning
    20-50 expense line items, this means tens of thousands of tokens of raw
    expense data accumulate in context.
    """
    messages: list[dict[str, Any]] = [{"role": "user", "content": PROMPT}]
    metrics = Metrics()
    start = time.time()
    final_text = ""

    console.print("\n[bold blue]═══ STANDARD TOOL CALLING ═══[/bold blue]\n")
    console.print("[dim]Every tool result enters Claude's context window.[/dim]\n")

    while True:
        response = client.messages.create(
            model=MODEL, max_tokens=4096, tools=TOOLS_STANDARD, messages=messages
        )
        metrics.api_calls += 1
        metrics.total_input_tokens += response.usage.input_tokens
        metrics.total_output_tokens += response.usage.output_tokens

        # Check for end of conversation
        if response.stop_reason == "end_turn":
            for block in response.content:
                if isinstance(block, TextBlock):
                    final_text = block.text
            break

        # Append assistant response to conversation
        messages.append({"role": "assistant", "content": response.content})

        # Process each tool call — results go INTO context
        tool_results = []
        for block in response.content:
            if isinstance(block, ToolUseBlock):
                result = execute_tool(block.name, block.input)
                result_size = len(result.encode("utf-8"))
                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result,
                    }
                )
                metrics.tool_calls += 1
                metrics.context_entries += 1
                metrics.context_bytes += result_size
                # ⬆️ Educational highlight: this result is now IN the context window
                console.print(
                    f"  [red]⬆ CONTEXT[/red] {block.name}({json.dumps(block.input)[:60]}...) "
                    f"→ [red]{result_size:,} bytes entered context[/red]"
                )

        messages.append({"role": "user", "content": tool_results})

    metrics.elapsed_seconds = time.time() - start
    return metrics, final_text


# ── Programmatic Tool Calling (PTC) ─────────────────────────────────────────


def run_ptc(client: Anthropic) -> tuple[Metrics, str]:
    """Run the task using Programmatic Tool Calling (PTC).

    In PTC, Claude writes Python code that calls tools within a sandboxed
    container. Tool results stay in the sandbox — only the final print()
    output enters Claude's context window. This dramatically reduces tokens.

    Key differences from standard:
    1. Tools have allowed_callers: ["code_execution_20260120"]
    2. A code_execution tool is added to the tools array
    3. Tool calls have a `caller` field indicating they came from code
    4. Container ID is captured and reused for state persistence
    """
    messages: list[dict[str, Any]] = [{"role": "user", "content": PROMPT}]
    metrics = Metrics()
    container_id: str | None = None
    start = time.time()
    final_text = ""

    console.print(
        "\n[bold green]═══ PROGRAMMATIC TOOL CALLING (PTC) ═══[/bold green]\n"
    )
    console.print(
        "[dim]Tool results stay in the sandbox. Only print() output enters context.[/dim]\n"
    )

    while True:
        kwargs: dict[str, Any] = {
            "model": MODEL,
            "max_tokens": 4096,
            "tools": TOOLS_PTC,
            "messages": messages,
        }
        # Reuse the sandbox container for state persistence across turns
        if container_id:
            kwargs["container"] = container_id

        response = client.messages.create(**kwargs)
        metrics.api_calls += 1
        metrics.total_input_tokens += response.usage.input_tokens
        metrics.total_output_tokens += response.usage.output_tokens

        # Capture container ID for reuse (sandbox state persists)
        if response.container:
            container_id = response.container.id

        # Educational logging — always runs, even on the final response
        for block in response.content:
            if isinstance(block, ServerToolUseBlock):
                console.print("  [cyan]🐍 Claude is writing Python code...[/cyan]")
                code = (
                    block.input.get("code", "")
                    if isinstance(block.input, dict)
                    else str(block.input)
                )
                if code:
                    console.print(
                        Panel(
                            code,
                            title="Generated sandbox code",
                            border_style="cyan",
                            padding=(0, 1),
                        )
                    )
            elif isinstance(block, CodeExecutionToolResultBlock):
                console.print("  [cyan]✅ Code execution complete[/cyan]")

        # Check for end of conversation
        if response.stop_reason == "end_turn":
            for block in response.content:
                if isinstance(block, TextBlock):
                    final_text = block.text
            break

        # Append assistant response
        messages.append({"role": "assistant", "content": response.content})

        # Process tool calls — check the caller field to determine context impact
        tool_results = []
        for block in response.content:

            if isinstance(block, ToolUseBlock):
                result = execute_tool(block.name, block.input)
                result_size = len(result.encode("utf-8"))
                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result,
                    }
                )
                metrics.tool_calls += 1

                # ── The key PTC distinction ──
                # Check caller.type to know if result enters context or stays in sandbox
                caller_type = (
                    getattr(block.caller, "type", "direct")
                    if block.caller
                    else "direct"
                )

                if caller_type == "code_execution_20260120":
                    # Result goes to sandbox, NOT to context window
                    metrics.sandbox_entries += 1
                    console.print(
                        f"  [green]🔒 SANDBOX[/green] {block.name}({json.dumps(block.input)[:60]}...) "
                        f"→ [green]{result_size:,} bytes stayed in sandbox[/green]"
                    )
                else:
                    # Direct call — result enters context (rare in PTC mode)
                    metrics.context_entries += 1
                    metrics.context_bytes += result_size
                    console.print(
                        f"  [red]⬆ CONTEXT[/red] {block.name}({json.dumps(block.input)[:60]}...) "
                        f"→ [red]{result_size:,} bytes entered context[/red]"
                    )

        # When responding to programmatic tool calls, send ONLY tool_result blocks
        if tool_results:
            messages.append({"role": "user", "content": tool_results})

    metrics.elapsed_seconds = time.time() - start
    return metrics, final_text


# ── Comparison Display ───────────────────────────────────────────────────────


def display_comparison(std_metrics: Metrics, ptc_metrics: Metrics) -> None:
    """Display a side-by-side comparison of standard vs PTC metrics."""
    console.print("\n")
    console.print(Panel("[bold]📊 COMPARISON: Standard vs PTC[/bold]", expand=False))

    table = Table(show_header=True, header_style="bold")
    table.add_column("Metric", style="cyan", width=30)
    table.add_column("Standard", justify="right", style="red")
    table.add_column("PTC", justify="right", style="green")
    table.add_column("Savings", justify="right", style="yellow")

    # Total tokens
    std_total = std_metrics.total_input_tokens + std_metrics.total_output_tokens
    ptc_total = ptc_metrics.total_input_tokens + ptc_metrics.total_output_tokens
    token_savings = ((std_total - ptc_total) / std_total * 100) if std_total > 0 else 0
    table.add_row(
        "Total tokens", f"{std_total:,}", f"{ptc_total:,}", f"{token_savings:.1f}%"
    )

    # Input tokens (most impacted by context window)
    input_savings = (
        (
            (std_metrics.total_input_tokens - ptc_metrics.total_input_tokens)
            / std_metrics.total_input_tokens
            * 100
        )
        if std_metrics.total_input_tokens > 0
        else 0
    )
    table.add_row(
        "Input tokens",
        f"{std_metrics.total_input_tokens:,}",
        f"{ptc_metrics.total_input_tokens:,}",
        f"{input_savings:.1f}%",
    )

    table.add_row(
        "Output tokens",
        f"{std_metrics.total_output_tokens:,}",
        f"{ptc_metrics.total_output_tokens:,}",
        "",
    )
    table.add_row(
        "API calls", f"{std_metrics.api_calls}", f"{ptc_metrics.api_calls}", ""
    )
    table.add_row(
        "Tool calls", f"{std_metrics.tool_calls}", f"{ptc_metrics.tool_calls}", ""
    )
    table.add_row(
        "Results in context",
        f"{std_metrics.context_entries}",
        f"{ptc_metrics.context_entries}",
        "",
    )
    table.add_row(
        "Results in sandbox",
        f"{std_metrics.sandbox_entries}",
        f"{ptc_metrics.sandbox_entries}",
        "",
    )
    table.add_row(
        "Context data size",
        f"{std_metrics.context_bytes:,} bytes",
        f"{ptc_metrics.context_bytes:,} bytes",
        (
            f"{((std_metrics.context_bytes - ptc_metrics.context_bytes) / std_metrics.context_bytes * 100):.1f}%"
            if std_metrics.context_bytes > 0
            else ""
        ),
    )
    table.add_row(
        "Elapsed time",
        f"{std_metrics.elapsed_seconds:.1f}s",
        f"{ptc_metrics.elapsed_seconds:.1f}s",
        "",
    )

    console.print(table)

    # Key takeaway
    console.print("\n[bold yellow]💡 Key Takeaway:[/bold yellow]")
    console.print(
        f"  Standard tool calling put [red]{std_metrics.context_bytes:,} bytes[/red] "
        f"of raw tool data into Claude's context window across "
        f"[red]{std_metrics.context_entries} tool results[/red]."
    )
    console.print(
        f"  PTC kept [green]{ptc_metrics.sandbox_entries} tool results in the sandbox[/green], "
        f"with only [green]{ptc_metrics.context_bytes:,} bytes[/green] entering context."
    )
    if token_savings > 0:
        console.print(
            f"  Total token savings: [yellow]{token_savings:.1f}%[/yellow] "
            f"({std_total - ptc_total:,} fewer tokens)."
        )


# ── Entry Point ──────────────────────────────────────────────────────────────


def main() -> None:
    """Entry point: run both approaches and compare."""
    console.print(
        Panel(
            "[bold]Claude PTC (Programmatic Tool Calling) Educational Demo[/bold]\n\n"
            "This demo runs the SAME task using two approaches:\n"
            "  1. [red]Standard tool calling[/red] — every tool result enters context\n"
            "  2. [green]PTC[/green] — tool results stay in a sandbox, only summaries enter context\n\n"
            f"Task: {PROMPT}",
            title="🔧 PTC Demo",
            expand=False,
        )
    )

    client = Anthropic()  # Uses ANTHROPIC_API_KEY from environment

    # Run standard approach first
    std_metrics, std_answer = run_standard(client)
    console.print(f"\n[bold blue]Standard Answer:[/bold blue]\n{std_answer}\n")

    # Run PTC approach with the same task
    ptc_metrics, ptc_answer = run_ptc(client)
    console.print(f"\n[bold green]PTC Answer:[/bold green]\n{ptc_answer}\n")

    # Show the comparison
    display_comparison(std_metrics, ptc_metrics)


if __name__ == "__main__":
    main()
