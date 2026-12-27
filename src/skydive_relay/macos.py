"""Run the bundled Swift helper. Message text travels over stdin."""

from pathlib import Path
import subprocess

from .errors import SkydiveError


def desktop_action(text=None, draft=False):
    if subprocess.run(["/usr/bin/xcode-select", "-p"], capture_output=True).returncode:
        raise SkydiveError("Install Apple's Command Line Tools with xcode-select --install.")
    action = "status" if text is None else "draft" if draft else "send"
    helper = Path(__file__).with_name("Composer.swift")
    try:
        result = subprocess.run(
            ["/usr/bin/swift", str(helper), action],
            input=(text or "").encode("utf-8"), capture_output=True, timeout=90,
        )
    except subprocess.TimeoutExpired as exc:
        raise SkydiveError("Swift timed out. Check Skydive before trying again.") from exc
    if result.returncode:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise SkydiveError(detail or "The Skydive Accessibility helper failed.")
    if text is None:
        return result.stdout.decode("utf-8").strip()
