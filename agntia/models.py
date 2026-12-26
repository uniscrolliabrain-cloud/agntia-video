import math
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import timing


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class MusicSettings(StrictModel):
    asset_id: str | None = None
    volume: float = Field(default=0.15, ge=0, le=1)
    start: float = Field(default=0, ge=0)
    loop: bool = True
    ducking: bool = True
    fade_seconds: float = Field(default=1, ge=0, le=10)


class CaptionStyle(StrictModel):
    """Aspecto de los subtitulos; el panel y la exportacion usan los mismos campos."""
    template: Literal["clean", "highlight", "word", "bounce", "pop"] = "clean"
    color: str = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")
    accent: str = Field(default="#ffd166", pattern=r"^#[0-9a-fA-F]{6}$")
    size: int = Field(default=44, ge=16, le=120)
    position: Literal["bottom", "middle", "top", "auto"] = "bottom"
    # Emoji opcional: solo se dibuja si esta la fuente con licencia incluida.
    emoji: bool = False


class Settings(StrictModel):
    source_language: Literal["auto", "es", "en", "fr"] = "auto"
    subtitles: Literal["off", "original", "es", "en", "fr"] = "off"
    fit: Literal["contain", "crop"] = "contain"
    # "auto" follows the first cut: a phone video stays vertical.
    format: Literal["horizontal", "vertical", "auto"] = "horizontal"
    voice_enhancement: Literal["off", "studio", "ai"] = "off"
    voice_strength: float = Field(default=0.8, ge=0, le=1)
    music: MusicSettings = Field(default_factory=MusicSettings)
    caption_style: CaptionStyle = Field(default_factory=CaptionStyle)
    # Ver imagenes (enviar algunos fotogramas a Google) es opcional y apagado por defecto.
    vision: bool = False
    # Los montajes nuevos usan -14 LUFS; los antiguos conservan su -16.
    audio_profile: Literal["legacy", "v2"] = "legacy"
    style: Literal["dynamic", "elegant", "interview", "ad"] | None = None


def validate_settings(settings: Settings, assets: list[dict]) -> Settings:
    if settings.music.asset_id:
        asset = next((a for a in assets if a["id"] == settings.music.asset_id), None)
        if not asset or not asset["has_audio"]:
            raise ValueError("Elige un archivo con audio para la música")
        if settings.music.start >= asset["duration"]:
            raise ValueError("El inicio de la música debe estar dentro del archivo")
    return settings


class Zoom(StrictModel):
    """Acercamiento de un corte: va de `start` a `end` alrededor de un punto (0-1)."""
    start: float = Field(default=1, ge=1, le=3)
    end: float = Field(default=1.2, ge=1, le=3)
    x: float = Field(default=0.5, ge=0, le=1)
    y: float = Field(default=0.5, ge=0, le=1)


class Color(StrictModel):
    """Mismo calculo que los filtros CSS brightness, contrast y saturate del panel."""
    brightness: float = Field(default=1, ge=0.5, le=1.5)
    contrast: float = Field(default=1, ge=0.5, le=1.5)
    saturation: float = Field(default=1, ge=0, le=2)


class Overlay(StrictModel):
    """Titulo, imagen o toma de apoyo encima del video. Tiempos del montaje; x e y son el centro (0-1)."""
    id: str = Field(default_factory=lambda: uuid.uuid4().hex, min_length=1, max_length=64)
    kind: Literal["text", "image", "video"] = "text"
    text: str = Field(default="", max_length=200)
    asset_id: str | None = None
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    x: float = Field(default=0.5, ge=0, le=1)
    y: float = Field(default=0.2, ge=0, le=1)
    # Texto: tamano sobre 1080 de alto. Imagen: tanto por ciento del ancho.
    size: float = Field(default=72, ge=5, le=200)
    color: str = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")
    box: bool = False
    fade: bool = True

    @model_validator(mode="after")
    def complete(self):
        if self.end - self.start < 0.1:
            raise ValueError("El título o la imagen debe durar al menos 0,1 s")
        if self.kind == "text" and not self.text.strip():
            raise ValueError("Escribe el texto del título")
        if self.kind in ("image", "video") and not self.asset_id:
            raise ValueError("Elige la imagen o toma de apoyo que va encima")
        return self


