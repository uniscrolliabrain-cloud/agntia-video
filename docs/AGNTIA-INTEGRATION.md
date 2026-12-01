# Contrato de integración vertical con agente

Base observada: 0af2c5bb442e3c9fc55d7fc6d9455b3d571a8ff7, README.md. Documento de objetivos y comprobaciones pendientes, no certificación.

## Estado e instalación
README declara MVP 0.4, Python 3.11+, FFmpeg/ffprobe, SDK @agntia/video TypeScript, Hono y distribución GitHub/artefacto, no npm público. Verificar build, servicio autenticado, versión fijada, almacenamiento y aislamiento de proyectos por tenant. No asumir que falta el SDK.
## Vertical dogfood
Inspección de medios, montaje, subtítulos, limpieza de voz, preview/export, clips verticales TikTok/LinkedIn, podcast y paquete de publicación manual. Reutilizar proyectos y revisiones nativos. Entradas: referencias autorizadas a medios, briefing, plan/revisión y modo. Salidas: project/job ID, estado, revisión, artefactos, formato, duración y digest verificable. Confirmar rutas reales de descarga y asociación job/render antes de integrar.
## APIs
DeepSeek/Gemini opcionales según README; FFmpeg/RNNoise local. No requiere API social para producir clips. Publicación pertenece al padre.
## Pendientes de aceptación
SDK reproducible, servicio aislado, render fixture, revisión obsoleta rechazada, resultado pendiente/error/confirmado diferenciado, descarga y digest comprobados, coste y tiempo medidos. Conectar handler nativo y documentos/proyectos del padre; no duplicar editor.

## Léxico y propagación
Referencia rectora: https://github.com/uniscrolliabrain-cloud/agente/blob/integration/agntes/docs/agntes/design/05-REPOSITORIOS-HIJOS.md . Usar contrato de capacidad nativo del padre, identificadores exactos y versiones/digests; los nombres de operaciones aquí no son IDs publicados. Slow propone, kernel autoriza, runtime ejecuta, Fast comunica. El hijo recibe alcance mínimo y no autoridad empresarial, perfiles completos ni credenciales globales. Mapear resultados tipados a entidades/documentos/proyectos existentes, recibos y evidencia; bus/grafo/cognición cuando corresponda, sin duplicar stores. Correlación causal, tenant, operación, versión, idempotencia, estado y referencias de artefactos se vinculan en el adaptador nativo del padre; no inventar envelope universal. Aceptado no equivale a confirmado; incertidumbre requiere reconciliación. Registrar trazas, duración, coste, errores y fuentes sin secretos. No publicar ni instalar automáticamente.
