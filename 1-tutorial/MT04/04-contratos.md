# Contratos propuestos
Pydantic StrictModel autoridad, TypeScript espejo. Todos tiempos enteros ms, intervalos [start,end), referencias a assets del proyecto. Ejemplo conceptual:
```ts
type VoiceJob = {version:1;takeId:string;inputAssetId:string;voiceProfileId:string;mode:'sts'|'original';presetId:string;revision:number};
type VoiceReceipt = {inputSha256:string;outputSha256:string;provider:string;model:string;voiceProfileId:string;settingsVersion:string;requestId?:string;status:'done'|'error'|'unknown_outcome'};
type Alignment = {sourceAssetId:string;digitalAssetId:string;anchors:{sourceMs:number;digitalMs:number}[];residualMs?:number;status:'verified'|'review_required'};
type Word = {id:string;text:string;startMs:number;endMs:number;confidence?:number};
type SubtitleCue = {id:string;text:string;startMs:number;endMs:number;wordIds:string[]};
```
VoiceProfile servidor referencia voice_id y autorización; no incluir clave ni muestras. Validar IDs, pertenencia, hashes, límites, anclas estrictamente crecientes, palabras dentro de duración y cues coherentes. Captions legacy segundos, conversión única en frontera. Versionar schema y presets. Guardar audio original, convertido bruto, alineado y mezcla como assets derivados con provenance; snapshot por revisión. Job stages queued→extract→convert→align→transcribe→validate→ready; failed/unknown_outcome/review_required explícitos. No asumir reanudación existente.