class Transition(StrictModel):
    """Transicion hacia este corte desde el anterior. Acorta el montaje lo que duran."""
    type: Literal["mix", "slide", "zoom", "fade"] = "mix"
    seconds: float = Field(default=0.35, ge=0.1, le=1.5)


class Segment(StrictModel):
    asset_id: str
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    audio_id: str | None = None
    audio_start: float | None = Field(default=None, ge=0)
    note: str = Field(default="", max_length=1000)
    speed: float = Field(default=1, ge=0.5, le=2)
    zoom: Zoom | None = None
    color: Color | None = None
    fade_in: float = Field(default=0, ge=0, le=2)
    fade_out: float = Field(default=0, ge=0, le=2)
    fade_color: Literal["black", "white"] = "black"
    transition: Transition | None = None

    @model_validator(mode="after")
    def ordered(self):
        if self.end <= self.start:
            raise ValueError("El final debe ser mayor que el inicio")
        if self.audio_start is not None and self.audio_id is None:
            raise ValueError("audio_start necesita audio_id")
        return self


class Clip(StrictModel):
    title: str = Field(min_length=1, max_length=120)
    start: float = Field(ge=0)
    end: float = Field(gt=0)


class Caption(StrictModel):
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    text: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def ordered(self):
        if self.end <= self.start:
            raise ValueError("El subtítulo debe terminar después de empezar")
        return self


class SubtitleWord(StrictModel):
    text: str = Field(min_length=1, max_length=42)
    start: float = Field(ge=0)
    end: float = Field(gt=0)


class Subtitle(StrictModel):
    """Subtitulo ligado al archivo original (start y end son tiempo de archivo)."""
    id: str = Field(default_factory=lambda: uuid.uuid4().hex, min_length=1, max_length=64)
    asset_id: str
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    text: str = Field(min_length=1, max_length=2000)
    words: list[SubtitleWord] = Field(default_factory=list, max_length=200)
    edited: bool = False

    @model_validator(mode="after")
    def ordered(self):
        if self.end <= self.start:
            raise ValueError("El subtítulo debe terminar después de empezar")
        return self


class Plan(StrictModel):
    segments: list[Segment] = Field(default_factory=list, max_length=500)
    clips: list[Clip] = Field(default_factory=list, max_length=30)
    captions: list[Caption] | None = Field(default=None, max_length=3000)
    # Si existe manda sobre `captions`; `captions` queda para montajes antiguos.
    subtitles: list[Subtitle] | None = Field(default=None, max_length=3000)
    overlays: list[Overlay] = Field(default_factory=list, max_length=100)


