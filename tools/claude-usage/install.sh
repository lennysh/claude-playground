#!/usr/bin/env bash
# Install claude-usage: hook logger + report command for Claude Code.
# Safe to re-run. Backs up ~/.claude/settings.json before changing it.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOOK_DIR="${HOME}/.claude/hooks"
SETTINGS="${HOME}/.claude/settings.json"
USAGE_DIR="${CLAUDE_USAGE_DIR:-${HOME}/claude-usage}"
BIN_DIR="${HOME}/.local/bin"
RETENTION_DAYS="${CLAUDE_RETENTION_DAYS:-3650}"
HOOK_CMD="python3 ~/.claude/hooks/claude-usage-log.py"

for cmd in python3 jq; do
  command -v "$cmd" >/dev/null || { echo "error: '$cmd' is required" >&2; exit 1; }
done

echo "==> Installing scripts to ${HOOK_DIR}"
mkdir -p "$HOOK_DIR" "$USAGE_DIR" "$BIN_DIR"
install -m 0755 "$REPO_DIR/bin/claude-usage-log.py" "$HOOK_DIR/claude-usage-log.py"
install -m 0755 "$REPO_DIR/bin/claude-usage-report.py" "$HOOK_DIR/claude-usage-report.py"
install -m 0644 "$REPO_DIR/pricing.json" "$HOOK_DIR/pricing.json"   # default prices
if [[ ! -f "$USAGE_DIR/pricing.json" ]]; then
  install -m 0644 "$REPO_DIR/pricing.json" "$USAGE_DIR/pricing.json" # your editable copy
else
  echo "    keeping existing $USAGE_DIR/pricing.json (compare with $REPO_DIR/pricing.json for new models)"
fi
ln -sf "$HOOK_DIR/claude-usage-report.py" "$BIN_DIR/claude-usage"

echo "==> Updating ${SETTINGS}"
[[ -f "$SETTINGS" ]] || echo '{}' > "$SETTINGS"
cp "$SETTINGS" "${SETTINGS}.bak.$(date +%Y%m%d%H%M%S)"
tmp="$(mktemp)"
jq --arg cmd "$HOOK_CMD" --argjson days "$RETENTION_DAYS" '
  def addhook($event):
    .hooks[$event] = (
      (.hooks[$event] // [])
      | if any(.[]?; any(.hooks[]?; .command == $cmd)) then .
        else . + [{"hooks": [{"type": "command", "command": $cmd, "timeout": 30}]}] end);
  .cleanupPeriodDays = ([(.cleanupPeriodDays // 0), $days] | max)
  | addhook("Stop") | addhook("SessionEnd")
' "$SETTINGS" > "$tmp"
mv "$tmp" "$SETTINGS"

if [[ -n "${CLAUDE_USAGE_DIR:-}" ]]; then
  echo "    NOTE: CLAUDE_USAGE_DIR is set; make sure it is also set in the environment Claude Code runs in"
  echo "          (e.g. add \"env\": {\"CLAUDE_USAGE_DIR\": \"$CLAUDE_USAGE_DIR\"} to $SETTINGS)."
fi

echo "==> Importing existing transcripts"
python3 "$HOOK_DIR/claude-usage-log.py" --backfill

case ":$PATH:" in *":$BIN_DIR:"*) ;; *) echo "    NOTE: add $BIN_DIR to your PATH to use 'claude-usage'";; esac

echo
echo "Done. Restart any running Claude Code sessions, then try:  claude-usage weekly"
