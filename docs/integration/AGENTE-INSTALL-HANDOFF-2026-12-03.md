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

## Macroturno de código · 2026-12-03

- Base inspeccionada: `a89063a3925515ea4a330ed7c22fc35ef4f0ca0e`.
- Paquete declarativo: `@agntia-install/agntia-video`, en `integration/agente-module`. Expone el manifiesto y calcula huellas de artefactos previamente construidos. El host conserva registro, identidad, permisos, auditoría y ejecución.
- Fuentes reutilizadas: `typescript/agents.ts`, `typescript/hono.ts`.
- Estado: DECLARED. Pendientes las pruebas en consumidor aislado, la certificación y la decisión GO/NO_GO.
- Pendiente de integración: Emparejar el servicio Python/FFmpeg y el SDK. Enlazar la ACL del host antes de exponer herramientas o rutas de medios.

### Conectores y acciones manuales

- **Análisis de medios y traducción**. Proveedor, cuenta, scopes, permisos, secretos y prueba controlada se deben fijar con el operador tras elegir el adaptador. Estado DECLARED. Sin credenciales configuradas.

### Empaquetado y rollback

Construir el paquete declarativo con `npm pack ./integration/agente-module --ignore-scripts`. En el macroturno de verificación, instalar el tarball en un consumidor temporal e importar `@agntia-install/agntia-video`. Para revertir el ensayo, quitar la dependencia y restaurar el lockfile desde el punto de partida del consumidor. Los artefactos de servicio usan sus mecanismos nativos. La huella SHA-256 identifica bytes y requiere cotejo con procedencia fiable antes de instalar.

## Macroturno de verificación · 2026-12-03

- **GO condicionado.** Typecheck, build y 8 tests TS pasaron. Tarball instalado e importado. Wheel instalado en venv, con 32 tests y 4 subtests Python aprobados.
- Base de campaña en GitHub: `94830e2462e15e29345c7c4a6f9c2da4009bd828`.
- Evidencia común: Empaquetado npm del módulo declarativo, instalación offline en un consumidor temporal, importación ESM, estados deshabilitados, huellas reproducibles con ficheros sintéticos, rechazo de entradas inválidas y retirada del paquete comprobados.
- Pendiente: Fijar dependencias del SDK, verificar media y autorización del host antes de exponer conectores.
- La calificación corresponde al alcance indicado. La integración con el registro y las autorizaciones de agente queda pendiente. Sin cambios de estado en el host, conectores reales ni despliegue.
