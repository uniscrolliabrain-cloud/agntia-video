# Producción híbrida — selección de motor por plano v0.1

La unidad de decisión, coste y calidad es el plano, no el reel. Aplicar las diez dimensiones de STANDARD.md antes de elegir proveedor.

| Necesidad del plano | Candidato | Restricción |
|---|---|---|
| Diálogo frontal o conversación | Anam | Avatar aprobado, verificar captura/exportación y voz |
| Foto + audio ElevenLabs, interpretación generada | Kling Avatar / HeyGen | Verificar entrada de audio y límites reales |
| Vídeo existente + audio, labios visibles | Lip sync posterior | Verificar rostro, orientación, duración |
| Acción, calle, travelling, sin diálogo visible | Generación image-to-video | Voz en off independiente, evitar labios contradictorios |
| B-roll genérico | Stock licenciado | Licencia, procedencia, encaje visual |
| Branding, tipografía, gráficos | IAMotion | Activo versionado, render reproducible |
| Edición final | Agntia Video | Timeline, cortes, audio, render |

## Pipeline propuesto
Briefing → patrón documentado → guion y audio maestro ElevenLabs → especificaciones de planos → decisión de proveedor y presupuesto → aprobación cuando proceda → obtención de activos → revisión visual/identidad/lip sync → montaje sobre audio maestro → previsualización → aprobación → exportación.
El LLM propone; kernel valida; runtime ejecuta. Cada llamada externa tiene autorización, clave idempotente, límites de gasto, recibo y referencia a resultado persistido. Replay usa activos existentes; no promete regeneración bit a bit. No repetir llamadas facturables en replay. No asumir que una sesión conversacional puede descargarse ni que es equivalente a una API de vídeo.

## Presupuesto
Tarifas de conversación citadas por el fundador: Anam 0,16 por minuto (moneda y condiciones pendientes de confirmar). No guardar como tarifa oficial. Consultar precios y redondeos por proveedor, mínimos, créditos, generación de foto, audio, reintentos, almacenamiento y render antes de ejecutar. Registrar coste previsto y real. Un reel puede abrir con 5–10 s de personaje hablando y continuar con voz en off, B-roll y motion; esto es una propuesta de producción, no patrón cinematográfico documentado.

## Gate de calidad
Continuidad de rostro, vestuario y voz; naturalidad labial; coherencia temporal; adecuación a las diez dimensiones; audio sin cortes de frase; licencias; previsualización humana. Registrar errores y coste por segundo aceptado, no solo generado. Comparar proveedores con la misma foto, audio y especificación, sin afirmar superioridad antes de prueba.

## Integración
Ambos motores exportan capacidades al padre agente. IAMotion no implementa de nuevo editor FFmpeg; Video no implementa de nuevo dirección estética. La interfaz de cualquiera puede consumir ambas capacidades vía runtime. Diseño documental, sin cambios de código ni altas de servicios.
