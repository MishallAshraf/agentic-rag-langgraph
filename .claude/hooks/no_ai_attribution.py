"""Claude Code hook (PreToolUse on Bash): block a commit or pull request that credits Claude.

The repository's rule (CLAUDE.md): no Claude co-author or attribution lines in commits or pull
requests. A rule in prose depends on being remembered; this hook enforces it. Exit code 2 blocks
the command and shows Claude the reason, so it rewrites the message and tries again.

It reads the command Claude is about to run. A message passed in a file (git commit -F) is read too.
"""

import json
import re
import shlex
import sys
from pathlib import Path

ATTRIBUTION = re.compile(r"co-authored-by:\s*claude|generated with \[?claude code|noreply@anthropic\.com", re.I)
SENDS_TEXT = re.compile(r"\bgit\s+commit\b|\bgh\s+pr\s+(create|edit)\b|\bgit\s+tag\b")

command = json.load(sys.stdin).get("tool_input", {}).get("command", "")
if not SENDS_TEXT.search(command):
    sys.exit(0)

text = command
try:
    words = shlex.split(command, posix=True)
except ValueError:
    words = []
for flag in ("-F", "--file", "--body-file"):
    if flag in words[:-1]:
        try:
            text += "\n" + Path(words[words.index(flag) + 1]).read_text(encoding="utf-8")
        except OSError:
            pass

if ATTRIBUTION.search(text):
    print("Blocked: this repository's commits and pull requests carry no Claude co-author or attribution "
          "lines (CLAUDE.md). Remove the line and run the command again.", file=sys.stderr)
    sys.exit(2)
