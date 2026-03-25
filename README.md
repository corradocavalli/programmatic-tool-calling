---
title: "Programmatic Tool Calling (PTC) Educational Demo"
description: "Side-by-side comparison of Claude's standard tool calling vs programmatic tool calling, showing token savings and context window efficiency"
author: Microsoft
ms.date: 2026-03-24
ms.topic: tutorial
keywords:
  - claude
  - programmatic tool calling
  - ptc
  - anthropic
  - tool use
  - token optimization
estimated_reading_time: 10
---

## Overview

An educational Python demo that runs the same multi-tool task using both standard and programmatic tool calling (PTC) approaches, then compares token usage, API calls, and context efficiency side by side.

You see exactly how PTC prevents tool responses from flooding the context window and where the token savings come from.

## What Is Programmatic Tool Calling?

Programmatic Tool Calling (PTC) lets Claude write Python code that calls your tools inside a sandboxed execution container. Instead of each tool result entering the conversation context, Claude fetches, filters, and aggregates data in code. Only the final `print()` output enters context.

Two changes activate PTC:

1. Add a code execution tool to the request: `{"type": "code_execution_20260120", "name": "code_execution"}`
2. Set `allowed_callers: ["code_execution_20260120"]` on each tool definition

## How It Works

Standard tool calling sends every raw tool result back through the context window. PTC keeps raw data inside the sandbox and sends only a summary.

```text
Standard Tool Calling:
┌──────┐    ┌───────┐    ┌───────┐    ┌───────┐
│Prompt│───>│Claude │───>│Tool 1 │───>│Claude │───> ... ───> Final Answer
└──────┘    └───────┘    └───────┘    └───────┘
                          Result        Result
                          enters        enters       All raw data
                          context       context      floods context

Programmatic Tool Calling (PTC):
┌──────┐    ┌───────┐    ┌────────────────────-─┐    ┌───────┐
│Prompt│───>│Claude │───>│  Sandbox (Python)    │───>│Claude │───> Final Answer
└──────┘    │writes │    │  await tool1()       │    └───────┘
            │Python │    │  await tool2()       │     Only print()
            │code   │    │  filter, aggregate   │     output enters
            └───────┘    │  print(summary)      │     context
                         └─────────────────────-┘
```

## Project Structure

```text
prog-tool-calling/
├── README.md           # This file: concepts, setup, and reference
├── main.py             # Complete educational demo (standard vs PTC)
├── tools.py            # Mock tool implementations (expense data generators)
├── pyproject.toml      # Project metadata and dependencies (uv)
└── .env.example        # ANTHROPIC_API_KEY placeholder
```

## Prerequisites

