"""Pasos calculados: quitar silencios, mover, insertar, subtitulos y azar."""
import random
import unittest

from agntia import changes

SETTINGS = {"fit": "contain", "format": "auto", "subtitles": "off", "voice_enhancement": "off",
            "voice_strength": 0.8, "music": {"asset_id": None, "volume": 0.15, "start": 0, "loop": True, "ducking": True, "fade_seconds": 1}}


def state(segments, settings=None, captions=None, subtitles=None, clips=None):
    plan = {"segments": segments, "clips": clips or []}
    if captions is not None:
        plan["captions"] = captions
    if subtitles is not None:
        plan["subtitles"] = subtitles
    return {"plan": plan, "settings": settings or SETTINGS}


def roundtrip(before, after, tool="edit"):
    made = changes.steps(before, after, tool)
    assert changes.apply(before, made) == after, (before, after, made)
    return made


class StepTests(unittest.TestCase):
    def test_silence_gap_is_removed_left_to_right(self):
        before = state([{"asset_id": "a", "start": 0, "end": 9}])
        after = state([{"asset_id": "a", "start": 0, "end": 3.12}, {"asset_id": "a", "start": 5.88, "end": 9}])
        made = roundtrip(before, after, "remove_silences")
        self.assertEqual([s["type"] for s in made], ["remove"])
        self.assertAlmostEqual(made[0]["at"], 3.12, places=2)
        self.assertAlmostEqual(made[0]["duration"], 2.76, places=2)
        self.assertIn("Quito un silencio", made[0]["text"])

    def test_trim_start_end_and_split(self):
        before = state([{"asset_id": "a", "start": 0, "end": 10}])
        after = state([{"asset_id": "a", "start": 1, "end": 9}])
        made = roundtrip(before, after)
        self.assertEqual([s["type"] for s in made], ["trim", "trim"])
        self.assertEqual(changes.apply(before, [{"type": "split", "at": 4}])["plan"]["segments"][0]["end"], 4)

    def test_move_and_insert(self):
        one, two, three = ({"asset_id": "a", "start": 0, "end": 2}, {"asset_id": "b", "start": 0, "end": 3}, {"asset_id": "a", "start": 4, "end": 5})
        before = state([one, two, three])
        after = state([two, one, three])
        self.assertEqual([s["type"] for s in roundtrip(before, after)], ["move"])
        after = state([one, three, {"asset_id": "b", "start": 8, "end": 9}])
        made = roundtrip(before, after)
        self.assertIn("insert", [s["type"] for s in made])
        self.assertIn("remove", [s["type"] for s in made])

    def test_settings_and_captions(self):
        before = state([{"asset_id": "a", "start": 0, "end": 5}], captions=[])
        after = state([{"asset_id": "a", "start": 0, "end": 5}], captions=[{"start": 0, "end": 1, "text": "Hola"}],
                      settings={**SETTINGS, "fit": "crop"})
        made = roundtrip(before, after)
        self.assertEqual(sorted(s["type"] for s in made), ["caption_add", "setting"])
        edited = state([{"asset_id": "a", "start": 0, "end": 5}], captions=[{"start": 0, "end": 1.5, "text": "Hola!"}], settings={**SETTINGS, "fit": "crop"})
        made = roundtrip(after, edited)
        self.assertEqual([s["type"] for s in made], ["caption_edit"])
        removed = state([{"asset_id": "a", "start": 0, "end": 5}], captions=[], settings={**SETTINGS, "fit": "crop"})
        self.assertEqual([s["type"] for s in roundtrip(edited, removed)], ["caption_remove"])

    def test_subtitles_by_id_and_unrepresentable_change_is_replace(self):
        sub = {"id": "s1", "asset_id": "a", "start": 1, "end": 2, "text": "Hola", "words": [], "edited": False}
        before = state([{"asset_id": "a", "start": 0, "end": 5}], subtitles=[])
        after = state([{"asset_id": "a", "start": 0, "end": 5}], subtitles=[sub])
        made = roundtrip(before, after)
        self.assertEqual([s["type"] for s in made], ["caption_add"])
        fixed = {**sub, "text": "Adiós", "edited": True}
        made = roundtrip(after, state([{"asset_id": "a", "start": 0, "end": 5}], subtitles=[fixed]))
        self.assertEqual([s["type"] for s in made], ["caption_edit"])
        # Cambiar clips a la vez no se puede contar paso a paso: replace verificado.
        weird = state([{"asset_id": "a", "start": 0, "end": 5}], clips=[{"title": "C", "start": 0, "end": 1}])
        made = roundtrip(after, weird)
        self.assertEqual([s["type"] for s in made], ["replace"])
        self.assertEqual(changes.apply(after, made), weird)

    def test_thousand_random_edits_always_verify(self):
        rng = random.Random(20261225)
        for _ in range(1000):
            segments = []
            for _ in range(rng.randint(0, 5)):
                start = round(rng.uniform(0, 8), 2)
                end = round(start + rng.uniform(0.3, 4), 2)
                cut = {"asset_id": rng.choice("abc"), "start": start, "end": end}
                if rng.random() < 0.2:
                    cut["audio_id"] = rng.choice("vx")
                    cut["audio_start"] = round(rng.uniform(0, 5), 2)
                segments.append(cut)
            captions = [{"start": round(rng.uniform(0, 2), 2), "end": round(rng.uniform(2, 4), 2), "text": rng.choice(["Hola", "Adiós", "Voy a quitar"])} for _ in range(rng.randint(0, 2))]
            subtitles = [{"id": f"s{i}", "asset_id": rng.choice("abc"), "start": round(rng.uniform(0, 5), 2), "end": round(rng.uniform(5, 9), 2),
                          "text": rng.choice(["Hola", "Adiós"]), "words": [], "edited": rng.random() < 0.5} for i in range(rng.randint(0, 2))]
            settings = {**SETTINGS, "fit": rng.choice(["contain", "crop"]), "music": {**SETTINGS["music"], "volume": rng.choice([0.15, 0.3])}}
            before = state([dict(s) for s in segments], settings=settings, captions=captions if subtitles == [] else None, subtitles=subtitles or None)
            made = []
            kind = rng.randrange(7)
            after = None
            if kind == 0 and segments:  # quitar silencio interior
                index = rng.randrange(len(segments))
                cut = segments[index]
                if cut["end"] - cut["start"] > 1:
                    left = round(cut["start"] + (cut["end"] - cut["start"]) * 0.3, 2)
                    right = round(cut["start"] + (cut["end"] - cut["start"]) * 0.6, 2)
                    made = [{"type": "remove", "at": sum(s["end"] - s["start"] for s in segments[:index]) + left - cut["start"], "duration": right - left}]
                    after = changes.apply(before, made)
            elif kind == 1 and segments:  # mover un corte
                index, target = rng.randrange(len(segments)), rng.randrange(len(segments))
                made = [{"type": "move", "index": index, "to": target}]
                after = changes.apply(before, made)
            elif kind == 2 and segments:  # recortar el final de un corte no final
                index = rng.randrange(len(segments))
                cut = segments[index]
                if cut["end"] - cut["start"] > 0.8:
                    at = cut["start"] + (cut["end"] - cut["start"]) * 0.7
                    made = [{"type": "trim", "at": sum(s["end"] - s["start"] for s in segments[:index]) + at - cut["start"], "duration": cut["end"] - at}]
                    after = changes.apply(before, made)
            elif kind == 3:  # ajuste
                made = [{"type": "setting", "key": "fit", "after": "crop" if settings["fit"] == "contain" else "contain"}]
                after = changes.apply(before, made)
            elif kind == 4 and subtitles:  # corregir subtitulo
                fixed = {**subtitles[0], "text": "Corregido", "edited": True}
                made = [{"type": "caption_edit", "id": subtitles[0]["id"], "after": fixed}]
                after = changes.apply(before, made)
            elif kind == 5 and subtitles:  # quitar subtitulo
                made = [{"type": "caption_remove", "id": subtitles[0]["id"]}]
                after = changes.apply(before, made)
            elif kind == 6 and segments:  # insertar un corte nuevo
                at = sum(s["end"] - s["start"] for s in segments[:1])
                fresh = {"asset_id": "c", "start": 1.0, "end": 2.0}
                made = [{"type": "insert", "at": at, "segment": fresh}]
                after = changes.apply(before, made)
            if after is None or after == before:
                continue
            computed = changes.steps(before, after)
            self.assertEqual(changes.apply(before, computed), after, (before, after, computed))
            self.assertTrue(all(step.get("type") for step in computed))


if __name__ == "__main__":
    unittest.main()
