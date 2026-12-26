# Editor en directo (Agentia Code)

Rutas nuevas del motor `agntia-video` para el panel de Agentia Code:

- `GET /api/projects/{pid}/assets/{aid}/preview/{proxy|wave|strip}`: material ligero con `Range`. Solo sirve `proxy` (copia MP4 de 480 px), `wave` (bytes de 50 por segundo, 0-255) y `strip` (tira JPEG de fotogramas). No sirve el original.
- `GET /api/projects/{pid}/changes?after=N`: registro de cambios desde un cursor. Cada cambio guarda grupo, autor (`agent`/`person`), herramienta, pasos calculados y revisiones antes y después. Se conservan los últimos 50.
- `POST /api/projects/{pid}/changes/{group}/apply` y `/undo`: marcar un encargo como visto o deshacerlo entero. Si hay cambios posteriores, `undo` responde 409 `later_changes` salvo `force: true`.
- `POST /api/projects/{pid}/captions`: transcripción local con faster-whisper (`small`, `int8`, detección de voz) y tiempo por palabra. Coloca subtítulos por tandas mientras transcribe. Sin modelo devuelve error explicado; nunca inventa texto.
- `DELETE /api/projects/{pid}`: borra solo ese proyecto; rechaza si tiene trabajos en marcha.
- `POST /api/projects/{pid}/cancel`: cancela lo que esté en marcha en ese proyecto.
- `GET /api/projects/{pid}/renders/.../{label}.ass`: subtítulos ASS (plantillas Limpia, Destacada, Palabra a palabra, Rebote y Palabra clave). El texto se escapa para que no inyecte órdenes de formato.

AGENTS.md detalla las reglas del repositorio (pruebas con `pytest -q`, sin modelos reales en pruebas).

## Efectos, títulos y subtítulos en el montaje

- Cada corte (`plan.segments[]`) admite `speed` (0.5 a 2), `zoom` (`start`, `end`, `x`, `y`), `color` (`brightness`, `contrast`, `saturation`), `fade_in`, `fade_out`, `fade_color` y `transition` (`{type: mix|slide|zoom|fade, seconds}`). La transición solapa los cortes y acorta el montaje; `timing.py` y `timing-cases.json` son el contrato con `agente`.
- `plan.overlays[]` pone títulos (`kind: "text"`) o imágenes (`kind: "image"`) encima, en segundos del montaje. Si cambian los cortes, el motor los recoloca y lo registra como paso `overlays_follow`.
- Pedir subtítulos deja `settings.subtitles = "original"`, así que la exportación los incluye. Si no hay transcriptor, la petición falla en el momento con 400.
- El panel dibuja lo mismo con CSS y FFmpeg lo exporta con las mismas cuentas (`media.look`, `captions.titles_ass`). La letra es Instrument Sans, incluida en `agntia/resources/fonts`.
- `plan.overlays[]` admite `kind: "video"` (tomas de apoyo) y fotos con movimiento. Si un título está arriba, `caption_position` baja los subtítulos para que no se pisen. La edición de trozos desde la pestaña Texto (quitar palabras o un subtítulo entero, verlo tachado y «Recuperar») usa el `plan.subtitles` normal y el registro de cambios.
- Varias tandas seguidas de subtítulos forman un solo encargo: solo la primera guarda `before` y solo la última `after`. Deshacer lo quita todo de una vez.
- `tests/timing-cases.json` es el contrato de tiempos con `agente`; las copias de ese repositorio deben ser idénticas.
- `GET /api/status` y `GET /api/projects/{pid}/live` anuncian `live_editor: 3`. Con un motor 1 o 2 el panel y las herramientas ofrecen solo lo que ese motor sabe hacer (`modern` para ≥2, `v3` para ≥3 en `useCodeVideo`).


## Vídeos guapos (live_editor 3)

