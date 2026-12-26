FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libglib2.0-0 libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md ./
COPY agntia ./agntia
# El motor incluye faster-whisper (small, int8) y su modelo para transcribir sin
# descargar nada al usarlo. La fuente de títulos y subtítulos va dentro de agntia/resources/fonts.
RUN pip install --no-cache-dir '.[whisper]' && python -c "from huggingface_hub import snapshot_download; snapshot_download('Systran/faster-whisper-small', local_dir='/app/models/faster-whisper-small')" && ffmpeg -v error -f lavfi -i sine=d=1 /tmp/s.wav && python -c "from faster_whisper import WhisperModel; list(WhisperModel('/app/models/faster-whisper-small', compute_type='int8').transcribe('/tmp/s.wav')[0])" && rm /tmp/s.wav && useradd --create-home --uid 10001 agntia && mkdir -p /app/data /app/inbox && chown -R agntia:agntia /app
ENV AGNTIA_WHISPER_MODEL_DIR=/app/models/faster-whisper-small
USER agntia
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "agntia.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