* Python 3.10 or later
* [uv](https://docs.astral.sh/uv/) package manager
* An [Anthropic API key](https://console.anthropic.com/) with access to Claude Sonnet 4.6

## Quick Start

1. Install uv (if you don't have it):

   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

2. Clone the repository:

   ```bash
   git clone <repo-url> prog-tool-calling
   cd prog-tool-calling
   ```

3. Copy the environment file and add your API key:

   ```bash
   cp .env.example .env
   # Edit .env and set ANTHROPIC_API_KEY=sk-ant-...
   ```

4. Run the demo:

   ```bash
   uv run main.py
   ```

   uv automatically creates a virtual environment and installs dependencies on first run.

## Expected Output

The demo runs both approaches against the same prompt, then prints a comparison.
Here is the metric comparison table from an actual run:

```text
╭────────────────────────────────╮
│ 📊 COMPARISON: Standard vs PTC │
╰────────────────────────────────╯
┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━┳━━━━━━━━━┳━━━━━━━━━┓
┃ Metric                         ┃     Standard ┃     PTC ┃ Savings ┃
┡━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━╇━━━━━━━━━╇━━━━━━━━━┩
│ Total tokens                   │       35,124 │  17,864 │   49.1% │
│ Input tokens                   │       33,090 │  16,627 │   49.8% │
│ Output tokens                  │        2,034 │   1,237 │         │
│ API calls                      │            3 │       3 │         │
│ Tool calls                     │           17 │      17 │         │
│ Results in context             │           17 │       0 │         │
│ Results in sandbox             │            0 │      17 │         │
│ Context data size              │ 83,515 bytes │ 0 bytes │  100.0% │
│ Elapsed time                   │        29.7s │   32.5s │         │
└────────────────────────────────┴──────────────┴─────────┴─────────┘

💡 Key Takeaway:
  Standard tool calling put 83,515 bytes of raw tool data into Claude's
  context window across 17 tool results.
  PTC kept 17 tool results in the sandbox, with only 0 bytes entering context.
  Total token savings: 49.1% (17,260 fewer tokens).
```

> [!NOTE]
> Exact numbers vary per run. The relative difference is the key takeaway.

### Generated Sandbox Code

During PTC execution, Claude autonomously writes Python code that runs inside the sandbox. This code orchestrates tool calls, processes results, and builds the final analysis, all without putting raw data into the context window.

Here is an example of a code block Claude generated during a run, fetching expenses and budgets in parallel:

```python
import asyncio

async def get_all_data():
    members = await tool.get_team_members(department="engineering")
    member_ids = [m["employee_id"] for m in members["team_members"]]

    tasks = []
    for mid in member_ids:
        tasks.append(tool.get_expenses(employee_id=mid, year=2024, quarter=4))
        tasks.append(tool.get_custom_budget(employee_id=mid, fiscal_year=2024))

    results = await asyncio.gather(*tasks)
    # results alternates: expenses_0, budget_0, expenses_1, budget_1, ...
    return members, results

members, results = await get_all_data()
print(f"Got {len(members['team_members'])} members, {len(results)} result sets")
```

All 16 tool results stayed inside the sandbox. Claude processed them there and produced a concise summary as its final response.

## Key Concepts

### `allowed_callers`

Controls how a tool can be invoked. Set `"allowed_callers": ["code_execution_20260120"]` to restrict a tool to programmatic-only calling from the sandbox. Omit the field (or use `["direct"]`) for standard calling.

### The `caller` Field

Each `tool_use` block in the response includes a `caller` field that tells you who invoked the tool:

* `{"type": "direct"}` means Claude called the tool directly (standard flow).
* `{"type": "code_execution_20260120", "tool_id": "srvtoolu_..."}` means the tool was called from code running in the sandbox.

### Container Reuse

The API returns a `container` object with an `id` and `expires_at` timestamp. Pass the container ID back on subsequent requests to reuse the same execution environment, preserving variables and imported modules between turns.

### Sandbox Isolation

Tool results returned to the sandbox stay inside the sandbox. They do not enter the conversation context. Only `print()` output or explicit return values from the code block reach Claude for its final response.

## When to Use PTC

PTC is most valuable when:

* Tool results return large JSON payloads that would flood context (database queries, API responses with many records)
* Multiple tool calls depend on each other in sequence (fetch list, then fetch details for each item)
* You need conditional logic based on intermediate results (check a threshold before making additional calls)
* Data aggregation, filtering, or transformation is required before presenting results
* Token budget is a concern and raw data does not need to appear in the conversation

Standard tool calling remains appropriate for simple, single-tool interactions where the full result is useful context for the response.

## Supported Models

| Model            | Code Execution Version       |
|------------------|------------------------------|
| Claude Opus 4.6  | `code_execution_20260120`    |
| Claude Sonnet 4.6| `code_execution_20260120`    |
| Claude Sonnet 4.5| `code_execution_20260120`    |
| Claude Opus 4.5  | `code_execution_20260120`    |

## API Reference

| Field               | Location          | Description                                                                                    |
|---------------------|-------------------|------------------------------------------------------------------------------------------------|
| `allowed_callers`   | Tool definition   | Array controlling invocation method: `["code_execution_20260120"]` for PTC, `["direct"]` or omitted for standard |
| `caller`            | `tool_use` block  | Object identifying who invoked the tool (`direct` or `code_execution_20260120`)                |
| `container`         | Response root     | Object with `id` (string) and `expires_at` (ISO timestamp) for sandbox reuse                   |
| `code_execution`    | Tools array       | Tool entry `{"type": "code_execution_20260120", "name": "code_execution"}` that activates PTC  |

## Limitations

* Structured outputs (`strict: true`) are not supported alongside PTC.
* `tool_choice` cannot force programmatic invocation. Claude decides whether to call tools from code or directly.
* MCP connector tools cannot be called programmatically from the sandbox.
* PTC is not eligible for Zero Data Retention (ZDR) deployments.
* When responding to programmatic tool calls, messages must contain only `tool_result` blocks (no text content).

## Further Reading

* [Programmatic Tool Calling documentation](https://platform.claude.com/docs/en/agents-and-tools/tool-use/programmatic-tool-calling)
* [PTC cookbook notebook](https://github.com/anthropics/claude-cookbooks/blob/main/tool_use/programmatic_tool_calling_ptc.ipynb)
* [Advanced tool use (engineering blog)](https://www.anthropic.com/engineering/advanced-tool-use)
