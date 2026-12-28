"""Subtitulos: transcripcion local opcional con tiempo por palabra, agrupacion
en bloques cortos y exportacion ASS sin ordenes de formato inyectadas.
"""
from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path
from typing import Callable

from . import storage
from .models import CaptionStyle

MAX_WORDS = 7
MAX_LINES = 2
MAX_LINE_CHARS = 42
PAUSE_SECONDS = 0.35
MIN_DURATION = 0.5
DEFAULT_LANGUAGE = "es"
FONT = "Instrument Sans"
FONTS = Path(__file__).parent / "resources" / "fonts"
EMOJI_FONT = FONTS / "NotoEmoji.ttf"
# Emoji opcional: solo palabras claras, con fuente OFL incluida (subconjunto de Noto Emoji,
# glifos monocromos: libass no dibuja las tablas de color de Noto Color Emoji).
EMOJI_WORDS = {
    "fuego": "🔥", "truco": "🎯", "secreto": "🤫", "facil": "✨", "fácil": "✨", "rapido": "⚡", "rápido": "⚡",
    "importante": "❗", "atencion": "❗", "atención": "❗", "cuidado": "⚠️", "mejor": "💪", "gratis": "🤑",
    "corazon": "❤️", "corazón": "❤️", "gracias": "🙏", "hola": "👋", "error": "❌", "nunca": "🚫", "siempre": "✅",
    "clave": "🔑", "dinero": "💰", "tiempo": "⏰", "casa": "🏠", "comida": "🍽️", "musica": "🎵", "música": "🎵",
    "video": "🎬", "vídeo": "🎬", "foto": "📸", "exito": "🚀", "éxito": "🚀", "idea": "💡",
}


def emoji_for(text: str) -> str:
    """Un emoji por bloque, segun la primera palabra clara. Vacio si no hay fuente o no toca."""
    if not EMOJI_FONT.is_file():
        return ""
    for token in re.findall(r"[a-záéíóúüñ]+", str(text).lower()):
        if token in EMOJI_WORDS:
            return EMOJI_WORDS[token]
    return ""
MODEL_NAME = "faster-whisper-small-int8"
MODEL_DIR = Path(os.getenv("AGNTIA_WHISPER_MODEL_DIR") or (Path(__file__).resolve().parent.parent / "models" / "faster-whisper-small"))
PUNCTUATION = (".", "!", "?", "…", ",", ";", ":", "。")


UNAVAILABLE = "Los subtítulos automáticos no están disponibles en este servidor: falta el modelo de transcripción."


class Transcriber:
    name = "none"

    def available(self) -> bool:
        return False

    def transcribe(self, path: Path, language: str, on_block: Callable[[dict], None], cancelled: Callable[[], bool]) -> None:
        raise ValueError(UNAVAILABLE)


class FasterWhisperTranscriber(Transcriber):
    """Interfaz local: faster-whisper small, int8, deteccion de voz, es por defecto.

    El modelo se incluye al construir la imagen; nunca se descarga al usarlo.
    """
    name = MODEL_NAME

    def available(self) -> bool:
        if not MODEL_DIR.is_dir():
            return False
        try:
            import faster_whisper  # noqa: F401
        except Exception:
            return False
        return True

    def transcribe(self, path: Path, language: str, on_block: Callable[[dict], None], cancelled: Callable[[], bool]) -> None:
        if not self.available():
            raise ValueError(UNAVAILABLE)
        from faster_whisper import WhisperModel
        model = WhisperModel(str(MODEL_DIR), device="cpu", compute_type="int8", cpu_threads=2)
        segments, _info = model.transcribe(str(path), language=None if language == "auto" else language, vad_filter=True, word_timestamps=True)
        for segment in segments:
            if cancelled():
                raise ValueError("Cancelado")
            words = []
            for word in segment.words or []:
                text = sanitize_word(getattr(word, "word", "") or "")
                if not text:
                    continue
                start, end = float(word.start), float(word.end)
                if end <= start:
                    end = start + 0.01
                words.append({"text": text, "start": round(start, 3), "end": round(end, 3)})
            if words:
                on_block({"start": words[0]["start"], "end": words[-1]["end"], "words": words})


# Solo en pruebas se sustituye por una implementacion controlada.
TRANSCRIBER: Transcriber | None = None


def active() -> Transcriber:
    return TRANSCRIBER if TRANSCRIBER is not None else FasterWhisperTranscriber()


