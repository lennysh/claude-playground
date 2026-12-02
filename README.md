# claude-playground

A collection of scripts, tools, hooks, and other bits for working with [Claude Code](https://code.claude.com).

## Tools

| Tool | What it does | Language |
|------|--------------|----------|
| [claude-usage](tools/claude-usage/README.md) | Hook + report command that keeps a permanent, deduplicated ledger of your Claude Code token usage and estimated cost | Python, Bash installer |
| [session-manager](tools/session-manager/README.md) | List all Claude Code sessions across projects; resume any of them from any directory, or archive, restore, or delete them (interactive or CLI) | Python |

## Layout

```text
.
├── README.md            ← this index
├── CLAUDE.md            ← conventions for Claude Code sessions in this repo
└── tools/
    └── <tool-name>/     ← one self-contained folder per tool
        ├── README.md    ← what it does, install, usage
        ├── docs/        ← (optional) deeper docs
        └── ...          ← scripts, configs, installer
```

Every tool is self-contained: it has its own README and installer (if needed) and doesn't depend on other tools in this repo.

## Adding a tool

1. Create `tools/<tool-name>/` with a `README.md` that starts with a `[← back to all tools](../../README.md)` link.
2. Add a row to the **Tools** table above.
