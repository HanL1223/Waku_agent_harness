"""Keeping the conversation inside the model's context window.

Two stages, cheapest first, and both only once the history is over budget
(any rewrite of old messages invalidates the provider's prompt cache, so we
don't do it a little at a time):

  1. clear_old_tool_results() - replace the content of all but the newest tool
     results with a placeholder. Keeps the message structure (every tool call
     still has its result) and the list length, so it is safe mid-turn.
  2. compact() - at the start of a turn, if stage 1 wasn't enough, ask the
     model to summarise everything before the latest turn and replace those
     messages with the summary.

Sizes are estimated (characters / 4); set WAKU_CONTEXT_TOKENS to your model's
usable window. Ollama's num_ctx is often smaller than the model supports.
"""

import json
import os

KEEP_RECENT_RESULTS = 6  # tool results left untouched by stage 1
CLEARED = "[old tool output cleared to save context; run the tool again if you need it]"


def limit() -> int:
    """Token budget, read on each call because .env is loaded after this module is imported."""
    return int(os.environ.get("WAKU_CONTEXT_TOKENS", "32000"))

SUMMARY_PROMPT = """Summarise the conversation below so a coding agent can continue it without the original.
Keep: the user's goals and requests, decisions made, files read or changed (with paths), commands run and
what they showed, errors and how they were resolved, and what is still unfinished. Drop chit-chat and raw
tool output. Use short bullet points. Do not invent anything.

<conversation>
{transcript}
</conversation>"""


def estimate_tokens(messages: list) -> int:
    return sum(len(json.dumps(m, ensure_ascii=False, default=str)) for m in messages) // 4


def over_budget(messages: list) -> bool:
    return estimate_tokens(messages) > limit()


def clear_old_tool_results(messages: list, keep: int = KEEP_RECENT_RESULTS) -> int:
    """Stage 1. Returns how many results were cleared."""
    tool_messages = [m for m in messages if m.get("role") == "tool"]
    cleared = 0
    for message in tool_messages[: max(len(tool_messages) - keep, 0)]:
        if message["content"] != CLEARED and len(message["content"]) > len(CLEARED):
            message["content"] = CLEARED
            cleared += 1
    return cleared


def transcript(messages: list) -> str:
    """Render messages as plain text, so the summariser needs no tool schemas."""
    lines = []
    for m in messages:
        role = m.get("role")
        if role == "tool":
            lines.append(f"[tool result]\n{m['content'][:2000]}")
            continue
        if m.get("content"):
            lines.append(f"[{role}]\n{m['content']}")
        for call in m.get("tool_calls") or []:
            lines.append(f"[{role} calls {call['function']['name']}] {call['function']['arguments'][:500]}")
    text = "\n\n".join(lines)
    max_chars = limit() * 3  # ~75% of the window, leaving room for the prompt and the summary
    if len(text) > max_chars:
        text = "[earliest part omitted]\n" + text[-max_chars:]
    return text


def compact(messages: list, notify=lambda text: None) -> bool:
    """Bring `messages` (edited in place) under budget. Call between turns only. True if it changed."""
    if not over_budget(messages):
        return False
    cleared = clear_old_tool_results(messages)
    if not over_budget(messages):
        notify(f"Context compacted: cleared {cleared} old tool results.")
        return True

    # Keep the system prompt and the latest turn (its user message onwards); summarise the rest.
    last_user = max((i for i, m in enumerate(messages) if m.get("role") == "user"), default=0)
    old = messages[1:last_user]
    if not old:
        return cleared > 0

    from waku_agent_harness.llm import call_llm  # late import: llm loads the API client config

    notify("Context is full: summarising earlier conversation…")
    summary = call_llm([{"role": "user", "content": SUMMARY_PROMPT.format(transcript=transcript(old))}], tools=[])
    messages[1:last_user] = [
        {
            "role": "user",
            "content": "<summary of earlier conversation>\n"
            + (summary.content or "(empty summary)")
            + "\n</summary of earlier conversation>",
        }
    ]
    notify(f"Context compacted: {len(old)} messages replaced by a summary (~{estimate_tokens(messages)} tokens now).")
    return True
