"""Unico calculo del tiempo: archivo -> montaje y montaje -> archivo.

Todas las sumas de duraciones del motor pasan por aqui. `second` es tiempo de
archivo cuando la funcion lo dice, y tiempo de montaje en el resto.
"""
from __future__ import annotations

from typing import Any

EPS = 1e-6


def _get(item: Any, key: str, default: Any = None) -> Any:
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def segment_speed(segment: Any) -> float:
    speed = float(_get(segment, "speed", 1) or 1)
    return speed if speed > 0 else 1.0


def segment_length(segment: Any) -> float:
    """Segundos que ocupa un corte en el resultado."""
    length = (float(_get(segment, "end")) - float(_get(segment, "start"))) / segment_speed(segment)
    return max(0.0, length)


def plan_length(plan: Any) -> float:
    return sum(segment_length(segment) for segment in (_get(plan, "segments", []) or []))


def _audio_range(segment: Any) -> tuple[float, float] | None:
    if not _get(segment, "audio_id"):
        return None
    start = float(_get(segment, "start"))
    audio_start = _get(segment, "audio_start")
    begin = float(audio_start) if audio_start is not None else start
    return begin, begin + (float(_get(segment, "end")) - start)


def to_output(plan: Any, asset_id: str, second: float) -> list[float]:
    """Puntos del montaje donde aparece `second` del archivo `asset_id`.

    Puede devolver varios puntos: un mismo trozo puede repetirse. Vale tanto
    para la imagen como para la voz de otro archivo (`audio_id`).
    """
    points: list[float] = []
    cursor = 0.0
    for segment in _get(plan, "segments", []) or []:
        speed = segment_speed(segment)
        length = segment_length(segment)
        start, end = float(_get(segment, "start")), float(_get(segment, "end"))
        if _get(segment, "asset_id") == asset_id and start - EPS <= second <= end + EPS:
            points.append(cursor + (min(max(second, start), end) - start) / speed)
        voice = _audio_range(segment)
        if _get(segment, "audio_id") == asset_id and voice:
            begin, finish = voice
            if begin - EPS <= second <= finish + EPS:
                points.append(cursor + (min(max(second, begin), finish) - begin) / speed)
        cursor += length
    points.sort()
    unique: list[float] = []
    for point in points:
        if not unique or abs(point - unique[-1]) > EPS:
            unique.append(point)
    return unique


def to_source(plan: Any, second: float) -> dict | None:
    """Corte y segundo del archivo que suenan en `second` del montaje."""
    segments = list(_get(plan, "segments", []) or [])
    total = plan_length(plan)
    if second < -EPS or second > total + EPS:
        return None
    cursor = 0.0
    for index, segment in enumerate(segments):
        speed = segment_speed(segment)
        length = segment_length(segment)
        finish = cursor + length
        last = index == len(segments) - 1
        at_boundary = abs(second - finish) <= EPS and not last
        if (cursor - EPS <= second <= finish + EPS) and (second < finish - EPS or last or not at_boundary):
            offset = min(max(second - cursor, 0.0), length) * speed
            start = float(_get(segment, "start"))
            voice = _audio_range(segment)
            return {
                "index": index,
                "asset_id": _get(segment, "asset_id"),
                "source_time": round(start + offset, 6),
                "audio_id": _get(segment, "audio_id"),
                "audio_time": round(voice[0] + offset, 6) if voice else None,
            }
        cursor = finish
    return None


def project_subtitles(plan: Any, subtitles: list[Any]) -> list[dict]:
    """Lleva subtitulos guardados en tiempo de archivo al tiempo del montaje.

    Si un subtitulo se corta por la mitad, sale una parte en cada trozo que lo
    conserva y las palabras se reparten entre las partes.
    """
    cues: list[dict] = []
    cursor = 0.0
    for segment in _get(plan, "segments", []) or []:
        speed = segment_speed(segment)
        length = segment_length(segment)
        start, end = float(_get(segment, "start")), float(_get(segment, "end"))
        voice = _audio_range(segment)
        for subtitle in subtitles:
            asset = _get(subtitle, "asset_id")
            source = None
            if asset == _get(segment, "asset_id"):
                source = (start, end)
            elif voice and asset == _get(segment, "audio_id"):
                source = voice
            if not source:
                continue
            begin, finish = source
            left = max(begin, float(_get(subtitle, "start")))
            right = min(finish, float(_get(subtitle, "end")))
            if right - left <= EPS:
                continue
            words = []
            for word in _get(subtitle, "words", []) or []:
                w_start, w_end = max(begin, float(_get(word, "start"))), min(finish, float(_get(word, "end")))
                w_left, w_right = max(w_start, left), min(w_end, right)
                if w_right - w_left <= EPS:
                    continue
                words.append({
                    "text": _get(word, "text"),
                    "start": round(cursor + (w_left - begin) / speed, 6),
                    "end": round(cursor + (w_right - begin) / speed, 6),
                })
            cues.append({
                "id": _get(subtitle, "id"),
                "start": round(cursor + (left - begin) / speed, 6),
                "end": round(cursor + (right - begin) / speed, 6),
                "text": _get(subtitle, "text"),
                "words": words,
            })
        cursor += length
    return sorted(cues, key=lambda cue: (cue["start"], cue["end"]))
