#!/usr/bin/env bash
# Remove T3 Code succinct wiring across all providers.

set -euo pipefail

HOME_DIR="${HOME}"
T3_HOME="${SUCCINCT_T3_HOME:-$HOME_DIR/.t3/hooks/succinct}"

rm -f \
  "$HOME_DIR/.local/bin/succinct" \
  "$HOME_DIR/.claude/skills/succinct" \
  "$HOME_DIR/.codex/skills/succinct" \
  "$HOME_DIR/.agents/skills/succinct" \
  "$HOME_DIR/.gemini/config/skills/succinct" \
  "$HOME_DIR/.omp/agent/skills/succinct"

python3 - "$HOME_DIR" <<'PY'
import json
import sys
from pathlib import Path

home = Path(sys.argv[1])


def clean_groups(path: Path) -> None:
    if not path.is_file():
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        return
    for event in list(hooks.keys()):
        groups = [
            g for g in hooks[event]
            if not any("hooks/t3.py" in str(h.get("command", "")) and "succinct" in str(h.get("command", "")) for h in g.get("hooks", []))
        ]
        if groups:
            hooks[event] = groups
        else:
            del hooks[event]
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


clean_groups(home / ".claude" / "settings.json")
clean_groups(home / ".codex" / "hooks.json")

agy_targets = [home / ".gemini" / "config" / "hooks.json"]
t3_agy_root = home / ".t3" / "userdata" / "providers" / "antigravity"
if t3_agy_root.is_dir():
    for instance in sorted(t3_agy_root.iterdir()):
        cfg = instance / "config" / "hooks.json"
        if cfg.is_file():
            agy_targets.append(cfg)

for target in agy_targets:
    if not target.is_file():
        continue
    data = json.loads(target.read_text(encoding="utf-8"))
    if "succinct" in data:
        del data["succinct"]
        target.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
PY

rm -rf "$T3_HOME"
echo "Removed T3 Code succinct wiring."
