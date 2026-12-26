# Componentes de terceros

## Modelo RNNoise

`agntia/resources/rnnoise.rnnn` contiene el modelo estándar de Xiph RNNoise, convertido al formato del filtro FFmpeg `arnndn` y distribuido en [richardpl/arnndn-models](https://github.com/richardpl/arnndn-models).

- Archivo fuente: `std.rnnn`.
- Git blob fijado: `2c940d14b54486e50cdd188232a3f1cb75ec6af7`.
- [Contenido de esa versión](https://api.github.com/repos/richardpl/arnndn-models/git/blobs/2c940d14b54486e50cdd188232a3f1cb75ec6af7).
- El README del distribuidor identifica `std.rnnn` como el modelo originalmente incluido con Xiph RNNoise.
- Proyecto original: [xiph/rnnoise](https://github.com/xiph/rnnoise).
- Licencia BSD con tres condiciones: se conserva el aviso completo en [RNNOISE-LICENSE.txt](agntia/resources/RNNOISE-LICENSE.txt).

El modelo tiene su propia licencia y no queda relicenciado como MIT. El código original de Agntia-video sigue bajo MIT. El modelo se usa para reducir ruido de voz localmente; no genera voces ni envía grabaciones a una API.

## FFmpeg

Se utiliza como ejecutable externo. Su licencia y las de los códecs dependen de la compilación instalada. El Dockerfile instala el paquete FFmpeg de la distribución base. No se incorpora su código al paquete Python.

## Subtitulos y transcripcion (opcional)

- **faster-whisper 1.1.1** (extra `whisper`): licencia MIT. Implementacion CTranslate2 de Whisper para transcribir en local con tiempos por palabra.
- **Modelo Systran/faster-whisper-small**: convertido de Whisper (OpenAI), licencia MIT. Se descarga solo al construir la imagen (`/app/models/faster-whisper-small`) y se usa en CPU con `compute_type="int8"`.
- **Instrument Sans** (`agntia/resources/fonts`, SIL Open Font License 1.1, texto completo en `OFL.txt`): fuente de títulos y subtítulos. Son los subconjuntos latinos de `@fontsource/instrument-sans` unidos en un archivo por grosor; el panel de Agentia Code usa la misma familia, así lo exportado se parece a lo que se ve.
- **Noto Emoji** (`agntia/resources/fonts/NotoEmoji.ttf`, SIL Open Font License 1.1, texto completo en `OFL-NotoEmoji.txt`): subconjunto de 28 glifos monocromos (`wght` 400) de [google/fonts/ofl/notoemoji](https://github.com/google/fonts/tree/main/ofl/notoemoji), recortado con fontTools a los emojis de `EMOJI_WORDS`. Se usa solo si `caption_style.emoji` está activo. Es monocromo a propósito: libass no dibuja las tablas de color de Noto Color Emoji. El panel de Agentia Code sigue mostrando emoji a color con la fuente del sistema.


## NumPy

- **numpy** (dependencia de `pyproject.toml`, para análisis local de luz, tono y movimiento): licencia BSD 3-Clause. No se modifica ni se relicencia.

## OpenCV y detector de caras

- **opencv-python-headless** (dependencia de `pyproject.toml`; el Dockerfile añade `libglib2.0-0` y `libgomp1`): OpenCV se distribuye bajo Apache License 2.0. `opencv-python-headless` empaqueta OpenCV y sus dependencias con sus licencias correspondientes.
- **Detector Haar**: se usa el clasificador `haarcascade_frontalface_default.xml` que ya viene dentro de `opencv-python-headless` (`cv2.data.haarcascades`); no se guarda una copia propia en el repositorio. Se usa solo en local para detectar posiciones de caras; no identifica personas ni envía imágenes.

## Material de prueba

- `scripts/make_test_media.py` dibuja caras y productos sintéticos y genera audio con armónicos mediante Python y FFmpeg. No incorpora fotos, voces, música ni modelos de terceros. `piper-tts` no se incluye ni se usa para generar los vídeos de prueba: no hay un modelo de voz con licencia comprobada en esta entrega.
