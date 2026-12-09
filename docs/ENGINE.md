# Motor determinista

Referencia técnica de `src/kairos/engine/`: qué calcula cada módulo, con qué fórmulas, con qué
constantes y de dónde salen.

El motor es Python puro: sin BD, sin red, sin reloj (la fecha de hoy entra como argumento) y sin
LLM. Mismas entradas, mismas salidas. Todo número que la app enseña (kcal, proteína, ritmos,
kilómetros, puntuaciones, ritmo de pérdida) sale de aquí. La IA solo interpreta texto libre
(comidas que la BD no reconoce) y redacta; nunca produce una cifra: cita las del JSON del motor y
`ai/guard.py` lo comprueba (ADR 0001).

Convenciones de este documento:

- Las constantes se dan con el valor literal del código (`0.45`); en el texto, con coma decimal.
- Las funciones se citan como `módulo.función`.
- "Regla propia" = el código no cita ninguna fuente; se indica el motivo que dan sus comentarios.
- Los servicios (`src/kairos/services/`) preparan las entradas (sesiones, pesadas, ingesta) y
  guardan las salidas; aquí solo se documenta el cálculo.

Mapa de dependencias:

```
calendar ─┬─> training ──> planner ──> guardrails
paces ────┘                   │            │
energy ──> nutrition ─────────┴────────────┘
weight, compliance, deviations, replan, food, workouts: independientes
```

---

## energy.py — Gasto energético

Calcula la tasa metabólica basal (TMB), el gasto de un día sin entreno, el gasto neto de cada
sesión y la corrección del TDEE a partir de lo observado (ingesta y tendencia de peso).

### Fórmulas

TMB, `energy.bmr` (kcal/día):

```
hombre: TMB = 10·kg + 6,25·cm − 5·edad + 5
mujer:  TMB = 10·kg + 6,25·cm − 5·edad − 161
```

Cualquier valor de `sex` distinto de `"male"` usa la rama de mujer.

Gasto de un día sin entreno, `energy.base_expenditure`:

```
gasto_base = TMB × LIFESTYLE_FACTOR        (1,35 por defecto; parámetro lifestyle_factor)
```

Gasto neto de una sesión (por encima del reposo), `energy.session_kcal`:

```
carrera (run, long_run):  kcal = RUN_KCAL_PER_KG_KM × kg × km
                          si no hay km (None o 0): km = minutos / DEFAULT_EASY_PACE_MIN_PER_KM
fuerza, movilidad, otras: kcal = (MET − 1) × kg × minutos / 60
```

Se resta 1 MET porque el reposo ya está en la TMB. Un tipo sin MET propio usa el de `other`.

Edad, `energy.age_on`: años cumplidos en la fecha dada, con mínimo 14. Sin fecha de nacimiento
devuelve `default=30`.

TDEE adaptativo, `energy.adaptive_tdee(intake_by_day, trend_by_day, theoretical_by_day)`:

1. Días usados = los que tienen ingesta, tendencia de peso y TDEE teórico. `n` = número de días;
   `span` = días de calendario entre el primero y el último.
2. Si `n < 14` o `span < 13`: sin corrección (`observed=None`, `correction=0`, `confidence=0`).
3. Si no:

```
ingesta_media = media de la ingesta de los días usados
Δkg           = tendencia[último] − tendencia[primero]
observado     = ingesta_media − Δkg × 7700 / span
teórico       = media del TDEE teórico de los días usados
peso          = min(0,8; 0,8 × (n − 14 + 1) / (42 − 14 + 1))
límite        = 0,20 × teórico
corrección    = recorta((observado − teórico) × peso, −límite, +límite)
```

Salida (`AdaptiveTDEE`): `observed`, `theoretical` y `correction` redondeados a kcal enteras;
`confidence` = `peso` con 2 decimales; `days` = `n`. Si no hay días usados, `theoretical` es la
media de todo `theoretical_by_day`.

Qué cuenta como día registrado lo decide el servicio, no el motor: `services/state.py` usa una
ventana de 42 días antes de hoy (`ADAPTIVE_WINDOW_DAYS = 42`) y solo cuenta días con al menos 2
comidas con kcal (`LOGGED_DAY_MIN_MEALS = 2`) y al menos 1000 kcal (`LOGGED_DAY_MIN_KCAL = 1000`).
El TDEE teórico de cada día es el gasto base más las sesiones registradas (45' si no se dio
duración). La tendencia es la EMA de `weight.ema`.

### Constantes

| Nombre | Valor | Significado |
|---|---|---|
| `KCAL_PER_KG_TISSUE` | `7700` | kcal por kg de tejido perdido o ganado |
| `LIFESTYLE_FACTOR` | `1.35` | factor de actividad sin entreno (oficina + andar) |
| `RUN_KCAL_PER_KG_KM` | `1.0` | coste neto de correr, kcal por kg y km |
| `DEFAULT_EASY_PACE_MIN_PER_KM` | `7.0` | ritmo para estimar km si una carrera no los trae |
| `MET[strength]` | `5.0` | MET de fuerza |
| `MET[mobility]` | `2.5` | MET de movilidad |
| `MET[other]` | `4.0` | MET de otras actividades (y valor por defecto) |
| `ADAPTIVE_MIN_DAYS` | `14` | días con ingesta mínimos para corregir |
| `ADAPTIVE_FULL_DAYS` | `42` | días a los que el peso de lo observado llega al máximo |
| `ADAPTIVE_MAX_WEIGHT` | `0.8` | peso máximo de lo observado |
| `ADAPTIVE_MAX_CORRECTION` | `0.20` | corrección máxima, fracción del TDEE teórico |

### Fuentes

- TMB: Mifflin-St Jeor (1990).
- Factor 1,35: entre "sedentario" (1,2) y "ligeramente activo" (1,375) de la escala FAO/OMS;
  elegido para trabajo de oficina con vida diaria activa. Configurable.
- Carrera, ~1 kcal/kg/km: Margaria et al. (1963); el coste neto por km apenas depende del ritmo.
- MET: Compendium of Physical Activities (Ainsworth 2011).
- 7700 kcal/kg: Hall (2008) da ~7000-7700 según composición.
- Ritmo de 7:00/km para estimar km, curva de peso 14-42 días, tope del 0,8 y del ±20 %: regla
  propia (aprender el gasto real sin fiarse de pocos días ni irse a extremos).

### Tests

`tests/test_engine_nutrition.py`: valores de referencia de Mifflin (80 kg, 180 cm, 30 años,
hombre = 1780; 60 kg, 165 cm, 30 años, mujer = 1320,25), `session_kcal` (carrera con y sin km,
fuerza), sin corrección con 13 días, aprende un TDEE real de 2600 con datos sintéticos de 42 días
(confianza 0,8, corrección ≈ 160) y la corrección nunca pasa del 20 %.

---

## nutrition.py — Objetivos nutricionales del día

Calcula, para un día y sus sesiones planificadas: TDEE, déficit, kcal objetivo con su banda,
proteína con su banda, grasa mínima, carbohidratos y una línea de "por qué".
Función principal: `nutrition.day_nutrition`. `nutrition.nutrition_band` es la vista v1 (banda y
valores por defecto) que usan `guardrails` y `planner`.

`day_nutrition` no recibe ninguna ingesta: no puede compensar un exceso ni un defecto de otro día.
El test `test_no_intake_input_means_no_compensation` lo comprueba sobre la firma de la función.

### Fórmulas y orden de aplicación

