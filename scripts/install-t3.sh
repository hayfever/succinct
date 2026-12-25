#!/usr/bin/env bash
# Install succinct across all T3 Code providers with one shared persistent flag:
# Claude Code, Codex, Antigravity (standalone + T3 Code), OMP, and Pi.
#
# Usage: ./scripts/install-t3.sh [--on|--off]
#   --on   Start with succinct ON globally.
#   --off  Start with succinct OFF globally.
#   (default: preserve existing .succinct-always state, or OFF if none exists)

set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HOME_DIR="${HOME}"
T3_HOME="${SUCCINCT_T3_HOME:-$HOME_DIR/.t3/hooks/succinct}"
FLAG_PATH="${SUCCINCT_FLAG_PATH:-$T3_HOME/.succinct-always}"
MODE="preserve"

for arg in "$@"; do
  case "$arg" in
    --on) MODE="on" ;;
    --off) MODE="off" ;;
    -h|--help)
      echo "Usage: $0 [--on|--off]"
      exit 0
      ;;
    *)
      echo "Unknown argument: $arg" >&2
      exit 1
      ;;
  esac
done

chmod +x "$REPO_DIR/hooks/t3.py" "$REPO_DIR/scripts/succinct-cli.sh"

mkdir -p "$T3_HOME"
: > "$T3_HOME/.t3-shared"
ln -sfn "$REPO_DIR/hooks/t3.py" "$T3_HOME/t3.py"
ln -sfn "$REPO_DIR/scripts/succinct-cli.sh" "$T3_HOME/succinct"

if [ "$MODE" = "on" ]; then
  : > "$FLAG_PATH"
elif [ "$MODE" = "off" ]; then
  rm -f "$FLAG_PATH"
elif [ ! -f "$FLAG_PATH" ]; then
  # Carry over an existing harness flag if the user already opted in.
  for existing in \
    "$HOME_DIR/.omp/agent/.succinct-always" \
    "$HOME_DIR/.pi/agent/.succinct-always" \
    "$HOME_DIR/.claude/.succinct-always" \
    "$HOME_DIR/.codex/.succinct-always"
  do
    if [ -f "$existing" ]; then
      : > "$FLAG_PATH"
      break
    fi
  done
fi

# CLI and skills symlinks
mkdir -p "$HOME_DIR/.local/bin" \
  "$HOME_DIR/.claude/skills" \
  "$HOME_DIR/.codex/skills" \
  "$HOME_DIR/.agents/skills" \
  "$HOME_DIR/.gemini/config/skills" \
  "$HOME_DIR/.omp/agent/skills"

ln -sfn "$REPO_DIR/scripts/succinct-cli.sh" "$HOME_DIR/.local/bin/succinct"
ln -sfn "$REPO_DIR/skills/succinct" "$HOME_DIR/.claude/skills/succinct"
ln -sfn "$REPO_DIR/skills/succinct" "$HOME_DIR/.codex/skills/succinct"
ln -sfn "$REPO_DIR/skills/succinct" "$HOME_DIR/.agents/skills/succinct"
ln -sfn "$REPO_DIR/skills/succinct" "$HOME_DIR/.gemini/config/skills/succinct"
ln -sfn "$REPO_DIR/skills/succinct" "$HOME_DIR/.omp/agent/skills/succinct"

# Wire Claude Code, Codex, and Antigravity hooks idempotently.
python3 - "$HOME_DIR" "$REPO_DIR" <<'PY'
import json
import sys
from pathlib import Path

home = Path(sys.argv[1])
repo = Path(sys.argv[2])
hook_py = str(repo / "hooks" / "t3.py")
marker = "hooks/t3.py"


def load_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def upsert_hook_group(groups: list, match_str: str, new_group: dict) -> list:
    updated = []
    replaced = False
    for group in groups:
        if any(match_str in str(h.get("command", "")) and "succinct" in str(h.get("command", "")) for h in group.get("hooks", [])):
            if not replaced:
                updated.append(new_group)
                replaced = True
        else:
            updated.append(group)
    if not replaced:
        updated.append(new_group)
    return updated


