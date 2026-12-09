# Comunidad

Capa opcional para conectar a personas de la misma ciudad con objetivos parecidos: la misma
carrera, una distancia parecida en fechas cercanas o la misma disciplina. **Desde la v2.0 está
construida** (pantalla `/comunidad`), con todo desactivado por defecto. No hay perfiles de
ejemplo ni gente inventada: lo que se ve sale de perfiles reales que han dicho que sí. Mientras la
app tenga un solo usuario, la pantalla enseña tu ficha y un recuento («eres el único perfil
visible en Madrid»), nunca personas.

## Qué está construido (v2.0)

| Pieza | Dónde |
|---|---|
| Emparejamiento puro (filtro de ciudad y bloqueos, puntos por carrera, distancia, disciplina, ritmo y horario, umbral por ciudad) | `src/kairos/engine/community.py` |
| Ficha con opt-in, edición, pausa y borrado real | `services/community.py`, `PUT/DELETE /api/community/profile` |
| Coincidencias (como mucho 5) con motivos en texto; por debajo de 10 perfiles visibles en la ciudad, solo el recuento | `GET /api/community/matches` |
| Propuestas con doble consentimiento: aceptar, rechazar, cerrar; una propuesta por pareja; 5 por semana | `/api/community/intros` |
| Mensajes solo tras aceptar; enlaces, emails, teléfonos y @usuarios bloqueados hasta 3 mensajes de cada parte | `/api/community/intros/{id}/messages` |
| Bloqueo silencioso (cierra las conversaciones abiertas) y denuncias con motivo | `/api/community/blocks`, `/api/community/reports` |
| Tablas separadas de las de salud: `community_profile`, `_intro`, `_message`, `_block`, `_report` | migración `f6f0de5e0006` |

Diferencias con el diseño de abajo, a propósito:

- **Sin catálogo de carreras**: la carrera es texto libre más fecha y distancia (por defecto, la
  tuya del plan). Dos carreras coinciden si el nombre normalizado y la fecha son iguales.
- **Ciudades**: lista cerrada de 77 en el código, no una tabla.
- **Coincidencias al vuelo**, no un trabajo periódico: con pocos perfiles no compensa guardarlas.
- **Sin fase del plan** en la ficha ni en la puntuación (la ficha comparte menos así).
- **Pendiente para más de un usuario** (ADR 0003): verificación de cuenta y mayoría de edad antes
  de proponer, y una cola de moderación para las denuncias (hoy se guardan con estado `open`). La
  API ya resuelve el usuario con `current_user_id()`, que hoy devuelve siempre el usuario 1.
- La exportación de datos incluye tu ficha; no incluye mensajes ni propuestas, que también son de
  la otra persona.

## Qué problema resuelve

Entrenar para un maratón en solitario es más difícil de sostener. Mucha gente correría acompañada
si supiera que alguien de su barrio prepara la misma carrera, a un ritmo parecido y con un horario
compatible. Los clubes resuelven esto para quien ya está en uno; Strava lo resuelve a medias y
exponiendo rutas y horarios.

Lo que Kairos sabe y otras apps no: la carrera objetivo y su fecha, la fase del plan, el ritmo
suave real y las franjas libres. Con eso se puede proponer «hay 3 personas en tu ciudad
preparando el mismo maratón; dos corren tus rodajes a menos de 15 s/km de diferencia», sin
publicar nada más.

## Principios

1. **Opt-in explícito.** Por defecto nadie es visible ni emparejable. Activarlo es una decisión
   con pantalla propia que explica qué se comparte.
2. **Ciudad como máximo.** Nunca coordenadas, nunca barrio, nunca rutas ni puntos de salida. La
   ciudad la elige la persona de una lista; no se deduce del GPS ni de la IP.
3. **Sin perfiles públicos.** No hay página de perfil indexable ni buscador de personas. Solo se
   ve a quien coincide contigo y también lo ha activado.
4. **Lo mínimo para decidir.** Un alias, la carrera y su fecha, la fase del plan, una banda de
   ritmo suave (no el ritmo exacto) y franjas de disponibilidad gruesas (mañana, mediodía, tarde;
   laborable o fin de semana). Nada de peso, comidas, puntuación ni historial.
5. **Contacto con doble consentimiento.** Ver a alguien no da acceso a hablarle: se envía una
   propuesta, y solo si la otra parte acepta se abre un canal. Cualquiera de las dos puede
   cerrarlo y bloquear sin dar explicaciones.
6. **Se puede salir del todo.** Desactivar borra la ficha de comunidad y las coincidencias; los
   mensajes se borran para quien se va.

## Modelo de datos (borrador)

