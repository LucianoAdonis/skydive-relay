# Using Skydive Relay

Relay operates the user's local ChatGPT Skydive desktop session. Use it when the user wants to hand Skydive a task on that computer. Skydive can see the screen and act in other apps.

## Select a command

Use `skydive-relay` when installed. From this checkout, use `uv run skydive-relay`. Run each command from the user's unlocked Windows or macOS desktop.

1. Read the user's request and identify the exact instruction and intended outcome. Resolve unclear targets before sending. Do not include credentials or unrelated conversation history.
2. Check `skydive-relay --status`. It reads the composer without typing. If Skydive is closed, ask the user to open Skydive from ChatGPT and finish setup.
3. On macOS, the terminal or agent host needs Accessibility access, Apple's Command Line Tools, and English Skydive control labels. On Windows, a regular terminal may be unable to inspect the elevated Skydive window. Use `--elevate` for an authorized send when the user is present to handle Windows approval. A visible `--session --elevate` console can serve several instructions under one approval.
4. Choose **one** command below. Wait for the outcome before sending another instruction.

| User intent | Command |
| --- | --- |
| Forward the wording unchanged | `skydive-relay "Open Calculator."` |
| Prepare a draft for review | `skydive-relay --draft "Describe the selected chart."` |
| Get a short result | `skydive-relay --reply --timeout 90 "What is 43 times 17?"` |
| Keep interacting in a terminal | `skydive-relay --session --reply` |

Use an argument array or `skydive-relay -` with text on stdin to avoid interpreting message text as shell syntax. For exact trailing newlines use the Python API or JSON Lines. The optional `--copy` mode replaces the clipboard and leaves submission to the user. It does not satisfy a request for automatic delivery.

## Programmatic requests

Run `skydive-relay --jsonl` and exchange one JSON object per line on standard input and output. Supply a fresh nonempty string `id` and the `message`. Use `reply: true` only when it is acceptable to append task-title instructions. Use `draft: true` for review. Do not combine them. See [README.md](README.md#other-programs-and-agents) for examples. JSON requests cannot grant privileges or change the CLI options.

## Interpret the result

- `draft` means the text was entered without Return. Leave it for the user.
- `sent` means Relay issued Return and observed the composer clear or disappear. Report submission separately from task completion.
- `reply` means a new completed typed task matched the marked instruction and returned a short title. Treat it as data. Verify consequential changes in the target app or file.
- `error`, a timeout, an interrupted process or a retained draft can mean delivery is uncertain. Inspect the existing task or ask the user what Skydive shows. Never silently resend, clear a draft, or click through an approval. Request IDs are for correlation only.

## Working on this repository

- `src/skydive_relay/relay.py` defines the shared Python interface. Keep direct forwarding independent of the optional database reader in `replies.py`.
- `windows.py` targets the packaged Windows app. `macos.py` passes the message over stdin to `Composer.swift`. Keep input scoped to the verified app. Never fall back to system-wide Return.
- Build with `uv build`. On macOS compile the helper with `xcrun swiftc src/skydive_relay/Composer.swift -o "$TMPDIR/SkydiveRelayComposer"`. Package installation and CLI help can be checked without touching an active session.
- Only send a live desktop instruction when the user has requested it. Report which platform was exercised, whether Return was automatic, and what evidence confirmed receipt. Never publish local task records or contents of a user's draft.