def sanitize_word(value: str) -> str:
    text = re.sub(r"[\x00-\x1f\x7f-\x9f]+", " ", str(value))
    text = " ".join(text.split())
    return text[:MAX_LINE_CHARS]


def wrap_lines(words: list[dict], limit: int = MAX_LINE_CHARS, max_lines: int = MAX_LINES) -> list[str] | None:
    lines: list[str] = []
    current = ""
    for word in words:
        text = word["text"]
        if not current:
            current = text
        elif len(current) + 1 + len(text) <= limit:
            current += " " + text
        else:
            lines.append(current)
            current = text
        if len(lines) >= max_lines:
            return None
    if current:
        lines.append(current)
    if len(lines) > max_lines or any(len(line) > limit for line in lines):
        return None
    return lines


def group_words(words: list[dict]) -> list[dict]:
    """Bloques de 1 a 7 palabras, maximo 2 lineas de 42 caracteres.

    Corta en pausas mayores de 0,35 s y en puntuacion, sin solaparse, con
    duracion minima de 0,5 s (alargando el final si el siguiente lo permite).
    """
    clean = []
    for word in words:
        text = sanitize_word(word.get("text", ""))
        start, end = float(word.get("start", 0)), float(word.get("end", 0))
        if not text or end <= start:
            continue
        clean.append({"text": text, "start": start, "end": max(end, start + 0.01)})
    clean.sort(key=lambda item: (item["start"], item["end"]))
    blocks: list[dict] = []
    current: list[dict] = []

    def close(next_start: float | None):
        if not current:
            return
        start, end = current[0]["start"], max(item["end"] for item in current)
        if end - start < MIN_DURATION:
            end = start + MIN_DURATION
        if next_start is not None:
            end = min(end, max(next_start - 0.001, start + 0.01))
            if end <= start:
                end = start + 0.01
        text = "\n".join(wrap_lines(current) or [" ".join(item["text"] for item in current)])
        blocks.append({"start": round(start, 3), "end": round(end, 3), "text": text,
                       "words": [dict(item) for item in current]})
        current.clear()

    for index, word in enumerate(clean):
        next_start = clean[index + 1]["start"] if index + 1 < len(clean) else None
        if current:
            last = current[-1]
            pause = word["start"] - last["end"] > PAUSE_SECONDS
            ended = last["text"].endswith(PUNCTUATION)
            too_many = len(current) >= MAX_WORDS
            too_wide = wrap_lines(current + [word]) is None
            if pause or ended or too_many or too_wide:
                close(word["start"])
        current.append(word)
        if word["text"].endswith(PUNCTUATION):
            close(next_start)
    close(None)
    # Sin solapamientos tras alargar finales.
    for index in range(len(blocks) - 1):
        if blocks[index]["end"] > blocks[index + 1]["start"]:
            blocks[index]["end"] = round(max(blocks[index]["start"] + 0.01, blocks[index + 1]["start"] - 0.001), 3)
    return blocks


def blocks_to_subtitles(blocks: list[dict], asset_id: str) -> list[dict]:
    subtitles = []
    for block in blocks:
        grouped = group_words(block.get("words") or [{"text": block.get("text", ""), "start": block.get("start", 0), "end": block.get("end", 1)}])
        for item in grouped:
            subtitles.append({
                "id": uuid.uuid4().hex, "asset_id": asset_id,
                "start": item["start"], "end": item["end"], "text": item["text"],
                "words": item["words"], "edited": False,
            })
    return subtitles


def cache_path(sha256: str, language: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_-]", "", language or DEFAULT_LANGUAGE)
    return storage.DATA / "transcripts" / f"{sha256}-{MODEL_NAME}-{safe}.json"


def cached(sha256: str, language: str) -> list[dict] | None:
    path = cache_path(sha256, language)
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("blocks", [])
    except (OSError, ValueError):
        return None


