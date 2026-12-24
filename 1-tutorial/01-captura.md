# Captura dual
## Playwright
Claude graba la interfaz y registra clicks, escritura, navegación, scroll, selección, apertura de menús, coordenadas y bounding boxes con tiempos relativos al reloj del vídeo. Instrumentar acciones y verificar desfase, escala y resolución. El usuario reproduce el vídeo en el móvil y narra; cámara frontal opcional. MediaRecorder conserva voz y cámara separadas; sincronizar con el reloj de reproducción, incluyendo pausas y búsquedas.
## Humana
Grabar pantalla y hablar simultáneamente. MVP: subir MP4 con micrófono. En Android probar Mostrar pulsaciones y comprobar que el grabador las incluye. OpenCV puede detectar círculos y trayectorias, con falsos positivos; no garantiza coordenadas exactas. En AgntiaPro instrumentar React con InteractionRecorder: PointerEvents, scroll, swipe, pop-ups, workspace, navegación y selección; excluir texto sensible. Una web no puede registrar toques globales de otras apps; para ello estudiar captura nativa y permisos. Gemini puede inferir eventos desde vídeo, pero son estimaciones. Segunda narración descriptiva opcional, no requisito.
## UX
Narration Studio: reproductor, timeline, onda de voz, grabar/pausar/repetir, cámara opcional, confirmar. Conservar vídeo original, audio, cámara, eventos y tiempos por separado. Claro/oscuro, móvil primero.
