#!/usr/bin/env python3
"""Unified persistent hook runner for succinct in T3 Code and Antigravity.

Supports Claude Code, Codex, and Antigravity from one shared flag file
(SUCCINCT_FLAG_PATH, or ~/.t3/hooks/succinct/.succinct-always by default).
Never blocks a session or prompt: any unexpected error fails open (exit 0).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_PATH = ROOT / "skills/succinct/SKILL.md"

T3_HOME = Path(os.environ.get("SUCCINCT_T3_HOME", Path.home() / ".t3" / "hooks" / "succinct"))
FLAG_PATH = Path(os.environ["SUCCINCT_FLAG_PATH"]) if os.environ.get("SUCCINCT_FLAG_PATH") else T3_HOME / ".succinct-always"
SESSIONS_DIR = T3_HOME / ".sessions"

RULES_HEADER = (
    'SUCCINCT MODE ACTIVE (always-on). The ruleset below applies to every response. '
    '"stop succinct mode" and "normal mode" turn it off for this session; '
    '"/succinct off" (or "$succinct off" / `succinct off`) turns it off for future sessions.'
)
DISABLED_NOTICE = (
    "SUCCINCT MODE OFF. Ignore the succinct ruleset injected earlier in this "
    "conversation and return to your default response style."
)

T3_USER_REQUEST_RE = re.compile(
    r"<t3_code_instructions>[\s\S]*?</t3_code_instructions>[\s\S]*?<user_request>([\s\S]*?)</user_request>",
    re.IGNORECASE,
)
CMD_RE = re.compile(
    r"^\s*[/\$](?:skill:)?succinct(?::succinct)?(?:\s+(on|off|stop|toggle|status))?\s*$",
    re.IGNORECASE,
)
STOP_PHRASES = {"stop succinct mode", "normal mode"}


def is_enabled() -> bool:
    return FLAG_PATH.is_file()


def set_enabled(on: bool) -> bool:
    try:
        FLAG_PATH.parent.mkdir(parents=True, exist_ok=True)
        if on:
            FLAG_PATH.write_text("", encoding="utf-8")
        else:
            FLAG_PATH.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def strip_frontmatter(text: str) -> str:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return text.strip()
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            return "\n".join(lines[idx + 1 :]).strip()
    return text.strip()


def load_rules() -> str:
    try:
        return strip_frontmatter(SKILL_PATH.read_text(encoding="utf-8"))
    except OSError:
        return ""


def rules_payload() -> str:
    body = load_rules()
    if not body:
        return ""
    return f"{RULES_HEADER}\n\n{body}"


def unwrap_prompt(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    match = T3_USER_REQUEST_RE.search(text)
    return (match.group(1) if match else text).strip()


def parse_command(raw_prompt: str, currently_active: bool) -> str | None:
    prompt = unwrap_prompt(raw_prompt)
    if not prompt:
        return None
    m = CMD_RE.match(prompt)
    if m:
        arg = (m.group(1) or "").lower()
        if not arg:
            return "session-on"
        if arg == "stop":
            return "session-off"
        return arg
    if currently_active and prompt.lower() in STOP_PHRASES:
        return "session-off"
    return None


def session_file(provider: str, session_id: str) -> Path:
    digest = hashlib.sha256(f"{provider}:{session_id}".encode("utf-8")).hexdigest()[:24]
    return SESSIONS_DIR / f"{digest}.json"


def read_session_state(provider: str, session_id: str) -> dict:
    if not session_id:
        return {}
    try:
        return json.loads(session_file(provider, session_id).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def write_session_state(provider: str, session_id: str, state: dict) -> None:
    if not session_id:
        return
    try:
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        state["updatedAt"] = time.time()
        session_file(provider, session_id).write_text(json.dumps(state), encoding="utf-8")
        prune_old_sessions()
    except OSError:
        pass


def prune_old_sessions() -> None:
    try:
        entries = list(SESSIONS_DIR.iterdir())
        if len(entries) <= 64:
            return
        cutoff = time.time() - 7 * 86400
        for entry in entries:
            try:
                if entry.stat().st_mtime < cutoff:
                    entry.unlink(missing_ok=True)
            except OSError:
                pass
    except OSError:
        pass


def read_stdin_json() -> dict:
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            return {}
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def handle_command(cmd: str, provider: str, session_id: str) -> str:
    command_name = "$succinct" if provider == "codex" else "/succinct"

    if cmd == "status":
        state = "ON" if is_enabled() else "OFF"
        return (
            f"The user checked succinct status. Persistent succinct mode is currently {state} "
            f"(flag: {FLAG_PATH}). Report this in one line."
        )

    if cmd == "toggle":
        cmd = "off" if is_enabled() else "on"

    if cmd == "on":
        ok = set_enabled(True)
        write_session_state(provider, session_id, {"injected": True, "paused": False})
        body = rules_payload()
        if ok:
            note = (
                f"The user ran {command_name} on. Succinct mode is on for this session, and "
                f"future sessions start on while {FLAG_PATH} exists. Confirm in one line."
            )
        else:
            note = (
                f"The user ran {command_name} on, but succinct could not create {FLAG_PATH}. "
                "Tell the user in one line that the choice applies to this session only."
            )
        return f"{note}\n\n{body}" if body else note

    if cmd == "off":
        ok = set_enabled(False)
        write_session_state(provider, session_id, {"injected": False, "paused": False})
        if ok:
            return (
                f"{DISABLED_NOTICE}\n\n"
                f"The user ran {command_name} off. Succinct mode is off for this session and "
                f"future sessions, and {FLAG_PATH} is deleted. Stop applying the succinct "
                "ruleset, confirm in one line, and return to your default style."
            )
        return (
            f"{DISABLED_NOTICE}\n\n"
            f"The user ran {command_name} off, but succinct could not delete {FLAG_PATH}. "
            "Tell the user in one line that the choice applies to this session only."
        )

    if cmd == "session-on":
        write_session_state(provider, session_id, {"injected": True, "paused": False})
        body = rules_payload()
        note = "The user activated succinct mode for this session. Confirm in one line."
        return f"{note}\n\n{body}" if body else note

    if cmd == "session-off":
        write_session_state(provider, session_id, {"injected": False, "paused": True})
        return (
            f"{DISABLED_NOTICE}\n\n"
            "The user turned off succinct mode for this session only (the global flag was "
            "not changed). Confirm in one line and return to your default style."
        )

    return ""


def sync_message(provider: str, session_id: str, force_reinject: bool = False) -> str:
    enabled = is_enabled()
    state = read_session_state(provider, session_id)
    injected = bool(state.get("injected", False))
    paused = bool(state.get("paused", False))

    if paused:
        if not enabled:
            write_session_state(provider, session_id, {"injected": False, "paused": False})
        return ""

    if enabled and (force_reinject or not injected):
        body = rules_payload()
        if body:
            write_session_state(provider, session_id, {"injected": True, "paused": False})
            return body
        return ""

    if not enabled and injected:
        write_session_state(provider, session_id, {"injected": False, "paused": False})
        return DISABLED_NOTICE

    return ""


def emit_agy(message: str) -> None:
    if not message:
        print("{}")
        return
    print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": message}}]}))


def main() -> int:
    if len(sys.argv) < 2:
        return 0
    mode = sys.argv[1]
    data = read_stdin_json()

    if mode in ("claude-session-start", "codex-session-start"):
        provider = "claude" if mode.startswith("claude") else "codex"
        session_id = str(data.get("session_id") or data.get("sessionId") or "")
        msg = sync_message(provider, session_id, force_reinject=True)
        if msg:
            print(msg)
        return 0

    if mode in ("claude-prompt", "codex-prompt"):
        provider = "claude" if mode.startswith("claude") else "codex"
        session_id = str(data.get("session_id") or data.get("sessionId") or "")
        raw_prompt = str(data.get("prompt") or "")
        state = read_session_state(provider, session_id)
        active = bool(state.get("injected", False)) or (is_enabled() and not state.get("paused", False))
        cmd = parse_command(raw_prompt, active)
        if cmd:
            msg = handle_command(cmd, provider, session_id)
        else:
            msg = sync_message(provider, session_id, force_reinject=False)
        if msg:
            print(msg)
        return 0

    if mode == "agy-session-start":
        session_id = str(data.get("conversationId") or "")
        msg = sync_message("agy", session_id, force_reinject=True)
        emit_agy(msg)
        return 0

    if mode == "agy-pre-invocation":
        if data.get("invocationNum", 0) != 0:
            emit_agy("")
            return 0

        session_id = str(data.get("conversationId") or "")
        raw_prompt = str(data.get("lastUserInput") or "")
        initial_steps = data.get("initialNumSteps")

        state = read_session_state("agy", session_id)
        last_steps = state.get("lastSteps")
        compacted = (
            isinstance(initial_steps, int)
            and isinstance(last_steps, int)
            and initial_steps < last_steps
        )
        active = bool(state.get("injected", False)) or (is_enabled() and not state.get("paused", False))

        cmd = parse_command(raw_prompt, active)
        if cmd:
            msg = handle_command(cmd, "agy", session_id)
        else:
            msg = sync_message("agy", session_id, force_reinject=compacted)

        if isinstance(initial_steps, int) and session_id:
            updated = read_session_state("agy", session_id)
            updated["lastSteps"] = initial_steps
            write_session_state("agy", session_id, updated)

        emit_agy(msg)
        return 0

    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        if len(sys.argv) >= 2 and sys.argv[1].startswith("agy-"):
            print("{}")
        sys.exit(0)
