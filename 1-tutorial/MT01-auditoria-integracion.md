# MT01 — Auditoría estática y decisiones de integración
Base observada: 15fafa412a81831976d0686383b310cba8d8179e. Árbol main completo, no truncado. Lectura selectiva de código y arquitectura; sin ejecución de tests, sin auditoría de ramas ni repos hermanos. Estado: DOCUMENTADO/PARCIAL, no PASS de implementación.
## Inventario y delta
| Ruta | Patrimonio observado | Delta tutorial |
|---|---|---|
| agntia/models.py | StrictModel Pydantic, Settings, Segment, Clip, Caption, Plan, validate_plan, slice_plan | Extensión versionada para eventos, palabras y overlays; conservar planes antiguos |
| agntia/storage.py | JSON por proyecto, revisión, lock RLock, reemplazo temporal, SHA256 | Guardar manifest y assets derivados en almacenamiento existente; no introducir PostgreSQL para MVP |
| agntia/providers.py | Gemini audiovisual, DeepSeek JSON, caché por hash/modelo/idioma | Adaptador ElevenLabs y análisis tutorial diferenciado; ampliar clave de caché con versión/preset |
| agntia/media.py | run, probe, resize, render, timeline_cues, thumbnail, srt | Reutilizar FFmpeg y añadir composición de overlays y transformación espacial |
| agntia/audio.py | RNNoise, filtros, mezcla, beats | No confundir mejora de voz local con clonación; reutilizar mezcla |
| agntia/jobs.py | submit, update, list_jobs, get_job | Reutilizar trabajos, añadir etapas/recibos; no asumir reanudación ni idempotencia garantizada |
| agntia/app.py | API proyectos, upload, analyze, chat, render, jobs, download-plan | Extender API existente con operaciones tutorial; revisión/409 |
| agntia/static/ | Editor web existente | Modo tutorial móvil; no crear frontend React independiente por defecto |
| typescript/types.ts | Tipos Plan, Project, Asset, Status, Job | Reflejar contratos Python; no mantener dos autoridades |
| typescript/client.ts, agents.ts, hono.ts | SDK y adaptadores existentes (presencia en árbol) | Extender tras lectura detallada, no duplicar cliente |
| tests/ | test_audio.py, test_studio.py, browser_smoke.py, agent_integration.mjs, typescript.test.mjs | Regresión y fixtures tutorial |
| .github/workflows/test.yml | CI presente | Ejecutar baseline y añadir gates; estado actual no comprobado |
## Hallazgos críticos
1. Gemini actual usa proxy 320 px y 1 fps, bloques de 180 s; adecuado para semántica general, insuficiente para certificar pulsaciones breves. Mantener perfil podcast y crear perfil tutorial separado con fotogramas de evidencia y timestamps PTS.
2. Caption actual es por frase, no palabra. Plan usa segundos de origen para Segment y segundos de salida para Clip/Caption. Manifest debe distinguir reloj origen/salida y convertir explícitamente; evitar duplicar offsets.
3. AssetRole TS actual: dialogue/avatar/broll/audio/music. Añadir roles solo con compatibilidad o metadatos separados; no romper clientes.
4. Status actual anuncia DeepSeek/Gemini y audio local, no ElevenLabs. Añadir capability real y errores explícitos; no afirmar proveedor operativo sin prueba.
5. La arquitectura actual usa FFmpeg fuera de edge, 25 fps según docs, sin framework JS de vídeo. Para círculos y subtítulos MVP, preferir FFmpeg/SVG rasterizado o ASS; Remotion opcional tras demostrar necesidad y coste. No introducir Node renderer obligatorio.
6. Storage actual JSON, no PostgreSQL; conservarlo para vertical local. RLock no es garantía multiproceso. Caché Gemini actual global bajo DATA/cache; revisar aislamiento antes de usar datos sensibles.
7. Documentación histórica advierte token global y ausencia de multitenancy certificada. No publicar grabaciones privadas ni claves; autorización y consentimiento de voz antes de llamadas.
8. No hay manifest táctil, Speech to Speech, overlays tutorial ni sincronización automática demostrados en código leído.
## Arquitectura diferencial propuesta
Captura humana o Playwright → upload existente → normalización de reloj/PTS → extracción de audio → conversión vocal opcional autorizada → alineación/subtítulos → eventos observados o inferidos → propuesta editorial → validación Pydantic → snapshot de revisión → render FFmpeg → QA → MP4/SRT/manifest. Mantener originales. Gemini propone, no ejecuta shell. Guardar outputs generativos para replay.
## Campañas existentes relacionadas
VID-C01 baseline; C04 aislamiento; C05 revisión; C06 uploads; C07 jobs; C08 FFmpeg/RNNoise; C09 timecodes; C10 derechos voz; C11 voces opt-in; C13 SDK; C14 reconciliación; C15 QA; C17 costes; C18 aprobación. Referencias en docs/campaigns y FreeBuff/HANDOFF-RECONCILIADO-VID-C01-C18.md. Son planes históricos, no evidencia de ejecución.
## Gate antes de programar
Ejecutar python -m unittest discover -s tests -v; pnpm install/build/typecheck/test; node tests/agent_integration.mjs; python tests/browser_smoke.py según AGENTS.md. Registrar SHA, logs y skips. Revisar docs/factory/01-PIPELINE.md: implementación en rama, aprobación founder, no tocar padre ni despliegue. Este MT solo añade documentación a main conforme a la carpeta solicitada.
## Handoff MT02
Diseñar captura Playwright + narración móvil usando API upload existente, contrato de reloj y manifest de eventos. MT03 captura humana y detección. MT04 voz y palabras. MT05 overlays y render. MT06 integración y QA. Auditar repos hermanos antes de importar componentes; no afirmar reutilización no comprobada.
