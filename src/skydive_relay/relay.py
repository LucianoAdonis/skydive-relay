"""Public API. The default path forwards the text unchanged."""

from contextlib import closing
import math
import os
from pathlib import Path
import secrets
import subprocess
import sys

from .errors import SkydiveError
from .replies import open_task_store, wait_for_reply


def _platform():
    if sys.platform == "win32":
        from . import windows
        return windows
    if sys.platform == "darwin":
        from . import macos
        return macos
    raise SkydiveError("Use a local Windows or macOS desktop running ChatGPT Skydive.")


def status() -> str:
    """Inspect the composer without opening it or modifying the draft."""
    return _platform().desktop_action()


def _copy(text):
    if sys.platform == "darwin":
        command = ["/usr/bin/pbcopy"]
    else:
        ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        command = [str(ps), "-NoProfile", "-NonInteractive", "-Command",
                   "$ErrorActionPreference='Stop'\n[Console]::InputEncoding=[Text.Encoding]::UTF8\n"
                   "Set-Clipboard -Value ([Console]::In.ReadToEnd())"]
    subprocess.run(command, input=text.encode("utf-8"), check=True)
    print("Copied. Paste into an empty Skydive text box and press Return.", file=sys.stderr)


def send(message: str, *, reply: bool = False, timeout: float = 90,
         draft: bool = False, copy: bool = False, elevate: bool = False) -> str | None:
    """Forward one message, optionally waiting for a short matching task title."""
    if not isinstance(message, str) or not message.strip() or "\0" in message:
        raise ValueError("Provide a nonempty message without NUL characters.")
    if draft and (copy or reply):
        raise ValueError("A draft cannot be combined with copy or reply.")
    if elevate and (copy or sys.platform != "win32"):
        raise ValueError("Elevation only applies to automatic Windows input.")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Timeout must be a positive number of seconds.")
    backend = _platform()

    def deliver(text):
        if copy:
            _copy(text)
        elif elevate:
            backend.elevated_input(text, draft)
        else:
            backend.desktop_action(text, draft)

    if not reply:
        deliver(message)
        return None

    marker = secrets.token_hex(8).upper()
    request = (
        f"{message} When finished, set the Skydive task title to '{marker} ' followed "
        "by your short answer on one line. Do not type the answer into another app."
    )
    with closing(open_task_store()) as db:
        before = db.execute("SELECT coalesce(max(id), 0) FROM tasks").fetchone()[0]
        deliver(request)
        return wait_for_reply(db, before, request, marker, timeout)
