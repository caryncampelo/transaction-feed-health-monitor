#!/usr/bin/env bash
# log-collaboration.sh — Kiro "UserPromptSubmit" hook.
#
# Appends each submitted prompt to ai-collaboration-history/session-log.md.
#
# Invoked from the project root by .kiro/hooks/log-collaboration.json:
#     bash .kiro/hooks/log-collaboration.sh
# All paths are resolved from this script's own location, so the hook works
# wherever the repository is cloned. No absolute paths are needed.
#
# Input, per the Kiro hook documentation:
#   - USER_PROMPT environment variable (prompt-submit hooks), and/or
#   - a JSON event on stdin, which may include "prompt" and "session_id".
# Kiro does not pass the assistant's reply to this hook, so replies are not logged.
#
# Prompts longer than 2,000 characters are truncated, and the entry says so.
# Only the prompt text, a session ID, and a UTC timestamp are written.
#
# The hook must never block a prompt, so it always exits 0.

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
LOG_FILE="$PROJECT_ROOT/ai-collaboration-history/session-log.md"

STDIN_DATA=""
if [ ! -t 0 ]; then
  STDIN_DATA="$(cat 2>/dev/null || true)"
fi

HOOK_STDIN="$STDIN_DATA" LOG_FILE="$LOG_FILE" python3 - <<'PY' || echo "Collaboration log: entry not written (logger error)."
import datetime
import json
import os
import re

MAX_CHARS = 2000
log_file = os.environ["LOG_FILE"]


def text_of(content):
    if isinstance(content, list):
        return " ".join(p.get("text", "") for p in content if isinstance(p, dict))
    return "" if content is None else str(content)


event = {}
raw = os.environ.get("HOOK_STDIN", "")
if raw.strip():
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            event = parsed
    except ValueError:
        pass

prompt = os.environ.get("USER_PROMPT") or text_of(event.get("prompt"))
if not prompt:
    # Fallback for payloads that carry a transcript instead of a prompt field.
    turns = [t for t in event.get("transcript") or [] if isinstance(t, dict) and t.get("role") == "user"]
    if turns:
        prompt = text_of(turns[-1].get("content"))

if not prompt.strip():
    print("Collaboration log: no prompt text was provided to the hook; nothing written.")
    raise SystemExit(0)

session = str(event.get("session_id") or "not provided")
now = datetime.datetime.now(datetime.timezone.utc)

original_length = len(prompt)
shown = prompt[:MAX_CHARS]
truncated = original_length > MAX_CHARS

# Use a code fence longer than any run of backticks inside the prompt.
longest = max((len(m) for m in re.findall(r"`+", shown)), default=0)
fence = "`" * max(3, longest + 1)

os.makedirs(os.path.dirname(log_file), exist_ok=True)
if not os.path.exists(log_file):
    with open(log_file, "w", encoding="utf-8") as f:
        f.write(
            "# AI Collaboration History\n\n"
            "Written by a Kiro `UserPromptSubmit` hook (`.kiro/hooks/log-collaboration.sh`).\n"
            "Each entry is one user prompt with a UTC timestamp and session ID.\n"
            "Assistant replies are not available to this hook and are not recorded.\n"
            f"Prompts longer than {MAX_CHARS:,} characters are truncated, and each such entry says so.\n"
            "This file is not a complete transcript.\n\n---\n"
        )

entry = [
    f"\n## {now:%Y-%m-%d %H:%M} UTC\n",
    f"\n**Session:** `{session}`\n",
    "\n### Prompt\n",
    f"\n{fence}\n{shown}\n{fence}\n",
]
if truncated:
    entry.append(
        f"\n*Truncated: showing the first {MAX_CHARS:,} of {original_length:,} characters.*\n"
    )
entry.append("\n---\n")

with open(log_file, "a", encoding="utf-8") as f:
    f.write("".join(entry))

note = f", truncated from {original_length:,} characters" if truncated else ""
print(f"Logged collaboration entry at {now:%Y-%m-%dT%H:%M:%SZ}{note}.")
PY

exit 0
