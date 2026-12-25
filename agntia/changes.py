"""Pasos de un cambio de montaje: se calculan comparando antes y despues.

Regla de oro: `apply(antes, pasos)` tiene que dar exactamente `despues`. Si no
se puede garantizar, se devuelve un unico paso `replace`. Nunca se ensena algo
que no haya pasado por esa comprobacion.
"""
from __future__ import annotations

import copy
import json

from .timing import cut_segment, project_subtitles, segment_length, segment_speed

EPS = 1e-6
PLAN_KEYS = {"segments", "clips", "captions", "subtitles", "overlays"}

LABELS = {
    "fit": "el encaje", "format": "el formato", "voice_enhancement": "la voz",
    "voice_strength": "la fuerza de voz", "subtitles": "los subtítulos",
    "source_language": "el idioma", "caption_style": "el estilo de subtítulos",
    "music.volume": "el volumen de la música", "music.start": "el inicio de la música",
    "music.loop": "la repetición", "music.ducking": "bajar la música con voz",
    "music.asset_id": "la música", "music.fade_seconds": "el fundido",
}


def _num(value: float) -> str:
    return f"{value:.1f}".replace(".", ",")


def _clean(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return round(float(value), 6)
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(item) for item in value]
    return value


def _key(value) -> str:
    return json.dumps(_clean(value), ensure_ascii=False, sort_keys=True)


_speed, _length, _slice = segment_speed, segment_length, cut_segment


def _remove_interval(plan: dict, at: float, duration: float) -> None:
    start, end = max(0.0, at), max(0.0, at + duration)
    pieces, cursor = [], 0.0
    for segment in plan.get("segments", []):
        length = _length(segment)
        left, right = cursor, cursor + length
        cursor = right
        cut_left, cut_right = max(start, left) - left, min(end, right) - left
        if cut_right <= cut_left + EPS:
            pieces.append(segment)
            continue
        if cut_left > EPS:
            pieces.append(_slice(segment, 0.0, cut_left))
        if length - cut_right > EPS:
            pieces.append(_slice(segment, cut_right, length))
    plan["segments"] = pieces


def _insert_segment(plan: dict, at: float, segment: dict) -> None:
    segments, cursor = plan.get("segments", []), 0.0
    for index, current in enumerate(segments):
        length = _length(current)
        if at < cursor + length - EPS:
            offset = max(0.0, at - cursor)
            if offset <= EPS:
                segments.insert(index, copy.deepcopy(segment))
            elif length - offset <= EPS:
                segments.insert(index + 1, copy.deepcopy(segment))
            else:
                segments[index:index + 1] = [_slice(current, 0.0, offset), copy.deepcopy(segment), _slice(current, offset, length)]
            return
        cursor += length
    segments.append(copy.deepcopy(segment))


def _split(plan: dict, at: float) -> None:
    segments, cursor = plan.get("segments", []), 0.0
    for index, current in enumerate(segments):
        length = _length(current)
        if cursor + EPS < at < cursor + length - EPS:
            offset = at - cursor
            segments[index:index + 1] = [_slice(current, 0.0, offset), _slice(current, offset, length)]
            return
        cursor += length


