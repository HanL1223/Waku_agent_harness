"""Kernel-enforced limits on what bash can touch.

One policy - read anything, write only inside the project (never its .git), the
temp dirs and ~/.cache, no network - and a different enforcement mechanism per
OS. The idea ports; the mechanism never does.

- macOS: Seatbelt (`sandbox-exec`), always available.
- Linux: bubblewrap (`bwrap`), if installed.
- Anything else (Windows, Linux without bwrap): no sandbox; commands run as
  before and only the approval prompt protects you.

Set WAKU_SANDBOX=off to turn it off (e.g. for commands that need the network).

The macOS profile is adapted from openai/codex (Apache-2.0), simplified.
https://github.com/openai/codex
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT = Path.cwd().resolve()
HOME_CACHE = Path.home() / ".cache"


def _seatbelt_str(path) -> str:
    """Quote a path as a Seatbelt string literal."""
    return '"' + str(path).replace("\\", "\\\\").replace('"', '\\"') + '"'


PROFILE = f"""(version 1)
(deny default)
(allow process-exec process-fork signal)
(allow file-read*)
(allow sysctl-read)
(allow user-preference-read)
(allow ipc-posix-sem ipc-posix-shm)
(allow mach-lookup
  (global-name "com.apple.system.opendirectoryd.libinfo")
  (global-name "com.apple.bsd.dirhelper")
  (global-name "com.apple.system.logger"))
(deny network*)
(allow file-write*
  (subpath {_seatbelt_str(PROJECT)})
  (subpath "/private/tmp")
  (subpath "/private/var/folders")
  (subpath {_seatbelt_str(HOME_CACHE)})
  (literal "/dev/null")
  (literal "/dev/tty")
  (regex #"^/dev/fd/"))
(deny file-write* (subpath {_seatbelt_str(PROJECT / ".git")}))
"""


def name() -> str:
    """Which sandbox commands run under: seatbelt, bubblewrap, off or none."""
    if os.environ.get("WAKU_SANDBOX", "").lower() in ("0", "off", "false", "no"):
        return "off"
    if sys.platform == "darwin" and shutil.which("sandbox-exec"):
        return "seatbelt"
    if sys.platform.startswith("linux") and shutil.which("bwrap"):
        return "bubblewrap"
    return "none"


def _bwrap_args(command: str) -> list[str]:
    args = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
    # Writable: the project, temp, and ~/.cache (uv/pip caches) - same as macOS.
    for path in (PROJECT, Path(tempfile.gettempdir()).resolve(), Path("/tmp"), HOME_CACHE):
        if path.is_dir():
            args += ["--bind", str(path), str(path)]
    # Later mounts win, so this puts .git back to read-only.
    if (PROJECT / ".git").exists():
        args += ["--ro-bind", str(PROJECT / ".git"), str(PROJECT / ".git")]
    args += ["--unshare-net", "--die-with-parent", "--chdir", str(Path.cwd()), "/bin/sh", "-c", command]
    return args


def wrap(command: str) -> list[str] | None:
    """Wrap a shell command in an OS sandbox. None means no sandbox is in use."""
    kind = name()
    if kind == "seatbelt":
        return ["sandbox-exec", "-p", PROFILE, "/bin/sh", "-c", command]
    if kind == "bubblewrap":
        return _bwrap_args(command)
    return None


_warned = False


def run(command: str, timeout: float) -> subprocess.CompletedProcess:
    """Run a shell command, sandboxed when the OS lets us. Raises like subprocess.run."""
    global _warned
    sandboxed = wrap(command)
    if sandboxed is None and name() == "none" and not _warned:
        _warned = True
        hint = " (install bubblewrap to enable it)" if sys.platform.startswith("linux") else ""
        print(f"waku: no OS sandbox on {sys.platform}{hint}; shell commands run unsandboxed.", file=sys.stderr)
    return subprocess.run(
        sandboxed or command,
        shell=sandboxed is None,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