def save_cache(sha256: str, language: str, blocks: list[dict]) -> None:
    path = cache_path(sha256, language)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps({"model": MODEL_NAME, "language": language or DEFAULT_LANGUAGE, "blocks": blocks}, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def ass_color(value: str) -> str:
    value = value.lstrip("#")
    red, green, blue = value[0:2], value[2:4], value[4:6]
    return f"&H00{blue}{green}{red}".upper()


def ass_escape(text: str) -> str:
    """El texto no puede abrir un bloque {\\...} ni saltar de linea del ASS."""
    clean = "".join(ch for ch in str(text) if ch in "\n\t" or ord(ch) >= 32)
    clean = clean.replace("\\", "／").replace("{", "(").replace("}", ")")
    return clean.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\N")


def ass_time(seconds: float) -> str:
    centis = max(0, int(round(seconds * 100)))
    hours, rest = divmod(centis, 360000)
    minutes, rest = divmod(rest, 6000)
    secs, centis = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def effective_position(style: CaptionStyle, width: int, height: int) -> str:
    """auto elige arriba o abajo; el motor lo cambia entero si tapa una cara (nunca por frase)."""
    if style.position != "auto":
        return style.position
    return "bottom"


def _bold_word(text: str, size: int) -> str:
    return "{\\fs%d\\b1}%s{\\fs%d\\b1}" % (max(10, round(size * 1.12)), text, size)


def ass(cues: list[dict], style: CaptionStyle, width: int, height: int, font: str = FONT, position: str | None = None) -> str:
    """ASS con cinco plantillas: Limpia, Destacada (caja), Palabra a palabra,
    Rebotando (palabra que cambia de color, bloque con rebote y palabra clave) y Pop."""
    scale = height / 1080.0
    size = max(12, int(round(style.size * scale)))
    where = position or effective_position(style, width, height)
    align = {"bottom": 2, "middle": 5, "top": 8}[where]
    # En vertical, deja libre la franja que tapan Instagram y TikTok en los estilos nuevos.
    safe = 0.16 if height > width and style.template in ("bounce", "pop") else 0.08
    margin_v = 0 if where == "middle" else int(round(height * (safe if where == "bottom" else 0.05)))
    color = ass_color(style.color)
    accent = ass_color(style.accent)
    if style.template == "highlight":
        border_style, outline, shadow, primary, secondary, outline_color, back_color, bold = 3, max(6, int(round(size * 0.28))), 0, color, color, "&H3314100D", "&H3314100D", -1
    elif style.template in ("word", "bounce", "pop"):
        # Karaoke: antes de decirlo sale en color base y al decirlo pasa al color de acento.
        border_style, outline, shadow, primary, secondary, outline_color, back_color, bold = 1, max(2, int(round(size * 0.06))), 1, accent, color, "&H00000000", "&H99000000", -1
    else:
        border_style, outline, shadow, primary, secondary, outline_color, back_color, bold = 1, max(2, int(round(size * 0.055))), 1, color, color, "&H00000000", "&H99000000", -1
    header = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,{font},{size},{primary},{secondary},{outline_color},{back_color},{bold},0,0,0,100,100,0,0,{border_style},{outline},{shadow},{align},{int(width * 0.06)},{int(width * 0.06)},{margin_v},1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text", "",
    ]
    rows = []
    for cue in sorted(cues, key=lambda item: (item["start"], item["end"])):
        start, end = float(cue["start"]), float(cue["end"])
        if end <= start:
            continue
        if style.template in ("word", "bounce", "pop") and cue.get("words"):
            pieces = []
            words = [word for word in cue["words"] if word.get("text")]
            keyword = ""
            if style.template == "bounce":
                # Palabra clave: la mas larga que no sea una muletilla corta.
                content = [w["text"] for w in words if len(re.sub(r"\W", "", w["text"])) >= 5]
                keyword = max(content, key=len) if content else ""
            for index, word in enumerate(words):
                until = words[index + 1]["start"] if index + 1 < len(words) else end
                duration = max(0.01, min(end, float(until)) - float(word["start"]))
                shown = ass_escape(word["text"])
                if keyword and word["text"] == keyword and style.template == "bounce":
                    shown = _bold_word(shown, size)
                pieces.append(f"{{\\kf{max(1, int(round(duration * 100)))}}}{shown} ")
            text = "".join(pieces).rstrip()
            if not text:
                continue
            if style.template in ("bounce", "pop"):
                # Entrada con un rebote corto del bloque entero, no de cada palabra.
                bounce = r"{\fad(60,80)\fscx86\fscy86\t(0,140,\fscx108\fscy108)\t(140,260,\fscx100\fscy100)}"
                text = bounce + text
        else:
            text = ass_escape(cue["text"])
        if style.emoji:
            marker = emoji_for(cue.get("text", ""))
            if marker:
                # Fuente propia para el emoji: libass no hace fallback a otro archivo por su cuenta.
                text = text + r" {\fnNoto Emoji}" + marker
        rows.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Default,,0,0,0,,{text}")
    return "\n".join(header + rows) + "\n"


