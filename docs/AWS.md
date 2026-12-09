# Migración a AWS (plan, no ejecutado)

Cómo pasar de «un proceso en un PC de casa» a un servicio con cuentas en AWS. No hay nada
desplegado; este documento dice qué piezas se usarían, qué cambia en el código y cuánto costaría,
aproximadamente.

## Hoy

Un proceso Python (FastAPI + APScheduler) sirve la API y el frontend compilado, con SQLite en
disco, `claude -p` (Claude Code headless con la suscripción) para la IA, SMTP de Gmail para los
emails y una contraseña única. Un supervisor de Windows lo arranca, lo reinicia y despliega desde
`main`. Detrás, Tailscale.

## Arquitectura objetivo

```mermaid
flowchart LR
  U[Navegador / PWA] --> CF[CloudFront]
  CF -- "/*" --> S3[(S3: frontend)]
  CF -- "/api/*" --> AR[App Runner o ECS Fargate: API]
  U -. login .-> COG[Cognito]
  AR --> DB[(RDS Postgres o Aurora Serverless v2)]
  AR --> BR[Bedrock: Claude]
  AR --> SES[SES]
  EB[EventBridge Scheduler] --> JOB[Tareas: emails, revisión, plan]
  JOB --> DB
  JOB --> BR
  JOB --> SES
  AR --> SM[Secrets Manager]
  AR --> CW[CloudWatch Logs]
```

| Pieza | Hoy | En AWS |
|---|---|---|
| Cuentas | contraseña única en `.env` | Cognito (user pool, email verificado, MFA opcional) |
| BD | SQLite (`data/kairos.db`) | RDS for PostgreSQL; Aurora Serverless v2 si la carga es muy variable |
| API | proceso en el PC | contenedor en App Runner (lo más simple) o ECS Fargate (más control de red) |
| Frontend | lo sirve FastAPI | S3 + CloudFront (o Amplify Hosting) |
| Programación | APScheduler dentro del proceso | EventBridge Scheduler |
| Email | SMTP de Gmail | SES |
| IA | `claude -p` con la suscripción | Bedrock (modelos Claude) |
| Secretos | `.env` | Secrets Manager |
| Copias | `kairos backup` a disco | copias automáticas de RDS con recuperación a un instante |
| Despliegue | supervisor que hace `git pull` | GitHub Actions con OIDC → ECR → App Runner / ECS |
| Logs | `logs/kairos.log` | CloudWatch Logs (ya son JSON por línea) |

CloudFront sirve frontend y API bajo el mismo dominio (`/api/*` como comportamiento aparte): la
cookie de sesión y la comprobación CSRF por origen siguen valiendo sin
cambios.

## Qué cambia en el código

El código ya separa lo que depende de la máquina. Por pieza:

1. **BD.** `Settings.db_url` hoy construye una URL de SQLite; pasa a leer `KAIROS_DATABASE_URL`.
   SQLModel y Alembic ya hablan Postgres. Las migraciones usan `render_as_batch` (necesario en
   SQLite, inocuo en Postgres). Los `PRAGMA` de `infra/db.py` solo se aplican si el motor es
   SQLite. Hay que probar cada migración contra Postgres en CI (servicio `postgres` en el job).
   Datos: `pgloader` o un script con la exportación JSON por usuario.
2. **Cuentas.** Es lo más grande, y el esquema ya está listo (ADR 0003: `user_id` en todas las
   tablas). Falta:
   - `api/auth.py`: validar el JWT de Cognito (JWKS) en lugar de la contraseña, y una
     dependencia `current_user_id()`;
   - pasar `user_id` a los servicios y filtrar por él en `services/state.py` y en las escrituras;
   - tests de aislamiento (un usuario nunca ve datos de otro);
   - el perfil de `data/profile.yaml` pasa a la tabla `profile` por usuario (ya existe).
