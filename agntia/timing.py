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


def transition_seconds(segment: Any, previous: Any = None) -> float:
    """Segundos que se solapan este corte y el anterior por la transicion."""
    if previous is None:
        return 0.0
    transition = _get(segment, "transition", None)
    if not transition:
        return 0.0
    seconds = float(_get(transition, "seconds", 0.35) or 0)
    if seconds <= 0:
        return 0.0
    return min(seconds, segment_length(segment) * 0.5, segment_length(previous) * 0.5)


def _layout(plan: Any) -> tuple[list[Any], list[float], list[float]]:
    segments = list(_get(plan, "segments", []) or [])
    starts: list[float] = []
    ends: list[float] = []
    cursor = 0.0
    previous = None
    for segment in segments:
        overlap = transition_seconds(segment, previous)
        start = max(0.0, cursor - overlap) if previous is not None else 0.0
        starts.append(start)
        ends.append(start + segment_length(segment))
        cursor = ends[-1]
        previous = segment
    return segments, starts, ends


def segment_starts(plan: Any) -> list[float]:
    """Segundo del montaje en el que empieza cada corte (con transiciones incluidas)."""
    return _layout(plan)[1]


def plan_length(plan: Any) -> float:
    _segments, _starts, ends = _layout(plan)
    return round(ends[-1], 6) if ends else 0.0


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
    segments, starts, _ends = _layout(plan)
    for index, segment in enumerate(segments):
        speed = segment_speed(segment)
        at = starts[index]
        start, end = float(_get(segment, "start")), float(_get(segment, "end"))
        if _get(segment, "asset_id") == asset_id and start - EPS <= second <= end + EPS:
            points.append(at + (min(max(second, start), end) - start) / speed)
        voice = _audio_range(segment)
        if _get(segment, "audio_id") == asset_id and voice:
            begin, finish = voice
            if begin - EPS <= second <= finish + EPS:
                points.append(at + (min(max(second, begin), finish) - begin) / speed)
    points.sort()
    unique: list[float] = []
    for point in points:
        if not unique or abs(point - unique[-1]) > EPS:
            unique.append(point)
    return unique


def to_source(plan: Any, second: float) -> dict | None:
    """Corte y segundo del archivo que suenan en `second` del montaje."""
    segments, starts, ends = _layout(plan)
    total = ends[-1] if ends else 0.0
    if second < -EPS or second > total + EPS:
        return None
    for index, segment in enumerate(segments):
        speed = segment_speed(segment)
        length = segment_length(segment)
        start_at = starts[index]
        last = index == len(segments) - 1
        finish = ends[index] if last else starts[index + 1]
        at_boundary = abs(second - finish) <= EPS and not last
        if (start_at - EPS <= second <= finish + EPS) and (second < finish - EPS or last or not at_boundary):
            offset = min(max(second - start_at, 0.0), length) * speed
            start = float(_get(segment, "start"))
            voice = _audio_range(segment)
            return {
                "index": index,
                "asset_id": _get(segment, "asset_id"),
                "source_time": round(start + offset, 6),
                "audio_id": _get(segment, "audio_id"),
                "audio_time": round(voice[0] + offset, 6) if voice else None,
            }
    return None


def project_subtitles(plan: Any, subtitles: list[Any]) -> list[dict]:
    """Lleva subtitulos guardados en tiempo de archivo al tiempo del montaje.

    Si un subtitulo se corta por la mitad, sale una parte en cada trozo que lo
    conserva y las palabras se reparten entre las partes.
    """
    cues: list[dict] = []
    segments, starts, ends = _layout(plan)
    for index, segment in enumerate(segments):
        speed = segment_speed(segment)
        at = starts[index]
        last = index == len(segments) - 1
        window_end = ends[index] if last else starts[index + 1]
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
            # Lo que cae dentro de la transicion ya no tiene subtitulo encima: lo lleva el corte siguiente.
            allowed = begin + (window_end - at) * speed
            left = max(begin, float(_get(subtitle, "start")))
            right = min(finish, float(_get(subtitle, "end")), allowed)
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
                    "start": round(at + (w_left - begin) / speed, 6),
                    "end": round(at + (w_right - begin) / speed, 6),
                })
            cues.append({
                "id": _get(subtitle, "id"),
                "start": round(at + (left - begin) / speed, 6),
                "end": round(at + (right - begin) / speed, 6),
                "text": _get(subtitle, "text"),
                "words": words,
            })
    return sorted(cues, key=lambda cue: (cue["start"], cue["end"]))


def cut_segment(segment: dict, left: float, right: float) -> dict:
    """Trozo [left, right] de un corte, en segundos del montaje. Unica forma de partir un corte.

    La voz separada avanza igual, el zoom sigue por donde iba y cada fundido se
    queda en el extremo que le corresponde.
    """
    speed, length = segment_speed(segment), segment_length(segment)
    piece = {**segment, "start": round(float(segment["start"]) + left * speed, 6),
             "end": round(float(segment["start"]) + right * speed, 6)}
    if segment.get("audio_id"):
        base = segment.get("audio_start")
        piece["audio_start"] = round((float(segment["start"]) if base is None else float(base)) + left * speed, 6)
    zoom = segment.get("zoom")
    if zoom and length > EPS:
        step = (zoom["end"] - zoom["start"]) / length
        piece["zoom"] = {**zoom, "start": round(zoom["start"] + step * left, 6), "end": round(zoom["start"] + step * right, 6)}
    if left > EPS and segment.get("fade_in"):
        piece["fade_in"] = 0.0
    if right < length - EPS and segment.get("fade_out"):
        piece["fade_out"] = 0.0
    if left > EPS and segment.get("transition"):
        piece["transition"] = None
    return piece


def follow_overlays(before: Any, after: Any) -> list[dict]:
    """Titulos e imagenes siguen a lo que tenian debajo cuando cambian los cortes."""
    result = []
    segments = _get(before, "segments", []) or []
    for overlay in _get(before, "overlays", None) or []:
        item = dict(overlay) if isinstance(overlay, dict) else overlay.model_dump()
        pieces, cursor = [], 0.0
        for segment in segments:
            length, speed = segment_length(segment), segment_speed(segment)
            left, right = max(item["start"], cursor), min(item["end"], cursor + length)
            if right - left > EPS:
                begin = float(_get(segment, "start"))
                pieces.append((_get(segment, "asset_id"), begin + (left - cursor) * speed, begin + (right - cursor) * speed))
            cursor += length
        found = []
        segments_after, starts_after, _ends = _layout(after)
        for index, segment in enumerate(segments_after):
            at, speed, begin = starts_after[index], segment_speed(segment), float(_get(segment, "start"))
            for asset, left, right in pieces:
                a, b = max(left, begin), min(right, float(_get(segment, "end")))
                if asset == _get(segment, "asset_id") and b - a > EPS:
                    found.append((at + (a - begin) / speed, at + (b - begin) / speed))
        groups: list[list[float]] = []
        for left, right in sorted(found):
            if groups and left - groups[-1][1] <= 0.05:
                groups[-1][1] = max(groups[-1][1], right)
            else:
                groups.append([left, right])
        if groups:
            left, right = max(groups, key=lambda group: group[1] - group[0])
            if right - left >= 0.1:
                result.append({**item, "start": round(left, 3), "end": round(right, 3)})
    return result
