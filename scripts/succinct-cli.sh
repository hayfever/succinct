#!/usr/bin/env sh
# Toggle the persistent T3 Code succinct flag across all wired providers.
# Usage: succinct [on|off|toggle|status]

set -eu

T3_HOME="${SUCCINCT_T3_HOME:-$HOME/.t3/hooks/succinct}"
FLAG_PATH="${SUCCINCT_FLAG_PATH:-$T3_HOME/.succinct-always}"

cmd="${1:-status}"

case "$cmd" in
  on)
    mkdir -p "$(dirname "$FLAG_PATH")"
    : > "$FLAG_PATH"
    printf 'succinct: ON (%s)\n' "$FLAG_PATH"
    ;;
  off)
    rm -f "$FLAG_PATH"
    printf 'succinct: OFF (%s)\n' "$FLAG_PATH"
    ;;
  toggle)
    if [ -f "$FLAG_PATH" ]; then
      rm -f "$FLAG_PATH"
      printf 'succinct: OFF (%s)\n' "$FLAG_PATH"
    else
      mkdir -p "$(dirname "$FLAG_PATH")"
      : > "$FLAG_PATH"
      printf 'succinct: ON (%s)\n' "$FLAG_PATH"
    fi
    ;;
  status)
    if [ -f "$FLAG_PATH" ]; then
      printf 'succinct: ON (%s)\n' "$FLAG_PATH"
    else
      printf 'succinct: OFF (%s)\n' "$FLAG_PATH"
    fi
    ;;
  -h|--help|help)
    cat <<'EOF'
Usage: succinct <command>

Commands:
  on      Enable succinct globally and persistently across T3 Code providers
  off     Disable succinct globally and persistently across T3 Code providers
  toggle  Flip the global ON/OFF state
  status  Show current state (default)
EOF
    ;;
  *)
    printf 'Unknown command: %s\nRun "succinct --help" for usage.\n' "$cmd" >&2
    exit 1
    ;;
esac