def apply(before: dict, steps: list[dict]) -> dict:
    """Aplica pasos a un estado {plan, settings}. No modifica `before`."""
    state = copy.deepcopy({"plan": before.get("plan", {}), "settings": before.get("settings", {})})
    plan, settings = state["plan"], state["settings"]
    for step in steps or []:
        kind = step.get("type")
        if kind == "replace":
            after = step["after"]
            plan = copy.deepcopy(after.get("plan", {}))
            settings = copy.deepcopy(after.get("settings", {}))
        elif kind == "setting":
            key, value = step["key"], step["after"]
            if key.startswith("music."):
                settings.setdefault("music", {})[key.split(".", 1)[1]] = copy.deepcopy(value)
            else:
                settings[key] = copy.deepcopy(value)
        elif kind in ("remove", "trim"):
            _remove_interval(plan, float(step["at"]), float(step["duration"]))
        elif kind == "split":
            _split(plan, float(step["at"]))
        elif kind == "insert":
            _insert_segment(plan, float(step["at"]), step["segment"])
        elif kind == "move":
            segments = plan.get("segments", [])
            index, target = int(step["index"]), int(step["to"])
            if 0 <= index < len(segments) and 0 <= target < len(segments):
                segment = segments.pop(index)
                segments.insert(target, segment)
        elif kind == "effect":
            plan["segments"][int(step["index"])] = copy.deepcopy(step["after"])
        elif kind == "overlays_follow":
            plan["overlays"] = copy.deepcopy(step["after"])
        elif kind == "overlay_add":
            plan["overlays"] = (plan.get("overlays") or []) + [copy.deepcopy(step["overlay"])]
        elif kind == "overlay_edit":
            plan["overlays"] = [copy.deepcopy(step["after"]) if item["id"] == step["id"] else item for item in plan.get("overlays") or []]
        elif kind == "overlay_remove":
            plan["overlays"] = [item for item in plan.get("overlays") or [] if item["id"] != step["id"]]
        elif kind == "caption_add":
            if "subtitle" in step:
                if not isinstance(plan.get("subtitles"), list):
                    plan["subtitles"] = []
                plan["subtitles"].append(copy.deepcopy(step["subtitle"]))
            else:
                if not isinstance(plan.get("captions"), list):
                    plan["captions"] = []
                plan["captions"].append(copy.deepcopy(step["caption"]))
        elif kind == "caption_edit":
            if "id" in step:
                for index, item in enumerate(plan.get("subtitles") or []):
                    if item.get("id") == step["id"]:
                        plan["subtitles"][index] = copy.deepcopy(step["after"])
                        break
            else:
                captions = plan.get("captions")
                if isinstance(captions, list) and 0 <= int(step["index"]) < len(captions):
                    captions[int(step["index"])] = copy.deepcopy(step["caption"])
        elif kind == "caption_remove":
            if "id" in step:
                plan["subtitles"] = [item for item in (plan.get("subtitles") or []) if item.get("id") != step["id"]]
            else:
                captions = plan.get("captions")
                if isinstance(captions, list) and 0 <= int(step["index"]) < len(captions):
                    captions.pop(int(step["index"]))
        elif kind == "clips":
            plan["clips"] = copy.deepcopy(step["clips"])
    return {"plan": plan, "settings": settings}


def _replace(before: dict, after: dict) -> dict:
    return {"type": "replace", "at": 0.0, "text": "Cambio el montaje",
            "before": copy.deepcopy(before), "after": copy.deepcopy(after)}


EXTRAS = ("note", "speed", "zoom", "color", "fade_in", "fade_out", "fade_color")
EFFECTS = {"speed": "la velocidad", "zoom": "el zoom", "color": "el color", "fade_in": "el fundido de entrada",
           "fade_out": "el fundido de salida", "fade_color": "el color del fundido", "note": "la nota",
           "audio_id": "el sonido", "audio_start": "el sonido"}


def _effect_text(old: dict, new: dict) -> str:
    changed = [key for key in EFFECTS if _key(old.get(key)) != _key(new.get(key))]
    if changed == ["speed"]:
        return f"Pongo el corte a velocidad {_num(_speed(new))}×"
    if changed == ["zoom"]:
        return "Hago zoom en el corte" if new.get("zoom") else "Quito el zoom del corte"
    names = list(dict.fromkeys(EFFECTS[key] for key in changed))
    return "Cambio " + (" y ".join([", ".join(names[:-1]), names[-1]]) if len(names) > 1 else names[0] if names else "el corte")


def _overlay_text(item: dict) -> str:
    return f"el título «{_subtitle_text(item.get('text', ''))}»" if item.get("kind") == "text" else "una imagen"


def _overlay_steps(old_list: list, new_list: list) -> list[dict]:
    old, new = {item["id"]: item for item in old_list}, {item["id"]: item for item in new_list}
    made = [{"type": "overlay_remove", "id": key, "at": item["start"], "text": f"Quito {_overlay_text(item)}"} for key, item in old.items() if key not in new]
    made += [{"type": "overlay_edit", "id": key, "at": item["start"], "duration": item["end"] - item["start"], "before": old[key], "after": item,
              "text": f"Cambio {_overlay_text(item)}"} for key, item in new.items() if key in old and old[key] != item]
    return made + [{"type": "overlay_add", "at": item["start"], "duration": item["end"] - item["start"], "overlay": item,
                    "text": f"Pongo {_overlay_text(item)}"} for key, item in new.items() if key not in old]


