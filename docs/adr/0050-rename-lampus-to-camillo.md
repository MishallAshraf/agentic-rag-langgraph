# 0050. Rename the tutoring product from Lampus to Camillo

- Status: Accepted
- Date: 2026-12-04
- Step: between Camillo Phase 2 and Phase 3

## Context

The tutoring product was called Lampus. It needed a short name with a real meaning that learning apps were not already using. Fehm and several other candidates were already taken by learning apps.

## Decision

**The product is now Camillo**, after Giulio Camillo's 16th-century Memory Theatre, where every idea has its own place. A tutor that keeps each student's progress in its place fits the name.

What moved:
- the product folder `lampus/` → `camillo/`, so its modules are `camillo.textbook`, `camillo.ingest_textbook`, `camillo.bench.*`, and its data is in `camillo/evals/` and `camillo/bench/results/`;
- the tests `tests/lampus/` → `tests/camillo/` (`test_camillo_language.py`, `test_camillo_textbook.py`);
- the tutor's bot file `bots/lampus_tutor.yaml` → `bots/camillo_tutor.yaml`. A bot's id is its file name, so the id is now `camillo_tutor` and the route is `/v1/bots/camillo_tutor/...`;
- the Python package name in `pyproject.toml`, the nginx upstream, the Postgres advisory-lock names, the CI coverage paths and the Claude Code rules;
- the product name in the README, the docs and every ADR. The older ADRs now say Camillo; what they decided and measured is unchanged.

What stays as `lampus`, because renaming it would break data or set-ups that already exist:
- **The Postgres user, password and database name** (`docker-compose.yml`, `.github/workflows/ci.yml`, `.env.example`, `deploy/replica-entrypoint.sh`, the default `DATABASE_URL` in `engine/storage/db.py` and `tests/__init__.py`, `scripts/start_copies.sh`, `bench/README.md`). Postgres creates them only the first time a data volume starts. A renamed default would no longer reach the database in an existing volume or Codespace, or the `.env` files that point at it.
- **The Redis key prefix** default `lampus:` (`engine/storage/shared.py`). A new prefix would hide every key already stored, including queued builds and rate-limit counters.
- **Benchmark results written before the rename** (`camillo/bench/results/*.json`). They record the paths and the bot id as they were when the run happened. Editing them would change a record of what was run.
- The GitHub Codespace's display name, `lampus-dev`, which is a setting on GitHub, not in this repo.

A clean install can use any database name by setting `DATABASE_URL`.

## Alternatives considered

- **Rename everything, the database included.** This would leave no old name behind, but every existing volume, Codespace and `.env` would need a migration for no gain to a reader.
- **Rename only the docs and keep the `lampus/` folder.** Less to move, but then the code and the product would have different names, and the folder is the first thing a reader of the repo sees.

## Consequences

- Everything that imports or runs the product uses the new paths: `python -m camillo.bench.bench_hints`, `camillo/evals/hint_set.jsonl`, `camillo/textbook.py`.
- **An existing database still grants the old id.** On a database made before this change, one statement moves the grants: `UPDATE grants SET bot_id = 'camillo_tutor' WHERE bot_id = 'lampus_tutor';`. Conversations saved under `lampus_tutor` are not moved. The audit log is not edited, because its rows form a hash chain.
- **Downloaded textbooks are git-ignored**, so a checkout does not move them. On a machine that has them, move `lampus/textbooks/*/` to `camillo/textbooks/` or run `python -m camillo.textbooks.fetch` again. The search index is not affected: lineage stores each file's path relative to the bot's folder, and the collection (`prealgebra`) keeps its name.
- The course record ([ai-system-design-lab](https://github.com/MishallAshraf/ai-system-design-lab)) links to these paths and was updated to match.
