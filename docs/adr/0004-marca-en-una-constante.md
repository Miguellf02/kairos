# ADR 0004: La marca vive en una constante

- Estado: aceptado (v2, 2026-12-03)

## Contexto
"Kairos" es un nombre en clave. Otras apps de fitness y hábitos ya lo usan, así que si esto se
publica cambiará de nombre.

## Decisión
- Backend: `src/kairos/brand.py` (`BRAND`). Frontend: `web/src/brand.ts`. Logo e iconos se generan
  desde `brand/mark.svg` con `scripts/make_brand.py`.
- El nombre del paquete Python (`kairos`) no se considera marca: cambiarlo es un refactor aparte.

## Consecuencias
Para cambiar de marca hay que editar dos archivos y el SVG del símbolo, y luego ejecutar el script.