# 1. Claude Code (~/.claude/settings.json)
claude_path = home / ".claude" / "settings.json"
claude = load_json(claude_path)
claude_hooks = claude.setdefault("hooks", {})
claude_hooks["SessionStart"] = upsert_hook_group(
    claude_hooks.get("SessionStart", []),
    marker,
    {
        "matcher": "startup|resume|clear|compact|fork",
        "hooks": [
            {
                "type": "command",
                "command": f"[ ! -f '{hook_py}' ] || python3 '{hook_py}' claude-session-start",
                "timeout": 10,
                "statusMessage": "Checking succinct mode",
            }
        ],
    },
)
claude_hooks["UserPromptSubmit"] = upsert_hook_group(
    claude_hooks.get("UserPromptSubmit", []),
    marker,
    {
        "hooks": [
            {
                "type": "command",
                "command": f"[ ! -f '{hook_py}' ] || python3 '{hook_py}' claude-prompt",
                "timeout": 10,
            }
        ],
    },
)
save_json(claude_path, claude)

# 2. Codex (~/.codex/hooks.json)
codex_path = home / ".codex" / "hooks.json"
codex = load_json(codex_path)
codex_hooks = codex.setdefault("hooks", {})
codex_hooks["SessionStart"] = upsert_hook_group(
    codex_hooks.get("SessionStart", []),
    marker,
    {
        "matcher": "startup|resume|clear|compact|fork",
        "hooks": [
            {
                "type": "command",
                "command": f"[ ! -f '{hook_py}' ] || python3 '{hook_py}' codex-session-start",
                "timeout": 10,
                "statusMessage": "Checking succinct mode",
            }
        ],
    },
)
codex_hooks["UserPromptSubmit"] = upsert_hook_group(
    codex_hooks.get("UserPromptSubmit", []),
    marker,
    {
        "hooks": [
            {
                "type": "command",
                "command": f"[ ! -f '{hook_py}' ] || python3 '{hook_py}' codex-prompt",
                "timeout": 10,
            }
        ],
    },
)
save_json(codex_path, codex)

# 3. Antigravity (~/.gemini/config/hooks.json + T3 provider configs)
agy_entry = {
    "SessionStart": [
        {
            "type": "command",
            "command": f"python3 {hook_py} agy-session-start",
            "timeout": 10,
        }
    ],
    "PreInvocation": [
        {
            "type": "command",
            "command": f"python3 {hook_py} agy-pre-invocation",
            "timeout": 10,
        }
    ],
}
agy_targets = [home / ".gemini" / "config" / "hooks.json"]
t3_agy_root = home / ".t3" / "userdata" / "providers" / "antigravity"
if t3_agy_root.is_dir():
    for instance in sorted(t3_agy_root.iterdir()):
        cfg = instance / "config"
        if cfg.is_dir():
            agy_targets.append(cfg / "hooks.json")

for target in agy_targets:
    agy = load_json(target)
    agy["succinct"] = agy_entry
    save_json(target, agy)

print(f"Wired Claude Code, Codex, and {len(agy_targets)} Antigravity hook config(s).")
PY

# Wire OMP: link local checkout (replacing stale cached marketplace copy if present)
if command -v omp >/dev/null 2>&1; then
  omp plugin uninstall --scope user succinct@succinct >/dev/null 2>&1 || true
  omp plugin link "$REPO_DIR" --scope user >/dev/null 2>&1 || true
  echo "Linked succinct in OMP."
fi

# Wire Pi: install local checkout
if command -v pi >/dev/null 2>&1; then
  pi install "$REPO_DIR" >/dev/null 2>&1 || true
  echo "Installed succinct in Pi."
fi

"$REPO_DIR/scripts/succinct-cli.sh" status
