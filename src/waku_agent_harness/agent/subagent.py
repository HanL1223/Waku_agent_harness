"""Subagents: exploration that happens somewhere else.

A subagent is a whole agent loop with its own message list. That list is never
shown to the main agent and never outlives the call - the only thing that
crosses back is the final report.

Exploring a repo burns tens of thousands of tokens of tool output to produce a
few hundred tokens of answer. compaction.py throws context away after it has
been spent; a subagent spends it somewhere that is thrown away by design, so
the main transcript never pays for it.

Four rules:

  1. it starts from an empty history          (no memory of anything)
  2. it holds no task/plan/file-edit tools    (no recursion, read-only by construction)
  3. it runs the same loop as the main agent  (same run_tool, approvals and sandbox)
  4. only its last message comes back         (the rest is discarded)
"""

import os

from waku_agent_harness.agent.compaction import clear_old_tool_results, over_budget

MAX_TURNS = 12  # a runaway explorer is worse than a missing answer

# --- rule 2 ---
# `task` would let a subagent spawn subagents forever. `write_todos` belongs to
# the main agent's plan. write_file/str_replace are withheld so "read-only" is
# structural, not just a request in the prompt. (bash can still change things,
# but goes through the same approval prompt and sandbox as the main agent.)
WITHHELD = {"task", "write_todos", "write_file", "str_replace"}

SYSTEM_PROMPT = f"""You are an exploration subagent. You were given one question by a lead agent
and you answer it. That is the whole job.

You cannot see the conversation that spawned you, and the lead agent cannot
see anything you do here. Only your final message crosses back, so it has to
stand on its own.

You are working in {os.getcwd()}. Search inside it. Never search from / or
from the home directory - that scans the whole machine and will time out.

How to work:
- Use bash, read_file and read_skill to find out what is actually true.
  Prefer rg: it skips .gitignore'd folders like .venv. If you use grep -r or
  find, exclude .venv, .git and .claude, or you will drown in dependencies.
  Use paths relative to the working directory.
- You are here to read and report, not to change anything. Do not run
  commands with side effects.
- Search in batches. Several tool calls in one turn beat one per turn.
- Stop as soon as you can answer. Do not keep looking to be thorough.

Your final message is the entire report, so keep it short: under 150 words.
Findings only: file paths with line numbers, names, values. No preamble, no
long code blocks. Say plainly what you could not find; a gap is useful, a
guess is not.
"""

TASK_TOOL = {
    "type": "function",
    "function": {
        "name": "task",
        "description": (
            "Hand a self-contained exploration question to a fresh agent with its own context window "
            "and get back only its findings. Use it to learn how the codebase works (tracing behaviour, "
            "locating where something is implemented, surveying files) so the search costs you one "
            "answer instead of dozens of tool results. It cannot see this conversation, so include "
            "every detail it needs. It reads and reports; it never edits files."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "description": {
                    "type": "string",
                    "description": (
                        "The question, written to stand alone: what to find out, where to start "
                        "looking, and what the answer should contain."
                    ),
                }
            },
            "required": ["description"],
            "additionalProperties": False,
        },
    },
}


def toolset() -> list:
    from waku_agent_harness.agent.agent import TOOLS  # late import: agent imports this module

    return [t for t in TOOLS if t["function"]["name"] not in WITHHELD]


def task(description: str, ui) -> str:
    """Run a fresh agent on one question and return only its final answer."""
    from waku_agent_harness.agent.agent import AgentUI, run_tool
    from waku_agent_harness.llm import call_llm

    class NestedUI(AgentUI):
        """Show the subagent's tool calls under the parent's, hide its text, forward approvals."""

        def tool_call(self, name, arguments):
            ui.tool_call(f"task › {name}", arguments)

        def tool_result(self, name, result):
            ui.tool_result(f"task › {name}", result)

        def approve(self, request, title="Run this command?"):
            return ui.approve(request, f"[subagent] {title}")

    nested = NestedUI()
    allowed = {t["function"]["name"] for t in toolset()}

    # --- rule 1 --- born here, discarded at return
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": description}]
    report = None  # newest thing it has said, kept in case it runs out of turns

    # --- rule 3 --- the same call / append / run tools / append loop as agent.run_turn
    for _ in range(MAX_TURNS):
        if over_budget(messages):
            clear_old_tool_results(messages)
        message = call_llm(messages, toolset())
        messages.append(message.model_dump(exclude_unset=True))
        report = message.content or report

        # --- rule 4 --- no tool calls means it is answering
        if not message.tool_calls:
            return report or "(the subagent came back with nothing)"

        for call in message.tool_calls:
            nested.tool_call(call.function.name, call.function.arguments)
            if call.function.name in allowed:
                result = run_tool(call, nested)
            else:  # the model may hallucinate a withheld tool name
                result = f"Tool {call.function.name!r} is not available to subagents."
            nested.tool_result(call.function.name, result)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})

    if report:
        return (
            f"(stopped after {MAX_TURNS} turns, before finishing. Partial findings below; "
            f"narrow the question and ask again.)\n\n{report}"
        )
    return f"(stopped after {MAX_TURNS} turns with nothing to report.)"
