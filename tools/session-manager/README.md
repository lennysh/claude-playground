# session-manager

[← back to all tools](../../README.md)

`claude-sessions.py` lists your [Claude Code](https://code.claude.com) sessions across every project. From the same tool you can **resume** any of them from any directory, **archive** them (hide them from `/resume` but keep them restorable), **restore** them, or **delete** them for good.

```text
$ claude-sessions.py list --sort size
      ID  LAST ACTIVE         SIZE   #P  PROJECT                   TITLE
a1b2c3d4  2026-11-30 09:27   32.7M   16  notes                     Slide deck draft
e5f6a7b8  2026-12-01 19:41    9.6M   74  my-webapp                 Refactor auth middleware [LIVE]
9f8e7d6c  2026-11-24 11:41    7.1M   23  dotfiles                  Shell config cleanup
```

`#P` is the number of prompts you typed. `[LIVE]` marks a session that is running right now.

## Requirements

- Python 3.8+ (standard library only)
- Linux or macOS

## Install (optional)

It runs from anywhere. To make it a command on your `PATH`, plus a `claude-resume` shortcut:

```bash
ln -sf "$PWD/claude-sessions.py" ~/.local/bin/claude-sessions
ln -sf "$PWD/claude-sessions.py" ~/.local/bin/claude-resume   # same script, defaults to 'resume'
```

## Resuming a session from anywhere

`claude --resume` only finds a session if you start it from the session's project directory. `resume` handles that for you: it finds the session, changes into its project directory, and runs `claude --resume <id>`.

```bash
claude-resume                    # pick from a list of all sessions
claude-resume slide              # search: resumes it directly if exactly one session matches, otherwise shows a list
claude-resume a1b2               # by ID prefix
claude-resume --project my-repo  # only sessions from one project
claude-resume a1b2 --fork        # continue in a new session ID, leaving the original untouched
claude-resume a1b2 -- --model sonnet   # anything after -- is passed to claude
claude-resume a1b2 -n            # dry run: just print the cd + claude command
```

(`claude-sessions resume ...` is the same thing.) In interactive mode, `o <n>` does the same for a row in the table.

Notes:

- **Your shell's directory doesn't change.** A script can't change its parent shell's directory, so the tool changes directory itself and then *becomes* `claude`. When you exit Claude you're back where you started.
- **Archived sessions** are offered for restore first, then resumed.
- **LIVE sessions** (already open in another terminal) ask for confirmation, because two processes would be writing to one transcript. `--fork` avoids the problem.
- Empty sessions (no prompts) are left out of the list, because there's nothing to resume.

## Interactive mode

Run it with no arguments:

```bash
./claude-sessions.py
```

You get a numbered table and a `>` prompt. A `<sel>` is a single number (`3`), a list or range (`1,4,7-9`), or `all`. Selections refer to the rows currently shown, so filter first, then act.

| Command   | Action |
|-----------|--------|
| `o <n>`   | Open: change into the project directory and resume the session in `claude` |
| `a <sel>` | Archive: move to the archive dir, hidden from `/resume` |
| `d <sel>` | Delete permanently (you must type `yes`) |
| `r <sel>` | Restore from the archive (in the archived view) |
| `i <sel>` | Details: title, first prompt, cost, every file path, and the `claude --resume` command |
| `/ text`  | Search titles, prompts, IDs, and paths (`/` alone clears it) |
| `p text`  | Filter by project path (`p` alone clears it) |
| `s`       | Cycle the sort: date → size → prompts |
| `v`       | Switch between the active and archived views |
| `e`       | Hide or show empty sessions (0 prompts) |
| `n`       | Turn dry-run mode on or off |
| `h` / `q` | Help / quit |

## Command-line mode

Good for scripts. Session IDs can be any unique prefix (`a1b2`).

```bash
claude-sessions.py list                          # all active sessions, newest first
claude-sessions.py list --sort size --project my-repo
claude-sessions.py list --archived
claude-sessions.py info a1b2
claude-sessions.py resume a1b2                   # see "Resuming a session from anywhere"
claude-sessions.py archive a1b2 9f8e
claude-sessions.py restore a1b2
claude-sessions.py delete a1b2                   # asks you to type 'yes'
claude-sessions.py delete a1b2 -y                # no prompt
claude-sessions.py delete --archived a1b2        # delete something already archived
claude-sessions.py -n archive a1b2               # dry run: print what would move
```

| Option | Meaning |
|--------|---------|
| `--archive-dir DIR` | Archive location (default `~/.claude-archive`, or `$CLAUDE_SESSIONS_ARCHIVE`) |
| `--archived` | Work on archived sessions instead of active ones |
| `--project TEXT` / `--search TEXT` | Filters |
| `--sort date\|size\|prompts` | Sort order |
| `-n`, `--dry-run` | Show what would happen without changing anything |
| `--force` | Allow acting on LIVE sessions (not recommended) |

## What makes up a session

| Path | Contents |
|------|----------|
| `~/.claude/projects/<project>/<id>.jsonl` | The transcript |
| `~/.claude/projects/<project>/<id>/` | Subagent transcripts and large tool results |
| `~/.claude/file-history/<id>/` | File backups used by rewind |
| `~/.claude/session-env/<id>/` | Session environment |

Archive, restore, and delete always handle all of these together. The archive mirrors the same layout under `~/.claude-archive/`, so restoring puts everything back exactly where it was.

The tool never touches `~/.claude/projects/<project>/memory/` (your saved memories) or `~/.claude/history.jsonl` (your prompt history).

### Where titles come from

In order of preference: a title you set with `/rename` (`custom-title`), the session's agent name, the auto-generated `ai-title`, and finally the first prompt you typed.

### LIVE detection

Running Claude Code processes register themselves in `~/.claude/sessions/<pid>.json`. If that PID is still alive, the session is marked LIVE and archive/delete skip it unless you pass `--force`. Moving the transcript of a running session out from under it would break the session.

## Related

- [claude-usage](../claude-usage/README.md) raises `cleanupPeriodDays` to 10 years so transcripts aren't auto-deleted, which means sessions pile up. This tool is the way to clean them out. Your usage ledger is unaffected: the claude-usage hook has already recorded each session's token counts, so deleting a transcript doesn't lose usage history.
