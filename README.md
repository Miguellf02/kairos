# kairos

Planificador personal de entreno, nutrición, hábitos y focos con fecha (un examen, un trabajo nuevo). Cada mañana dice
qué toca hoy (sesión con hora y ritmos, energía y proteína) y cada noche revisa el día con una
puntuación. Las cifras las calcula un motor determinista; la IA solo redacta y estima comidas.

![Hoy, en escritorio (BD demo)](docs/screenshots/after/desktop-hoy.png)

<p>
  <img src="docs/screenshots/after/mobile-hoy.png" alt="Hoy en el móvil" width="200">
  <img src="docs/screenshots/after/mobile-plan.png" alt="Plan en el móvil" width="200">
  <img src="docs/screenshots/after/mobile-nutricion.png" alt="Nutrición en el móvil" width="200">
</p>

Capturas generadas con la BD de demostración (`scripts/seed_demo.py`): datos sintéticos, ningún
dato real.

## Determinista primero

- **Todo número sale de `src/kairos/engine/`**: Python puro, sin IO, con tests de propiedades
  (Hypothesis) y un plan golden. Energía (Mifflin-St Jeor + actividad), ritmos (VDOT de Daniels),
  plan de maratón por fases, puntuación diaria ponderada, desviaciones y replanificación con
  reglas con nombre. Detalle en [docs/ENGINE.md](docs/ENGINE.md).
- **La IA redacta y estima, no decide.** Tres agentes con salida JSON validada: FoodEstimator (solo
  para lo que la BD de alimentos no reconoce), redactor de la revisión y Strategist semanal. Un
  guard rechaza textos con cifras que no estén en los datos que recibieron. Sin IA, la app
  funciona igual con plantillas. [ADR 0002](docs/adr/0002-capa-ia.md).
- **Cada cifra dice de dónde sale**: «BD · estimado», «Tuyo», «IA · estimado».

## Arquitectura

```mermaid
flowchart LR
  PWA["PWA React 19<br/>Vite · Tailwind v4"] -- "cookie de sesión" --> API
  subgraph P["kairos serve (un proceso, un puerto)"]
    API["FastAPI<br/>API + frontend estático<br/>cabeceras, CSRF, /api/health"]
    SVC["services/<br/>plan · revisión · comida · stats · emails"]
    ENG["engine/<br/>energía · ritmos · plan · puntuación<br/>desviaciones · replan · guardrails"]
    AI["ai/<br/>agentes · guard · LLMClient"]
    SCH["APScheduler<br/>07:30 · 21:30 · dom · 04:00"]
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

- Cuentas con usuario y contraseña; cada una solo ve sus datos
  ([ADR 0005](docs/adr/0005-cuentas.md)).
- La marca vive en una constante (`src/kairos/brand.py`, `web/src/brand.ts`;
  [ADR 0004](docs/adr/0004-marca-en-una-constante.md)).
- Plan de migración a AWS en [docs/AWS.md](docs/AWS.md).

## Arrancar

Requisitos: Python 3.12 con [uv](https://docs.astral.sh/uv/), Node 22 y, para la IA,
[Claude Code](https://code.claude.com) con sesión iniciada (opcional).

```bash
cp .env.example .env                          # contraseña, secreto de sesión, SMTP
cp profile.example.yaml data/profile.yaml     # perfil semilla (solo el primer arranque)
uv sync
(cd web && npm ci && npm run build)           # compila el frontend en src/kairos/static
uv run kairos                                 # http://127.0.0.1:8000
```

Las migraciones se aplican al arrancar. Variables con prefijo `KAIROS_`. Para el frontend con recarga en caliente: `uv run kairos` y, en otra terminal,
`cd web && npm run dev`.

Para probar sin datos propios, la BD demo:

```bash
uv run python scripts/seed_demo.py data/demo
KAIROS_DATA_DIR=data/demo KAIROS_DB_FILE=demo.db KAIROS_PORT=8101 KAIROS_LLM_ENABLED=false uv run kairos
```

### Comandos

| Comando | Qué hace |
|---|---|
| `kairos` / `kairos serve` | API + frontend + scheduler |
| `kairos email morning\|evening [--date D] [--preview f.html] [--no-ai]` | Envía o previsualiza un email |
| `kairos review [--date D] [--no-ai]` | Revisión del día, sin email |
| `kairos plan [--days N]` | Regenera el plan desde hoy |
| `kairos strategist` | Revisión estratégica ahora |
| `kairos eval food\|writer\|all` | Evals de la IA (usan Claude) |
| `kairos backup [--dest D]` / `kairos restore F` | Copia y restauración de la BD |

## Probar

```bash
uv run pytest --cov=kairos        # backend: unidad, propiedades, golden, API (no llaman a Claude)
uv run ruff check . && uv run mypy
cd web
npm test                          # componentes (Vitest)
npm run build && npm run test:e2e # Playwright: escritorio y móvil, con axe WCAG AA
```

Los e2e levantan su propia instancia en `:8110` con la BD demo en un directorio temporal. CI en
GitHub Actions ejecuta todo lo anterior en cada push ([.github/workflows/ci.yml](.github/workflows/ci.yml)).

## Estructura

```text
src/kairos/
  engine/        motor determinista (puro, sin IO)
  services/      casos de uso: plan, revisión, comida, stats, emails
  ai/            agentes, esquemas, guard de textos, LLMClient
  api/           FastAPI: rutas, auth, seguridad
  infra/         BD (SQLModel + Alembic), scheduler, email, logs, backup, ajustes
  domain/        tipos compartidos
  data/          BD de alimentos (CSV)
  brand.py       nombre, tagline, colores, palabras prohibidas
web/
  src/pages/     Hoy, Plan, Nutrición, Progreso, Objetivos, Futuro, Comunidad, Ajustes, onboarding
  src/components/  ui/ (primitivas), art/ (ilustraciones SVG), Calendar, Checklist…
  e2e/           Playwright
  scripts/brand.ts  genera favicon, iconos, splash y PNG de los emails
tests/           pytest (golden en tests/golden)
scripts/         BD demo, servidor e2e, capturas, comprobación de migraciones
docs/            ENGINE, DESIGN, VISION, COMMUNITY, AWS, adr/, capturas
```

## Documentación

- [docs/ENGINE.md](docs/ENGINE.md): fórmulas, constantes y fuentes del motor.
- [docs/DESIGN.md](docs/DESIGN.md): tokens, componentes, ilustraciones y lista anti AI-slop.
- [docs/COMMUNITY.md](docs/COMMUNITY.md): la comunidad (opt-in, por ciudad, sin gente inventada).
- [docs/VISION.md](docs/VISION.md), [docs/AWS.md](docs/AWS.md): hacia dónde podría ir.
- [docs/adr/](docs/adr/): decisiones y por qué.

## Privacidad

Secretos solo en `.env`; `data/`, `.env`, copias y logs fuera de git. Los logs no incluyen textos
personales salvo `KAIROS_LOG_PERSONAL_DATA=true`. La app nunca lee ni guarda tokens de Claude:
ejecuta el binario oficial.