```
entreno = Σ energy.session_kcal(sesión, kg)
TDEE    = energy.base_expenditure(stats) + entreno + tdee_correction
```

Déficit (cada paso puede bajarlo, nunca subirlo):

1. Base: `déficit = min(600, redondeo_a_5(0,45 × 7700 / 7))` = 495 kcal.
2. Ritmo de pérdida (`recent_loss_rates`, kg/semana, la semana más reciente primero; positivo =
   bajando). Se miran las 2 primeras:
   - las 2 existen y las 2 son > 0,75 → `déficit = min(déficit, 150)`, flag `too_fast_2w`;
   - si no, la primera es > 0,75 → `déficit = min(déficit, 300)`, flag `too_fast_1w`.
   - Una semana `None` no cuenta como demasiado rápida.
   - Bajar demasiado lento no aprieta el déficit: lo corrige el TDEE adaptativo.
3. Tipo de día:
   - hay tirada larga (`kind == long_run`) y déficit > 150 → déficit = 150, flag `long_run`;
   - si no, hay sesión de calidad y déficit > 200 → déficit = 200, flag `quality`.
4. Objetivo y suelo:

```
suelo    = redondeo_arriba_a_10(max(suelo_absoluto, TMB × 1,1))
           suelo_absoluto = 1500 (hombre) / 1200 (resto)
objetivo = redondeo_arriba_a_10(TDEE − déficit)
si objetivo < suelo: objetivo = suelo, flag floor
déficit  = max(0, round(TDEE − objetivo))      (déficit real tras redondeos y suelo)
```

El redondeo hacia arriba garantiza que el déficit real nunca supera el tope por redondeo. Si el
suelo queda por encima del TDEE, el objetivo es el suelo y el déficit mostrado es 0.

Sesión de calidad, `nutrition.is_quality`: si la sesión trae `intensity`, es calidad solo si vale
`"quality"`. Si no la trae (planes antiguos o editados a mano), es calidad una sesión `run` cuyo
título en minúsculas contiene alguna de `QUALITY_KEYWORDS`.

Macros, sobre el peso de referencia:

```
peso_ref  = min(kg, 27 × (cm/100)²)                 nutrition.reference_weight
prot_min  = techo(peso_ref × 1,8)
prot_max  = suelo(peso_ref × 2,0)
proteína  = recorta(redondeo_a_5(peso_ref × 1,9), prot_min, prot_max)
grasa_min = techo(peso_ref × 0,8)
carbos    = max(0, int((objetivo − 4·proteína − 9·grasa_min) / 4))
```

Los carbohidratos son el resto, así que suben en días de carrera (más TDEE y menos déficit).

Banda y salida:

```
kcal_min = max(suelo, objetivo − 100)
kcal_max = objetivo + 100
TDEE mostrado = redondeo_a_10(TDEE); training_kcal = round(entreno)
```

Línea "por qué" (`_why`): plantilla elegida por el último motivo que tocó el déficit, en este
orden de prioridad efectivo: suelo > tirada larga > calidad > 2 semanas rápido > 1 semana rápido >
base. La base distingue "carrera", "fuerza", "entreno" o "Descanso". El déficit del texto se
redondea a 10. Nunca la escribe un LLM.

Ejemplo (90 kg, 180 cm, 30 años, hombre; peso de referencia 87,48 kg; suelo 2070):

| Día | TDEE | Déficit | Objetivo | Banda kcal | Proteína (banda) | Grasa mín. | Carbos | Flags |
|---|---|---|---|---|---|---|---|---|
| Descanso | 2540 | 468 | 2070 | 2070-2170 | 165 (158-174) | 70 | 195 | `floor` |
| Rodaje 6 km | 3080 | 488 | 2590 | 2490-2690 | 165 (158-174) | 70 | 325 | — |
| Larga 18 km | 4160 | 148 | 4010 | 3910-4110 | 165 (158-174) | 70 | 680 | `long_run` |

### Constantes (`NutritionConfig`, instancia `DEFAULT_CONFIG`)

| Nombre | Valor | Significado |
|---|---|---|
| `target_loss_kg_week` | `0.45` | ritmo objetivo de pérdida (kg/semana) |
| `max_loss_kg_week` | `0.75` | por encima, "demasiado rápido" |
| `deficit_cap` | `600` | déficit máximo (≈ 0,55 kg/semana) |
| `quality_deficit_cap` | `200` | déficit máximo en día de calidad |
| `long_run_deficit_cap` | `150` | déficit máximo en día de tirada larga |
| `too_fast_1w_deficit` | `300` | déficit si la última semana fue demasiado rápida |
| `too_fast_2w_deficit` | `150` | déficit si las 2 últimas lo fueron |
| `kcal_floor_male` | `1500` | suelo absoluto, hombre |
| `kcal_floor_female` | `1200` | suelo absoluto, mujer |
| `bmr_floor_factor` | `1.1` | suelo relativo: TMB × 1,1 |
| `protein_g_per_kg` | `(1.8, 2.0)` | banda de proteína (g/kg de referencia) |
| `protein_default_g_per_kg` | `1.9` | proteína por defecto |
| `fat_min_g_per_kg` | `0.8` | grasa mínima |
| `band_kcal` | `100` | margen ± alrededor del objetivo de kcal |
| `reference_bmi_cap` | `27.0` | IMC del peso de referencia máximo |
| `QUALITY_KEYWORDS` | `("series", "tempo", "umbral", "fartlek", "ritmo maratón", "x1 km", "x800")` | palabras que marcan calidad si no hay `intensity` |

### Fuentes

El código no cita fuente para ninguna de estas cifras: son regla propia. Motivos que da el código:

- 0,45 kg/semana dentro del objetivo de 0,4-0,5; tope de 600 para quedar lejos de 0,75 kg/semana.
- Déficit reducido en días duros (larga, calidad) para entrenar y recuperar.
- Suelo TMB × 1,1 y 1500/1200 kcal: no bajar de un mínimo seguro.
- Peso de referencia con tope en IMC 27: con mucha grasa corporal, g/kg sobre el peso total infla
  la proteína y deja sin hueco a los carbohidratos.
- El 7700 kcal/kg viene de `energy` (Hall 2008).

### Tests (Hypothesis)

`tests/test_engine_nutrition.py`, `test_guardrails_always_hold` (400 ejemplos; peso 45-150 kg,
altura 150-205 cm, edad 18-70, ambos sexos, hasta 3 sesiones, ritmos −1,5 a 2,0 o `None`,
corrección ±500):

- objetivo ≥ TMB × 1,1, ≥ suelo absoluto y ≥ `kcal_floor`;
- déficit planificado ≤ 600 y déficit × 7 / 7700 < 0,75 kg/semana;
- con tirada larga, déficit ≤ 150; con calidad, ≤ 200;
- 2 semanas > 0,75 → déficit ≤ 150;
- peso de referencia ≤ peso real; proteína entre 1,8 y 2,0 g/kg de referencia; grasa ≥ 0,8 g/kg;
- 4·P + 9·G + 4·C ≤ objetivo + 4;
- "por qué" no vacío y de 120 caracteres como mucho.

`test_more_training_never_means_less_food` (200 ejemplos): añadir una sesión nunca baja el
objetivo de kcal. Además: detección de calidad por título, plantillas del "por qué" y
`tests/test_no_compensation.py` (integración: comer de más hoy no baja el objetivo de mañana).

---

## paces.py — Ritmos de entrenamiento