3. **IA.** `ai/client.py` define `LLMClient` (`status`, `complete_json`). Se añade
   `BedrockClient` (API Converse de `bedrock-runtime`, con la salida JSON forzada por esquema) y
   `build_client` lo elige por configuración. El coste por llamada se calcula con los tokens que
   devuelve Bedrock y se guarda en `AgentRun.cost_usd` como hoy. Agentes, guard y evals no cambian.
4. **Email.** `infra/email/sender.py` envía por SMTP: SES tiene interfaz SMTP, así que basta con
   cambiar `KAIROS_SMTP_HOST/USER/PASSWORD` y verificar el dominio (SPF, DKIM, DMARC). El
   destinatario sale del usuario, no de `.env`.
5. **Programación.** `infra/scheduler.py` registra cuatro trabajos (07:30 «Hoy toca», 21:30
   revisión, domingo Strategist, 04:00 mantenimiento del plan). En AWS:
   `KAIROS_SCHEDULER_ENABLED=false` en la API, y cada trabajo se vuelve un comando del CLI
   (`kairos email morning --user N`, …) que EventBridge Scheduler lanza como tarea de ECS. Una
   programación por usuario y trabajo, con su zona horaria: EventBridge Scheduler admite zona
   horaria por programación, así que «07:30 en Madrid» sigue siendo una línea.
6. **Frontend.** Sin cambios de código: `npm run build` sube a S3 y se invalida CloudFront. El
   service worker ya excluye `/api/`.
7. **Operación.** El supervisor y las tareas de Windows de la instalación local dejan de usarse. Salud:
   `/api/health` sirve como health check de App Runner / ALB tal cual.
8. **Copias y exportación.** Las copias pasan a RDS. `GET /api/export` se queda: es el derecho de
   acceso y portabilidad de cada usuario. Falta un borrado de cuenta completo.

## Orden

1. Postgres en CI y `KAIROS_DATABASE_URL`. La app sigue con un usuario.
2. Contenedor (Dockerfile), ECR, App Runner con RDS pequeño, CloudFront + S3. Migrar los datos
   actuales. Cognito con un único usuario.
3. EventBridge + SES + Bedrock. Apagar el PC.
4. Multiusuario real (pasos de ADR 0003), registro y borrado de cuenta.
5. Lo que haga falta para abrirlo a más gente: términos, privacidad, RGPD para datos de salud.

## Coste aproximado

**Orden de magnitud, no presupuesto.** Precios públicos de AWS en una región europea consultados
de memoria para este documento; no están verificados contra la calculadora y cambian. Antes de
decidir, pasar por la AWS Pricing Calculator.

Supuestos: región UE, 100 usuarios activos, 2 emails al día por usuario, 1 revisión con IA al día
por usuario, 1 Strategist a la semana, unas pocas comidas al día que la BD no reconoce.

| Servicio | Configuración | Al mes (USD, aprox.) |
|---|---|---|
| RDS for PostgreSQL | `db.t4g.micro`, 20 GB, una zona | 15-25 |
| (alternativa) Aurora Serverless v2 | mínimo 0,5 ACU | 45-60 |
| App Runner | 1 instancia de 0,25-1 vCPU, poco tráfico | 10-30 |
| (alternativa) ECS Fargate + ALB | 1 tarea pequeña + balanceador | 25-35 |
| S3 + CloudFront | unos GB de transferencia | 1-5 |
| Cognito | por debajo de los primeros miles de usuarios activos | 0-5 |
| SES | ~6000 emails | 1 |
| EventBridge Scheduler + tareas ECS | ~6000 ejecuciones cortas | 1-5 |
| Secrets Manager, CloudWatch, ECR | | 5-10 |
| Bedrock (Claude, modelo medio) | ~3500 llamadas de pocos miles de tokens | 40-90 |
| **Total** | | **~75-170** |

La IA es la partida que escala con el uso; el resto es casi fijo hasta muchos más usuarios. Con un
solo usuario (lo de hoy, pero en AWS) el total baja a unos 30-50 al mes, casi todo BD y API
encendidas. Hoy el coste marginal es cero: el PC ya está encendido y la IA va con la suscripción.
