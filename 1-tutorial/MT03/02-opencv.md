# Detección de pulsaciones en vídeo
## Algoritmo propuesto
1. ffprobe: streams, dimensiones, rotación, timebase, duración. Decodificar con PTS reales (no índice/fps para VFR); normalizar orientación y registrar transformación.
2. Calibrar plantilla del indicador Android con muestra real: radio, color, transparencia, duración. Procesar resolución suficiente; no usar proxy Gemini 320px/1fps.
3. Detectar candidatos por diferencia temporal local, contornos circulares, plantilla y contraste; HoughCircles opcional, nunca única evidencia. Compensar desplazamiento de fondo durante scroll mediante flujo óptico/registro cuando fiable.
4. Asociar candidatos por proximidad espacial y temporal; distinguir aparición breve de icono estático, cursor o animación de interfaz. Agrupar frames en track, estimar onset/offset y centro robusto. Descartar pistas persistentes incompatibles con plantilla.
5. Clasificar tap si desplazamiento pequeño y duración corta; swipe si trayectoria continua; long press si permanece. Umbrales iniciales a calibrar: radio 4–40 px a 1080p, asociación 30 px, tap <=350 ms, desplazamiento <=2% diagonal. No tratar estos valores como universales.
6. Emitir evidencia: frame PTS, bbox, centro normalizado, score heurístico, método y motivo; score no es probabilidad calibrada. Si indicador no visible, devolver unavailable, no inventar clicks.
## Pseudocódigo
```python
for frame, pts_ms in decode_with_pts(asset):
    upright = apply_rotation(frame)
    candidates = detector.find(upright, previous, calibration)
    tracker.update(candidates, pts_ms)
    previous = upright
events = classify(tracker.finish(), calibration)
```
Proponer OpenCV headless como dependencia opcional, no instalar sin revisar licencia/imagen Docker. Alternativa FFmpeg + detector simple. Procesamiento local, sin API de pago. No borrar indicador original mediante inpainting en MVP; overlay centrado puede cubrirlo.
## QA
Fixtures con puntos conocidos, scroll, fondos blancos, iconos redondos, animaciones, VFR, rotación, compresión. Medir precision/recall, error temporal y espacial; objetivo provisional precision >=95% en perfil calibrado, recall >=85%, error <=80 ms y <=1% diagonal. Reportar por dispositivo, no extrapolar. Si no alcanza, revisión manual.