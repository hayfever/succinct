import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
T3_HOOK = str(ROOT / "hooks" / "t3.py")
CLI = str(ROOT / "scripts" / "succinct-cli.sh")


class T3HooksTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.t3_home = Path(self.tmp.name) / "t3-succinct"
        self.env = {
            **os.environ,
            "SUCCINCT_T3_HOME": str(self.t3_home),
            "SUCCINCT_FLAG_PATH": str(self.t3_home / ".succinct-always"),
        }

    def run_hook(self, mode, payload):
        result = subprocess.run(
            [sys.executable, T3_HOOK, mode],
            input=json.dumps(payload),
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(0, result.returncode, result.stderr)
        return result.stdout.strip()

    def run_cli(self, *args):
        shell = shutil.which("sh")
        if shell is None:
            self.skipTest("no sh runtime is available")
        result = subprocess.run(
            [shell, CLI, *args],
            env=self.env,
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout.strip()

    def flag(self):
        return self.t3_home / ".succinct-always"

    def test_cli_toggles_shared_flag(self):
        self.assertIn("OFF", self.run_cli("status"))
        self.assertIn("ON", self.run_cli("on"))
        self.assertTrue(self.flag().is_file())
        self.assertIn("OFF", self.run_cli("toggle"))
        self.assertFalse(self.flag().exists())
        self.assertIn("ON", self.run_cli("toggle"))
        self.assertTrue(self.flag().is_file())

    def test_claude_session_start_and_cross_session_sync(self):
        self.assertEqual("", self.run_hook("claude-session-start", {"session_id": "s1"}))

        wrapped_on = (
            "<t3_code_instructions>meta</t3_code_instructions>\n\n"
            "<user_request>\n/succinct on\n</user_request>"
        )
        on_out = self.run_hook("claude-prompt", {"session_id": "s1", "prompt": wrapped_on})
        self.assertIn("The user ran /succinct on.", on_out)
        self.assertIn("## 1. Lead with the answer", on_out)
        self.assertTrue(self.flag().is_file())

        # Subsequent normal prompt emits nothing (already injected)
        self.assertEqual(
            "",
            self.run_hook("claude-prompt", {"session_id": "s1", "prompt": "Explain TCP"}),
        )

        # External flag deletion syncs OFF once on next turn
        self.flag().unlink()
        off_sync = self.run_hook("claude-prompt", {"session_id": "s1", "prompt": "Next"})
        self.assertIn("SUCCINCT MODE OFF.", off_sync)
        self.assertEqual(
            "",
            self.run_hook("claude-prompt", {"session_id": "s1", "prompt": "After"}),
        )

    def test_codex_prompt_and_stop_phrase(self):
        self.flag().parent.mkdir(parents=True, exist_ok=True)
        self.flag().write_text("", encoding="utf-8")

        start = self.run_hook("codex-session-start", {"session_id": "c1"})
        self.assertIn("SUCCINCT MODE ACTIVE (always-on).", start)

        # Stop phrase pauses session without deleting shared flag
        pause = self.run_hook("codex-prompt", {"session_id": "c1", "prompt": "normal mode"})
        self.assertIn("SUCCINCT MODE OFF.", pause)
        self.assertTrue(self.flag().is_file())

        # Wrapped $succinct off deletes shared flag
        wrapped_off = (
            "<t3_code_instructions>meta</t3_code_instructions>\n"
            "<user_request>\n$succinct off\n</user_request>"
        )
        off = self.run_hook("codex-prompt", {"session_id": "c1", "prompt": wrapped_off})
        self.assertIn("The user ran $succinct off.", off)
        self.assertFalse(self.flag().exists())

    def test_antigravity_strict_json_debounce_and_compaction(self):
        self.flag().parent.mkdir(parents=True, exist_ok=True)
        self.flag().write_text("", encoding="utf-8")

        start = json.loads(self.run_hook("agy-session-start", {"conversationId": "a1"}))
        self.assertEqual(["injectSteps"], list(start.keys()))
        self.assertIn(
            "SUCCINCT MODE ACTIVE (always-on).",
            start["injectSteps"][0]["systemMessage"]["systemMessage"],
        )

        # Normal prompt on turn 1 does not duplicate
        self.assertEqual(
            {},
            json.loads(
                self.run_hook(
                    "agy-pre-invocation",
                    {
                        "conversationId": "a1",
                        "invocationNum": 0,
                        "initialNumSteps": 5,
                        "lastUserInput": "Fix the bug",
                    },
                )
            ),
        )

        # Follow-up invocation within same turn (invocationNum > 0) always no-ops
        self.assertEqual(
            {},
            json.loads(
                self.run_hook(
                    "agy-pre-invocation",
                    {
                        "conversationId": "a1",
                        "invocationNum": 1,
                        "initialNumSteps": 6,
                        "lastUserInput": "/succinct off",
                    },
                )
            ),
        )
        self.assertTrue(self.flag().is_file())

        # Compaction (step count drops) re-injects ruleset
        compacted = json.loads(
            self.run_hook(
                "agy-pre-invocation",
                {
                    "conversationId": "a1",
                    "invocationNum": 0,
                    "initialNumSteps": 1,
                    "lastUserInput": "Keep going",
                },
            )
        )
        self.assertIn(
            "SUCCINCT MODE ACTIVE (always-on).",
            compacted["injectSteps"][0]["systemMessage"]["systemMessage"],
        )

        # T3-wrapped /succinct off clears shared flag
        wrapped_off = (
            "<t3_code_instructions>meta</t3_code_instructions>\n"
            "<user_request>\n/succinct off\n</user_request>"
        )
        off = json.loads(
            self.run_hook(
                "agy-pre-invocation",
                {
                    "conversationId": "a1",
                    "invocationNum": 0,
                    "initialNumSteps": 3,
                    "lastUserInput": wrapped_off,
                },
            )
        )
        self.assertIn(
            "SUCCINCT MODE OFF.",
            off["injectSteps"][0]["systemMessage"]["systemMessage"],
        )
        self.assertFalse(self.flag().exists())


if __name__ == "__main__":
    unittest.main()
