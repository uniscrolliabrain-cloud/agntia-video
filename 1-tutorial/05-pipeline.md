# SOP de producción
1. Recibir grabación y validar assets.
2. Extraer pistas FFmpeg.
3. Transformar voz ElevenLabs.
4. Transcribir audio final.
5. Recuperar eventos Playwright/React/OpenCV.
6. Comprender narrativa Gemini.
7. Proponer efectos con salida tipada.
8. Validar manifest mediante Zod y Kernel.
9. Componer timeline Remotion.
10. Renderizar FFmpeg/Remotion.
11. Verificar sincronización, duración, coordenadas y legibilidad.
12. Exportar MP4, SRT/VTT y manifest.
Runtime con pasos idempotentes, recibos, reintentos, almacenamiento de outputs generativos y revisión cuando falle una validación. PostgreSQL para metadatos, versiones y trabajos; assets separados. Fijar versiones de render, fuentes, fps y presets para reproducibilidad.
## Orden de implementación
MVP: subir screen recording con voz, pulsar Producir, obtener voz digital propia, subtítulos y marcas propuestas. Después instrumentar React, integrar Playwright, cámara separada y editor de presets. No construir primero un editor genérico ni grabador Android nativo. Reutilizar SOPs existentes tras inventario del repo. Aplicaciones: tutoriales, demos comerciales, cursos, reels y documentación.
## Aceptación
Vídeo real de 60 s; voz propia transformada, subtítulos alineados, marcas verificadas, exportación reproducible desde manifest guardado; conservar originales; errores visibles y sin efectos inventados. Pendiente implementación y pruebas reales.