Calcula el VDOT a partir de una marca, las zonas de ritmo, la predicción de maratón y media, y el
desentrenamiento por parón.

### Fórmulas

Daniels & Gilbert (v en m/min, t en min):

```
VO2(v)  = −4,60 + 0,182258·v + 0,000104·v²
%máx(t) = 0,8 + 0,1894393·e^(−0,012778·t) + 0,2989558·e^(−0,1932605·t)
VDOT    = VO2(d / t) / %máx(t)                                   paces.vdot
```

- `paces.velocity_for_vo2`: inversa de VO2(v), raíz positiva de la cuadrática.
- `paces.predict_time_s(v, d)`: tiempo con el que la distancia `d` da VDOT `v`, por bisección en
  [60 s, 36 000 s] con 80 iteraciones (el VDOT decrece con el tiempo).
- `paces.riegel_time_s`: `T2 = T1 · (D2/D1)^1,06`. Solo como contraste; el plan no la usa.

Zonas, `paces.paces_from_vdot`: para cada zona `(lo, hi)` se toma `VDOT × fracción` como VO2 y se
convierte en velocidad:

```
ritmo_rápido = s/km de velocity_for_vo2(VDOT × hi)
ritmo_lento  = s/km de velocity_for_vo2(VDOT × lo)
s/km         = round(60000 / v)
```

- Maratón: `round(tiempo_previsto_maratón / 42,195)` s/km.
- `Paces.vdot` se redondea a 1 decimal; los tiempos previstos, a segundos.
- `Paces.easy_mid` = media entera de los dos extremos de la zona suave.

Desentrenamiento, `paces.detraining_factor` y `paces.current_paces`:

```
semanas_parón = (min(resumed_on o hoy, hoy) − fecha_marca) en días / 7   (mínimo 0)
perdido       = max(0, semanas_parón − 1) × 0,0125
factor        = 1 − min(0,12; perdido)
VDOT_hoy      = VDOT_marca × factor
```

El parón va de la marca a la primera carrera registrada después (`resumed_on`) o hasta hoy si aún
no se ha vuelto. Una vez fijado `resumed_on`, el factor no cambia hasta que haya marca nueva: la
forma no vuelve de golpe por volver a correr. El tope del 12 % se alcanza a las 10,6 semanas.

Ejemplo, VDOT 38 (el valor por defecto de `planner`): suave 6:22-7:00/km, maratón 5:41/km, umbral
5:18-5:34/km, intervalos 4:47-4:59/km, maratón previsto 14 370 s (3:59:30), media 6951 s.

### Constantes

| Nombre | Valor | Significado |
|---|---|---|
| `MARATHON_M` | `42195.0` | metros de maratón |
| `HALF_M` | `21097.5` | metros de media maratón |
| `RIEGEL_EXP` | `1.06` | exponente de Riegel |
| `DETRAIN_PER_WEEK` | `0.0125` | VDOT perdido por semana de parón desde la 2.ª |
| `DETRAIN_MAX` | `0.12` | pérdida máxima |
| `ZONES["easy"]` | `(0.62, 0.70)` | suave, fracción del VDOT |
| `ZONES["threshold"]` | `(0.83, 0.88)` | umbral |
| `ZONES["interval"]` | `(0.95, 1.00)` | intervalos |

### Fuentes

- VDOT y %máx: Daniels & Gilbert, "Oxygen Power" (1979); "Daniels' Running Formula". La
  predicción por igual VDOT equivale a las tablas de Daniels.
- Riegel (exponente 1,06), como contraste.
- Desentrenamiento: aproximación a la tabla de vuelta tras parón de Daniels (el código lo indica
  como aproximación).

### Tests (Hypothesis)

`tests/test_engine_paces.py`: el VDOT coincide con las tablas de Daniels (media 1:43:00 ≈ 43,6;
10 km 50:03 ≈ 40; maratón 3:10:49 ≈ 50); ida y vuelta de la predicción (±2 s) y Riegel a menos
de 6' de la predicción de maratón. Propiedades: para VDOT 30-70 las zonas están ordenadas
(intervalos < umbral < maratón < suave); un VDOT mayor nunca da ritmos más lentos. Unitarios del
factor (1 con 0-1 semanas, 0,88 de tope) y de que el parón termina al volver a correr.

---

## calendar.py — Fechas, fases y franjas

Fechas clave del plan, fase de cada día y franja horaria en la que cabe una sesión.

### Fases, `calendar.phase_for`

| Condición | Fase | Semana |
|---|---|---|
| `d < MARATHON_PLAN_START` | `base` | — |
| `d == RACE_DATE` | `race` | 16 |
| `d > RACE_DATE` | `recovery` | — |
| resto, semana > `MARATHON_PEAK_WEEK` (13) | `taper` | `(d − MARATHON_PLAN_START) // 7 + 1` |
| resto | `marathon` | ídem |

`calendar.base_week_index`: 0 para la semana del 30/11/2026, +1 por semana (mínimo 0).
`calendar.week_start`: lunes de la semana ISO.

### Franja de entreno, `calendar.training_window`

```
sin bloque de trabajo:  sábado/domingo → 08:00-20:00
                        entre semana   → 07:30-12:00
con bloque de trabajo:  fin    = entrada al trabajo − 45'
                        inicio = 07:30 si la entrada es a las 10:00 o más tarde; si no, 07:00
```

Con entrada a las 10:00 la franja es 07:30-09:15; a las 09:00, 07:00-08:15.
`calendar.work_block_for` devuelve el primer tramo del horario cuyo `from`/`until` contiene el día
(nunca en fin de semana). `calendar.add_minutes` recorta el resultado a 00:00-23:59.

### Constantes

| Nombre | Valor | Significado |
|---|---|---|
| `RACE_DATE` | `date(2027, 4, 25)` | Maratón de primavera |
| `MARATHON_PLAN_START` | `date(2027, 1, 4)` | lunes de la semana 1 del plan |
| `MARATHON_PLAN_WEEKS` | `16` | semanas del plan de maratón |
| `BASE_PHASE_START` | `date(2026, 11, 30)` | lunes de la primera semana de base |
| `TARGET_TIME_DECISION` | `date(2027, 2, 15)` | hasta aquí, calidad "sin objetivo de tiempo" |
| `EARLIEST_SESSION` | `time(7, 0)` | ninguna sesión antes de las 07:00 |
| `WEEKEND_WINDOW` | `(time(8, 0), time(20, 0))` | franja de fin de semana |
| `PRE_WORK_MARGIN_MIN` | `45` | minutos entre fin de sesión y entrada (ducha + desplazamiento) |

### Fuentes

Regla propia. Fechas del perfil del usuario; 07:00 como hora mínima porque "sueño > todo";
45' de margen para ducha y desplazamiento.

### Tests

Sin test de propiedades propio. `tests/test_guardrails.py` cubre las franjas según el horario
(`test_training_window_depends_on_job`) y las fases (`test_phases`).

---

## training.py — Plan de entreno

Genera el plan completo por reglas: base hasta el 3/1/2027, 16 semanas de maratón (con taper) y
recuperación tras la carrera. Entrada: ritmos (`paces.Paces`) y una función de franja por día.
Función principal: `training.build_training_plan(start, end, paces, window)`, que devuelve las
semanas completas (lunes-domingo) que cubren `[start, end]`.

### Volumen

Volumen de la última semana de base, `training.base_week_km(i)` con `i = n_base − 1`
(`n_base = max(1, días(marathon_start − base_start) // 7)`, 5 con las fechas actuales):