def _segment_steps(before_plan: dict, after_plan: dict, tool: str = "edit") -> list[dict] | None:
    """Caso frecuente: el resultado son trozos del original en el mismo orden."""
    before_segments = before_plan.get("segments", [])
    after_segments = after_plan.get("segments", [])
    positions = []  # (inicio, fin) en la linea de tiempo anterior
    starts, cursor = [], 0.0
    for segment in before_segments:
        starts.append(cursor)
        cursor += _length(segment)
    total = cursor
    next_index, previous_end = 0, 0.0
    for piece in after_segments:
        found = None
        factor = _speed(piece)
        for index in range(next_index, len(before_segments)):
            original = before_segments[index]
            if original.get("asset_id") != piece.get("asset_id") or _speed(original) != factor:
                continue
            if (original.get("audio_id") or None) != (piece.get("audio_id") or None):
                continue
            off_start = (float(piece["start"]) - float(original["start"])) / factor
            off_end = (float(piece["end"]) - float(original["start"])) / factor
            original_length = _length(original)
            if off_start < -EPS or off_end > original_length + EPS or off_end - off_start <= EPS:
                continue
            if piece.get("audio_id"):
                expected = float(original.get("audio_start") if original.get("audio_start") is not None else original["start"]) + off_start * factor
                got = float(piece.get("audio_start") if piece.get("audio_start") is not None else piece["start"])
                if abs(expected - got) > 1e-4:
                    continue
            else:
                if piece.get("audio_start") is not None:
                    continue
            expected = _slice(original, off_start, off_end)
            if any(_key(expected.get(key)) != _key(piece.get(key)) for key in EXTRAS):
                continue
            found = (index, starts[index] + off_start, starts[index] + off_end)
            break
        if not found:
            return None
        index, left, right = found
        if left < previous_end - 1e-4:
            return None
        positions.append((left, right))
        previous_end = right
        next_index = index
    # Huecos que desaparecen, de izquierda a derecha.
    steps, removed, previous = [], 0.0, 0.0
    gaps = []
    for left, right in positions:
        if left - previous > 0.01:
            gaps.append((previous, left, previous <= EPS or abs(previous) <= EPS))
        previous = right
    if total - previous > 0.01:
        gaps.append((previous, total, False))
    result_plan = copy.deepcopy(before_plan)
    result_segments = result_plan.get("segments", [])
    for gap_start, gap_end, at_start in gaps:
        duration = gap_end - gap_start
        at = max(0.0, gap_start - removed)
        at_end = abs(gap_end - total) <= 1e-4
        if at_start or at_end:
            text = f"Recorto {_num(duration)} s del {'principio' if at_start else 'final'}"
            steps.append({"type": "trim", "at": round(at, 6), "duration": round(duration, 6), "text": text})
        else:
            text = f"Quito {'un silencio' if tool == 'remove_silences' else 'un trozo'} de {_num(duration)} s"
            steps.append({"type": "remove", "at": round(at, 6), "duration": round(duration, 6), "text": text})
        removed += duration
        _remove_interval(result_plan, at, duration)
    return steps


def _subtitle_text(text: str) -> str:
    short = " ".join(str(text).split())
    return short if len(short) <= 30 else short[:29] + "…"


