"""Match only new typed tasks in Skydive's local schema 4 database."""

from pathlib import Path
import json
import sqlite3
import sys
import time

from .errors import SkydiveError


def open_task_store():
    """Only --reply needs the local task index. Never write to the client's data."""
    if sys.platform == "darwin":
        root = Path.home() / "Library/Application Support/com.openai.sky.dive/Tasks"
        files = list(root.glob("*/primary.sqlite3"))
    else:
        root = Path.home() / ".codex/skydive/tasks"
        files = list(root.glob("com.openai.skydive.*/*/primary.sqlite3"))
    if len(files) != 1:
        raise SkydiveError("Reply mode needs one Skydive profile. Open Skydive or omit --reply.")
    db = sqlite3.connect(files[0].as_uri() + "?mode=ro", uri=True, timeout=1)
    try:
        db.execute("PRAGMA query_only = ON")
        db.execute("PRAGMA trusted_schema = OFF")
        if db.execute("PRAGMA user_version").fetchone() != (4,):
            raise SkydiveError("Unknown Skydive task format. Omit --reply to send normally.")
        db.execute("SELECT id, record FROM tasks LIMIT 0")
        return db
    except Exception:
        db.close()
        raise


def wait_for_reply(db, before, request, marker, timeout):
    # A task title may appear after completion. Never return an unrelated title
    # or resubmit a task if the client didn't expose the expected answer.
    deadline = time.monotonic() + timeout
    task = None
    failures = {"failed", "cancelled", "canceled", "stopped", "error", "interrupted"}
    while time.monotonic() < deadline:
        rows = db.execute(
            "SELECT id, record FROM tasks WHERE id > ? AND instr(record, ?) > 0",
            (before, marker.encode("ascii")),
        ).fetchall()
        answer = None
        for row_id, blob in rows:
            record = json.loads(blob)
            if record.get("request") != request or record.get("source") != "typed":
                continue
            identity = (row_id, record.get("submission_id"))
            if row_id != record.get("id") or not identity[1] or task not in (None, identity):
                raise SkydiveError("Ambiguous Skydive result. Check the task in the app.")
            task = identity
            if record.get("state") in failures or record.get("reason") in failures:
                raise SkydiveError("Skydive stopped or failed. Check the task in the app.")
            title = record.get("title") or ""
            if record.get("state") == "done" and title.startswith(marker + " "):
                answer = title[len(marker):].strip()
        if answer and answer.isprintable():
            return answer
        time.sleep(0.4)
    raise SkydiveError("No matching reply before timeout. Check Skydive before resending.")
