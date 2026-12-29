# kairos

[![CI](https://github.com/Miguellf02/kairos/actions/workflows/ci.yml/badge.svg)](https://github.com/Miguellf02/kairos/actions/workflows/ci.yml)

A personal planner for training, food, habits and anything with a deadline, like an exam or a new job. In the morning it
tells you what today looks like: the session, with its time and paces, and how much to eat. At night it reviews the day
and gives it a score.

The app and most of the docs are in Spanish.

![Today screen on desktop, demo data](docs/screenshots/after/desktop-hoy.png)

<p>
  <img src="docs/screenshots/after/mobile-hoy.png" alt="Today screen on a phone" width="200">
  <img src="docs/screenshots/after/mobile-plan.png" alt="Plan screen on a phone" width="200">
  <img src="docs/screenshots/after/mobile-nutricion.png" alt="Food screen on a phone" width="200">
</p>

The screenshots use the demo database (`scripts/seed_demo.py`). None of it is real data.

## The model never decides a number

- **Every number comes from `src/kairos/engine/`.** It is plain Python with no I/O, covered by property tests
  (Hypothesis) and a golden plan. It works out energy (Mifflin-St Jeor plus activity), running paces (Daniels' VDOT), a
  phased marathon plan, the daily score, and what to change when a day goes off plan.
  Formulas are in [docs/ENGINE.md](docs/ENGINE.md).
- **Claude writes, and estimates meals the food database doesn't know.** Three agents return validated JSON. A guard
  rejects any text with a figure that wasn't in the data the agent received. With the AI switched off, the app falls back
  to templates and keeps working. See [ADR 0002](docs/adr/0002-capa-ia.md).
- **Each figure says where it came from**: the database, you, or an AI estimate.

## Architecture

```mermaid
flowchart LR
  PWA["PWA, React 19<br/>Vite, Tailwind v4"] -- "session cookie" --> API
  subgraph P["kairos serve (one process, one port)"]
    API["FastAPI<br/>API and static frontend<br/>security headers, CSRF, /api/health"]
    SVC["services/<br/>plan, review, food, stats, emails"]
    ENG["engine/<br/>energy, paces, plan, score,<br/>deviations, replanning, guardrails"]
    AI["ai/<br/>agents, guard, LLMClient"]
    SCH["APScheduler<br/>07:30, 21:30, Sundays, 04:00"]
  end
  DB[("SQLite + Alembic")]
  CL["claude -p<br/>(Claude Code headless)"]
  SMTP["SMTP"]
  API --> SVC
  SCH --> SVC
  SVC --> ENG
  SVC --> AI --> CL
  SVC --> DB
  SVC --> SMTP
```

- Accounts use a username and password, and each one only sees its own data ([ADR 0005](docs/adr/0005-cuentas.md)).
- The brand lives in one constant: `src/kairos/brand.py` and `web/src/brand.ts`
  ([ADR 0004](docs/adr/0004-marca-en-una-constante.md)).
- [docs/AWS.md](docs/AWS.md) has a plan for moving it to AWS.

## Run it

You need Python 3.12 with [uv](https://docs.astral.sh/uv/) and Node 22. The AI features also need
[Claude Code](https://code.claude.com), signed in.

```bash
cp .env.example .env                          # password, session secret, SMTP
cp profile.example.yaml data/profile.yaml     # starting profile, read on first run only
uv sync
(cd web && npm ci && npm run build)           # builds the frontend into src/kairos/static
uv run kairos                                 # http://127.0.0.1:8000
```

Migrations run on startup. Settings use the `KAIROS_` prefix. For frontend hot reload, keep `uv run kairos` running and
start `cd web && npm run dev` in another terminal.

To try it without your own data:

```bash
uv run python scripts/seed_demo.py data/demo
KAIROS_DATA_DIR=data/demo KAIROS_DB_FILE=demo.db KAIROS_PORT=8101 KAIROS_LLM_ENABLED=false uv run kairos
```

| Command | What it does |
|---|---|
| `kairos` or `kairos serve` | API, frontend and scheduler |
| `kairos email morning\|evening [--date D] [--preview f.html] [--no-ai]` | Sends or previews an email |
| `kairos review [--date D] [--no-ai]` | Reviews a day without emailing |
| `kairos plan [--days N]` | Rebuilds the plan from today |
| `kairos strategist` | Runs the weekly strategy review now |
| `kairos eval food\|writer\|all` | AI evals (these call Claude) |
| `kairos backup [--dest D]`, `kairos restore F` | Backs up or restores the database |

## Tests

```bash
uv run pytest --cov=kairos        # unit, property, golden and API tests; none call Claude
uv run ruff check . && uv run mypy
cd web
npm test                          # components (Vitest)
npm run build && npm run test:e2e # Playwright on desktop and mobile, with axe WCAG AA checks
```

The end-to-end tests start their own server on `:8110` with the demo database in a temporary folder. CI runs all of this
on every push.

## Where things are

```text
src/kairos/
  engine/        deterministic engine, no I/O
  services/      plan, review, food, stats, emails
  ai/            agents, schemas, text guard, LLMClient
  api/           FastAPI routes, auth, security
  infra/         database, scheduler, email, logs, backups, settings
  domain/        shared types
  data/          food database (CSV)
web/             React app, Playwright tests
tests/           pytest
docs/            engine, design, community, AWS, decision records
```

## Privacy

Secrets live only in `.env`. `data/`, `.env`, backups and logs stay out of git. Logs leave out personal text unless you
set `KAIROS_LOG_PERSONAL_DATA=true`. The app never reads or stores Claude tokens; it runs the official binary.

## License

MIT
