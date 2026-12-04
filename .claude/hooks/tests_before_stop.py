"""Claude Code hook (Stop): before Claude ends a turn that changed Python files, run the tests.

If they fail, exit code 2 keeps Claude working and shows it the failures, so a turn can't
end with "done" while tests are red. Runs every suite that needs no database (about 20 s);
CI runs all of them, with Postgres and Redis, on every push.

Claude Code sets stop_hook_active when Claude is already continuing because of this hook.
Then the hook lets it stop, so a test Claude can't fix never traps it in a loop.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

if json.load(sys.stdin).get("stop_hook_active"):
    sys.exit(0)

# -uall lists each new file, not just a new folder, so .py files in a new folder count.
changed = subprocess.run(["git", "status", "--porcelain", "-uall"], capture_output=True, text=True).stdout
if not any(line.rstrip().endswith(".py") for line in changed.splitlines()):
    sys.exit(0)

# Suites that import tests._env need Postgres; the rest run anywhere. Found each time,
# so a new test file is included without editing this hook.
# Tests live in folders that mirror the code (tests/engine/<area>/, tests/camillo/), so search them all.
suites = [".".join(p.with_suffix("").parts) for p in sorted(Path("tests").rglob("test_*.py"))
          if "tests._env" not in p.read_text(encoding="utf-8")]

# The tests never call a real model: a placeholder key and a closed port, as in CI.
env = {**os.environ, "OPENROUTER_API_KEY": "placeholder-not-a-key", "LLM_BASE_URL": "http://127.0.0.1:9/v1"}
result = subprocess.run([sys.executable, "-m", "unittest", *suites], capture_output=True, text=True, env=env)
if result.returncode != 0:
    out = result.stderr
    # Every failing test's name first, then as much of the tracebacks as fits.
    names = "\n".join(re.findall(r"^(?:FAIL|ERROR): .*$", out, flags=re.M))
    print(f"Tests fail; fix them before finishing (or say plainly that they fail):\n{names}\n\n{out[:6000]}",
          file=sys.stderr)
    sys.exit(2)
