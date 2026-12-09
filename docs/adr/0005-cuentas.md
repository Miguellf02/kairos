# ADR 0005: Cuentas y aislamiento por usuario

- Estado: aceptado (v2.4, 2026-12-09). Sustituye a la 0003.

## Contexto
La app la va a usar más de una persona en el mismo servidor. Nadie puede ver ni tocar los datos de
otra cuenta, y los datos de la cuenta original no se pueden perder ni cambiar.

## Decisión
- `user` gana usuario, hash scrypt de la contraseña, admin y email. Tabla `invite` (solo el hash
  del token). Migración `g7a0de5e0007`, probada sobre una copia de la BD real: 0 filas perdidas en
  upgrade, downgrade y upgrade.
- La cookie firmada lleva el id de la cuenta y una huella del hash de su contraseña.
- **El aislamiento lo fuerza la sesión de BD** (`infra/db.py`):
  - `do_orm_execute` añade `user_id = <cuenta>` con `with_loader_criteria` a toda consulta que toque
    una tabla con `user_id` (detectada por tablas, también en `count()`); alimentos: comunes + suyos.
  - `before_flush` pone el `user_id` de la sesión en toda fila nueva y rechaza modificar o borrar
    filas de otra cuenta.
  - Sin usuario en la sesión → `TenantError` (falla cerrada). Las rutas usan `api.auth.get_session`;
    scheduler, CLI y tareas abren `session_scope(uid=...)` explícito.
  - Excepción deliberada: la ficha de comunidad (se ve entre cuentas por diseño; filtra su servicio).
- Programa por cuenta (`services/program.py`): `maraton2027` (el plan a medida, intacto) o
  `general` (`engine/general.py`, preferencias del perfil). Fase, carrera y fechas clave salen de ahí.

## Consecuencias
Una consulta nueva queda aislada sin acordarse de filtrar. El coste es ~17 opciones por consulta,
despreciable con SQLite local.
