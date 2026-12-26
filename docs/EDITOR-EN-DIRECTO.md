# Editor en directo (Agentia Code)

Rutas nuevas del motor `agntia-video` para el panel de Agentia Code:

- `GET /api/projects/{pid}/assets/{aid}/preview/{proxy|wave|strip}`: material ligero con `Range`. Solo sirve `proxy` (copia MP4 de 480 px), `wave` (bytes de 50 por segundo, 0-255) y `strip` (tira JPEG de fotogramas). No sirve el original.
- `GET /api/projects/{pid}/changes?after=N`: registro de cambios desde un cursor. Cada cambio guarda grupo, autor (`agent`/`person`), herramienta, pasos calculados y revisiones antes y después. Se conservan los últimos 50.
- `POST /api/projects/{pid}/changes/{group}/apply` y `/undo`: marcar un encargo como visto o deshacerlo entero. Si hay cambios posteriores, `undo` responde 409 `later_changes` salvo `force: true`.
- `POST /api/projects/{pid}/captions`: transcripción local con faster-whisper (`small`, `int8`, detección de voz) y tiempo por palabra. Coloca subtítulos por tandas mientras transcribe. Sin modelo devuelve error explicado; nunca inventa texto.
- `DELETE /api/projects/{pid}`: borra solo ese proyecto; rechaza si tiene trabajos en marcha.
- `POST /api/projects/{pid}/cancel`: cancela lo que esté en marcha en ese proyecto.
- `GET /api/projects/{pid}/renders/.../{label}.ass`: subtítulos ASS (plantillas Limpia, Destacada y Palabra a palabra). El texto se escapa para que no inyecte órdenes de formato.

AGENTS.md detalla las reglas del repositorio (pruebas con `pytest -q`, sin modelos reales en pruebas).

## Efectos, títulos y subtítulos en el montaje

- Cada corte (`plan.segments[]`) admite `speed` (0.5 a 2), `zoom` (`start`, `end`, `x`, `y`), `color` (`brightness`, `contrast`, `saturation`), `fade_in`, `fade_out` y `fade_color`.
- `plan.overlays[]` pone títulos (`kind: "text"`) o imágenes (`kind: "image"`) encima, en segundos del montaje. Si cambian los cortes, el motor los recoloca y lo registra como paso `overlays_follow`.
- Pedir subtítulos deja `settings.subtitles = "original"`, así que la exportación los incluye. Si no hay transcriptor, la petición falla en el momento con 400.
- El panel dibuja lo mismo con CSS y FFmpeg lo exporta con las mismas cuentas (`media.look`, `captions.titles_ass`). La letra es Instrument Sans, incluida en `agntia/resources/fonts`.
- Varias tandas seguidas de subtítulos forman un solo encargo: solo la primera guarda `before` y solo la última `after`. Deshacer lo quita todo de una vez.
- `tests/timing-cases.json` es el contrato de tiempos con `agente`; las copias de ese repositorio deben ser idénticas.
- `GET /api/status` anuncia `live_editor: 2`. Un puente o panel nuevo con un motor anterior ofrece solo subir, ver y exportar.