def validate_plan(plan: Plan, assets: list[dict]) -> Plan:
    index = {a["id"]: a for a in assets}
    for segment in plan.segments:
        if segment.asset_id not in index:
            raise ValueError("El plan menciona un archivo inexistente")
        asset = index[segment.asset_id]
        if asset.get("is_image"):
            raise ValueError("Las imágenes van encima del vídeo, no como corte")
        if segment.end > asset["duration"] + 0.05:
            raise ValueError(f"El corte supera la duración de {asset['name']}")
        duration = segment.end - segment.start
        if segment.audio_id:
            audio = index.get(segment.audio_id)
            if not audio or not audio["has_audio"]:
                raise ValueError("La pista de audio no existe o no tiene audio")
            start = segment.audio_start if segment.audio_start is not None else segment.start
            if start + duration > audio["duration"] + 0.05:
                raise ValueError("El corte supera la duración del audio separado")
    total = timing.plan_length(plan)
    for clip in plan.clips:
        if not math.isfinite(clip.end) or clip.end <= clip.start or clip.end > total + 0.01:
            raise ValueError("Los clips deben estar dentro del podcast montado")
    for caption in plan.captions or []:
        if caption.end > total + 0.01:
            raise ValueError("Los subtítulos deben estar dentro del podcast montado")
    names: set[str] = set()
    for overlay in plan.overlays:
        if overlay.id in names:
            raise ValueError("Hay dos títulos o imágenes con el mismo identificador")
        names.add(overlay.id)
        if overlay.end > total + 0.05:
            raise ValueError("Los títulos y las imágenes deben estar dentro del montaje")
        if overlay.kind == "image" and not index.get(overlay.asset_id, {}).get("is_image"):
            raise ValueError("Esa imagen no está en el montaje")
        if overlay.kind == "video" and not index.get(overlay.asset_id, {}).get("has_video"):
            raise ValueError("Esa toma de apoyo no es un vídeo del montaje")
    seen: set[str] = set()
    for subtitle in plan.subtitles or []:
        if subtitle.id in seen:
            raise ValueError("Hay dos subtítulos con el mismo identificador")
        seen.add(subtitle.id)
        asset = index.get(subtitle.asset_id)
        if not asset:
            raise ValueError("El subtítulo menciona un archivo inexistente")
        if subtitle.end > asset["duration"] + 0.05:
            raise ValueError("El subtítulo supera la duración de su archivo")
        previous = 0.0
        for word in subtitle.words:
            if word.end <= word.start or word.start < previous - 0.05 or word.end > asset["duration"] + 0.05:
                raise ValueError("Las palabras del subtítulo deben ir en orden y dentro del archivo")
            previous = word.start
    return plan


def slice_plan(plan: Plan, start: float, end: float) -> Plan:
    """Clip times belong to the OUTPUT timeline, not to the source files."""
    result = []
    cursor = 0.0
    for segment in plan.segments:
        duration = timing.segment_length(segment)
        left, right = max(start, cursor), min(end, cursor + duration)
        if right > left:
            result.append(Segment(**timing.cut_segment(segment.model_dump(), left - cursor, right - cursor)))
        cursor += duration
    captions = None if plan.captions is None else [Caption(start=max(start, c.start)-start, end=min(end, c.end)-start, text=c.text) for c in plan.captions if min(end, c.end)>max(start, c.start)]
    subtitles = None if plan.subtitles is None else [s.model_dump() for s in plan.subtitles]
    overlays = [{**o.model_dump(), "start": max(start, o.start) - start, "end": min(end, o.end) - start}
                for o in plan.overlays if min(end, o.end) - max(start, o.start) >= 0.1]
    if result:
        result[0].transition = None
    return Plan(segments=result, captions=captions, subtitles=subtitles, overlays=overlays)


def captions_to_subtitles(plan: Plan, assets: list[dict] | None = None) -> list[dict] | None:
    """Convierte subtitulos antiguos (tiempo de montaje) a subtitulos ligados al archivo.

    Mantiene el texto corregido y reparte una frase entre los cortes que toca.
    """
    if plan.subtitles is not None:
        return [s.model_dump() for s in plan.subtitles]
    if not plan.captions:
        return None
    result: list[dict] = []
    for caption in plan.captions:
        at = 0.0
        for segment in plan.segments:
            length = timing.segment_length(segment)
            left, right = max(caption.start, at), min(caption.end, at + length)
            if right - left > 0.001:
                speed = timing.segment_speed(segment)
                audio = bool(segment.audio_id)
                base = (segment.audio_start if segment.audio_start is not None else segment.start) if audio else segment.start
                start = base + (left - at) * speed
                end = base + (right - at) * speed
                result.append({
                    "id": uuid.uuid4().hex,
                    "asset_id": segment.audio_id if audio else segment.asset_id,
                    "start": round(start, 3), "end": round(end, 3),
                    "text": caption.text, "words": [], "edited": True,
                })
            at += length
    return result or None
