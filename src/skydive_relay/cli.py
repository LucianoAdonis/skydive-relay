"""Command line and standard input interfaces for Skydive Relay."""

import argparse
import json
import math
import sqlite3
import subprocess
import sys

from .errors import SkydiveError
from .relay import send, status

ERRORS = (SkydiveError, ValueError, OSError, sqlite3.Error, subprocess.CalledProcessError)


def session(args):
    if args.elevate:
        if sys.platform != "win32":
            raise ValueError("--elevate is for Windows only.")
        from . import windows
        if not windows.is_admin():
            child = ["--session", "--timeout", str(args.timeout)]
            if args.reply:
                child.append("--reply")
            if args.message is not None:
                child += ["--", args.message]
            return windows.launch_approved(child, console=True)
    first = args.message
    print("Skydive Relay. Send one instruction per line. Enter /quit to exit.")
    while True:
        try:
            if first is None:
                message = input("You > ")
            else:
                message, first = first, None
            if message == "/quit":
                return
            if message.strip():
                answer = send(message, reply=args.reply, timeout=args.timeout)
                print(answer if answer is not None else "Sent Return to Skydive.")
        except (EOFError, KeyboardInterrupt):
            return
        except ERRORS as exc:
            print(f"Skydive Relay: {exc}", file=sys.stderr)


def relay_lines(timeout):
    """Handle one request at a time. Never interpret input as CLI arguments."""
    failed = False
    for line in sys.stdin.buffer:
        correlation = None
        try:
            item = json.loads(line.decode("utf-8"))
            if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"]:
                raise ValueError("Expected a JSON object with a nonempty string id.")
            correlation = item["id"]
            if set(item) - {"id", "message", "reply", "draft"}:
                raise ValueError("Allowed fields are id, message, reply and draft.")
            reply, draft = item.get("reply", False), item.get("draft", False)
            if not isinstance(reply, bool) or not isinstance(draft, bool):
                raise ValueError("reply and draft must be booleans.")
            answer = send(item.get("message"), reply=reply, draft=draft, timeout=timeout)
            state = "reply" if reply else "draft" if draft else "sent"
            result = {"id": correlation, "state": state, "answer": answer}
        except ERRORS as exc:
            failed = True
            result = {"id": correlation, "state": "error", "error": str(exc)}
        print(json.dumps(result), flush=True)
    return int(failed)


def main():
    if (sys.platform == "win32" and len(sys.argv) == 3
            and sys.argv[1] in ("--input-draft", "--input-send")):
        from .windows import input_worker
        return input_worker(sys.argv[2], sys.argv[1] == "--input-draft")
    parser = argparse.ArgumentParser(description="Forward instructions to ChatGPT Skydive on this computer.")
    parser.add_argument("message", nargs="?", help="Quoted message, or - to read stdin")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--status", action="store_true", help="Inspect the composer without typing")
    modes.add_argument("--session", action="store_true", help="Send multiple messages until /quit")
    modes.add_argument("--jsonl", action="store_true", help="Read one JSON request per line on stdin")
    modes.add_argument("--draft", action="store_true", help="Fill the composer and leave it for review")
    modes.add_argument("--copy", action="store_true", help="Copy the request for manual submission")
    parser.add_argument("--elevate", action="store_true", help="Request Windows approval for input or a session")
    parser.add_argument("--reply", action="store_true", help="Request a short answer via the task title")
    parser.add_argument("--timeout", type=float, default=90, help="Seconds to wait for a reply (default 90)")
    args = parser.parse_args()
    try:
        if not math.isfinite(args.timeout) or args.timeout <= 0:
            parser.error("Use a positive, finite timeout.")
        if args.status or args.jsonl:
            if args.message is not None or args.elevate or args.reply:
                parser.error("--status and --jsonl do not take a message, --elevate or --reply.")
            if args.jsonl:
                return relay_lines(args.timeout)
            print(status())
            return 0
        if args.session:
            return session(args)
        if args.message is None:
            parser.error("Supply a message or use --session, --jsonl or --status.")
        message = sys.stdin.read().rstrip("\r\n") if args.message == "-" else args.message
        answer = send(message, reply=args.reply, timeout=args.timeout, draft=args.draft,
                      copy=args.copy, elevate=args.elevate)
        if answer is not None:
            print(answer)
        elif not args.copy:
            print("Draft ready in Skydive." if args.draft else "Sent Return to Skydive.")
        return 0
    except ERRORS as exc:
        parser.exit(1, f"Skydive Relay: {exc}\n")
    except KeyboardInterrupt:
        parser.exit(130, "Interrupted. Check Skydive before resending.\n")
