"""Limpiar lo que se dice: muletillas, repeticiones y frases abandonadas.

Trabaja con el tiempo por palabra de los subtitulos. Ante la duda, no quita.
"""
from __future__ import annotations

import copy
import re

from . import storage, timing
from .models import Plan, validate_plan

LEVELS = {"suave": 0, "normal": 1, "fuerte": 2}
ALWAYS = {"eh", "em", "mmm", "mm", "ah", "ehh", "emm", "mmmm", "uh", "uhm"}
CONDITIONAL = {"este", "bueno", "o sea", "pues", "sabes", "verdad", "como"}
CONDITIONAL_PHRASES = [("o", "sea"), ("es", "que"), ("o", "sea")]
SENTENCE_END = (".", "!", "?", "...", "…")


def _norm(text: str) -> str:
    return re.sub(r"[^\wáéíóúüñ]+", "", str(text).lower())


def montage_words(plan: Plan) -> list[dict]:
    """Palabras con su tiempo en el montaje, sacadas de los subtitulos ligados al archivo."""
    cues = timing.project_subtitles(plan, plan.subtitles or []) if plan.subtitles else []
    words: list[dict] = []
    for cue in cues:
        listed = [w for w in cue.get("words", []) if str(w.get("text", "")).strip()]
        if not listed:
            continue
        for word in listed:
            words.append({"text": str(word["text"]), "start": float(word["start"]), "end": float(word["end"])})
    words.sort(key=lambda item: (item["start"], item["end"]))
    return words


def _sentences(words: list[dict]) -> list[list[dict]]:
    groups: list[list[dict]] = []
    current: list[dict] = []
    for word in words:
        if current and word["start"] - current[-1]["end"] > 0.7:
            groups.append(current)
            current = []
        current.append(word)
        if str(word["text"]).rstrip().endswith(SENTENCE_END):
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    return groups


def propose(project: dict, plan: Plan, level: str = "suave") -> dict:
    """Propone tramos a quitar, en segundos del montaje. No cambia nada."""
    if level not in LEVELS:
        raise ValueError("Nivel no valido: suave, normal o fuerte")
    strength = LEVELS[level]
    words = montage_words(plan)
    if not words:
        raise ValueError("Para limpiar la voz hacen falta subtítulos con tiempo por palabra. Pulsa Subtítulos primero.")
    tokens = [_norm(word["text"]) for word in words]
    marked: dict[int, str] = {}

    # 1. Repeticiones de una palabra: se queda la ultima completa.
    index = 0
    while index < len(words):
        token = tokens[index]
        if not token:
            index += 1
            continue
        end = index
        while end + 1 < len(words) and tokens[end + 1] == token and words[end + 1]["start"] - words[end]["end"] <= 1.0:
            end += 1
        if end > index:
            for earlier in range(index, end):
                marked[earlier] = "palabra repetida"
            index = end + 1
        else:
            index += 1

    # 2. Frase empezada y vuelta a empezar: se queda la ultima. Tiene que ser seguida, dentro de la misma
    # frase: «de la mudanza ... de la cocina» no es un tropiezo.
    if strength >= 1:
        for size in (5, 4, 3, 2):
            for start in range(0, len(words) - size + 1):
                phrase = tokens[start:start + size]
                if any(i in marked for i in range(start, start + size)) or not all(phrase):
                    continue
                for later in range(start + size, min(start + size + (3 if size >= 3 else 1), len(words) - size + 1)):
                    if any(str(words[i]["text"]).rstrip().endswith(SENTENCE_END) for i in range(start, later)):
                        break
                    if words[later]["start"] - words[start + size - 1]["end"] > 3.0:
                        break
                    if tokens[later:later + size] == phrase and not any(i in marked for i in range(later, later + size)):
                        for i in range(start, later):
                            marked.setdefault(i, "frase repetida")
                        break

    # 3. Muletillas. Las palabras con sentido solo salen con pausa o repeticion.
    for i, word in enumerate(words):
        token = tokens[i]
        if not token or i in marked:
            continue
        before = words[i - 1]["end"] if i > 0 else 0.0
        after = words[i + 1]["start"] if i + 1 < len(words) else plan_end(plan)
        pause_before, pause_after = word["start"] - before, after - word["end"]
        sentence_start = i == 0 or str(words[i - 1]["text"]).rstrip().endswith(SENTENCE_END) or pause_before >= 0.5
        if token in ALWAYS:
            marked[i] = "muletilla"
            continue
        phrase = " ".join(tokens[i:i + 2]) if i + 1 < len(words) else token
        conditional = token in CONDITIONAL or phrase in CONDITIONAL
        if not conditional:
            continue
        # Suelta entre dos pausas, o abriendo la frase: con una sola pausa puede ser parte de ella («es verdad.»).
        if strength >= 1 and ((sentence_start or pause_before >= 0.25) and pause_after >= 0.15):
            marked[i] = "muletilla"
            if phrase in CONDITIONAL and i + 1 < len(words):
                marked[i + 1] = "muletilla"
        elif strength >= 2 and (pause_before >= 0.12 or pause_after >= 0.12) and sentence_start:
            marked[i] = "muletilla"
            if phrase in CONDITIONAL and i + 1 < len(words):
                marked[i + 1] = "muletilla"

    # 4. Frases empezadas y abandonadas: antes de una pausa larga hay un arranque corto
    # que se repite en la frase que viene justo despues.
    if strength >= 1:
        sentences = _sentences(words)
        for s_index in range(1, len(sentences)):
            previous, current = sentences[s_index - 1], sentences[s_index]
            if len(previous) <= 3 and current and previous[0]["text"] and _norm(previous[0]["text"]) == _norm(current[0]["text"]):
                for word in previous:
                    if word in words:
                        marked[words.index(word)] = "frase abandonada"
        # Un arranque de 1-2 palabras seguido de pausa larga y de una frase nueva.
        for i in range(len(words) - 1):
            if i in marked:
                continue
            if words[i + 1]["start"] - words[i]["end"] >= 0.9 and not str(words[i]["text"]).rstrip().endswith(SENTENCE_END):
                # Solo si el arranque no tiene verbo claro y es muy corto (1-2 palabras).
                count_in_sentence = 0
                for back in range(i, -1, -1):
                    count_in_sentence += 1
                    if back == 0 or str(words[back - 1]["text"]).rstrip().endswith(SENTENCE_END) or words[back]["start"] - words[back - 1]["end"] >= 0.6:
                        break
                if count_in_sentence <= 2:
                    for k in range(i - count_in_sentence + 1, i + 1):
                        marked.setdefault(k, "frase abandonada")

    # Tramos de tiempo, con margen hasta el silencio sin comerse palabras vecinas.
    intervals: list[list[float]] = []
    listed_words: list[dict] = []
    duration = timing.plan_length(plan)
    for i in sorted(marked):
        word = words[i]
        prev_end = words[i - 1]["end"] if i > 0 else 0.0
        next_start = words[i + 1]["start"] if i + 1 < len(words) else duration
        gap_before, gap_after = max(0.0, word["start"] - prev_end), max(0.0, next_start - word["end"])
        margin_before = min(0.05, gap_before * 0.4)
        margin_after = min(0.05, gap_after * 0.4)
        left = max(0.0, word["start"] - margin_before)
        right = min(duration, word["end"] + margin_after)
        if right - left < 0.02:
            continue
        if i > 0 and words[i - 1]["start"] >= left:
            continue
        if i + 1 < len(words) and words[i + 1]["end"] <= right and i + 1 not in marked:
            right = min(right, words[i + 1]["start"])
        if intervals and left <= intervals[-1][1] + 0.01:
            intervals[-1][1] = max(intervals[-1][1], right)
        else:
            intervals.append([round(left, 3), round(right, 3)])
        listed_words.append({"text": word["text"], "start": round(word["start"], 3), "end": round(word["end"], 3), "reason": marked[i]})
    removed = sum(right - left for left, right in intervals)
    return {"level": level, "seconds": round(removed, 3), "intervals": intervals, "words": listed_words,
            "note": "Ante la duda no se quita nada. Revisa las palabras marcadas antes de aplicar." if listed_words else "No he encontrado nada claro que quitar."}


