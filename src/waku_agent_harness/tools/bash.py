"""A shell tool that runs read-only commands directly and asks for approval for anything else."""

import re
import shlex
import subprocess

from waku_agent_harness.permissions import sandbox

BASH_TOOL = {
    "type": "function",
    "function": {
        "name": "bash",
        "description": (
            "Run a shell command in the current project directory. Simple read-only commands "
            "(ls, cat, grep, git status/log/diff, ...) run immediately; anything else needs user approval. "
            "Commands run in an OS sandbox when available: no network, and writes are only allowed inside "
            "the project (not .git), temp dirs and ~/.cache. GUI windows (tkinter, pygame, browsers) cannot "
            "open there, so test GUI code headlessly and ask the user to launch it. 'Operation not "
            "permitted', DNS or Tk startup errors usually mean the sandbox blocked it; say so instead "
            "of working around it or blaming the user's setup."
        ),
        "parameters": {
            "type": "object",
            "properties": {"command": {"type": "string", "description": "Shell command to run."}},
            "required": ["command"],
            "additionalProperties": False,
        },
    },
}

# Commands that only read. Anything not listed here (including commands that can write
# via a flag or script, like sed -i, awk, sort -o, tee, env, xargs) needs approval.
# (uniq and xxd are left out on purpose: a second file argument is an output file.)
READ_ONLY_COMMANDS = {
    "ls", "cat", "head", "tail", "wc", "grep", "rg", "pwd", "echo", "file", "stat",
    "du", "df", "which", "whoami", "date", "uname", "cut", "tr", "diff", "basename",
    "dirname", "realpath", "find", "git", "cd", "tree", "sort", "nl", "printf", "od",
    "hexdump", "md5", "md5sum", "shasum", "sha256sum", "readlink", "id", "hostname", "true",
}
READ_ONLY_GIT_SUBCOMMANDS = {
    "status", "log", "diff", "show", "ls-files", "blame", "rev-parse", "branch", "remote",
    "describe", "shortlog", "ls-tree", "cat-file", "grep",
}
# Git subcommands that also write when given other arguments: only these arguments are allowed.
GIT_ALLOWED_ARGS = {
    "branch": {"-a", "-r", "-v", "-vv", "--all", "--remotes", "--verbose", "--list", "--show-current"},
    "remote": {"-v", "--verbose"},
}
# Programs that are only safe when asking for their version.
VERSION_ONLY = {"python", "python3", "node", "npm", "uv", "ruff", "pip", "pip3", "cargo", "go", "java"}
# Flags that make an otherwise read-only command write files or run other programs.
FORBIDDEN_ARGS = {
    "find": ("-exec", "-execdir", "-ok", "-okdir", "-delete", "-fprint", "-fprint0", "-fprintf", "-fls"),
    "rg": ("--pre",),
    "git": ("--output", "--ext-diff", "--textconv"),
    "sort": ("-o", "--output"),
}
TIMEOUT_SECONDS = 600  # long enough for browser automation (ego-browser) scripts
# Characters that enable redirection, substitution, chaining or hidden extra lines, when the
# shell sees them (not quoted or escaped; see active_chars()).
UNSAFE_CHARS = set(";&<>`$()\n\r")
# Operators that chain whole commands; each side is then checked on its own.
CHAIN = re.compile(r"&&|\|\||;")
# Redirections that only discard or merge output: `2>/dev/null`, `>/dev/null`, `2>&1`.
HARMLESS_REDIRECT = re.compile(r"(?:(?<=\s)|^)(?:[12]?>>?\s*/dev/null|[12]>&[12])(?=\s|\||$)")


def active_chars(command: str) -> str:
    """The command with every character the shell treats literally replaced by a space.

    Single-quoted text is fully literal; inside double quotes only $ and ` stay
    active; a backslash outside quotes makes the next character literal (so find's
    `\\(` is fine). Same length as `command`, so positions line up.
    """
    out, quote, i = [], None, 0
    while i < len(command):
        char = command[i]
        if quote == "'":
            out.append(" " if char != "'" else "'")
            quote = None if char == "'" else quote
        elif quote == '"':
            if char == "\\" and i + 1 < len(command):
                out += "  "
                i += 1
            elif char == '"':
                out.append('"')
                quote = None
            else:
                out.append(char if char in "$`" else " ")
        elif char == "\\" and i + 1 < len(command):
            out += "  "
            i += 1
        else:
            out.append(char)
            quote = char if char in "'\"" else None
        i += 1
    return "".join(out)


def is_read_only(command: str) -> bool:
    """True only if every command in the line is known read-only.

    The line may chain commands with &&, || and ; (each part is checked on its own)
    and pipe them with |.
    """
    if not command.strip():
        return False
    active = active_chars(command)
    parts, start = [], 0
    for match in CHAIN.finditer(active):
        parts.append((command[start : match.start()], active[start : match.start()]))
        start = match.end()
    parts.append((command[start:], active[start:]))
    return all(_part_is_read_only(part, part_active) for part, part_active in parts)


def _part_is_read_only(command: str, active: str) -> bool:
    """Check one command (possibly a pipeline) with no chaining operators in it."""
    # Drop harmless redirections, then refuse any other active shell metacharacter.
    for match in reversed(list(HARMLESS_REDIRECT.finditer(active))):
        command = command[: match.start()] + command[match.end() :]
        active = active[: match.start()] + active[match.end() :]
    if not command.strip() or UNSAFE_CHARS & set(active):
        return False
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars="|")
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return False

    segments, current = [], []
    for token in tokens:
        if token == "|":
            segments.append(current)
            current = []
        elif set(token) == {"|"}:
            return False
        else:
            current.append(token)
    segments.append(current)

    for argv in segments:
        if not argv:
            return False
        name, args = argv[0], argv[1:]
        if name in VERSION_ONLY and args in (["--version"], ["-V"], ["version"]):
            continue
        if name not in READ_ONLY_COMMANDS:
            return False
        if name == "git":
            while args and args[0] in ("--no-pager", "-P"):
                args = args[1:]
            if not args or args[0] not in READ_ONLY_GIT_SUBCOMMANDS:
                return False
            limits = GIT_ALLOWED_ARGS.get(args[0])
            if limits is not None and not set(args[1:]) <= limits:
                return False
        if any(arg.startswith(flag) for arg in args for flag in FORBIDDEN_ARGS.get(name, ())):
            return False
    return True


def ask_in_terminal(command: str) -> bool:
    """Default approver: show the command and ask y/N on the terminal."""
    print(f"\nRequested shell command:\n{command}", flush=True)
    try:
        return input("Run this command? [y/N] ").strip().lower() == "y"
    except EOFError:  # no terminal to ask (e.g. input is piped) -> treat as "no"
        return False


def run_bash(command: str, approve=ask_in_terminal) -> str:
    """Run a shell command. Read-only commands run directly; others need approve(command) to be True.

    `approve` is a function so different frontends can ask in their own way (the CLI passes its own).
    """
    if not is_read_only(command) and not approve(command):
        return "Command denied by user."
    try:
        result = sandbox.run(command, timeout=TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        return f"Command timed out after {TIMEOUT_SECONDS} seconds."
    except OSError as error:
        return f"Could not run command: {error}"
    return f"Exit code: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
