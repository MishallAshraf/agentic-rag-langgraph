"""Claude Code hook (PostToolUse on Edit/Write): lint the Python file Claude just changed.

Claude Code sends the tool call as JSON on stdin. If ruff finds a problem, exit code 2
sends its output back to Claude, which then fixes it in the same turn. Rules: [tool.ruff] in pyproject.toml.
"""

import json
import subprocess
import sys

call = json.load(sys.stdin)
path = call.get("tool_input", {}).get("file_path", "")
if not path.endswith(".py"):
    sys.exit(0)

try:
    import ruff  # noqa: F401
except ImportError:  # an older Codespace without requirements-dev.txt: say so, don't block every edit
    print("ruff isn't installed here (pip install -r requirements-dev.txt); the edit was not linted.")
    sys.exit(0)

result = subprocess.run([sys.executable, "-m", "ruff", "check", "--output-format", "concise", path],
                        capture_output=True, text=True)
if result.returncode != 0:
    print(f"ruff found problems in {path}; fix them:\n{result.stdout}{result.stderr}", file=sys.stderr)
    sys.exit(2)
