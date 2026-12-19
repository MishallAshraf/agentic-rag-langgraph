---
paths:
  - "camillo/bench/**"
  - "bench/**"
  - "evals/**"
  - "camillo/evals/**"
---

# Benchmarks and eval sets

- Every number reported from a benchmark comes from its results file (`camillo/bench/results/*.json`, `bench/results.jsonl`) or the command's printed output in this session. Name the file or command next to the number.
- A run with LLM calls costs money: say how many calls and the model before starting, run it in the Codespace (the `codespace-bench` skill), and check which model actually answered (the fallback can answer silently).
- Synthetic data is labelled synthetic, and every new data source gets a line with its license in the course repo's `data/SOURCES.md`.
- With a few dozen examples, a difference of 1-3 is a hint, not proof.
- Don't overwrite a committed results file for a smoke run; restore it with `git checkout -- <file>`.