def _general_steps(before: dict, after: dict) -> list[dict] | None:
    before_plan, after_plan = before.get("plan", {}), after.get("plan", {})
    before_settings, after_settings = before.get("settings", {}), after.get("settings", {})
    steps: list[dict] = []
    # Ajustes
    for key in sorted(set(before_settings) | set(after_settings)):
        old, new = before_settings.get(key), after_settings.get(key)
        if key == "music" and isinstance(old, dict) and isinstance(new, dict):
            for part in sorted(set(old) | set(new)):
                if old.get(part) != new.get(part):
                    name = f"music.{part}"
                    steps.append({"type": "setting", "key": name, "at": 0.0, "before": old.get(part), "after": new.get(part),
                                  "text": f"Cambio {LABELS.get(name, name)}"})
        elif old != new:
            text = f"Cambio {LABELS.get(key, key)}"
            if key == "subtitles" and "off" in (old, new):
                text = "Quito los subtítulos" if new == "off" else "Activo los subtítulos"
            steps.append({"type": "setting", "key": key, "at": 0.0, "before": old, "after": new, "text": text})
    # Clips: se cambian enteros en un paso; si no coinciden, replace.
    if before_plan.get("clips", []) != after_plan.get("clips", []):
        return None
    # Subtitulos ligados al archivo (por id) o subtitulos antiguos (por indice).
    before_subs, after_subs = before_plan.get("subtitles"), after_plan.get("subtitles")
    if (before_subs is None) != (after_subs is None) and (before_plan.get("captions") is not None or after_plan.get("captions") is not None):
        return None
    if isinstance(before_subs, list) or isinstance(after_subs, list):
        old_list, new_list = before_subs or [], after_subs or []
        old_by_id = {item["id"]: item for item in old_list}

        def place(plan: dict, item: dict) -> dict:
            """Dónde se ve en el montaje: el panel lleva allí el cabezal."""
            cue = next(iter(project_subtitles(plan, [item])), None)
            return {"at": cue["start"], "duration": round(cue["end"] - cue["start"], 6)} if cue else {"at": 0.0}

        new_by_id = {item["id"]: item for item in new_list}
        for item in old_list:
            if item["id"] not in new_by_id:
                steps.append({"type": "caption_remove", "id": item["id"], **place(before_plan, item), "subtitle": item,
                              "text": "Quito un subtítulo"})
        for item in new_list:
            if item["id"] not in old_by_id:
                steps.append({"type": "caption_add", "subtitle": item, **place(after_plan, item),
                              "text": f"Añado un subtítulo: «{_subtitle_text(item.get('text', ''))}»"})
        for item in new_list:
            old_item = old_by_id.get(item["id"])
            if old_item is not None and old_item != item:
                steps.append({"type": "caption_edit", "id": item["id"], **place(after_plan, item), "before": old_item, "after": item,
                              "text": "Corrijo un subtítulo"})
    else:
        old_caps, new_caps = before_plan.get("captions") or [], after_plan.get("captions") or []
        if before_plan.get("captions") is None and after_plan.get("captions") is not None and after_plan["captions"]:
            # null (automaticos) -> lista: no se puede reconstruir sin replace.
            return None
        if after_plan.get("captions") is None and before_plan.get("captions") is not None and before_plan["captions"]:
            return None
        for index, caption in enumerate(old_caps):
            if index >= len(new_caps):
                steps.append({"type": "caption_remove", "index": index, "caption": caption, "at": 0.0, "text": "Quito un subtítulo"})
            elif new_caps[index] != caption:
                steps.append({"type": "caption_edit", "index": index, "at": 0.0, "caption": new_caps[index],
                              "text": "Corrijo un subtítulo"})
        for index in range(len(old_caps), len(new_caps)):
            steps.append({"type": "caption_add", "caption": new_caps[index], "at": 0.0,
                          "text": f"Añado un subtítulo: «{_subtitle_text(new_caps[index].get('text', ''))}»"})
    if (before_plan.get("overlays") or []) != (after_plan.get("overlays") or []):
        steps += _overlay_steps(before_plan.get("overlays") or [], after_plan.get("overlays") or [])
    # Segmentos: primero movimientos si es la misma lista en otro orden.
    before_segments = copy.deepcopy(before_plan.get("segments", []))
    after_segments = after_plan.get("segments", [])
    if sorted(map(_key, before_segments)) == sorted(map(_key, after_segments)) and before_segments != after_segments:
        working = list(before_segments)
        cursor = 0.0
        for target_index, target in enumerate(after_segments):
            if _key(working[target_index]) == _key(target):
                cursor += _length(target)
                continue
            found = next((index for index in range(target_index + 1, len(working)) if _key(working[index]) == _key(target)), None)
            if found is None:
                return None
            segment = working.pop(found)
            working.insert(target_index, segment)
            steps.append({"type": "move", "index": found, "to": target_index, "at": round(cursor, 6),
                          "text": f"Muevo un corte al segundo {_num(cursor)}"})
            cursor += _length(target)
        if working != after_segments:
            return None
    elif len(before_segments) == len(after_segments) and before_segments != after_segments and all(
            _key([a[k] for k in ("asset_id", "start", "end")]) == _key([b[k] for k in ("asset_id", "start", "end")]) for a, b in zip(before_segments, after_segments)):
        cursor = 0.0
        for index, (old, new) in enumerate(zip(before_segments, after_segments)):
            if _key(old) != _key(new):
                steps.append({"type": "effect", "index": index, "at": round(cursor, 6), "duration": round(_length(new), 6),
                              "before": old, "after": new, "text": _effect_text(old, new)})
            cursor += _length(new)
    elif before_segments != after_segments:
        working = list(before_segments)
        # Sobran segmentos que no estan en el resultado.
        counts: dict[str, int] = {}
        for segment in after_segments:
            counts[_key(segment)] = counts.get(_key(segment), 0) + 1
        keep: list[bool] = []
        for segment in working:
            key = _key(segment)
            if counts.get(key, 0) > 0:
                counts[key] -= 1
                keep.append(True)
            else:
                keep.append(False)
        for index in range(len(working) - 1, -1, -1):
            if keep[index]:
                continue
            at = sum(_length(item) for item in working[:index])
            duration = _length(working[index])
            if duration <= EPS:
                working.pop(index)
                continue
            boundary = at <= EPS or index == len(working) - 1
            steps.append({"type": "trim" if boundary and index == 0 else "remove", "at": round(at, 6), "duration": round(duration, 6),
                          "text": f"Recorto {_num(duration)} s" if index == 0 else f"Quito un trozo de {_num(duration)} s"})
            working.pop(index)
        # Faltan segmentos: se insertan en su sitio del resultado.
        cursor = 0.0
        for target_index, target in enumerate(after_segments):
            cursor = sum(_length(item) for item in after_segments[:target_index])
            if target_index < len(working) and _key(working[target_index]) == _key(target):
                continue
            # Si ya esta mas adelante, se quita y se mueve; aqui solo insertamos.
            steps.append({"type": "insert", "at": round(cursor, 6), "segment": copy.deepcopy(target),
                          "text": f"Añado un corte de {_num(_length(target))} s"})
            _insert_segment({"segments": working}, cursor, target)
        if working != after_segments:
            return None
    if not steps:
        return None
    result = apply(before, steps)
    if _key({"plan": result["plan"], "settings": result["settings"]}) != _key(after):
        return None
    return steps