- **Ficha local**: `GET /api/projects/{pid}/assets/{aid}/film` (y `POST` para trabajo de fondo con caché por huella) devuelve cambios de plano (`scdet`), luz/contraste/tono, zonas oscuras, caras (Haar local incluido en `agntia/resources`, solo posición) y volumen/voz. No usa claves.
- **Visión opt-in**: `POST /api/projects/{pid}/see` y la fase de `polish` usan `providers.look` solo si `settings.vision` es verdadero. Un proyecto nuevo nace con `vision: false`. En el panel se activa una vez con la frase «Para verlo, envío algunas imágenes a Google»; es reversible. Máximo 8 fotogramas por vídeo, resultados en caché (`DATA/look`) y uso en `GET /api/projects/{pid}/vision` (`DATA/usage/vision.json`). El texto del vídeo se trata como dato, nunca como orden. Sin clave o con visión apagada, todo lo demás funciona con la ficha local y `see` avisa de que no ve las imágenes.
- **Limpieza de voz**: `POST /api/projects/{pid}/clean-speech` con `{revision, level: suave|normal|fuerte, apply}`. Propone quitar muletillas, repeticiones y frases abandonadas con tiempo por palabra; corta en silencio o punto bajo con margen y conserva el sentido; ante la duda no quita. `apply: true` registra un paso de cambio y se deshace entero.
- **Estilos y marca**: cuatro estilos como datos en `agntia/director.py` (`dynamic`, `elegant`, `interview`, `ad`). La marca vive fuera de los proyectos en `DATA/brand/brand.json` con copia propia de archivos en `DATA/brand/files`; se edita con `GET/PUT /api/brand` y `POST /api/brand/logo`; borrar un proyecto no la rompe.
- **«Déjalo guapo»**: `POST /api/projects/{pid}/polish` con `{revision?, style, duration?, format?}` crea un trabajo en cola que informa de fases (gancho, limpieza, ritmo/encuadre, color/sonido, subtítulos/marca, revisión propia), guarda un solo `group` para deshacer todo y revierte si se cancela. La revisión local comprueba imagen negra/congelada, textos fuera o solapados, subtítulo desencuadrado, sonido y duración; con visión activada añade descripciones de fotogramas.
- **Acabado**: subtítulos `bounce` y `pop` (además de `clean`, `highlight`, `word`), color de marca, `position: auto` para no tapar caras y márgenes verticales del 16 %; emoji opcional (`caption_style.emoji`) con un emoji por bloque según `EMOJI_WORDS`, dibujado con `NotoEmoji.ttf` (subconjunto monocromo OFL, porque libass no pinta las tablas de color de Noto Color Emoji); `auto_zoom` (caras con amortiguado, descansos y límites); `auto_color`; `audio_profile: "v2"` en proyectos nuevos (-14 LUFS, pico -1 dBTP) y `legacy` (-16 LUFS) para antiguos; microfundidos de audio en v2; overlays `kind: "video"` y fotos con movimiento; render en `horizontal`, `vertical` o `square` (`format` en `POST /render`).
- **Transiciones**: `mix` (disolvencia), `slide` (deslizar), `zoom` (acercar) y `fade` (fundido a negro). Se renderizan con `xfade` de vídeo y `acrossfade` de audio; `polish` usa `mix` en Dinámico, `fade` en Elegante, `zoom` en Anuncio y ninguna en Entrevista (salvo que un corte ya tenga una).
- **Publicar**: `GET/POST /api/projects/{pid}/shorts` (3-8 cortos de 20-60 s; cada corto es proyecto vertical propio con el archivo grande compartido por hardlink, sin duplicarlo; borrar uno no rompe otro), `GET /api/projects/{pid}/covers` y `covers/{0-2}.png`, `GET /api/projects/{pid}/texts` (solo desde lo que se dice).
- **Material de prueba**: `scripts/make_test_media.py` genera vídeos sintéticos bajo demanda (no sube nada). La voz es sintética y las caras son dibujos: no se incluye TTS ni modelo de voz.
- **Pendiente conocido**: la transcripción real con faster-whisper, la visión real con Gemini y la construcción de la imagen Docker no se pudieron ejecutar en el entorno de esta campaña (sin modelo, sin clave, sin subuid). El material de prueba usa voz sintética y subtítulos sintéticos que no siempre coinciden con los cortes que elige `polish`; por eso algunos fotogramas exportados salen sin subtítulo.
