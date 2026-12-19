---
name: codespace-bench
description: Run a Camillo or engine benchmark in the GitHub Codespace (full Postgres, Redis, the textbook and the API key) and bring its results file back. Use for any benchmark with LLM calls or that needs the database.
disable-model-invocation: true
argument-hint: "<python -m module and args, e.g. camillo.bench.bench_hints live after>"
---

# Run a benchmark in the Codespace

The laptop is weak and has no database; benchmarks run in the Codespace. Runs with LLM calls cost money: before starting, state the number of calls and the model, and get a yes.

1. **Find the Codespace** (never hard-code its name): `gh codespace list --json name,state`. Start it if it is `Shutdown` by running any command over ssh.
2. **Bring its checkout to this branch:** push first, then `gh codespace ssh -c NAME -- "cd /workspaces/agentic-rag-langgraph && git fetch -q && git checkout -q BRANCH && git reset -q --hard origin/BRANCH"`. If it has local changes, `git stash -u` them first and say so.
3. **Write a run script** to `camillo/bench/cache/run_<name>.sh` (git-ignored) and copy it with `gh codespace cp -e -c NAME file remote:/path`. In the script:
   - `cd /workspaces/agentic-rag-langgraph && docker compose up -d --wait db redis`
   - the key, decoded inline and never printed or written to a file:
     `export OPENROUTER_API_KEY=$(grep "^OPENROUTER_API_KEY=" /workspaces/.codespaces/shared/.env-secrets | cut -d= -f2- | base64 -d)`
   - `python -m $ARGUMENTS`
4. **Start it detached**, so closing ssh doesn't kill it: `setsid nohup bash SCRIPT > LOG 2>&1 < /dev/null &`. Wrap every ssh call in `timeout`.
5. **Check on it** by reading the log's last lines; don't poll in a tight loop.
6. **Fetch the results file** (`camillo/bench/results/<name>.json`) with `gh codespace cp -e -c NAME remote:/path local/path`, and report the numbers from it, naming the file. Note which model answered (the fallback can answer silently).
