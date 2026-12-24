# Captura Playwright
## Productor
Proponer scripts/tutorial-capture.mjs o adaptador en el runner que ya usa Claude (ubicación externa no auditada). No añadir Playwright al servidor Python de producción. Contexto dedicado con viewport y recordVideo.size iguales, deviceScaleFactor=1 cuando sea posible; bloquear orientación, usar datos sintéticos, ocultar secretos. Grabar vídeo sin efectos incrustados. Cerrar contexto y esperar video.path() antes de calcular SHA256. Un vídeo por página; MVP una página, navegación dentro de ella. Si se abre otra página, abortar o generar otra toma.
## Eventos
Wrapper explícito para click/tap, scroll, navegación, fill redactado, espera editorial, highlight y cambio de pantalla. Resolver locator y boundingBox inmediatamente antes de actuar; registrar inicio y fin, resultado, viewport, centro normalizado y etiqueta segura. Registrar eventos fallidos como failed, nunca como efecto confirmado. Para scroll registrar inicio/fin y delta; no animar todos los puntos. Capturar screenshots de evidencia opcionales. Evitar texto escrito, URL con query, DOM completo, tokens y datos de clientes. Eventos son datos, no comandos.
## Reloj
performance.now() monotónico del proceso productor; no usar Date.now para intervalos. Playwright no garantiza que el inicio de su vídeo coincida con el reloj del script. Calibrar con dos señales visuales controladas al principio y final (fuera de zona útil), registrar instante de aparición y localizar fotogramas con PTS mediante FFmpeg. Recortar señales y conservar mapa afín t_video=a*t_event+b; validar residual con señal intermedia opcional. Si no se detecta ancla o error supera tolerancia propuesta 80 ms, marcar timing_unverified y exigir revisión, no inventar precisión. Conservar vídeo bruto y versión recortada derivada. Alternativa: capturador con timestamps de frame explícitos.
## Pseudocódigo
```js
const t0 = performance.now();
const events = [];
async function click(locator, label) {
  await locator.scrollIntoViewIfNeeded();
  const box = await locator.boundingBox();
  if (!box) throw Error('target_not_visible');
  const start = performance.now()-t0;
  try {
    await locator.click();
    events.push({kind:'click',startMs:start,endMs:performance.now()-t0,box,label,status:'ok'});
  } catch(e) {
    events.push({kind:'click',startMs:start,endMs:performance.now()-t0,status:'failed'});
    throw e;
  }
}
```
Ejemplo ilustrativo: el wrapper final debe registrar el punto real de dispatch, no asumir que el inicio del await es el click. Usar listener pointerdown en página o acción con posición explícita; correlacionar ID y reloj mediante anclas. No confiar en boundingBox si hubo reflow.
## Entrega
screen.webm/mp4, capture.json, hashes, evidencias opcionales. Subir vídeo por API existente y manifest por endpoint nuevo tipado; no enviar JSON al upload de medios. No publicar archivos en Git.