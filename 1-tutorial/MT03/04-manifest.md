# Fusión de evidencia y manifest
Extender contrato MT02 source con human_screen, no duplicar proyecto. Separar ObservedEvent, InferredStep y EffectProposal. Campos: id, source (react/android_visual/gemini/manual), startMs/endMs, point/bounds opcionales, coordinateSpace, evidenceRefs, verification (verified/estimated/unavailable), score opcional, action, status. Guardar originales y versiones de transformación.
## Algoritmo
Normalizar relojes y orientación; ordenar eventos. Correlacionar React y OpenCV por tiempo/espacio (ventana inicial 150 ms y 3% diagonal, calibrable). Si coinciden, conservar ambas evidencias y preferir coordenada registrada calibrada. Si discrepan, marcar conflicto; no promediar sin fundamento. Gemini vincula pasos a IDs, no reemplaza observaciones. Dedupe solo dentro de misma interacción, no eliminar doble tap. Sin punto verificado, no renderizar ripple preciso automáticamente. Permitir corrección manual en frame y registrar procedencia.
## Ejemplo sintético
```json
{"id":"e12","source":"android_visual","startMs":12450,"endMs":12600,"point":{"x":0.64,"y":0.47},"coordinateSpace":"upright_frame_normalized","verification":"estimated","evidenceRefs":["frame:12450"],"action":"tap","status":"candidate"}
```
Efectos aprobados referencian eventId/stepId y tiempo de salida; mantener mapa source→output cuando se recorte. El manifest final MT05 es snapshot versionado con hashes. No confundir detección con aprobación editorial.
## Política de confianza
React calibrado: candidato de alta precisión; OpenCV calibrado: candidato sujeto a QA; Gemini: semántica y tiempos aproximados; manual: revisión explícita. Los scores heurísticos no se presentan como certeza estadística. En modo automático solo marcas que cumplen gate de evidencia; resto se omite o solicita revisión. La voz y subtítulos pueden producirse aunque no existan marcas.