# ADR 0002: La IA redacta y estima; el motor decide

- Estado: aceptado (v2, 2026-12-03)

## Contexto
En la v1 un agente (Coach) proponía el plan de cada día y otros escribían textos con cifras. Dos
problemas: los números del texto no siempre cuadraban con los de la pantalla, y el plan cambiaba
de un día para otro sin una regla que lo explicase. Además la IA corre con `claude -p` en el PC de
casa: puede tardar, fallar o no estar.

## Decisión
1. **Todo número sale del motor** (`engine/`, ver ADR 0001). La IA no calcula energía, ritmos,
   puntuaciones ni cambios de plan. El Coach se elimina.
2. **Tres agentes con salida JSON validada** (`ai/schemas.py`, Pydantic):
   - **FoodEstimator**: solo para lo que la BD de alimentos no reconoce. Su confianza se limita a
     0,75 y la cifra se marca «IA · estimado» en la interfaz. Corregirla crea un alimento personal:
     la próxima vez sale de la BD.
   - **Redactor de la revisión**: recibe los hechos del día en JSON y devuelve frases.
   - **Strategist**: lectura semanal; propone, no cambia el plan.
3. **Guard de textos** (`ai/guard.py`): un texto con una cifra que no esté en los hechos que
   recibió, con una palabra de la lista prohibida o con emojis se rechaza. Con un reintento
   (`MAX_ATTEMPTS = 2`) y, si vuelve a fallar, plantilla.
4. **Una sola interfaz**: `LLMClient` (`status`, `complete_json`). Hoy `ClaudeCodeCLIClient`
   (suscripción, sin API keys) y `DisabledLLMClient`. Como mucho 2 llamadas a la vez y timeout por
   llamada. Cada llamada deja un `AgentRun` con entrada resumida, salida, intentos, duración y coste.
5. **Sin IA la app funciona igual**: plantillas para los textos y comidas sin estimar con una nota
   de qué falta. `/api/health` no se degrada por la IA.
6. **Evals** (`kairos eval food|writer`) con casos fijos: rango de kcal y proteína de comidas
   reales, y ausencia de cifras inventadas y palabras prohibidas en el redactor.

## Consecuencias
- Las cifras de la pantalla, los emails y los textos coinciden siempre.
- El plan solo cambia por reglas con nombre (`engine/replan.py`), que se pueden explicar y testear.
- Los textos son más sobrios: el redactor no puede adornar con números «redondos».
- Cambiar de proveedor (Bedrock en AWS, ver `docs/AWS.md`) es escribir otra clase de `LLMClient`.
