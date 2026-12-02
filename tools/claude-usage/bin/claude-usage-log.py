#!/usr/bin/env python3
"""Append Claude Code token usage to a permanent ledger.

Hook mode (default): reads hook JSON from stdin, processes that session's
transcript plus its subagent transcripts.
Backfill mode: `claude-usage-log.py --backfill` processes every transcript
under ~/.claude/projects.

Ledger: ~/claude-usage/usage.jsonl (one line per API response, deduped by
message id). Override with CLAUDE_USAGE_DIR.
"""
import fcntl
import glob
import json
import os
import socket
import sys

USAGE_DIR = os.path.expanduser(os.environ.get("CLAUDE_USAGE_DIR", "~/claude-usage"))
LEDGER = os.path.join(USAGE_DIR, "usage.jsonl")
STATE_DIR = os.path.join(USAGE_DIR, ".state")
PROJECTS = os.path.expanduser("~/.claude/projects")
HOST = socket.gethostname()
USAGE_FIELDS = ("input_tokens", "output_tokens",
                "cache_creation_input_tokens", "cache_read_input_tokens")


def session_files(transcript):
    """Main transcript plus <dir>/<session>/subagents/*.jsonl."""
    base = transcript[:-len(".jsonl")] if transcript.endswith(".jsonl") else transcript
    return [transcript] + sorted(glob.glob(os.path.join(base, "subagents", "*.jsonl")))


def extract(path):
    """Return {message_id: record}, keeping the most complete line per id."""
    out = {}
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return out
    with fh:
        for line in fh:
            if '"usage"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            msg = d.get("message") or {}
            usage = msg.get("usage")
            mid = msg.get("id")
            if not isinstance(usage, dict) or not mid or d.get("type") != "assistant":
                continue
            if msg.get("model") == "<synthetic>":
                continue
            rec = {
                "ts": d.get("timestamp"),
                "host": HOST,
                "session_id": d.get("sessionId"),
                "cwd": d.get("cwd"),
                "git_branch": d.get("gitBranch"),
                "model": msg.get("model"),
                "subagent": bool(d.get("isSidechain")) or "/subagents/" in path,
                "version": d.get("version"),
                "message_id": mid,
                "request_id": d.get("requestId"),
            }
            for f in USAGE_FIELDS:
                rec[f] = int(usage.get(f) or 0)
            cc = usage.get("cache_creation") or {}
            rec["cache_write_5m"] = int(cc.get("ephemeral_5m_input_tokens") or 0)
            rec["cache_write_1h"] = int(cc.get("ephemeral_1h_input_tokens") or 0)
            rec["speed"] = usage.get("speed") or "standard"
            prev = out.get(mid)
            if prev is None or rec["output_tokens"] >= prev["output_tokens"]:
                out[mid] = rec
    return out


def process_session(session_id, files):
    os.makedirs(STATE_DIR, exist_ok=True)
    recs = {}
    for f in files:
        recs.update(extract(f))
    if not recs:
        return 0
    # Global seen-id set: resumed/forked sessions copy earlier messages
    # (same message id) into a new transcript, so dedupe across sessions.
    state_path = os.path.join(STATE_DIR, "seen_ids")
    lock_path = os.path.join(USAGE_DIR, ".lock")
    with open(lock_path, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        seen = set()
        if os.path.exists(state_path):
            with open(state_path) as s:
                seen = {l.strip() for l in s if l.strip()}
        new = [r for mid, r in recs.items() if mid not in seen]
        if not new:
            return 0
        new.sort(key=lambda r: r["ts"] or "")
        with open(LEDGER, "a") as led:
            for r in new:
                led.write(json.dumps(r, separators=(",", ":")) + "\n")
        with open(state_path, "a") as s:
            for r in new:
                s.write(r["message_id"] + "\n")
    return len(new)


def main():
    os.makedirs(USAGE_DIR, exist_ok=True)
    if "--backfill" in sys.argv:
        total = 0
        for t in sorted(glob.glob(os.path.join(PROJECTS, "*", "*.jsonl"))):
            sid = os.path.basename(t)[:-len(".jsonl")]
            total += process_session(sid, session_files(t))
        print(f"backfilled {total} records into {LEDGER}")
        return
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    transcript = data.get("transcript_path")
    sid = data.get("session_id")
    if not transcript or not sid:
        return
    process_session(sid, session_files(os.path.expanduser(transcript)))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # never break the Claude session
        print(f"claude-usage-log: {e}", file=sys.stderr)
    sys.exit(0)