```text
community_profile          una fila por usuario que lo ha activado
  user_id        FK user, único
  alias          texto corto, único, sin nombre real por defecto
  city_id        FK city (lista cerrada, sin coordenadas finas)
  pace_band      enum: <4:30, 4:30-5:00, 5:00-5:30, 5:30-6:00, 6:00-6:30, >6:30 (min/km, suave)
  availability   bitmask: {laborable, finde} × {mañana, mediodía, tarde}
  disciplines    set: carrera, trail, fuerza…
  visible        bool (pausar sin borrar)
  created_at, updated_at

community_goal             qué objetivo compartido se anuncia (0..n por perfil)
  profile_id     FK community_profile
  event_id       FK event (catálogo de carreras: nombre, fecha, ciudad) o null
  kind           enum: maratón, media, 10k, hábito…
  target_date    fecha

city                       lista cerrada
  id, name, country, population_bucket

event                      catálogo de carreras
  id, name, date, city_id, distance_km

match                      coincidencia calculada, no publicada
  a_profile_id, b_profile_id, score, reasons[], computed_at

intro                      propuesta de contacto
  from_profile_id, to_profile_id, status (pendiente, aceptada, rechazada, caducada), created_at

thread / message           solo existen tras una intro aceptada
block / report             bloqueo y denuncia, con motivo y estado de revisión
```

Las tablas de comunidad viven separadas de las de salud: un fallo en la comunidad no puede leer
`meal`, `weight_log` ni `day_compliance`. En AWS, esquema o base de datos aparte con un rol de
base de datos distinto.

## Cómo se empareja

Un trabajo periódico calcula coincidencias para cada perfil visible, solo contra perfiles de la
misma ciudad:

1. **Filtro duro**: misma ciudad, los dos visibles, ninguno bloqueado por el otro.
2. **Objetivo** (peso más alto): mismo evento > misma distancia con fecha a menos de 6 semanas >
   misma disciplina.
3. **Ritmo**: misma banda de ritmo suave o adyacente.
4. **Horario**: al menos una franja de disponibilidad en común.
5. **Fase**: semanas de plan parecidas (las dos en base, o las dos en específico).

El resultado es una lista corta (como mucho 5) con los motivos en texto: «mismo maratón, misma
banda de ritmo, las dos podéis los sábados por la mañana». No hay ranking público, ni «personas
cerca de ti» con distancias.

**Ciudades pequeñas**: si una ciudad tiene menos de un umbral de perfiles visibles (p. ej. 10),
no se muestran coincidencias individuales, solo un recuento agregado («hay pocas personas en tu
ciudad con este objetivo»). Con dos o tres personas, alias + carrera + ciudad + horario bastan
para identificar a alguien.

## Seguridad y moderación

- **Verificación de cuenta** antes de poder enviar intros (email verificado; más adelante,
  antigüedad mínima de la cuenta y actividad real registrada).
- **Límites**: pocas intros por semana y por persona; una intro rechazada no se puede repetir.
- **Denuncias** desde cualquier mensaje o ficha, con revisión humana. Una cola con tiempos de
  respuesta, no solo un botón.
- **Bloqueo** inmediato y silencioso: la persona bloqueada deja de verte y de poder escribirte,
  sin aviso.
- **Mensajes**: solo texto, sin enlaces en los primeros mensajes, filtros básicos de spam y de
  datos de contacto (teléfonos, direcciones) hasta que ambas partes lleven un tiempo hablando.
- **Menores**: la comunidad requiere mayoría de edad.
- **Primer encuentro**: recomendaciones visibles (lugar público, avisar a alguien) antes de
  proponer quedar.
- **Registro de auditoría** de altas, bajas, intros y bloqueos, sin el contenido de los mensajes.
- **Borrado real**: al salir de la comunidad o borrar la cuenta, se borran ficha, coincidencias,
  intros y mensajes propios; los informes de moderación se conservan anonimizados el tiempo
  legal que corresponda.

## Riesgos de la geolocalización

- **Reidentificación por cruce.** Ciudad + carrera + horario + banda de ritmo pueden señalar a una
  persona concreta en una ciudad pequeña. Por eso el umbral mínimo por ciudad y las bandas gruesas.
- **Patrones de rutina.** Saber que alguien corre los sábados a primera hora en una ciudad ya dice
  mucho si se combina con otras fuentes. Por eso nunca rutas, ni puntos de salida, ni horas exactas.
- **Acoso.** Cualquier función que ayuda a encontrar gente sirve para encontrar a una persona
  concreta. Doble consentimiento, bloqueo silencioso y límites de intros lo hacen caro.
- **Triangulación.** Si se mostraran distancias («a 2 km»), con tres cuentas falsas se podría
  triangular una casa. Por eso no hay distancias, solo ciudad.
- **Datos de salud por la puerta de atrás.** Una banda de ritmo o una fase de plan son
  inofensivas; peso, comidas o puntuación no. Nada de eso entra nunca en la ficha de comunidad.
- **Filtraciones.** Separar tablas y roles limita lo que se expone si la comunidad tiene un fallo.

## Orden de construcción (pasos 2-6 hechos en la v2.0, salvo el catálogo de carreras)

1. Cuentas y aislamiento por usuario (ADR 0003, pasos pendientes).
2. Catálogo de ciudades y de carreras.
3. Ficha de comunidad con opt-in y borrado; sin coincidencias todavía.
4. Coincidencias con recuento agregado (sin personas) para medir densidad.
5. Intros con doble consentimiento, bloqueo y denuncias.
6. Mensajes, solo cuando lo anterior funcione y haya alguien para moderar.
