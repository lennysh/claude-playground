# Manual install

If you'd rather not run `install.sh`, do these steps yourself.

## 1. Copy the scripts

```bash
mkdir -p ~/.claude/hooks ~/claude-usage ~/.local/bin
cp bin/claude-usage-log.py bin/claude-usage-report.py ~/.claude/hooks/
chmod +x ~/.claude/hooks/claude-usage-*.py
cp pricing.json ~/claude-usage/pricing.json
ln -sf ~/.claude/hooks/claude-usage-report.py ~/.local/bin/claude-usage
```

## 2. Edit `~/.claude/settings.json`

Merge these keys into your existing settings. Don't replace the whole file.

```json
{
  "cleanupPeriodDays": 3650,
  "hooks": {
    "Stop": [
      {
        "hooks": [
          { "type": "command", "command": "python3 ~/.claude/hooks/claude-usage-log.py", "timeout": 30 }
        ]
      }
    ],
    "SessionEnd": [
      {
        "hooks": [
          { "type": "command", "command": "python3 ~/.claude/hooks/claude-usage-log.py", "timeout": 30 }
        ]
      }
    ]
  }
}
```

If you already have `Stop` or `SessionEnd` hooks, add the new entry to the existing array.

To keep the ledger somewhere other than `~/claude-usage`, also add:

```json
{
  "env": { "CLAUDE_USAGE_DIR": "/path/to/dir" }
}
```

and export the same variable in your shell so `claude-usage` reads from the same place.

## 3. Import existing transcripts

```bash
python3 ~/.claude/hooks/claude-usage-log.py --backfill
```

## 4. Restart Claude Code

Hooks apply to sessions started after the change. Run `/hooks` inside Claude Code to confirm they're registered.
