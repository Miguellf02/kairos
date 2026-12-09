# Diseño

El sistema visual de Kairos: tokens, tipografía, componentes, ilustraciones y la lista anti AI-slop.
Referencia de estilo: Vercel / Geist. Oscuro primero, negro casi puro, grises neutros, un único
acento, bordes de 1 px, radios pequeños y casi sin sombras.

Fuente de verdad: `web/src/index.css` (tokens), `web/src/brand.ts` y `src/kairos/brand.py`
(marca), `web/src/components/ui/` (componentes) y `web/src/art/` (ilustraciones).

## Marca

- **Nombre**: Kairos (nombre en clave, ver ADR 0004). Vive solo en `brand.ts` y `brand.py`; un
  test comprueba que coinciden y que no aparece escrito a mano en otro sitio.
- **Tagline**: «Hoy toca.»
- **Símbolo**: dos curvas de nivel que se cierran hacia una cima (el anillo interior, desplazado
  arriba a la derecha hasta casi tocar el exterior), y en la cima un punto (el momento). Mismo
  lenguaje que `<Contours/>`. Un solo dibujo de 16 a 512 px. Monocromo en favicon, iconos y emails; dentro de la app el punto va en ámbar.
  Geometría en `web/src/art/mark.ts`; SVG en `docs/brand/`.
- **Wordmark**: «kairos» en minúsculas, Geist 600, tracking −0,045 em.
- **Generación**: `node web/scripts/brand.ts` produce favicon SVG e ICO, iconos PWA (192, 512,
  maskable), apple-touch-icon, splash, los SVG de `docs/brand/` y los PNG de los emails.

## Color

| Token | Valor | Uso |
|---|---|---|
| `background` | `#0a0a0a` | fondo de la app |
| `card` | `#111111` | tarjetas y secciones |
| `muted` | `#1a1a1a` | fondos secundarios, esqueletos, pestaña activa |
| `border` | `#262626` | bordes de 1 px |
| `input` | `#2e2e2e` | borde de campos |
| `foreground` | `#ededed` | texto principal |
| `muted-foreground` | `#a1a1a1` | texto secundario |
| `subtle` | `#8f8f8f` | notas pequeñas; AA sobre `#0a0a0a` y `#111` |
| `accent` / `ring` | `#e8a33d` | ámbar: hoy, desviaciones, muesca de 80, foco |
| `good` | `#46a758` | hecho |
| `bad` | `#e5484d` | no hecho, errores |
| `warn` | `#e8a33d` | avisos (el mismo ámbar, para no sumar colores) |
| `event` | `#12a594` | eventos del calendario |
| `goal` | `#d4d4d4` | fechas de objetivos |

Reglas:

- **Un solo color de marca.** El ámbar marca lo que importa ahora; si todo es ámbar, nada lo es.
- Verde y rojo significan hecho y no hecho, nunca decoración.
- Las sesiones del calendario son neutras (borde y fondo grises); el color queda para estados.
- Gráficos: serie principal `#338ced` (azul validado para datos sobre fondo oscuro), fuerza
  `#e76624`, otros `#00a888`, MMA `#d28e05` (4.º de la paleta oscura validada; en la pila va junto a otros, nunca junto a fuerza), rejilla `#1f1f1f`, ejes `#737373`. El azul solo aparece en datos.
- Contraste mínimo WCAG AA en todo el texto. axe lo comprueba en CI en todas las pantallas.

## Tipografía

Geist Sans para texto y Geist Mono para cifras de tabla, ritmos y etiquetas técnicas. Las cifras
llevan `tabular-nums` (clase `.tabular`) para que no bailen al cambiar.

| Token | Tamaño / interlineado | Uso |
|---|---|---|
| `text-caption` | 12 / 16 px | etiquetas, notas, metadatos |
| `text-body` | 14 / 22 px | texto por defecto |
| `text-lead` | 16 / 24 px | entradillas, cifras secundarias |
| `text-title` | 20 / 28 px | títulos de página y de sección, cifras de `Stat` |
| `text-display` | 36 / 40 px | la puntuación del día, el peso, indicadores de Progreso |
| `text-hero` | 56 px / 1 | reservado (sin uso todavía) |

