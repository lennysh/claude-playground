# claude-usage

[← back to all tools](../../README.md)

Track your own [Claude Code](https://code.claude.com) token usage and estimated cost on a single machine, even when you share a cloud project or API key with other people (for example, a shared Google Vertex AI project where billing can't tell users apart).

It has two parts:

- **A logger.** A global Claude Code hook that runs after every response and at the end of every session. It appends one line per API call to a permanent file, `~/claude-usage/usage.jsonl`.
- **A report command.** `claude-usage` shows daily, weekly, monthly, per-project, per-model, per-session or per-host totals, with estimated cost.

```text
$ claude-usage weekly
Weekly              Calls  Input  Output  Cache wr  Cache rd   Est. $
------------------  -----  -----  ------  --------  --------  -------
week of 2026-11-02    120    300  200.0K      1.0M     20.0M   $12.00
week of 2026-11-09    450   1.0K  600.0K      8.0M    150.0M   $85.00
week of 2026-11-16    500   1.2K  700.0K      9.0M    160.0M   $95.00
------------------  -----  -----  ------  --------  --------  -------
TOTAL               1,070   2.5K    1.5M     18.0M    330.0M  $192.00
```

## Why you need it

Claude Code already saves every session transcript, with exact token counts, under `~/.claude/projects/`. But:

1. **Transcripts are deleted after 30 days by default** (the `cleanupPeriodDays` setting), so your history disappears.
2. Each transcript repeats every API response over several lines, resumed or forked sessions copy earlier messages into a new file, and subagent usage is stored in separate files. Simply adding up the transcripts over-counts some calls and misses others.

The logger deals with both: it keeps a deduplicated record that survives transcript cleanup.

## Requirements

- Linux or macOS
- Claude Code
- `python3` (3.8+, standard library only)
- `jq` (only needed by `install.sh`)

## Install

```bash
git clone https://github.com/lennysh/claude-playground.git
cd claude-playground/tools/claude-usage
./install.sh
```

`install.sh` is safe to run again (for example after `git pull`). It:

1. Copies the scripts to `~/.claude/hooks/`.
2. Links `~/.local/bin/claude-usage` to the report script.
3. Copies `pricing.json` to `~/claude-usage/pricing.json`, unless you already have one there.
4. Backs up `~/.claude/settings.json`, then:
   - sets `cleanupPeriodDays` to 3650 (it never lowers a larger value you already have)
   - adds `Stop` and `SessionEnd` hooks that run the logger, unless they're already there
5. Imports all the transcripts you still have into the ledger.

**Restart any Claude Code sessions that are already running** so they pick up the hooks.

Prefer to install by hand? See [docs/manual-install.md](docs/manual-install.md).

## Usage

```bash
claude-usage                          # daily totals (default)
claude-usage weekly
claude-usage monthly
claude-usage project --top 10         # most expensive projects first
claude-usage model                    # cost per model
claude-usage session --days 7         # sessions in the last 7 days
claude-usage host                     # useful if you combine ledgers from several machines

# filters (combine with any view)
claude-usage daily --days 14
claude-usage daily --since 2026-11-01 --until 2026-11-30
claude-usage weekly --project my-repo # rows whose working directory contains "my-repo"

# break any view down by model
claude-usage weekly --by-model        # each week, with a sub-row per model
claude-usage project --by-model --top 5
claude-usage weekly --model opus      # only calls to models whose name contains "opus"

# export
claude-usage monthly --csv > usage.csv
claude-usage weekly --by-model --csv > usage-by-model.csv   # one line per week and model
```

`--by-model` adds an indented sub-row for each model under every row, most expensive first. The sub-rows add up to the row above them, and the TOTAL line is unchanged:

```text
$ claude-usage weekly --by-model
Weekly                 Calls  Input  Output  Cache wr  Cache rd   Est. $
---------------------  -----  -----  ------  --------  --------  -------
week of 2026-11-02       400    900  500.0K      6.0M     90.0M   $60.00
  └ claude-opus-5-5      400    900  500.0K      6.0M     90.0M   $60.00
week of 2026-11-09       700   1.5K  800.0K      9.0M    140.0M   $95.00
  └ claude-opus-5-5      520   1.1K  600.0K      6.5M    100.0M   $70.00
  └ claude-sonnet-5-5    180    400  200.0K      2.5M     40.0M   $25.00
---------------------  -----  -----  ------  --------  --------  -------
TOTAL                  1,100   2.4K    1.3M     15.0M    230.0M  $155.00
```

Models running in fast mode are listed separately, with `(fast)` after the name. `--by-model` can't be combined with the `model` view, which is already per-model.

| Column   | Meaning |
|----------|---------|
| Calls    | API responses (one per model turn, including subagents) |
| Input    | Input tokens that weren't cached |
| Output   | Output tokens, including thinking |
| Cache wr | Tokens written to the prompt cache |
| Cache rd | Tokens read from the prompt cache |
| Est. $   | Estimated cost using `pricing.json` |

Claude Code resends the whole conversation on every turn, so **cache reads are usually the largest token count by far**. They're also the cheapest kind of token, so that's normal.

## About the cost estimates

The cost column is an **estimate** based on `~/claude-usage/pricing.json`, which ships with Anthropic's list prices (US dollars per million tokens).

- **Partner platforms bill differently.** Google Vertex AI and Amazon Bedrock set their own prices. If you know the rates you actually pay, edit `pricing.json`.
- The calculation covers input, output, cache reads, and cache writes. Cache writes cost 1.25× the input price for the 5-minute cache and 2× for the 1-hour cache, and the logger records which one each call used. Fast mode costs 2×, and models with a higher price above a certain prompt size (such as Haiku 5.5) are handled with `long_context`.
- Model names match by longest prefix, so `claude-opus-5-5` is priced as `claude-opus-5-5`, not `claude-opus-5`. A Vertex-style `@date` suffix is ignored.
- If a model has no price, the report prints a warning and counts it as $0. Add the model to `pricing.json` to fix that.

The report looks for the price file in this order: `$CLAUDE_USAGE_PRICING`, then `~/claude-usage/pricing.json`, then the `pricing.json` next to the script.

## Configuration

| Setting | Default | Purpose |
|---------|---------|---------|
| `CLAUDE_USAGE_DIR` | `~/claude-usage` | Where the ledger and state live. It must be set where Claude Code runs (for example in the `env` block of `~/.claude/settings.json`) as well as in your shell. |
| `CLAUDE_USAGE_PRICING` | *(unset)* | Use a specific price file |
| `CLAUDE_RETENTION_DAYS` | `3650` | The `cleanupPeriodDays` value `install.sh` sets |

### Several machines

Every record includes the hostname. To combine usage from several machines:

- Give each machine its **own** `CLAUDE_USAGE_DIR`, for example inside a synced folder at `.../claude-usage/<hostname>/`. Don't point two machines at the same file: the file locking only works on one machine, and sync tools can create conflicting copies.
- To report on all of them together, combine the files and point the report at the result:
  ```bash
  mkdir -p /tmp/all && cat ~/Sync/claude-usage/*/usage.jsonl > /tmp/all/usage.jsonl
  CLAUDE_USAGE_DIR=/tmp/all claude-usage host
  ```

## Maintenance

```bash
# import transcripts again (safe to repeat; already-recorded calls are skipped)
python3 ~/.claude/hooks/claude-usage-log.py --backfill

# rebuild the ledger from scratch (only covers transcripts that still exist!)
mv ~/claude-usage ~/claude-usage.old && mkdir ~/claude-usage \
  && cp ~/claude-usage.old/pricing.json ~/claude-usage/ \
  && python3 ~/.claude/hooks/claude-usage-log.py --backfill
```

## Uninstall

1. Remove the two hook entries that run `claude-usage-log.py`, and `cleanupPeriodDays` if you want it back, from `~/.claude/settings.json`. `install.sh` left timestamped backups next to it.
2. `rm ~/.claude/hooks/claude-usage-*.py ~/.claude/hooks/pricing.json ~/.local/bin/claude-usage`
3. If you no longer want the data: `rm -rf ~/claude-usage`

## Limits

- **Only Claude Code is tracked.** Other tools that call Claude with the same credentials (Cursor, scripts, the claude.ai web app, and so on) aren't included.
- **Usage is self-reported** from the token counts in Claude Code's transcripts. It will be close to your provider's bill but won't match it exactly.
- **History only goes back as far as your transcripts.** Anything Claude Code already deleted before you installed this is gone.
- The logger never blocks a Claude session: on any error it prints a message to stderr and exits successfully.

See [docs/how-it-works.md](docs/how-it-works.md) for how deduplication works and the ledger format.
