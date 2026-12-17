#!/usr/bin/env python3
"""
Convert a Kiro "Export Chat" file into a conversation-only Markdown transcript.

Usage:
    python3 export_conversation.py <export.zip | extracted-export-dir> [output.md]

The output contains the user's prompts and the assistant's visible replies, in the
order they were recorded, copied verbatim. Nothing is written by hand. The only
changes are the documented redactions and omissions below, and the script verifies
afterwards that every line of the output is either template text or text copied
from the export.

Included : user prompts (with attached text documents), assistant visible replies.
Omitted  : images, tool calls and their output, the assistant's hidden reasoning,
           hook output, sub-agent runs, approval prompts, and Kiro metadata.
Redacted : the exporting user's home directory path (replaced with "~"), any other
           occurrence of that account name (replaced with "<user>"), and the values
           of Google/Chrome tracking parameters (rlz, gs_lcrp, sei, ved, ei).
"""

import base64
import datetime
import json
import os
import re
import sys
import tempfile
import zipfile
from collections import Counter

TRACKING_PARAMS = ("rlz", "gs_lcrp", "sei", "ved", "ei")


# ── Loading ──────────────────────────────────────────────────────────────────

def find_export_dir(path):
    if zipfile.is_zipfile(path):
        tmp = tempfile.mkdtemp(prefix="kiro-export-")
        with zipfile.ZipFile(path) as z:
            z.extractall(tmp)
        path = tmp
    for root, _dirs, files in os.walk(path):
        if "messages.jsonl" in files:
            return root
    sys.exit(f"No messages.jsonl found in {path}")


def load(export_dir):
    with open(os.path.join(export_dir, "messages.jsonl"), encoding="utf-8") as f:
        records = [json.loads(line) for line in f if line.strip()]
    session = {}
    session_file = os.path.join(export_dir, "session.json")
    if os.path.exists(session_file):
        with open(session_file, encoding="utf-8") as f:
            session = json.load(f)
    return records, session


# ── Redaction ────────────────────────────────────────────────────────────────

class Redactor:
    def __init__(self):
        self.home = os.path.expanduser("~")
        self.user = os.path.basename(self.home)
        self.counts = Counter()
        # Match the parameter wherever it appears: in a URL or quoted on its own.
        self._tracking = re.compile(r"((?<![A-Za-z0-9_])(?:%s)=)[^&\s)\"'`\]]*" % "|".join(TRACKING_PARAMS))

    def __call__(self, text):
        n = text.count(self.home)
        if n:
            self.counts["home directory path → ~"] += n
            text = text.replace(self.home, "~")
        if len(self.user) >= 3:
            n = len(re.findall(re.escape(self.user), text, flags=re.IGNORECASE))
            if n:
                self.counts["account name → <user>"] += n
                text = re.sub(re.escape(self.user), "<user>", text, flags=re.IGNORECASE)
        text, n = self._tracking.subn(r"\1[redacted]", text)
        if n:
            self.counts["tracking parameter values → [redacted]"] += n
        return text


# ── Formatting helpers ───────────────────────────────────────────────────────

def utc(ts):
    t = datetime.datetime.strptime(ts.replace("Z", "+0000"), "%Y-%m-%dT%H:%M:%S.%f%z")
    return t.strftime("%Y-%m-%d %H:%M:%S UTC")


def fence_for(text):
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    return "`" * max(3, longest + 1)


def plural(n, word):
    if n == 1:
        return f"{n} {word}"
    return f"{n} {word[:-1] + 'ies' if word.endswith('y') and word[-2] not in 'aeiou' else word + 's'}"


# ── Conversion ───────────────────────────────────────────────────────────────

def convert(records, session, redact):
    body = []            # output lines for the conversation
    verbatim = []        # every redacted text block copied from the export
    omitted = Counter()
    turn = 0
    pending_tools = 0
    pending_subagents = 0

    def flush_omissions():
        nonlocal pending_tools, pending_subagents
        parts = []
        if pending_tools:
            parts.append(plural(pending_tools, "tool call") + " and output")
        if pending_subagents:
            parts.append(plural(pending_subagents, "sub-agent run"))
        if parts:
            body.append(f"*[Omitted: {', '.join(parts)}.]*\n")
        pending_tools = pending_subagents = 0

    for rec in records:
        p = rec.get("payload", {})
        kind = p.get("type")

        if kind == "user":
            flush_omissions()
            turn += 1
            text = redact(p.get("content") or "")
            verbatim.append(text)
            body.append(f"\n---\n\n## Prompt {turn}\n\n**User** · {utc(rec['timestamp'])}\n")
            body.append(text.rstrip("\n") + "\n")
            for doc in p.get("documents") or []:
                name = redact(doc.get("name", "document"))
                mime = doc.get("mimeType", "")
                if mime.startswith("text/") or name.endswith((".csv", ".txt", ".md", ".json")):
                    content = redact(base64.b64decode(doc.get("data", "")).decode("utf-8", "replace"))
                    verbatim.append(content)
                    fence = fence_for(content)
                    body.append(f"*Attached document: `{name}`*\n\n{fence}\n{content.rstrip(chr(10))}\n{fence}\n")
                else:
                    omitted["non-text attachments"] += 1
                    body.append(f"*[Omitted: attached document `{name}` ({mime}).]*\n")
            images = p.get("images") or []
            if images:
                omitted["images"] += len(images)
                body.append(f"*[Omitted: {plural(len(images), 'image')} attached to this prompt.]*\n")

        elif kind == "assistant":
            op = p.get("operationType")
            if op == "Say":
                flush_omissions()
                text = redact(p.get("content") or "")
                verbatim.append(text)
                body.append(f"\n**Kiro** · {utc(rec['timestamp'])}\n")
                body.append(text.rstrip("\n") + "\n")
            else:
                omitted["hidden reasoning records"] += 1

        elif kind == "tool_call":
            pending_tools += 1
            omitted["tool calls"] += 1
        elif kind == "sub_agent_start":
            pending_subagents += 1
            omitted["sub-agent runs"] += 1
        elif kind in ("tool_result",):
            omitted["tool results"] += 1
        elif kind == "ContextualHookInvoked":
            omitted["hook outputs"] += 1
        else:
            omitted["metadata and approval records"] += 1

    flush_omissions()
    return body, verbatim, omitted, turn


