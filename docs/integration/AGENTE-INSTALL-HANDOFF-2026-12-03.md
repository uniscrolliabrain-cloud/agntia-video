# Mini auditoría + campaña de instalación de agntia-video
Fecha 2026-12-03; inspección estática README/package.json; NO se han ejecutado builds ni instalado módulos.

## Evidencia y brechas específicas
@agntia/video v0.4, exports client/agents/hono, build/prepare/typecheck/test; servicio Python/FFmpeg separado.
Acción prioritaria: Probar npm pack + consumer, exports dist y types; bridge Hono auth; healthcheck de servicio Python y rutas de media.

## Oleadas y patchsets de Codex
P0: inspeccionar SHA main, ramas exclusivas, árbol, manifiestos, SDK, APIs, CI, permisos, tests y compatibilidad host solo lectura; enumerar archivos/hunks reales.
P1: reutilizar o crear manifest versionado con dominio, SOPs, capacidades y estado DECLARED/INSTALLED/CONNECTED/VERIFIED/ENABLED (sin capacidades falsas).
P2: construir o reparar paquete/SDK/adaptador HTTP y mecanismo idempotente consumible desde agente, trabajando solo aquí; si falta interfaz del padre, registrar bloqueo sin tocarlo.
P3: mapa por capacidad de Composio/MCP/API directa, scopes OAuth, cuentas manuales, secretos, límites, pruebas dry-run; adaptadores opt-in sin credenciales.
P4: pruebas de consumidor limpio, build, contratos, healthcheck, aislamiento tenant, fail-closed, efectos deshabilitados y rollback; reporte GO/NO_GO.

## Prompt de ejecución
Codex: realiza P0 primero y contrasta README con código; no dupliques paquetes, herramientas, conectores ni runtime. Propón hunks y patchsets con rutas antes de implementar. Ejecuta cambios seguros SOLO en agntia-video; agente es lectura exclusivamente. Documenta comandos reproducibles, evidencia, riesgos, y cualquier contrato requerido del padre. No despliegues ni habilites efectos reales. La instalación no implica habilitación.