def steps(before: dict, after: dict, tool: str = "edit") -> list[dict]:
    """Pasos con los que se pasa de `before` a `after`; siempre verificados."""
    before = copy.deepcopy({"plan": before.get("plan", {}), "settings": before.get("settings", {})})
    after = copy.deepcopy({"plan": after.get("plan", {}), "settings": after.get("settings", {})})
    if before == after:
        return []
    old, new = before["plan"], after["plan"]
    same = lambda *keys: all((old.get(key) or None) == (new.get(key) or None) for key in keys)
    if before["settings"] == after["settings"] and same("captions", "subtitles") and set(old) | set(new) <= PLAN_KEYS:
        candidate = _segment_steps(old, new, tool)
        if candidate:
            # Los clips caen y los títulos se recolocan solos al cambiar los cortes.
            if not same("clips"):
                candidate.append({"type": "clips", "at": 0.0, "clips": new.get("clips", []), "text": "Quito los clips anteriores"})
            if not same("overlays"):
                candidate.append({"type": "overlays_follow", "at": 0.0, "after": new.get("overlays", []), "text": "Recoloco los títulos"})
            if _key(apply(before, candidate)) == _key(after):
                return candidate
    candidate = _general_steps(before, after)
    if candidate is not None:
        result = apply(before, candidate)
        if _key(result) == _key(after):
            return candidate
    return [_replace(before, after)]