```
km_rodaje = base_easy_min[i] × 60 / ritmo_suave_lento
volumen   = 2 × km_rodaje + base_long_km[i]
```

Volúmenes del plan de maratón, `training.marathon_volumes(start_km)`:

```
carga = start_km × 1,05                       (semana 1: +5 %)
semana w = 1..13:
  w en (4, 8, 12): volumen = carga × 0,75     (descarga; la carga no cambia)
  si no:           si w > 1: carga = min(carga × 1,10; 60)
                   volumen = carga
pico  = max(volúmenes 1..13)
14, 15, 16 = pico × 0,8 / 0,6 / 0,4
cada volumen se redondea hacia abajo a 0,5 km
```

La semana 16 no cuenta la carrera. Tras una descarga se sube un 10 % sobre la última semana de
carga, no sobre la descarga.

Tirada larga por semana, `training.long_runs(vols, first_long)` con `first_long =
base_long_km[-1]` (12,5 km):

```
cuota = 0,50 si runs_per_week ≤ 3; si no, 0,35
tope  = min(32; cuota × volumen)
semana 1:            larga = min(tope, first_long)
semanas de carga:    larga = min(tope, larga_anterior_de_carga + 2,5)
descarga (4, 8, 12): min(tope, larga_de_carga × 0,75)   (no cambia la progresión)
taper (14-16):       tope
redondeo hacia abajo a 0,5 km
```

Ejemplo con VDOT 38 (último volumen de base 25,36 km):

| Semana | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 | 16 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Volumen (km) | 26,5 | 29 | 32 | 24 | 35 | 38,5 | 42,5 | 32 | 47 | 51,5 | 57 | 42,5 | 60 | 48 | 36 | 24 |
| Larga (km) | 12,5 | 14,5 | 16 | 12 | 17,5 | 19 | 21 | 15,5 | 23,5 | 25,5 | 28 | 21 | 30 | 24 | 18 | 12 |

(La larga de la semana 16 no se usa: ese domingo es la carrera.)

### Estructura semanal

Base (`training.base_week`), índice de semana `i` desde `base_start`:

| Día | Sesión | Intensidad | Duración / distancia |
|---|---|---|---|
| L | Legs: pierna + core | `heavy` | 45' |
| M, J | Rodaje suave | `easy` | `base_easy_min[i]` (recortado a la franja); km = `redondeo_0,5(min × 60 / ritmo_suave_lento)` |
| X | Push | `light` | 45' |
| V | Pull | `light` | 45' |
| S | descanso | — | — |
| D | Tirada larga, 09:00 | `long` | `base_long_km[i]` km; minutos = km × (ritmo_suave_lento + 15 s) / 60 |

En las 3 primeras semanas de base (`i < 3`) la descripción del rodaje añade la pauta de vuelta de
un parón (alternar 4' trote / 1' andando si hace falta).

Maratón (`training.marathon_week`), semanas 1-16:

| Día | Sesión | Intensidad | Duración / distancia |
|---|---|---|---|
| L | Push | `light` | 40' (taper: 30', "Mantenimiento, sin fallo.") |
| M | Calidad (ver abajo) | `quality` (semana 16: `easy`) | según tipo, recortada a la franja |
| X | Legs: pierna + core | `heavy` (taper: `light`) | 45' (taper: 30', pierna ligera) |
| J | Rodaje suave | `easy` | `e_km` (recortado a la franja) |
| V | Pull | `light` | 40' (taper: 30'); no hay en la semana 16 |
| S | descanso | — | — |
| D | Tirada larga, 09:00 | `long` | km de `long_runs`; minutos como en base |
| D (25/4/2027) | Maratón de primavera, 09:00 | `race` | 42,2 km; minutos = tiempo previsto / 60 |

Reparto de los km que no son la larga:

```
resto = max(0, volumen − larga)
q_km  = redondeo_0,5(max(5; resto × 0,5))       calidad
e_km  = redondeo_0,5(max(4; resto − q_km))      rodaje del jueves
```

Semana 16: la sesión del martes tiene `km = redondeo_0,5(30 × 60 / ritmo_suave_lento)`.
Fase de la semana: `taper` si semana > 13, si no `marathon`. El `volume_km` de la semana es la
suma de los km de las carreras `easy`, `quality` y `long`, redondeada a 0,5.

Recuperación (`training.recovery_week`, semanas después de la carrera): Push (ligero) el martes y
Pull (ligero) el viernes, 30' cada una, `light`.

Reglas comunes:

- Hora: inicio de la franja del día; la larga y la carrera, a las 09:00 (`long_time`).
- Recorte a la franja (`_fit`): duración = min(duración, minutos de la franja). Si se recorta, se
  apunta en `notes` de la semana. En la calidad recortada, km = redondeo_0,5(km × recortado /
  original).
- `_session` limita la duración a 10-360' y la descripción a 500 caracteres.
- Descripción de la larga: ritmo entre el lento de la zona suave y ese + 30 s/km; desde 16 km
  añade agua e hidratos a partir de los 75'.
