# How it works

## Data source

Claude Code writes a transcript for every session to:

```text
~/.claude/projects/<encoded-project-path>/<session-id>.jsonl                      # main conversation
~/.claude/projects/<encoded-project-path>/<session-id>/subagents/agent-*.jsonl    # subagents (Task/Agent tool)
```

Each assistant line carries `message.id`, `message.model`, and `message.usage` with token counts. Nothing is sent over the network: the logger only reads these local files.

## When the logger runs

`claude-usage-log.py` is registered for two [Claude Code hook](https://code.claude.com/docs/en/hooks) events:

| Event        | When it fires | Why |
|--------------|---------------|-----|
| `Stop`       | Every time Claude finishes a response | Records usage as you go, so it's captured even if a session crashes or is killed |
| `SessionEnd` | When a session exits | Catches anything recorded after the last `Stop` |

Claude Code passes JSON on stdin that includes `session_id` and `transcript_path`. The logger reads that session's main transcript and all of its subagent transcripts.

## Deduplication

Three things would cause over-counting if transcripts were simply added up:

1. **One response is split across several lines.** Each content block (thinking, text, tool use) gets its own line with the same `message.id` and the same usage. Within a run, the logger keeps one record per `message.id`, taking the line with the highest `output_tokens`.
2. **Resumed or forked sessions copy history.** `--resume`, `--continue`, and forking write earlier messages, with their original message IDs, into a new session file. The logger keeps a **global** list of recorded message IDs (`<usage dir>/.state/seen_ids`), so a call is recorded once no matter which session file it appears in.
3. **Hooks fire repeatedly.** `Stop` fires every turn and re-reads the whole transcript. The global seen-ID list makes this safe to repeat: only new message IDs are appended.

Writes are serialized with an exclusive `flock` on `<usage dir>/.lock`, so several sessions running at once can't interleave lines.

Lines with `model: "<synthetic>"` (local placeholder messages Claude Code generates without calling the API) are skipped.

## Files

```text
~/claude-usage/
├── usage.jsonl        # the ledger: one JSON object per API call
├── pricing.json       # your editable price table (used by the report)
├── .state/seen_ids    # message IDs already recorded (dedupe state)
└── .lock              # flock target
```

## Ledger format (`usage.jsonl`)

One JSON object per line:

```json
{
  "ts": "2026-11-23T16:29:35.936Z",
  "host": "my-laptop",
  "session_id": "00000000-1111-2222-3333-444444444444",
  "cwd": "/home/me/src/my-repo",
  "git_branch": "main",
  "model": "claude-opus-5-5",
  "subagent": false,
  "version": "2.1.323",
  "message_id": "msg_...",
  "request_id": "req_...",
  "input_tokens": 4,
  "output_tokens": 1489,
  "cache_creation_input_tokens": 1618,
  "cache_read_input_tokens": 60079,
  "cache_write_5m": 1618,
  "cache_write_1h": 0,
  "speed": "standard"
}
```

| Field | Notes |
|-------|-------|
| `ts` | UTC timestamp of the response, from the transcript |
| `host` | Hostname of the machine that logged it |
| `cwd` | Working directory of the session; the report groups projects by this |
| `subagent` | `true` for calls made by subagents |
| `cache_creation_input_tokens` | Total cache writes (= `cache_write_5m` + `cache_write_1h`) |
| `cache_write_5m` / `cache_write_1h` | Cache writes split by cache lifetime; they're priced differently |
| `speed` | `standard` or `fast` (fast mode is priced higher) |

The format is plain JSON lines, so you can query it with any tool, for example:

```bash
# output tokens per model
jq -s 'group_by(.model) | map({model: .[0].model, output: (map(.output_tokens) | add)})' ~/claude-usage/usage.jsonl

# subagent share of calls
jq -s '{total: length, subagent: (map(select(.subagent)) | length)}' ~/claude-usage/usage.jsonl
```

## Cost formula

For each call, using the matching `pricing.json` entry (US dollars per million tokens):

```text
cost = ( input_tokens          × input
       + output_tokens         × output
       + cache_read_tokens     × cache_read
       + cache_write_5m        × input × cache_write_5m_mult   (1.25)
       + cache_write_1h        × input × cache_write_1h_mult   (2.0)
       ) / 1,000,000
       × fast_mult (2.0, only when speed == "fast")
```

If a model entry has `long_context` and the prompt size (input + cache read + cache write) exceeds `threshold_tokens`, the `long_context` prices replace the normal ones for that call.
