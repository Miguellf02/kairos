# ADR 0001: Motor determinista primero

- Estado: aceptado (v2, 2026-12-03)

## Contexto
En la v1, el Coach (un LLM) decidía las kcal y la proteína de cada día dentro de una banda, y el
DailyReviewer redactaba con cifras que él mismo calculaba. Funcionaba, pero los números no eran
reproducibles ni se podían testear, y cada día había llamadas al LLM.

## Decisión
- Todo lo que se pueda calcular se calcula en `kairos/engine/`, con funciones puras, sin BD ni red.
- La IA solo entiende texto libre (comidas) y redacta (revisión nocturna, Strategist). Nunca
  produce un número que se muestre: los cita del JSON del motor, y una validación lo comprueba.
- Cada fórmula lleva su fuente en el docstring y en `docs/ENGINE.md`. Los guardrails se cubren con
  tests de propiedades (Hypothesis).

## Consecuencias
- Los objetivos de cada día son reproducibles y salen igual con o sin IA.
- Hay menos llamadas al LLM y la app funciona entera con la IA apagada.
- Perder el "criterio" del LLM al ajustar el plan se compensa con reglas explícitas. Las reglas
  nuevas se añaden al motor con su test.