Los títulos grandes llevan tracking negativo (−0,02 em a −0,04 em). Números con coma decimal y
sin separador de miles en cuatro cifras (2250 kcal), como dicta `es-ES`.

## Forma y movimiento

- Radios (v2.3): 5, 8 y 14 px (`sm`, `md`, `lg`). Tarjetas táctiles como en las apps de
  entreno; los checks son círculos.
- Bordes de 1 px; sin sombras salvo la de los diálogos.
- **Movimiento** (v2.1, `web/src/index.css`). Corto, con salida suave y sin rebotes; nada
  pasa de 300 ms salvo las hojas que suben desde abajo.
  - Curvas: `--ease-out` `cubic-bezier(0.23, 1, 0.32, 1)` para entrar y salir;
    `--ease-drawer` `cubic-bezier(0.32, 0.72, 0, 1)` para hojas. Nunca `ease-in`.
  - Cambio de pantalla: View Transitions nativas (`<ViewTransition default="page">` de React
    19.3 alrededor de las rutas). La pantalla que se va se apaga en 120 ms; la nueva entra en
    260 ms con 6 px de subida. Sin librerías de animación.
  - Cambio de día en Hoy (flechas, semana, «Ver día» o deslizar el dedo): se pide el día nuevo
    antes de navegar y el día entero se desliza, hacia la izquierda al ir a mañana y al revés al
    volver (`addTransitionType('day-next' | 'day-prev')`). Las barras de navegación tienen su
    propio `view-transition-name` y no se mueven.
  - Tarjetas que llegan tras el esqueleto: fundido con 4 px de subida (`.animate-enter`).
  - Diálogos: hoja desde abajo en móvil (360 ms), escala 0,96 → 1 en escritorio (200 ms).
    La salida es más corta que la entrada.
  - Botones: `scale(0.97)` al pulsar. Marcas de la checklist: el icono entra de 0,6 a 1.
  - Solo `transform` y `opacity` (las barras de progreso animan el ancho, 700 ms).
  - `prefers-reduced-motion`: sin desplazamientos ni escalas, solo fundidos cortos.
- Foco visible: contorno ámbar de 2 px con separación de 2 px en todo elemento enfocable.

## Hoy (v2.3)

De arriba abajo: fecha, franja de la semana (punto verde hecho, rojo sin hacer, ámbar a
medias, hueco pendiente), tres anillos, entrenos del día (planificados y registrados), comida
(«Quedan X kcal» y barra de proteína), hábitos. Avisos, peso, agenda, mañana y objetivos, después.
Patrones copiados de Runna, Garmin Connect, Whoop, Apple Fitness, MacroFactor y Streaks.

## Componentes

`web/src/components/ui/`:

- **Button**: `default` (claro sobre oscuro, la acción principal), `secondary`, `outline`, `ghost`,
  `destructive`, `link`; tamaños `sm` (32 px), `default` (36 px), `lg` (40 px), `icon`. Un botón
  solo con icono lleva siempre `aria-label`.
- **Field** + **Input** / **Select** / **Textarea**: la etiqueta envuelve el control (se asocia
  sola) y admite una pista debajo. Campos de 36 px.
- **Card**, **Badge** (`default`, `good`, `warn`, `bad`, `accent`), **Tabs** (Radix), **Dialog** (Radix),
  **Switch**, **Progress**, **Skeleton**.
- **page.tsx**, las piezas de página:
  - `PageHeader`: antetítulo, título, subtítulo, acciones y arte opcional (`grid` o `contours`)
    con una máscara radial para que no haya bordes duros;
  - `Section`: tarjeta con título y descripción, enlazable por `id`;
  - `Stat`: etiqueta, cifra, unidad y pista;
  - `EmptyState`, `ErrorState` (con reintento), `PageSkeleton`;
  - `SourceTag`: de dónde sale una cifra de comida («BD · estimado», «Tuyo», «IA · estimado»);
  - `ScoreMeter`: la puntuación 0-100 con una muesca ámbar en 80 (día hecho), `role="meter"`;
  - `ChartEmpty`: hueco vacío de un gráfico.
