# Camillo, and the bot-builder engine under it

**Camillo** is a math tutor for students in Pakistan, in English and Roman Urdu. It answers from one textbook with page citations, checks its own arithmetic with code, and gives hints rather than answers. It is built on a general **bot-builder engine**: agents, retrieval, guardrails, sign-in, quotas, an API, a web app and a builder that turns documents into a tested bot.

Every number in this repo comes from a command whose results file is committed. Every significant choice has an ADR ([49 so far](docs/adr/README.md)).

## How it fits together

```
 frontend/ (React)  ──HTTP + SSE──▶  engine/api/        routes per area, sign-in, limits, streaming
                                          │
                                          ▼
                                     engine/agent/      guard ▶ search ▶ answer ▶ fact check ▶ guard
                                      │        │
                    engine/search/ ◀──┘        └──▶ engine/tutoring/  check_math, hints, profile
                    graded retrieval                (switched on per bot in bots/*.yaml)
                          │
                          ▼
                    engine/storage/     Postgres + pgvector (users, conversations, chunks), Redis
                          ▲
                    engine/ingest/      documents ▶ chunks ▶ vectors, with lineage
                    engine/builder/     documents + a use case ▶ a reviewed bot (queue + worker)

 camillo/   the product: its textbook loader, benchmarks and eval sets. It imports the engine; never the reverse.
 bots/     each bot is a YAML file: prompt, tools, knowledge, settings. bots/camillo_tutor.yaml is the tutor.
```

More: [docs/architecture.md](docs/architecture.md).

## Run it

In a GitHub Codespace everything is installed (**Code → Codespaces → Create codespace**; add `OPENROUTER_API_KEY` as a Codespaces secret). Elsewhere, Python 3.11 and Docker:

```bash
pip install -e .[dev]                                   # pinned versions from requirements*.txt
docker compose up -d --wait db redis                    # Postgres with pgvector, and Redis
cp .env.example .env                                    # then add OPENROUTER_API_KEY
python -m camillo.textbooks.fetch && python -m camillo.ingest_textbook   # the tutor's textbook
python -m engine.users.manage_users add-student amina --grade 6 --language roman_urdu
python -m engine.api.app                                # API on :8000, docs at /docs
cd frontend && npm ci && npx vite                       # web app on :5173
```

Checks (CI runs them on every push):

```bash
ruff check .
OPENROUTER_API_KEY=placeholder-not-a-key LLM_BASE_URL=http://127.0.0.1:9/v1 \
  python -m unittest discover -s tests -t .             # never calls a real model
cd frontend && npx tsc -b && npm run lint && npm run check:math
```

## Results

Camillo Phase 2, the tutor MVP (details and every ADR: [camillo/README.md](camillo/README.md)):

| Change | Measured |
| --- | --- |
| Textbook loaded by its own structure, printed page numbers kept | questions finding their page in the top 5: 0 → 24 of 30 |
| Search queries written in the textbook's language | Roman Urdu questions finding their page: 23 → 25 of 30 |
| `check_math`: SymPy solves the exercise and checks each step | wrong worked solutions flagged: 14/20 → 20/20, right ones 0/20 → 0/20 |
| Context builder with a token budget, old passages trimmed | agent prompt on turns 5–8: 18,978 → 10,000 tokens, pages found unchanged |
| Hints, not answers: a prompt rule and an output check | answers given away: 24/24 → 0/24 (40 synthetic messages) |
| Students see only checked answers | draft or step events reaching a student: 4,202 → 0 |

Camillo Phase 1, the engine made production-ready ([docs/history.md](docs/history.md)): sign-in failures at 10 students at once 90% → 0% (Postgres), a student's limit held across two API copies (20 → 10 messages), builds survive a crashed worker, every student answered again within 20 s when one of three copies dies, duplicate turns from resends 10 → 0.

## Where things are

| Folder | What it holds |
| --- | --- |
| `engine/` | The bot builder, one folder per job: `agent/`, `search/`, `ingest/`, `storage/`, `api/`, `users/`, `builder/`, `quality/`, `tutoring/` |
| `camillo/` | The tutor product: textbook loading, its benchmarks (`bench/`) and eval sets (`evals/`) |
| `bots/` | Bot files. A new bot is a new YAML file, not new code |
| `frontend/` | The web app (React, TypeScript, Vite) |
| `tests/` | Mirrors the code: `tests/engine/<area>/`, `tests/camillo/`, and `test_boundaries.py` for the layout rules |
| `evals/`, `bench/` | The engine's quality evaluations and its load and speed benchmarks |
| `scripts/` | Things you run once or by hand: the API client, data migrations, starting several API copies |
| `deploy/`, `docker-compose.yml`, `.devcontainer/` | nginx, the Postgres replica, the Codespace |
| `docs/` | [ADRs](docs/adr/README.md), [architecture](docs/architecture.md), [history](docs/history.md), [roadmap](docs/roadmap.md), [restructure log](docs/restructure.md) |
| `dev/` | The lab bench: early learning steps, kept runnable; nothing imports it |

The course record this was built for, and the product plan, are in [ai-system-design-lab](https://github.com/MishallAshraf/ai-system-design-lab).

## Licence

The code is released under the [MIT License](LICENSE). Textbooks and source documents are not included and keep their own licences.
