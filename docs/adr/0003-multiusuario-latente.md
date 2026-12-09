# ADR 0003: Multiusuario latente

- Estado: sustituido por la 0005 (cuentas, v2.4, 2026-12-09)

## Contexto
Hoy Kairos tiene un único usuario en un PC de casa. La visión es un producto con cuentas en AWS
(`docs/AWS.md`). Rehacer el modelo de datos el día que haya cuentas sería caro y peligroso con datos
reales dentro.

## Decisión
- Tabla `user` y columna `user_id` (FK, indexada, `DEFAULT 1`) en **todas** las tablas.
- Las unicidades "una fila por día" pasan a ser por `(user_id, day)`.
- Migración `a1c0de5e0001` con downgrade, probada con `scripts/check_migration.py` sobre una copia de
  la BD real: 0 filas perdidas en upgrade y downgrade.
- Hoy no hay registro ni login múltiple. Las consultas no filtran todavía por usuario: el único que
  existe es el 1.

## Pendiente cuando haya cuentas
1. Dependencia `current_user_id()` en la API (sale de la sesión) y `user_id` explícito en los servicios.
2. Filtro por `user_id` en `services/state.py` (es el repositorio de lectura) y en las escrituras.
3. Tests de aislamiento: un usuario no ve datos de otro.

## Consecuencias
El esquema ya es el definitivo, y el paso 2 es mecánico. El riesgo hasta entonces es nulo, porque
solo existe el usuario 1.