def header(session, records, redact, omitted, turns, replies):
    first, last = records[0]["timestamp"], records[-1]["timestamp"]
    lines = [
        "# Kiro Conversation: Transaction Feed Health Monitor",
        "",
        "This is the conversation between the user and Kiro that produced this project. It was generated",
        "mechanically from Kiro's **Export Chat** file by `ai-collaboration-history/export_conversation.py`.",
        "",
        "**Wording is preserved.** Every prompt and every visible Kiro reply is copied verbatim, in the order",
        "Kiro recorded them. Nothing was reconstructed, summarised, or added. The only changes are the",
        "redactions listed below. The generator checks that every line of this file is either template",
        "text or text copied from the export.",
        "",
        f"- **Session:** `{session.get('id', 'unknown')}`",
        f"- **Recorded:** {utc(first)} to {utc(last)}",
        f"- **Contents:** {plural(turns, 'prompt')} and {plural(replies, 'visible reply')}",
        "",
        "## What was removed",
        "",
        "Omitted entirely. Where something was omitted between two messages, a marker shows it.",
        "",
        "| Omitted | Count | Why |",
        "|---|---|---|",
        f"| Tool calls and their output | {omitted['tool calls']} calls | Commands, file contents and test output. Large, and full of local paths. The resulting code is in the repository. |",
        f"| Kiro's hidden reasoning | {omitted['hidden reasoning records']} records | Not part of the visible conversation. |",
        f"| Images | {omitted['images']} | Browser screenshots attached by the user. |",
        f"| Hook output | {omitted['hook outputs']} | Automatic \"Logged collaboration entry\" notices, not the user's words. |",
        f"| Sub-agent runs | {omitted['sub-agent runs']} | Documentation look-ups. Their findings are reflected in the visible replies. |",
        f"| Approval prompts and Kiro metadata | {omitted['metadata and approval records']} records | Session bookkeeping. |",
        "",
        "Redacted inside the kept text:",
        "",
        "| Redaction | Occurrences |",
        "|---|---|",
    ]
    for rule in ("home directory path → ~", "account name → <user>", "tracking parameter values → [redacted]"):
        lines.append(f"| {rule} | {redact.counts.get(rule, 0)} |")
    lines += ["", "Code blocks and Markdown inside messages appear as they were written."]
    return lines


TEMPLATE_LINE = re.compile(
    r"^(---|## Prompt \d+|\*\*(User|Kiro)\*\* · \d{4}-\d\d-\d\d \d\d:\d\d:\d\d UTC"
    r"|\*\[Omitted: [^\]]+\]\*|\*Attached document: `[^`]+`\*|`{3,})$"
)


def verify(body_text, verbatim):
    """Every non-template line of the body must come from a verbatim block."""
    remaining = body_text
    for block in sorted(verbatim, key=len, reverse=True):
        block = block.rstrip("\n")
        if block and block in remaining:
            remaining = remaining.replace(block, "", 1)
        elif block:
            raise SystemExit("verification failed: a copied block was not found intact in the output")
    leftovers = [l for l in remaining.splitlines() if l.strip() and not TEMPLATE_LINE.match(l.strip())]
    if leftovers:
        raise SystemExit(f"verification failed: {len(leftovers)} line(s) not traceable to the export: {leftovers[:3]}")


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    export_dir = find_export_dir(sys.argv[1])
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "kiro-conversation.md")

    records, session = load(export_dir)
    redact = Redactor()
    body, verbatim, omitted, turns = convert(records, session, redact)
    replies = sum(1 for r in records if r.get("payload", {}).get("type") == "assistant"
                  and r["payload"].get("operationType") == "Say")

    body_text = "\n".join(body)
    verify(body_text, verbatim)

    document = "\n".join(header(session, records, redact, omitted, turns, replies)) + "\n" + body_text.rstrip() + "\n"
    with open(out, "w", encoding="utf-8") as f:
        f.write(document)
    print(f"Wrote {out}: {turns} prompts, {replies} replies, {len(document):,} characters. Verification passed.")
    for rule, n in redact.counts.items():
        print(f"  redacted {n:4d} × {rule}")


if __name__ == "__main__":
    main()
