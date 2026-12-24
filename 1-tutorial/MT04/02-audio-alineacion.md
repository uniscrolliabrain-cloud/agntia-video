# Audio y alineación
## Pipeline
FFprobe original: duración, sample rate, canales, start_time, PTS. Extraer micrófono separado o pista de voz del vídeo mediante FFmpeg. Conservar original y derivado PCM WAV mono con sample rate compatible con proveedor (propuesta 48kHz para edición; adaptar entrada según contrato). No mezclar música antes de STS. Si audio interno y micrófono están mezclados, advertir; separación de fuentes opcional, no garantizar calidad.
## Preprocesado
Reutilizar RNNoise/afftdn de agntia/audio.py solo si hay ruido, intensidad moderada y comparar A/B. Evitar doble denoise, compresión agresiva y eliminación de pausas. Mantener timeline y silencio inicial. Medir clipping y nivel. Convertir voz completa de un minuto preferentemente; segmentar solo por límites o deriva, en pausas naturales con contexto y unión suave sin cortar palabras.
## Alineación
1. Obtener anclas del MT02 o reloj PTS de grabación humana MT03.
2. Transcribir original y convertido para comparar contenido y tiempos; usar VAD y alineación de palabras cuando disponibles. No confiar solo en correlación de forma de onda entre voces distintas.
3. Construir mapa monotónico por tramos original→digital a partir de palabras/frases emparejadas. Rechazar inversiones y cambios semánticos graves.
4. Insertar silencio o recortar silencio excedente en fronteras seguras. Si deriva leve, aplicar atempo por tramo conservando pitch; límite provisional 0.97–1.03. No estirar vídeo para encajar voz sin aprobación.
5. Validar anclas y duración de salida; objetivo inicial residual <=80ms en puntos comprobables, sin truncar palabras. Si no alcanza, revisión manual o regeneración autorizada.
## Mezcla final
Normalizar diálogo con loudnorm (objetivo propuesto -16 LUFS estéreo/-19 mono, true peak <=-1 dBTP; ajustar a destino), música opcional con ducking existente. Conservar audio de sistema separado si existe y autorizado. Exportar WAV intermedio y AAC final. Verificar niveles reales, silencio, clipping, duración y sincronía. Cámara selfie: STS puede modificar fonemas y lip-sync; no prometer coincidencia perfecta, permitir ocultar cámara.
