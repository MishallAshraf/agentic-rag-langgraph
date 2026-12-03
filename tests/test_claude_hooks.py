"""The Claude Code hooks in .claude/hooks/ behave as CLAUDE.md says, run as Claude Code runs them.

    python -m unittest tests.test_claude_hooks -v
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / ".claude" / "hooks" / "no_ai_attribution.py"


def run(command: str) -> int:
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
    return subprocess.run([sys.executable, str(HOOK)], input=payload, capture_output=True, text=True).returncode


class NoAttribution(unittest.TestCase):
    def test_a_commit_crediting_claude_is_blocked(self):
        self.assertEqual(run('git commit -m "Fix it\n\nCo-Authored-By: Claude <noreply@anthropic.com>"'), 2)

    def test_a_pull_request_crediting_claude_is_blocked(self):
        self.assertEqual(run('gh pr create --title t --body "Done.\n\nGenerated with [Claude Code](https://x)"'), 2)

    def test_a_message_in_a_file_is_read(self):
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
            f.write("topic 49: layout\n\nCo-authored-by: Claude Opus <noreply@anthropic.com>\n")
        try:
            self.assertEqual(run(f"git commit -F {Path(f.name).as_posix()}"), 2)
        finally:
            Path(f.name).unlink()

    def test_a_clean_commit_and_other_commands_pass(self):
        self.assertEqual(run('git commit -m "restructure 5: docs"'), 0)
        self.assertEqual(run("git log --grep 'Co-Authored-By: Claude'"), 0)  # reading history is fine
        self.assertEqual(run("ls"), 0)


if __name__ == "__main__":
    unittest.main()
