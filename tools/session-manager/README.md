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
claude-resume                    # open the picker: type to filter, Enter to resume
claude-resume slide              # resumes directly if exactly one session matches, otherwise opens the picker pre-filtered
claude-resume a1b2               # by ID prefix
claude-resume --project my-repo  # only sessions from one project
claude-resume a1b2 --fork        # continue in a new session ID, leaving the original untouched
claude-resume a1b2 -- --model sonnet   # anything after -- is passed to claude
claude-resume a1b2 -n            # dry run: just print the cd + claude command
```

(`claude-sessions resume ...` is the same thing.) In the picker, `Enter` resumes the highlighted session.

Notes:

- **Your shell's directory doesn't change.** A script can't change its parent shell's directory, so the tool changes directory itself and then *becomes* `claude`. When you exit Claude you're back where you started.
- **Archived sessions** are offered for restore first, then resumed.
- **LIVE sessions** (already open in another terminal) ask for confirmation, because two processes would be writing to one transcript. `--fork` avoids the problem.
- Empty sessions (no prompts) are left out of the list, because there's nothing to resume.

## Interactive mode

Run it with no arguments:

```bash
claude-sessions
```

This opens a full-screen picker, much like `fzf`:

```text
 claude-sessions  │  ACTIVE  │  sort: date  │  3/42 sessions, 41.2M  │  1 marked
> webapp auth
  LAST ACTIVE          SIZE   #P  PROJECT     TITLE
● 2026-12-01 19:41     9.6M   74  my-webapp   Refactor auth middleware [LIVE]
  2026-11-28 10:02     2.1M   12  my-webapp   Add OAuth login
  2026-11-20 16:45   880.0K    3  my-webapp   Auth token expiry bug
────────────────────────────────────────────────────────────────────────
 e5f6a7b8-0000-4000-8000-000000000000 LIVE
 /home/me/src/my-webapp
 2026-12-01 19:41  ·  74 prompts  ·  9.6M  $12.40
 first prompt: The auth middleware is getting hard to follow, can we…

 Enter resume  Tab mark  ^A archive  ^X delete  ^R restore  ^T active/archived  ^S sort ...
```

**Type to filter.** The list narrows as you type. Every word must match somewhere in the title, first prompt, project path, or session ID, in any order. So `webapp auth` finds sessions in `my-webapp` that mention auth.

| Key | Action |
|-----|--------|
| *typing* | Filter (`Backspace`, `^W` deletes a word, `^U` clears) |
| `↑` `↓` / `^P` `^N`, `PgUp` `PgDn`, `Home` `End` | Move |
| `Enter` | **Resume** the highlighted session (changes into its project directory and runs `claude --resume`) |
| `Tab` | Mark or unmark a session for archive/delete (`Shift-Tab` marks or unmarks every visible row) |
| `^A` | Archive the marked sessions, or the highlighted one if none are marked |
| `^X` | Delete permanently (you must type `yes`) |
| `^R` | Restore (in the archived view) |
| `^T` | Switch between the active and archived views |
| `^S` | Cycle the sort: date → size → prompts |
| `^E` | Hide or show empty sessions (0 prompts) |
| `Esc` | Clear the filter, then the marks, then quit (`^C` quits right away) |

The preview pane at the bottom shows the highlighted session's ID, project path, cost, and first prompt. It appears when the terminal is at least 22 rows tall.

If a resume is cancelled (for example, a LIVE session you decide not to open), press Enter to return to the picker with your filter still in place.

### Plain mode

`claude-sessions --plain` gives the older numbered menu (`a 3`, `d 1,4-6`, `o 2`, `/ text`, …) for terminals where a full-screen UI isn't practical. Type `h` in it for help.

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
