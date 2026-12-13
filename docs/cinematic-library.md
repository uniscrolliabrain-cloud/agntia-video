# Biblioteca cinematográfica

La biblioteca vive en Agntia Video. IAMotion consume clips y fichas mediante el SDK; no duplica el motor FFmpeg. Desde Archivos del estudio abre Biblioteca cinematográfica (/cinematic.html).

1. Crea o selecciona un proyecto y sube vídeos, o marca originales ya cargados.
2. Activa Crear fichas con Gemini únicamente si autorizas el envío de proxies y su coste.
3. Pulsa Importar y procesar. Comprueba el resultado del lote, incluidos fallos parciales. Repetir un lote reutiliza detecciones, clips y fichas válidas.
4. Busca, selecciona, reproduce, descarga y edita fichas. Guarda selecciones como colecciones.

## SDK

```ts
import { AgntiaClient } from '@agntia/video';
const video = new AgntiaClient({baseUrl: process.env.AGNTIA_BASE_URL!, token: process.env.AGNTIA_ACCESS_TOKEN!});
const job = await video.cinematicBatch(projectId, {asset_ids: assetIds, analyze: true});
const result = await video.waitForJob(projectId, job.id);
if (result.batch_status !== 'done') console.log(result.results);
const hits = await video.searchCinematic({query:'luz dorada', analyzed:true});
if (hits.items.length) {
  const clip = hits.items[0].clip;
  const response = await video.downloadCinematicClip(clip.id);
  // Transmit response.body to authorized host storage.
}
```

Agent tools are explicitly opt-in: agntia_cinematic_batch, agntia_cinematic_search, agntia_cinematic_clip. Include agntia_job in allow to poll. Keep credentials server-side. The existing Hono host must implement its own authorization for any new media proxy.

## Limits and verification

Single trusted owner; cross-project catalog is not tenant isolation. Local lexical ranking, no embeddings. Hard-cut candidates require visual review; gradual transition detection is not certified. Jobs do not resume automatically after server restart; submit again to reuse completed artifacts. MP4 is reencoded, not bit-identical. Gemini descriptions are interpretations, not measurements. Card schema is provisional until mapped to IAMotion's atlas.

Run Python pytest and pnpm typecheck/build/test, plus browser verification of /cinematic.html on desktop and mobile. Test real clips with audio and silent clips, vertical and horizontal footage, and a real authorized Gemini request before certifying. No test execution or deployment is implied by publishing source.