- **Shell** (v2.3): barra lateral en escritorio con el botón «Registrar» arriba; en móvil, barra
  inferior con Hoy, Plan, «+» (centro, ámbar), Progreso y «Más» (Nutrición, Objetivos, Futuro,
  Comunidad, Ajustes). Enlace para saltar al contenido.
- **QuickAdd**: la hoja del «+». Comida, peso o entreno libre en un campo; al guardar avisa con el
  evento `kairos:logged` y Hoy se recarga.
- **SessionCard**: sesión con franja del color de su tipo, icono, hora, título, datos y un check
  redondo de 44 px a la derecha. Un toque la marca hecha (con «Deshacer»); tocar la tarjeta abre la
  descripción. Pasada y sin marcar: etiqueta roja.
- **Checklist**: filas enteras de un toque (48 px), círculo a la izquierda, «auto» y racha («5d»)
  a la derecha.
- **Ring**: anillo de progreso; Hoy enseña tres (Entreno, Hábitos, Proteína).

Patrones:

- Mientras algo carga, un esqueleto con la altura del contenido final (no saltos al llegar los
  datos).
- Un error se enseña donde ocurre, con un botón de reintento; el resto de la página sigue.
- Las acciones de escritura se aplican al momento en pantalla y se deshacen si el servidor falla.

## Ilustraciones

Generadas en código (SVG), nunca imágenes de IA, fotos ni 3D. Cada una tiene una semilla
determinista (por defecto, la fecha), así que cambian un poco cada día y nunca al recargar.

| Componente | Qué es | Dónde |
|---|---|---|
| `<GridGlow/>` | rejilla fina con un punto de luz en un cruce | login, onboarding, cabeceras de página (`art="grid"`) |
| `<Contours/>` | curvas de nivel, guiño al running | cabeceras de página (`art="contours"`), cabecera de los emails |
| `<Pulse/>` | una línea en calma con un único latido | panel de la semana en Plan |
| `<Logo/>`, `<Mark/>` | wordmark y símbolo | Shell, login, onboarding |

Todas son decorativas (`aria-hidden`), usan `currentColor` y se dibujan en gris; como mucho un
punto en ámbar. Con moderación: cabeceras, estados vacíos, onboarding y emails.

## Texto

- Español, de tú a tú, corto. Como hablaría un entrenador que te conoce.
- **Poco texto** (v2.1): sin descripciones que expliquen la tarjeta, sin pistas en los campos
  que el propio campo ya deja claras, sin explicar el motor en la interfaz (eso va en
  `docs/`). Lo que se usa poco va plegado («Horario y notas», «Llamadas a la IA», opciones de
  cada ítem de la checklist). Las descripciones de las sesiones, en dos líneas; el resto al tocar.
- Cifras concretas antes que adjetivos: «6 km suaves a 5:40» y no «un rodaje cómodo».
- La IA no se anuncia. Donde hace falta transparencia, una nota pequeña en gris («IA ·
  estimado», «redactada con IA · cifras verificadas»).
- Los asuntos de los emails informan: «Hoy toca: Rodaje suave a las 07:45», «Revisión del día:
  72/100, día hecho».

## Lista anti AI-slop

Prohibido en la interfaz, los emails y los textos de la IA:

- Emojis decorativos, el icono de destellos y cualquier «sparkles» para representar la IA.
- Gradientes morado-azul genéricos, glassmorphism exagerado y blobs.
- Las palabras: «desbloquea», «eleva», «potencia», «viaje», «sin fisuras», «revoluciona»,
  «mágico», «impulsado por IA», «tu mejor versión».
- Ilustraciones de personas generadas, fotos de stock y mockups 3D.
- Frases de relleno motivacional.
- Usuarios o datos inventados en la interfaz.

Cómo se hace cumplir:

- `BANNED_PATTERNS` en `src/kairos/brand.py` (con variantes: «eleva», «elevar», «potencia»…).
- `ai/guard.py` rechaza textos de la IA con palabras prohibidas, emojis o cifras que no estén en los
  datos que recibió.
- `tests/test_brand.py` recorre la UI (`web/src`), las plantillas de email y la BD de alimentos
  buscando palabras prohibidas, emojis y el nombre de la v1.
- Revisión manual de todos los textos al cerrar cada versión.
