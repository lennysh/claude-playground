# CLAUDE.md

This repo is a collection of independent Claude Code tools. See [README.md](README.md) for the index.

## Conventions

- One tool per folder under `tools/<tool-name>/`, using kebab-case names.
- Each tool folder has a `README.md` that starts with `[← back to all tools](../../README.md)` and covers what the tool does, requirements, install, usage, and uninstall where relevant. Put longer material in `tools/<tool-name>/docs/`.
- When you add, rename, or remove a tool, update the **Tools** table in the root `README.md` in the same change.
- Tools must not depend on each other. Cross-link related tools in a README "Related" section instead.
- Prefer Python 3 with the standard library only, so tools run without installing dependencies. Use Bash for thin installers.
- Scripts are executable (`chmod +x`) and have a shebang (`#!/usr/bin/env python3`).
- Never commit personal data such as usage ledgers, transcripts, or `.env` files. Add patterns to the tool's own `.gitignore`.

## Testing against ~/.claude

Tools that read or modify `~/.claude` should respect `CLAUDE_CONFIG_DIR`, so they can be tested against a throwaway copy:

```bash
export CLAUDE_CONFIG_DIR=$(mktemp -d)/claude
```

Never test destructive operations against the real `~/.claude`. Use a temp dir or `--dry-run`.