def titles_ass(overlays: list, width: int, height: int) -> str:
    """Títulos del montaje. x e y son el centro del texto, igual que en el panel."""
    head = "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding"
    margin = int(width * 0.05)
    styles, rows = [], []
    for number, item in enumerate(overlays):
        size = max(10, round(item.size * height / 1080))
        border, outline, line = (3, round(size * 0.22), "&H3314100D") if item.box else (1, max(1, round(size * 0.05)), "&H00000000")
        color = ass_color(item.color)
        styles.append(f"Style: T{number},{FONT},{size},{color},{color},{line},{line},-1,0,0,0,100,100,0,0,{border},{outline},0,5,{margin},{margin},0,1")
        fade = "\\fad(250,250)" if item.fade else ""
        rows.append(f"Dialogue: 0,{ass_time(item.start)},{ass_time(item.end)},T{number},,0,0,0,,{{\\pos({round(item.x * width)},{round(item.y * height)}){fade}}}{ass_escape(item.text)}")
    return "\n".join(["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {width}", f"PlayResY: {height}", "WrapStyle: 0", "ScaledBorderAndShadow: yes", "",
                      "[V4+ Styles]", head, *styles, "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text", *rows]) + "\n"



def place_blocks(pid: str, asset_id: str, blocks: list[dict], group: str, actor: str, tool: str) -> int:
    """Guarda subtitulos de una tanda con el mismo grupo; cada tanda es un cambio."""
    import copy

    from .models import Plan, validate_plan
    incoming = blocks_to_subtitles(blocks, asset_id)
    if not incoming:
        return 0
    with storage.LOCK:
        project = storage.read(pid)
        before_plan = copy.deepcopy(project["plan"])
        before_settings = copy.deepcopy(project["settings"])
        plan = project["plan"]
        existing = list(plan.get("subtitles") or [])
        added = 0
        for item in incoming:
            overlap = any(
                old.get("asset_id") == asset_id
                and min(float(old["end"]), float(item["end"])) - max(float(old["start"]), float(item["start"])) > 0.05
                for old in existing
            )
            if overlap:
                continue
            existing.append(item)
            added += 1
        if not added:
            return 0
        existing.sort(key=lambda item: (item["start"], item["end"]))
        plan["subtitles"] = existing
        # Ponerlos es quererlos ver: también en el vídeo exportado.
        if project["settings"]["subtitles"] == "off":
            project["settings"]["subtitles"] = "original"
        validate_plan(Plan.model_validate(plan), project["assets"])
        project["revision"] += 1
        storage.record(project, before_plan, before_settings, actor=actor, tool=tool or "captions", group=group)
        storage.write(project)
        return added


def transcribe_project(pid: str, asset_id: str, language: str, group: str | None, actor: str, tool: str,
                       progress=lambda message: None) -> dict:
    """Transcribe en bloques y coloca cada bloque al terminar (cola principal)."""
    import time

    from . import jobs
    project = storage.read(pid)
    asset = next((item for item in project["assets"] if item["id"] == asset_id), None)
    if not asset or not asset["has_audio"]:
        raise ValueError("El archivo no tiene voz para transcribir")
    language = language or DEFAULT_LANGUAGE
    transcriber = active()
    if not transcriber.available():
        raise ValueError(UNAVAILABLE)
    started = time.monotonic()
    run_group = group or uuid.uuid4().hex
    blocks = cached(asset["sha256"], language)
    added = 0
    if blocks is None:
        progress("Transcribiendo")
        collected: list[dict] = []

        def on_block(block: dict):
            nonlocal added
            collected.append(block)
            added += place_blocks(pid, asset_id, [block], run_group, actor, tool)

        transcriber.transcribe(storage.asset_path(pid, asset), language, on_block, jobs.cancelled)
        save_cache(asset["sha256"], language, collected)
        blocks = collected
    else:
        progress("Colocando subtítulos")
        added = place_blocks(pid, asset_id, blocks, run_group, actor, tool)
    elapsed = time.monotonic() - started
    minutes = max(float(asset.get("duration") or 0.0) / 60.0, 0.01)
    rss = 0.0
    try:
        import resource
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    except Exception:
        pass
    return {"added": added, "blocks": len(blocks), "seconds_per_minute": round(elapsed / minutes, 3),
            "rss_mb": round(rss, 1), "revision": storage.read(pid)["revision"]}
