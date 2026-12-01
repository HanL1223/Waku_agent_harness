"""Late injection: per-request context appended after the history, never stored in it.

Things that change between requests (time, branch, the plan, files edited behind
the agent's back) go in one trailing message that is rebuilt for every call and
never saved to `messages`. The saved history stays a stable prefix, so a
provider's prompt cache keeps hitting.
"""

import hashlib
import os
import subprocess
from datetime import datetime
from pathlib import Path

from waku_agent_harness.tools.todos import todos_prompt

LABELS = {"M": "modified", "D": "deleted", "A": "added", "R": "renamed", "??": "new", "": "reverted or committed"}

SEEN: dict[Path, str] = {}  # absolute path -> content fingerprint at the last check
_baseline_taken = False


def git(*args: str) -> str:
    """Run a git command; empty string when it fails or this isn't a repository."""
    try:
        result = subprocess.run(["git", *args], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout if result.returncode == 0 else ""


def fingerprint(path: Path) -> str:
    try:
        return hashlib.sha1(path.read_bytes()).hexdigest() if path.is_file() else "missing-or-dir"
    except OSError:
        return "unreadable"


def dirty_files() -> dict[Path, str]:
    """Absolute path -> short status code for every uncommitted file in the repository."""
    root = git("rev-parse", "--show-toplevel").strip()
    if not root:
        return {}
    entries = git("status", "--porcelain", "-z").split("\0")
    files, index = {}, 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if len(entry) < 4:
            continue
        code, path = entry[:2], entry[3:]
        if code[0] in "RC":  # renames/copies are followed by the old path
            index += 1
        files[Path(root, path)] = "??" if code == "??" else code.strip()[:1]
    return files


def file_changes() -> dict[Path, str]:
    """Files whose contents changed since the previous call (the first call only takes a baseline).

    Compares content hashes, so committing a file reports nothing, while editing,
    reverting or deleting one does. Edits made through the agent's own file tools
    are excluded with `mark_seen()`.
    """
    global _baseline_taken
    current = dirty_files()
    prints = {path: fingerprint(path) for path in current}
    changed = {}
    if _baseline_taken:
        for path, code in current.items():
            if SEEN.get(path) != prints[path]:
                changed[path] = code
        for path in SEEN.keys() - current.keys():  # left the dirty set
            if fingerprint(path) != SEEN[path]:
                changed[path] = ""
    _baseline_taken = True
    SEEN.clear()
    SEEN.update(prints)
    return changed


def mark_seen(path: str) -> None:
    """The agent changed this file itself, so don't tell it the file changed."""
    absolute = Path(path).resolve()
    SEEN[absolute] = fingerprint(absolute)


def changes_note() -> str:
    changed = file_changes()
    if not changed:
        return ""
    lines = [f"{LABELS.get(code, code)}: {os.path.relpath(path)}" for path, code in sorted(changed.items())]
    return (
        "\n<system-reminder>\n"
        "These files changed outside your tools since the last request. Read them again before "
        "editing:\n" + "\n".join(lines) + "\n</system-reminder>"
    )


def todos_note() -> str:
    plan = todos_prompt()
    return f"\n<todos>\n{plan}\n</todos>" if plan else ""


def reminder() -> dict:
    """The block appended after the messages on every request."""
    return {
        "role": "user",
        "content": (
            "<env>\n"
            f"time: {datetime.now():%Y-%m-%d %H:%M}\n"
            f"git branch: {git('branch', '--show-current').strip() or '(detached or not a repo)'}\n"
            "</env>" + todos_note() + changes_note()
        ),
    }