def plan_end(plan: Plan) -> float:
    return timing.plan_length(plan)


def apply(project: dict, plan: Plan, intervals: list[list[float]]) -> Plan:
    """Quita los tramos del montaje. Conserva efectos, subtitulos y títulos recolocados."""
    if not intervals:
        return plan
    pieces: list[dict] = []
    starts = timing.segment_starts(plan)
    ordered = sorted((max(0.0, float(a)), min(timing.plan_length(plan), float(b))) for a, b in intervals if b > a)
    for segment, begin in zip(plan.segments, starts):
        length = timing.segment_length(segment)
        end = begin + length
        keeps = [[0.0, length]]
        for left, right in ordered:
            a, b = max(left, begin) - begin, min(right, end) - begin
            if b <= a + 1e-6:
                continue
            next_keeps = []
            for k_start, k_end in keeps:
                if b <= k_start + 1e-6 or a >= k_end - 1e-6:
                    next_keeps.append([k_start, k_end])
                    continue
                if a - k_start > 0.04:
                    next_keeps.append([k_start, a])
                if k_end - b > 0.04:
                    next_keeps.append([b, k_end])
            keeps = next_keeps
        for k_start, k_end in keeps:
            if k_end - k_start > 0.04:
                pieces.append(timing.cut_segment(segment.model_dump(), k_start, k_end))
    if len(pieces) > 500:
        raise ValueError("Salen demasiados cortes. Prueba con el nivel suave.")
    if pieces and pieces[0].get("transition"):
        # El primer corte del montaje no entra con transicion desde nada.
        pieces[0]["transition"] = None
    after = Plan.model_validate({**plan.model_dump(), "segments": pieces, "clips": [], "captions": None})
    if plan.overlays:
        after.overlays = [type(o).model_validate(o) for o in []]
        followed = timing.follow_overlays(plan, after)
        after = Plan.model_validate({**after.model_dump(), "overlays": followed})
    return validate_plan(after, project["assets"])


def clean(project: dict, level: str = "suave", apply_now: bool = False, group: str | None = None,
          actor: str = "person", tool: str = "clean_speech", progress=lambda message: None) -> dict:
    """Propone (o aplica, en un solo encargo) la limpieza de la voz."""
    plan = Plan.model_validate(project["plan"])
    proposal = propose(project, plan, level)
    if not apply_now or not proposal["intervals"]:
        return {**proposal, "applied": False, "revision": project["revision"]}
    progress("Limpio lo que dices")
    trimmed = apply(project, plan, proposal["intervals"])
    before_plan, before_settings = copy.deepcopy(project["plan"]), copy.deepcopy(project["settings"])
    project["plan"] = trimmed.model_dump()
    project["revision"] += 1
    storage.record(project, before_plan, before_settings, actor=actor, tool=tool or "clean_speech", group=group)
    storage.write(project)
    return {**proposal, "applied": True, "revision": project["revision"], "cuts": len(trimmed.segments),
            "duration": round(timing.plan_length(trimmed), 2)}
