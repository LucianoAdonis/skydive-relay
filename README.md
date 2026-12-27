# Skydive Relay

Send messages to **ChatGPT Skydive** on macOS and Windows from a terminal, Python, or any program that can write JSON lines. Relay enters the instruction in the local Skydive composer and presses Return. By default it forwards the message as written. Add `--reply` to ask for a short answer.

[Installation](#install) · [Windows](#windows) · [macOS](#macos) · [Agent guide](AGENTS.md) · [Troubleshooting](#troubleshooting)

## Install

Open [Skydive in the ChatGPT desktop app](https://learn.chatgpt.com/docs/features/skydive) and finish its first-run setup. Use an unlocked desktop with one Skydive instance. Instructions act on that desktop and use your ChatGPT account.

Install with [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git. Relay requires Python 3.10 or later.

```sh
uv tool install git+https://github.com/LucianoAdonis/skydive-relay.git
skydive-relay --help
```

If the command is missing, run `uv tool update-shell` and reopen the terminal. To work from a checkout instead, run `uv run skydive-relay --help` inside the repository. The installed command is `skydive-relay`, so it can coexist with other Skydive tools.

### macOS

Use macOS 26 or later and Apple's Command Line Tools. Run `xcode-select --install` if they are missing. In **System Settings → Privacy & Security → Accessibility**, [allow the terminal or agent host](https://support.apple.com/guide/mac-help/allow-accessibility-apps-to-access-your-mac-mh43185/mac) that runs Relay. Reopen it after granting access.

```sh
skydive-relay --status
skydive-relay --draft "What is 43 times 17?"
```

Inspect the draft. Clear it before sending a different request. The native Swift helper looks for the English **Session** menu and **Instructions** field in Skydive. It addresses keyboard events to the Skydive process and checks the text before Return. It does not use the clipboard for automatic entry.

### Windows

Use the Windows ChatGPT desktop app with Skydive enabled. In PowerShell, try `skydive-relay --status` first. If Windows hides the controls because Skydive runs at a [higher privilege level](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-postmessagew), use `--elevate`.

```powershell
skydive-relay --session --elevate --reply "What is 43 times 17?"
```

Approve the Windows prompt once for that session. The new console accepts messages until `/quit`. Closing the console ends its elevated access. A single command with `--elevate` requests approval for just the input step. From a PowerShell window that already has access, omit `--elevate`. The sender checks the Windows package, executable and input control before directing Enter to the editor.

## Usage

| Goal | Command |
| --- | --- |
| Check composer access without typing | `skydive-relay --status` |
| Leave an instruction for review | `skydive-relay --draft "Describe the open chart."` |
| Send exact text and press Return | `skydive-relay "Open Calculator."` |
| Wait for a short answer | `skydive-relay --reply --timeout 60 "What is 123 times 456?"` |
| Keep the console open | `skydive-relay --session --reply` |
| Read a message from stdin | `skydive-relay -` |
| Copy a request for manual submission | `skydive-relay --copy --reply "What is 17 times 19?"` |

Start with an empty composer. `--draft` fills it without pressing Return. `--copy` replaces your clipboard and requires manual submission. Reading from stdin with `-` strips terminal line endings. A session submits one instruction per line. It doesn't guarantee that Skydive retains the context of an earlier task.

### Python

Install the package in the calling project's environment with `uv add git+https://github.com/LucianoAdonis/skydive-relay.git`. The Python API supports the same input options as the CLI.

```python
from skydive_relay import send, status

print(status())
answer = send("What is 43 times 17?", reply=True, timeout=60)
print(answer)
```

On Windows, pass `elevate=True` if necessary. Plain sends and drafts return `None`. With `reply=True` the return value is a string.

### Other programs and agents

Start `skydive-relay --jsonl` as a subprocess and write one UTF-8 JSON object per line. Each request needs a nonempty string `id` and a `message`. Optional booleans `reply` and `draft` default to false and cannot both be true. Example request and corresponding example output follow.

```json
{"id":"calc-1","message":"What is 43 times 17?","reply":true}
```

```json
{"id":"calc-1","state":"reply","answer":"731"}
```

Read one response before sending the next request. States are `draft`, `sent`, `reply` and `error`. Errors include an `error` string. The process exits with code 1 at EOF if a request failed. IDs correlate responses and do not prevent duplicate sends. The stream does not accept elevation requests. On Windows start it from a terminal with access. See [AGENTS.md](AGENTS.md) for operating instructions.

## What a reply means

Plain sends do not access the task database. A successful send means Relay issued Return and observed the editor clear or disappear. It does not establish that the requested work finished.

`--reply` appends a random marker and an instruction asking Skydive to put a short answer in the task title. Relay reads the local SQLite store in read-only mode. It matches a new typed record, the complete marked request, task and submission identifiers, a completed state and the marker in the title. The default wait is 90 seconds. Reply text can be shortened. A timeout leaves the task running.

The database is an undocumented interface. Relay supports schema 4 with one profile and expects these paths.

- macOS uses `~/Library/Application Support/com.openai.sky.dive/Tasks/*/primary.sqlite3`.
- Windows uses `%USERPROFILE%\.codex\skydive\tasks\com.openai.skydive.*\*\primary.sqlite3`.

## Troubleshooting

| Symptom | Next step |
| --- | --- |
| Control or editor unavailable | Open **Control computer** in Skydive. Check Accessibility on Mac or try a Windows session with `--elevate`. |
| A draft already exists | Inspect the text in Skydive. Finish or clear it yourself before another send. |
| Return was sent but the draft stayed, or the reply timed out | Check the app for an active task before resending. Relay never retries a submission automatically. |
| Reply store unavailable | Use an ordinary send and watch Skydive. A changed schema or multiple profiles prevent matching. |

## Development and credits

Run `uv build` to build the package. The Swift source ships inside the wheel. The build workflow compiles the Mac helper and installs the CLI on Windows and macOS. A successful build cannot confirm a live desktop interaction.

Independent project, unaffiliated with OpenAI. [Wangnov/skydive-cli](https://github.com/Wangnov/skydive-cli) documents automation on both platforms. [PallavAg/skydive-mac-cli](https://github.com/PallavAg/skydive-mac-cli) describes the task-title reply technique. See [third-party notices](THIRD_PARTY_NOTICES.md).
