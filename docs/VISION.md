# Visión

Kairos hoy es una herramienta personal que corre en un PC de casa. Esta página describe qué podría
ser como producto y por qué. Nada de esto está construido; la arquitectura solo deja la puerta
abierta (ADR 0003, `docs/AWS.md`, `docs/COMMUNITY.md`).

## El problema

Quien prepara una carrera y a la vez quiere cambiar su composición corporal reparte su día entre
tres o cuatro herramientas que no se hablan:

- una app de entreno que registra lo que hiciste, pero no ajusta lo que toca mañana si comiste
  poco o dormiste mal;
- una app de macros que cuenta calorías sin saber que mañana hay una tirada larga;
- un plan de carrera en PDF o en una plantilla, que no se mueve cuando la semana se tuerce;
- un chatbot al que hay que volver a explicarle todo cada vez, y que da cifras distintas según
  cómo le preguntes.

El coste es la coordinación: decidir cada día qué toca, cuánto comer y qué hacer con lo que salió
mal. Esa coordinación es la que más gente abandona.

## Para quién

Corredores populares con un objetivo fechado (una media, un maratón) que además tienen un
objetivo de peso o de hábitos, un trabajo con horario y poco tiempo para planificar. Gente que ya
registra cosas, pero en sitios distintos.

No es para atletas con entrenador, ni para quien busca una red social deportiva.

## Qué hace mejor

1. **Un solo plan para entreno, comida y hábitos.** La energía del día depende de la sesión del
   día; la sesión depende de la semana del plan; la puntuación junta las dos cosas.
2. **Un plan determinista que se adapta.** Las cifras salen de fórmulas conocidas (VDOT,
   Mifflin-St Jeor, proteína por kilo) y los cambios, de reglas con nombre: una sesión perdida se
   recoloca dentro de su semana sin juntar dos días duros, la tirada larga no se recoloca nunca,
   la energía sube si el peso baja demasiado rápido y los ritmos se rebajan tras semanas sin
   correr. Cada cambio sale con su motivo, y el mismo dato da el mismo plan.
3. **Un coach que te conoce sin inventar.** La IA lee tu historia y redacta la revisión del día,
   pero no pone números: los recibe del motor y un validador rechaza cualquier cifra que no venga
   de ahí. Sin IA, la app sigue funcionando.
4. **Dos momentos al día.** Por la mañana, lo que toca. Por la noche, cómo fue y qué cambia. No hay
   que abrir la app para saber qué hacer.

## Riesgos

- **Mercado saturado.** Hay muchas apps de entreno, de nutrición y de hábitos, con mucho dinero
  detrás. La apuesta es la integración y la honestidad de las cifras, y eso cuesta explicarlo en
  una captura de tienda.
- **Datos de salud.** Peso, comidas y entrenos son datos sensibles (categoría especial en el
  RGPD si se tratan como datos de salud). Un producto necesita base legal clara, cifrado,
  exportación y borrado reales, y no puede depender de vender datos.
- **Ubicación.** Una capa de comunidad que empareja por cercanía expone a la gente si se hace mal.
  Ver `docs/COMMUNITY.md`: ciudad como máximo, nunca coordenadas, opt-in.
- **Arranque en frío de la comunidad.** Emparejar por carrera y ciudad solo funciona con
  densidad. Sin masa crítica en una ciudad, la comunidad está vacía, y una comunidad vacía es
  peor que ninguna. Por eso el producto tiene que valer solo, sin comunidad.
- **Coste de la IA.** Cada revisión es una llamada a un modelo. El diseño (IA solo para redactar
  y para comidas que la BD no conoce) lo contiene, pero hay que medirlo por usuario activo.
- **Responsabilidad.** Un plan de entreno y de comida puede hacer daño si ignora una lesión o un
  trastorno alimentario. Los guardrails del motor (rampas de volumen, mínimos de energía,
  ritmos de pérdida de peso) son el punto de partida, no la solución completa.

## Qué haría falta para el siguiente paso

Cuentas (ADR 0003 ya deja el esquema listo), despliegue gestionado (`docs/AWS.md`), un onboarding
que funcione sin ayuda y una prueba con un grupo pequeño de corredores con la misma carrera
objetivo antes de construir nada de comunidad.
