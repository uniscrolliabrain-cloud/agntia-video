# Integración, patchset y aceptación
## API propuesta (no implementada)
POST /api/projects/{pid}/upload existente para vídeo y audio; register usa probe, SHA256, deduplicación y revision++. POST /api/projects/{pid}/tutorial/captures {revision,video_asset_id,manifest}; POST .../tutorial/captures/{cid}/takes {revision,take}; GET .../tutorial/captures/{cid}. Reusar autenticación y validación de pertenencia; 409 en stale revision, 422 para esquema, 413 para tamaño, 404 para asset no autorizado. Releer tras 409 y conciliar, no repetir a ciegas. Idempotencia propuesta por captureId/takeId y hash canónico; mismo ID distinto contenido → conflicto. No confiar en idempotencia actual de jobs. Persistir metadatos tutorial en proyecto con defaults legacy; escritura bajo LOCK existente, no prometer multiproceso. Revisar aislamiento antes de uso remoto.
## Archivos propuestos
scripts/tutorial-capture.mjs (productor); agntia/tutorial_models.py (contratos); agntia/tutorial_capture.py (validación y asociación); agntia/app.py (rutas); agntia/storage.py (compatibilidad); agntia/static/narration.js + index.html/style.css (UI); typescript/types.ts/client.ts (SDK); tests/test_tutorial_capture.py, tests/tutorial_capture.test.mjs y browser_smoke.py (regresión). Nombres propuestos, no archivos existentes. No tocar padre ni despliegue. Implementar en rama dedicada.
## Pruebas
T01 vídeo sintético 60s, clicks en coordenadas conocidas y señales de calibración; comprobar error temporal <=80 ms y espacial <=4 px en frame sin crop (umbrales iniciales a validar).
T02 navegación, scroll, click fallido, elemento desplazado, viewport distinto; no efecto falso.
T03 manifest inválido, NaN, hash incorrecto, ID duplicado, caja fuera, versión desconocida, asset ajeno.
T04 subida duplicada, 409, reintento tras desconexión, revisión concurrente.
T05 micrófono denegado, MIME alternativo, buffering, background, stop, repetir, liberación tracks.
T06 audio con señal conocida, offset y deriva; comprobar con ffprobe/forma de onda, no solo duración.
T07 navegador Android real: reproducir vídeo, hablar 60 s, confirmar toma, recuperar tras reinicio; guardar evidencia privada.
T08 regresión podcast: python -m unittest discover -s tests -v; pnpm build/typecheck/test; node tests/agent_integration.mjs; python tests/browser_smoke.py.
## Gate
Entregar vídeo original + manifest validado + narración asociada y reproducible; sin llamadas de pago ni render final en MT02. Si reloj no certificado, estado partial y revisión. Registrar SHA, logs, dispositivo, navegador, errores. MT03 comparte contrato para fuente humana. Estado actual: documentación solamente, sin tests ni integración ejecutados.