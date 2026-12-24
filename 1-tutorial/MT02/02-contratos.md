# Contratos propuestos v1
Autoridad Pydantic StrictModel (extra forbid, números finitos); SDK TS refleja JSON Schema. Zod solo en productor si necesario, sin autoridad duplicada.
```ts
type Rect = {x:number;y:number;width:number;height:number};
type CaptureEvent = {
 id:string; kind:'click'|'tap'|'scroll'|'navigate'|'fill'|'highlight'|'wait';
 startMs:number; endMs:number; status:'ok'|'failed';
 point?:{x:number;y:number}; bounds?:Rect; label?:string;
};
type CaptureManifest = {
 version:1; captureId:string; source:'playwright';
 videoSha256:string; durationMs:number;
 viewport:{width:number;height:number};
 frame:{width:number;height:number};
 clock:{scale:number;offsetMs:number;verified:boolean;maxResidualMs?:number};
 events:CaptureEvent[];
};
type NarrationTake = {
 version:1; takeId:string; captureId:string; videoAssetId:string;
 audioAssetId:string; cameraAssetId?:string;
 anchors:{recordingMs:number;videoMs:number}[];
 status:'draft'|'ready'|'invalid';
};
```
CaptureEvent tiempos en reloj productor; mapear a vídeo mediante clock, luego a salida por recorte/segmentos. Rect y point normalizados [0,1] respecto al viewport; declarar transformación viewport→frame incluyendo letterbox. Pseudocódigo de captura devuelve píxeles y debe normalizar antes de serializar. Validar IDs únicos, hash hex 64, duración positiva, límites de eventos exitosos tras mapeo, cajas contenidas, eventos ordenados, tamaño máximo propuesto 1 MB/5000 eventos, etiquetas 120 caracteres. Fallos fuera de timeline no producen efectos. Rechazar versión desconocida. NarrationTake anchors monotónicos, mínimo inicio/fin; asset pertenece a proyecto y contiene pista esperada. No guardar URLs de proveedor ni rutas arbitrarias.
## Ejemplo
```json
{"version":1,"captureId":"demo-001","source":"playwright","videoSha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","durationMs":60000,"viewport":{"width":1280,"height":720},"frame":{"width":1280,"height":720},"clock":{"scale":1,"offsetMs":0,"verified":true,"maxResidualMs":20},"events":[{"id":"e1","kind":"click","startMs":12450,"endMs":12500,"status":"ok","point":{"x":0.64,"y":0.47},"label":"Crear proyecto"}]}
```
Ejemplo sintético, no evidencia real. MT05 decidirá contrato de composición; no mezclar eventos observados con efectos propuestos.