- Carrera: primeros 10 km a ritmo maratón + 10 s/km o más lento.
- La movilidad va dentro del calentamiento de fuerza (10'), no como sesión aparte.

### Sesión de calidad, `training.quality_session(week, km, paces, day)`

Calentamiento y vuelta a la calma de 2 km cada uno; `main = max(0, km − 4)`. El tipo sale de
`QUALITY_SEQUENCE[min(week, 16) − 1]`:

| Semanas | Tipo | Contenido | Minutos |
|---|---|---|---|
| 1, 2, 4, 8, 12 | `strides` | rodaje de `km` + 6 rectas de 20" con 1' andando | km × suave_lento / 60 + 4 |
| 3 | `fartlek` | 8 × (1' a ritmo de intervalos + 1' suave) | 4 km a suave_lento + 16 |
| 5 | `threshold` | n × 1,6 km a umbral, rec 2'; n = int(max(2, min(5, main // 1,6))) | 4 km suave + n·1,6 km a umbral_lento + 2·(n − 1) |
| 6, 9, 14 | `intervals` | n × 1 km a intervalos, rec 2'; n = int(max(4, min(6, main))) | 4 km suave + n km a intervalos_lento + 2·(n − 1) |
| 7, 11 | `tempo` | t km continuos a umbral; t = max(4, min(8, redondeo_0,5(main))) | 4 km suave + t km a umbral_lento |
| 10, 13, 15 | `marathon_pace` | m km a ritmo maratón; m = max(4, min(12, redondeo_0,5(main))) | 4 km suave + m km a ritmo maratón |
| 16 | `shakeout` | 30' suaves con 3 × 1' a ritmo maratón | 30 |

Antes del 15/2/2027 (`TARGET_TIME_DECISION`) la descripción añade "sin objetivo de tiempo:
sensaciones".

### Constantes (`TrainingConfig`, instancia `DEFAULT_TRAINING`)

| Nombre | Valor | Significado |
|---|---|---|
| `base_start` | `BASE_PHASE_START` (30/11/2026) | inicio de la base |
| `marathon_start` | `MARATHON_PLAN_START` (4/1/2027) | semana 1 del plan |
| `race_date` | `RACE_DATE` (25/4/2027) | día de carrera |
| `plan_weeks` | `MARATHON_PLAN_WEEKS` (16) | semanas del plan |
| `base_easy_min` | `(25, 30, 35, 40, 45)` | minutos de rodaje por semana de base (la última se repite) |
| `base_long_km` | `(8.0, 9.0, 10.0, 11.5, 12.5)` | larga por semana de base |
| `max_weekly_increase` | `0.10` | subida máxima de volumen por semana |
| `first_week_increase` | `0.05` | subida de la semana 1 sobre la última de base |
| `cutback_weeks` | `(4, 8, 12)` | semanas de descarga |
| `cutback` | `0.25` | reducción en descarga |
| `peak_week` | `13` | semana pico |
| `peak_weekly_km` | `60.0` | volumen máximo |
| `taper` | `(0.8, 0.6, 0.4)` | semanas 14, 15, 16 sobre el pico |
| `long_share_3_runs` | `0.50` | larga máxima / volumen con ≤ 3 carreras por semana |
| `long_share` | `0.35` | larga máxima / volumen con 4 o más |
| `long_cap_km` | `32.0` | larga máxima |
| `long_step_km` | `2.5` | subida máxima de la larga por semana |
| `long_time` | `time(9, 0)` | hora de la larga y de la carrera |
| `runs_per_week` | `3` | carreras por semana |
| `QUALITY_SEQUENCE` | ver tabla | tipo de calidad por semana |

### Fuentes

El código no cita fuentes para la periodización: regla propia:

- Pico de 60 km porque se parte de cero con 3 salidas por semana.
- Larga ≤ 50 % del volumen con 3 salidas (el 35 % del brief está pensado para 4-5 salidas; con 3
  la larga no pasaría de 21 km).
- Pierna pesada el miércoles en fase de maratón: el lunes iría el día antes de la calidad del
  martes (regla: nunca pierna pesada el día antes de calidad o larga).
- Los ritmos vienen de `paces` (Daniels).

### Tests (Hypothesis y golden)

`tests/test_engine_training.py`. Invariantes (`_check_invariants`), comprobados con el plan por
defecto (VDOT 38, franja 07:00-09:00) y con Hypothesis (40 ejemplos: VDOT 30-65, inicio de franja
06:00-08:00, franja de 60-180'):

- ≤ 3 carreras por semana y ≤ 1 por día;
- al menos un día sin sesiones por semana; ninguna sesión en sábado;
- en semanas `base` y `marathon`, entre 6 y 10 sesiones;
- toda sesión con duración > 0; toda carrera que no sea la maratón, con km > 0;
- larga ≤ 32 km;
- nunca un día duro (`quality`, `long`, `race`) seguido de otro, ni pierna `heavy` el día antes
  de un día duro.

Otras propiedades: `test_volume_progression` (16 semanas; cada semana de carga ≤ +10 % sobre la
anterior de carga + 0,5; las descargas bajan; taper por debajo del pico y decreciente; pico ≤ 60)
y `test_long_runs_bounded` (larga ≤ 32, ≤ max(12,5; 50 % del volumen) + 0,5, nunca más de +2,5 km
sobre el máximo anterior). Unitarios: el día de carrera tiene una sola sesión `race`, y el plan
es determinista.

Golden: `tests/golden/plan_vdot38.json`, el plan completo con VDOT 38 del 30/11/2026 al 9/5/2027
(23 semanas), serializado semana a semana (fase, volumen, larga y cada sesión con día, hora, tipo,
intensidad, minutos, km y título).

---

## planner.py — Plan del día

Junta el plan de entreno, los objetivos nutricionales y el foco del día en un `PlanBundle`.

- `planner.build_plan(start, days, ctx)`: sesiones de `training.build_training_plan` para el
  rango y, para cada día, `kcal_target` y `protein_target_g` de `nutrition.day_nutrition` con las
  sesiones de ese día, la corrección del TDEE adaptativo y los ritmos de pérdida recientes (si no
  hay, `[loss_rate]`).
- `planner.km_for(minutes, sec_per_km)`: km a ese ritmo, redondeados a 0,5.
- Todo plan pasa por `guardrails.enforce_plan` antes de guardarse (lo hace el servicio).

Foco del día, `planner.focus_for_day`, primera regla que se cumpla:

1. Objetivo con fecha límite en los próximos 10 días (incluido hoy): bloque de foco de 60'.
2. Sesión `race`: salida conservadora.
3. Tirada larga.
4. Sesión `quality`.
5. Carrera `run`.
6. Fuerza.
7. Domingo anterior al inicio del plan de maratón: aviso de que empieza mañana.
8. Descanso.

### Constantes

| Nombre | Valor | Significado |
|---|---|---|
| `DEFAULT_VDOT` | `38.0` | VDOT sin marca de referencia (≈ media en 1:56) |
| `DEFAULT_PACES` | `paces_from_vdot(38.0)` | ritmos por defecto |
| `_deadline_near(days=…)` | `3` por defecto; `10` en `focus_for_day` | ventana para fechas límite |

### Fuentes

Regla propia. VDOT 38 "conservador a propósito".

### Tests

`tests/test_guardrails.py`, `test_deterministic_plan_is_always_valid` (parametrizado, sin
Hypothesis): para 7 lunes repartidos entre base, maratón y taper, `build_plan` + `enforce_plan`
no da ninguna violación, ≤ 3 carreras y 6-10 sesiones (salvo taper y carrera). También: la larga
de base va de 8 km a 12-14 km a final de diciembre y las fechas límite cambian el foco.

---

## guardrails.py — Reglas no negociables

Valida y corrige cualquier plan (del motor, replanificado o editado a mano) antes de guardarlo.
Es la última red: el generador ya cumple estas reglas por construcción.
Función principal: `guardrails.enforce_plan(bundle, schedule=…, stats=…, loss_rate=…,
existing=…, tdee_correction=…, recent_loss_rates=…)`, que devuelve el plan corregido y la lista de
violaciones encontradas.

### Reglas por sesión, `guardrails.check_session`

| Código | Condición |
|---|---|
| `sleep` | empieza antes de las 07:00 |
| `window` | empieza antes del inicio de la franja o termina después de su fin |
| `long_run_weekday` | tirada larga de lunes a viernes |
| `base_run_too_long` | fase base, `run` de más de 45' |
| `base_long_too_long` | fase base, `long_run` de más de 14 km |
| `long_too_long` | fuera de base y del día de carrera, carrera de más de 32 km |

### Reglas por semana, `guardrails.check_week`

| Código | Condición |
|---|---|
| `too_many_runs` | más de 3 carreras |
| `too_many_sessions` | más de 10 sesiones |
| `no_rest_day` | semana completa sin ningún día libre |
| `too_few_sessions` | semana completa con menos de 6 sesiones (exenta la semana de la carrera) |

"Semana completa" = entre las sesiones existentes fuera del bundle y los días del bundle se cubren
los 7 días.

### Reglas de objetivos, `guardrails.check_targets`

`kcal_band`: kcal fuera de `[kcal_min, kcal_max]`; `protein_band`: proteína fuera de
`[protein_min, protein_max]`. La banda es la de `nutrition.nutrition_band` para ese día.

### Corrección, en este orden

1. Tipos: se eliminan las sesiones que no sean `run`, `long_run` o `strength` (`kind_not_allowed`).
2. Cada sesión con violación pasa por `_fix_session`: recorta a 45' (rodaje de base), 14 km
   (larga de base) o 32 km (resto, salvo carrera); si queda fuera de la franja, la mueve al inicio
   de la franja con duración `max(10, min(duración, minutos de la franja))`.
3. Por semana (las sesiones de `existing` cuentan para los límites pero no se tocan):
   - `too_many_runs`: quita el exceso empezando por los rodajes `run` más tardíos; la tirada larga
     es lo último.
   - `too_many_sessions`: quita el exceso por prioridad `mobility` (0) < `other` (1) <
     `strength` (2) < `run` (3) < `long_run` (4).
   - `no_rest_day`: vacía el día cuya sesión más importante tenga menor prioridad; a igualdad,
     el sábado; si aún empatan, el primero por fecha (el orden no depende del proceso).
   - `too_few_sessions` solo se informa; no se corrige.
4. Nutrición: con las sesiones ya corregidas de cada día se recalcula la banda y se recortan kcal
   y proteína a ella. La banda no depende de lo que se comió otro día.

### Constantes

| Nombre | Valor | Significado |
|---|---|---|
| `ALLOWED_KINDS` | `{run, long_run, strength}` | tipos permitidos (correr y push/pull/legs) |
| `MAX_RUNS_PER_WEEK` | `3` | carreras máximas por semana |
| `MIN_SESSIONS_PER_WEEK` | `6` | sesiones mínimas en semana completa |
| `MAX_SESSIONS_PER_WEEK` | `10` | sesiones máximas por semana |
| `MIN_REST_DAYS_PER_WEEK` | `1` | días sin sesiones mínimos |
| `BASE_EASY_RUN_MAX_MIN` | `45` | rodaje máximo en base (min) |
| `BASE_LONG_RUN_MAX_KM` | `14` | larga máxima en base (km) |
| `MARATHON_LONG_RUN_MAX_KM` | `32` | carrera máxima fuera de base (km), salvo el día de carrera |
| `_DROP_PRIORITY` | `mobility 0, other 1, strength 2, run 3, long_run 4` | orden de descarte |

### Fuentes

Regla propia (perfil del usuario y brief): 3 carreras por semana, sueño antes que entreno,
progresión prudente en base, nunca compensar.

### Tests

`tests/test_guardrails.py` (unitarios, sin Hypothesis): más de 3 carreras se recortan conservando
la larga; las sesiones existentes cuentan para el límite; semana completa necesita descanso y
máximo de sesiones; sesión fuera de franja o antes de las 07:00 se mueve; larga solo en fin de
semana; topes de base; días duros con menos déficit; recorte de kcal y proteína a la banda;
banda de proteína 1,8-2,0 g/kg; solo correr y push/pull/legs; extras del Coach eliminados.

---

## replan.py — Replanificación de una sesión perdida

`replan.replan_missed(missed, week, today, window)` decide qué hacer con una sesión no hecha.
`week` son las sesiones vivas de su semana sin contar `missed`. Devuelve un `Move` con el día y
la hora nuevos, o `None` si se descarta, y el motivo en texto (plantilla).

### Reglas

1. Tirada larga o carrera (`intensity` `long` o `race`, o `kind` `long_run`): nunca se recoloca;
   la progresión sigue la semana siguiente.
2. Candidatos: días de la misma semana (lunes-domingo), en orden, posteriores a hoy y al día
   perdido, excepto el sábado (`REST_WEEKDAY = 5`).
3. Si la sesión perdida es una carrera:
   - el día no puede tener ya una carrera;
   - si es dura (`quality`, `long`, `race`): ni el día anterior ni el siguiente pueden tener una
     sesión dura, ni el anterior pierna `heavy`; y el propio día no puede tener pierna `heavy`.
4. Si no es carrera:
   - el día no puede tener ya una sesión del mismo tipo;
   - si es pierna `heavy`: ni ese día ni el siguiente pueden tener una sesión dura.
5. Hora (`_slot`): la mayor entre el inicio de la franja y el fin de las sesiones de ese día; la
   sesión tiene que terminar dentro de la franja con su duración original.
6. Se elige el primer día que cumpla todo. Si ninguno, se descarta: nunca se compensa alargando
   otra sesión.

No hace falta comprobar el máximo semanal de carreras: mover no suma.

### Constantes

| Nombre | Valor | Significado |
|---|---|---|
| `REST_WEEKDAY` | `5` | sábado, descanso real |
| `HARD` (`domain/types.py`) | `{"quality", "long", "race"}` | intensidades duras |

### Fuentes

Regla propia.

### Tests

`tests/test_replan.py` (unitarios): una calidad movida nunca queda junto a otro día duro ni tras
pierna pesada; un rodaje movido evita el sábado y los días con carrera; la pierna pesada nunca cae
antes de un día duro; nunca se mueve al pasado ni a otra semana; sin hueco se descarta; la larga
nunca se mueve. Más integración (motivo guardado, revisión sin IA, regeneración determinista).

---

## weight.py — Tendencia del peso

### Fórmulas

Media móvil, `weight.moving_average(entries, window_days=7)`: media de las pesadas de los últimos
7 días naturales (incluido el día), 2 decimales. Se mantiene para el gráfico.

Tendencia EMA, `weight.ema(entries, alpha=0.1)`, por día de calendario desde la primera pesada
hasta la última:

```
tendencia_0 = primera pesada
hueco       = max(1, días desde la pesada anterior)
α_efectivo  = 1 − (1 − α)^hueco
tendencia   = tendencia + α_efectivo × (pesada − tendencia)
```

Los días sin pesada heredan la tendencia anterior. Valores con 3 decimales. `alpha` fuera de
(0, 1] lanza `ValueError`. Es el peso que usa el motor (TDEE adaptativo y ritmos semanales).

Ritmo semanal, `weight.weekly_rate(points, lookback_days=21)`: regresión lineal de las pesadas
crudas de los últimos 21 días; hace falta un mínimo de 4 pesadas en 10 días o más.
`ritmo = −pendiente × 7`, 2 decimales, positivo = bajando.

Ritmos por semana, `weight.weekly_rates(trend, end, weeks=2)`: para cada semana `w` (0 = la más
reciente), `tendencia[end − 7(w+1)] − tendencia[end − 7w]`, 2 decimales; `None` si falta alguno
de los dos días. Alimentan `nutrition` (demasiado rápido) y `deviations`.

Proyección, `weight.project(entries, on, target_kg=None, lookback_days=28)`: regresión de los
últimos 28 días (mínimo 4 pesadas en 10 días o más):

```
kg(on)   = intercepto + pendiente × días(on − primera)
horizonte = max(0, días(on − última pesada))
semibanda = 1,96 × √((error_estándar_pendiente × horizonte)² + desviación_residual²)
banda    = kg ± semibanda       (redondeo a 0,1)
```

Fecha de llegada al objetivo: donde la recta corta `target_kg`, redondeando el día hacia arriba,
solo si no cae antes de la última pesada. La regresión (`_regression`) necesita 3 puntos y
varianza en x > 0.

### Constantes

| Nombre | Valor | Significado |
|---|---|---|
| `DEFAULT_ALPHA` | `0.1` | α diario de la EMA |
| `window_days` | `7` | ventana de la media móvil |
| `lookback_days` (`weekly_rate`) | `21` | ventana del ritmo semanal |
| `lookback_days` (`project`) | `28` | ventana de la proyección |
| mínimo de datos | 4 pesadas en ≥ 10 días | para ritmo y proyección |
| `1.96` | — | z de la banda del 95 % |

### Fuentes

- EMA con α = 0,1: "The Hacker's Diet" (J. Walker). Huecos tratados como (1 − α)^días.
- Banda del 95 %: error estándar de la pendiente × días + dispersión residual (regresión lineal
  por mínimos cuadrados).
- Ventanas de 21 y 28 días y mínimos de datos: regla propia.

### Tests

`tests/test_engine_nutrition.py`: EMA constante con huecos y valores exactos con α = 0,1; con
Hypothesis, la EMA queda siempre dentro del rango de las pesadas; ritmos semanales y proyección
sobre una serie lineal de 0,49 kg/semana (incluida la fecha de llegada); la banda crece con el
horizonte. `tests/test_weight_workouts.py`: media móvil de 7 días naturales con huecos y
`weekly_rate`.

---

## compliance.py — Checklist diaria y rachas

### Estado de cada ítem, `compliance.day_compliance`

- Ítem con `active_until` anterior al día: no aplica.
- Marcado a mano: manda siempre (`source="manual"`).
- Si no, `compliance.auto_status` según el tipo:

| Tipo | Hecho | No hecho | Pendiente |
|---|---|---|---|
| `training` | 0 sesiones planificadas (descanso), o hechas ≥ planificadas, o algún entreno registrado | día pasado sin cumplir | hoy sin cumplir |
| `kcal` | kcal entre objetivo × 0,85 y objetivo + 100 | kcal > objetivo + 100 (también hoy); o día pasado por debajo de objetivo × 0,85 | sin comidas o sin objetivo; o hoy por debajo |
| `protein` | proteína ≥ objetivo × 0,9 | día pasado por debajo | sin comidas o sin objetivo; o hoy por debajo |
| `sleep`, `alcohol`, `manual` | solo a mano | solo a mano | si no se marca |

### Puntuación

```
puntuación = round(100 × Σ peso(hechos) / Σ peso(ítems que aplican))     0 si no hay pesos
día cumplido = hay ítems y puntuación ≥ 80
```

Lo pendiente cuenta como no hecho. Cada ítem usa su `weight` o, si es `None`, el de su tipo.

Rachas: `compliance.streak` cuenta días cumplidos seguidos terminando hoy, o ayer si hoy aún no
está cumplido. `compliance.item_streak` hace lo mismo con un ítem concreto.

### Constantes

| Nombre | Valor | Significado |
|---|---|---|
| `DAY_DONE_THRESHOLD` | `0.8` | puntuación mínima de día cumplido (× 100) |
| `DEFAULT_WEIGHTS[training]` | `3.0` | peso del entreno |
| `DEFAULT_WEIGHTS[kcal]` | `2.0` | peso de kcal |
| `DEFAULT_WEIGHTS[protein]` | `2.0` | peso de proteína |
| `DEFAULT_WEIGHTS[sleep]` | `2.0` | peso del sueño |
| `DEFAULT_WEIGHTS[alcohol]` | `1.0` | peso del alcohol |
| `DEFAULT_WEIGHTS[manual]` | `1.0` | peso de ítems manuales (y de tipos sin peso) |
| `KCAL_LOW_FACTOR` | `0.85` | por debajo de objetivo × 0,85 no cumple ("nada de extremos") |
| `KCAL_HIGH_MARGIN` | `100` | margen por encima del objetivo |
| `PROTEIN_OK_FACTOR` | `0.9` | proteína suficiente desde el 90 % del objetivo |

### Fuentes

Regla propia. Comer muy por debajo del objetivo tampoco cuenta como cumplir.

### Tests

`tests/test_engine_deviations.py`: puntuación ponderada (ejemplo 3 + 2 + 1 + 2 = 8, hechos 4 →
50), el peso propio de un ítem manda sobre el del tipo y, con Hypothesis, la puntuación queda en
0-100 y "día cumplido" equivale a puntuación ≥ 80. `tests/test_compliance.py`: reglas de cada
tipo automático, manual sobre automático, `active_until` y rachas.

---

## deviations.py — Reglas de desviación

`deviations.evaluate(inp)` aplica cada regla de `RULES` a un resumen de los últimos días
(`DeviationInputs`, que construye `services/deviations.py`) y devuelve las activas ordenadas por
severidad (`alert`, `warn`, `info`). Los mensajes son plantillas con las cifras del motor.

Ventana de `N` días: días con `0 < (hoy − día) ≤ N`; hoy no cuenta.

| Regla | Severidad | Ventana | Umbral | Condición |
|---|---|---|---|---|
| `protein_low` | `warn` | 7 | 3 | días con comidas registradas, objetivo y proteína < objetivo × 0,9; al menos 3 |
| `loss_rate` | `alert` / `warn` | 14 (2 semanas) | 2 | las 2 últimas semanas existen y todas > 0,75 kg/semana (`alert`) o todas < 0,2 (`warn`, incluye ganar peso) |
| `runs_missed` | `warn` | 7 | 2 | suma de carreras no hechas ≥ 2 |
| `sleep_low` | `warn` | 7 | 3 | días con el ítem de sueño marcado como no cumplido ≥ 3 |
| `alcohol` | `info` | 7 | 1 | días con alcohol estando activo el ítem "0 alcohol" ≥ 1 |

En `loss_rate` el umbral es el número de semanas: si falta alguna (`None`), no salta.

### Constantes

| Nombre | Valor | Significado |
|---|---|---|
| `PROTEIN_OK` | `0.9` | mismo criterio que el ítem automático de proteína |
| `LOSS_BAND` | `(0.2, 0.75)` | kg/semana: por debajo, estancado; por encima, demasiado rápido |
| `RULES` | ver tabla | reglas activas |
| `SEVERITY_ORDER` | `alert 0, warn 1, info 2` | orden de salida |

### Fuentes

Regla propia. El 0,75 coincide con `max_loss_kg_week` de `nutrition`. No hay
registro de horas de sueño: se usa el ítem de la checklist.

### Tests

`tests/test_engine_deviations.py` (unitarios): sin datos no hay desviaciones; proteína necesita 3
de 7 y solo cuenta días con comidas; ritmo de pérdida en los dos sentidos y sin salto si falta
una semana; carreras perdidas fuera de la ventana no cuentan; el alcohol solo cuenta en periodo
de "0 alcohol"; orden por severidad.

---

## food.py — Emparejado de comidas con la BD de alimentos

Convierte texto libre ("media barra de pan y 2 cucharadas de aceite") en alimentos de la BD local
con su ración. Lo que no se reconoce se devuelve en `unmatched` para que lo estime el LLM; las
kcal de lo reconocido salen de la BD, no del LLM.

### Pipeline, `food.parse(text, index)`

1. `food.normalize`: minúsculas, sin tildes; fuera lo que va entre paréntesis; `1,5` → `1.5`;
   `200g` → `200 g`; fuera signos salvo `.` decimal, `+` y `,` (que quedan como tokens).
   `food.tokens` aplica además `stem`: quita la `s` final a palabras de más de 3 letras que no
   acaben en `ss`.
2. Índice (`food.build_index`): nombre y alias de cada alimento, tokenizados, ordenados por
   longitud descendente; a igual longitud, los personales primero; después por `id`.
3. Para cada alias, del más largo al más corto, se buscan apariciones sin solaparse con lo ya
   emparejado. Si el token anterior es `sin`, se consume y no cuenta ("café sin azúcar").
4. Cantidad (`_quantity_before`), leyendo hacia atrás: salta un `de`; consume recipientes
   (`CONTAINERS`) con su `de`; si hay `número + g/ml`, son gramos; si hay un número (cifra
   0 < v < 5000 o palabra de `NUMBER_WORDS`), es la cantidad. "un par" = 2. Sin número, 1.
5. Factor de raciones (`_factor`), redondeado a 2 decimales:

```
gramos:                 factor = gramos / portion_g   (si el alimento no tiene portion_g: factor = 1, una ración)
número explícito en la misma unidad que la ración ("16 piezas" con ración "8 piezas"):
                        factor = número / unidades_de_la_ración
resto:                  factor = número
```

   "un/una/unos/unas" no son explícitos: significan una ración, no una unidad.
6. Lo que queda sin emparejar se corta en segmentos por conectores (`CONNECTORS`) y por lo ya
   emparejado; se quitan stopwords y números, y se descartan segmentos sin ninguna palabra de más
   de 2 letras. Cada segmento se compara (sin recipientes) con todos los alias por
   `difflib.SequenceMatcher.ratio`; si el mejor ≥ 0,86, entra como aproximado con factor 1; si
   no, va a `unmatched`.
7. Menú: si hay algún alimento que no sea de categoría `menu`, se quitan los de categoría `menu`
   ("menú del día: A, B y C" cuenta los platos; el menú genérico solo si no se dicen).

Resultados: kcal por alimento = `round(kcal_ración × factor)`; proteína con 1 decimal. Una comida
está completa si tiene alimentos y nada en `unmatched`. `food.cache_key` = tokens unidos por
espacios.

Confianza (`MealParse.confidence`), media ponderada por kcal (mínimo 1 por alimento), 2 decimales:

| Origen | Confianza |
|---|---|
| alimento personal | 0,95 |
| BD, coincidencia exacta | 0,8 |
| coincidencia aproximada | 0,65 |

### Constantes

| Nombre | Valor | Significado |
|---|---|---|
| `FUZZY_MIN` | `0.86` | similitud mínima para la coincidencia aproximada |
| `MENU` | `"menu"` | categoría de los menús genéricos |
| `NUMBER_WORDS` | un/una/uno/unos/unas = 1; dos…diez = 2-10; media/medio = 0,5; par/doble = 2 | números en palabras |
| `VAGUE` | `{"un", "una", "uno", "unos", "unas"}` | cantidades no explícitas |
| `GRAM_UNITS` | `{"g", "gr", "grs", "gramo", "gramos", "ml"}` | unidades de peso o volumen |
| `CONTAINERS` | 26 palabras (plato, racion, vaso, taza, cucharada, lata, filete, …) | recipientes que no cambian el alimento |
| `CONNECTORS` | `{"y", "con", "mas", "luego", "tambien", "e", "+", ","}` | separadores de segmentos |
| `STOPWORDS` | ver código | palabras que no cuentan en lo no emparejado |

### Fuentes

Regla propia. Valores nutricionales de `src/kairos/data/foods_es.csv`, todos `source=estimate`
(valores de referencia habituales por ración, pendientes de revisar contra BEDCA/USDA).

### Tests (Hypothesis)

`tests/test_engine_food.py`: con Hypothesis (texto arbitrario de hasta 200 caracteres), `parse`
nunca falla, el total de kcal es la suma de los alimentos y la confianza está en [0, 1]. Además:
la BD semilla tiene suficientes alimentos y ningún alias duplicado; normalización; el alias más
largo gana; cantidades ("media", "200 g", "un par", "1,5 platos"); "sin" niega; erratas por
aproximación y desconocidos a `unmatched`; el personal gana al común; comidas de referencia en
rango de kcal; conteo en la misma unidad que la ración; menú de hamburguesa sin doble conteo.

---

## workouts.py — Entrenos en texto libre

`workouts.parse_workout(text)` extrae tipo, minutos y km de frases como "6 km suaves" o "fuerza
pierna 45 min". El texto se pasa a minúsculas y sin tildes.

- Km: número (con `.` o `,`) seguido de `km`, `k`, `kms`, `kilómetros` o `kilometros`.
- Minutos: número seguido de `min`, `mins`, `minutos`, `m` (palabra suelta) o `'`. Si no hay,
  horas: `1,5 h` → 90; `1h 20` → 80 (`int(horas × 60) + minutos`).
- Tipo, en este orden:
  1. hay km o alguna palabra de `_RUN_WORDS` → carrera; `long_run` si km ≥ 12 o el texto
     contiene "larga" o "tirada"; si no, `run`;
  2. alguna palabra de `_STRENGTH_WORDS` → `strength`;
  3. alguna de `_MOBILITY_WORDS` → `mobility`;
  4. si no, `other`.

Las palabras se buscan como subcadenas del texto. `workouts.same_family(a, b)`: mismo tipo, o
los dos son carrera (`run` / `long_run`).

### Constantes

| Nombre | Valor | Significado |
|---|---|---|
| `_RUN_WORDS` | correr, carrera, rodaje, run, trote, series, tempo, fartlek, tirada, suaves, suave, corrido | carrera |
| `_STRENGTH_WORDS` | fuerza, pecho, triceps, hombro, espalda, biceps, pierna, gym, gimnasio, pesas, core, dominadas, sentadilla, torso, pull, push, legs | fuerza |
| `_MOBILITY_WORDS` | movilidad, yoga, estiramientos, sauna, pilates, foam | movilidad |
| umbral de larga | `distance >= 12` | km a partir de los que una carrera es `long_run` |

### Fuentes

Regla propia.

### Tests

`tests/test_weight_workouts.py`: casos parametrizados de texto → (tipo, minutos, km). Sin
Hypothesis.

---

## Cómo cambiar una constante

1. Dónde viven:
   - Nutrición: `NutritionConfig` en `engine/nutrition.py` (y `QUALITY_KEYWORDS`).
   - Gasto: constantes de módulo en `engine/energy.py`.
   - Entreno: `TrainingConfig` en `engine/training.py`; fechas en `engine/calendar.py`.
   - Ritmos: `ZONES` y `DETRAIN_*` en `engine/paces.py`; VDOT por defecto en `engine/planner.py`.
   - Límites duros: constantes de módulo en `engine/guardrails.py`.
   - Puntuación: `DEFAULT_WEIGHTS` y factores en `engine/compliance.py` (el peso de cada ítem se
     cambia también por ítem, columna `checklistitem.weight`).
   - Desviaciones: `RULES`, `PROTEIN_OK`, `LOSS_BAND` en `engine/deviations.py`.
   - Peso: `DEFAULT_ALPHA` y ventanas en `engine/weight.py`.
   - Comida: `FUZZY_MIN` y listas de palabras en `engine/food.py`.
   - Fuera del motor: ventana y mínimos de "día registrado" del TDEE adaptativo en
     `services/state.py`.
2. Actualiza la tabla de este documento y, si es una decisión, añade un ADR en docs/adr/.
3. Pasa los tests del motor:

   ```
   uv run pytest tests/test_engine_*.py
   ```

   y, si tocas guardrails, compliance, replan, peso o entrenos registrados, también
   `tests/test_guardrails.py`, `tests/test_compliance.py`, `tests/test_replan.py`,
   `tests/test_weight_workouts.py` y `tests/test_no_compensation.py`.
4. Golden: cualquier cambio en `training`, `paces` o `calendar` que cambie el plan rompe
   `test_golden_plan`. Si el cambio es intencionado, regenera el fichero y revisa el diff en el PR:

   ```
   UPDATE_GOLDEN=1 uv run pytest tests/test_engine_training.py
   ```

   (En PowerShell: `$env:UPDATE_GOLDEN = '1'; uv run pytest tests/test_engine_training.py` y
   después `Remove-Item Env:UPDATE_GOLDEN`.) Si `tests/golden/plan_vdot38.json` no existe, el test
   lo crea en la primera ejecución.
