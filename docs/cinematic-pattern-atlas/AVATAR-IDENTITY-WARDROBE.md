# Identidad audiovisual y armario digital — diseño v0.1

Complemento del estándar fundador. Requisitos expresados por el fundador; decisiones técnicas propuestas, no implementación certificada.

## Identidad estable
Cada personaje tiene un identificador estable, referencias visuales autorizadas y versionadas, voz ElevenLabs (referencia a credencial/voice ID, nunca secreto), catálogo de variantes y restricciones de identidad. Separar identidad de proveedor, sesión y apariencia. Consentimiento y derechos de imagen/voz obligatorios.

## Armario digital
Objetivo inicial propuesto: 15 variantes por personaje, con vestuario, entorno, encuadre, iluminación, foto de referencia y avatar ID por proveedor. La voz permanece constante. Variantes aprobadas por humano; no regenerar el rostro cada día. Registrar procedencia, versión, estado y compatibilidad. Un avatar puede servir tanto para conversación como para grabaciones cuando el proveedor lo permita.

## Selección temporal
Resolver appearance_id al inicio de la jornada del personaje según zona horaria del tenant y calendario; persistir elección con fecha, motivo y versión de política. Mantener elección durante el día y durante una sesión activa; cambio manual o evento explícito autorizado, no cambio aleatorio en cada conversación. Rotación sin repetir las últimas variantes cuando haya alternativas compatibles. Idempotencia por tenant/personaje/fecha/política; si falta variante aprobada, usar fallback aprobado o bloquear. Separar escena ficticia de ubicación real: no afirmar que el agente está físicamente en un lugar.

## Contrato propuesto
- CharacterIdentity: tenantId, characterId, identityVersion, voiceRef, referenceAssetIds, rightsRef.
- Appearance: appearanceId, characterId, outfitTags, environmentTags, referenceAssetId, providerAvatarRefs, approvalState, version.
- DailyAppearance: tenantId, characterId, localDate, timezone, appearanceId, policyVersion, reason.
- ShotBinding: shotId, identityVersion, appearanceId, audioAssetId, provider, modelVersion, outputAssetId.

Datos de cliente fuera de repos públicos; registro de activos y secretos gobernados por agente. No duplicar kernel, runtime, memoria ni aislamiento. IAMotion prepara referencias y variantes; Video consume activos y montaje; las dos UX acceden a capacidades registradas en agente. No presupone API de creación masiva de avatares, exportación de sesiones o control de voz externa: verificar contrato de Anam antes de implementación.

## Pruebas de aceptación propuestas
Misma identidad visual y vocal en las 15 variantes; misma apariencia durante una jornada y sesión; rotación entre jornadas; dos tenants aislados; replay recupera decisión sin llamada generativa; cambio explícito auditable; fallo de proveedor sin sustitución silenciosa; imágenes y voz autorizadas.
