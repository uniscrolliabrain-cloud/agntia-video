"""El mismo archivo de casos prueba el calculo de tiempo en Python y en TypeScript."""
import json
import unittest
from pathlib import Path

from agntia import timing

CASES = json.loads((Path(__file__).parent / "timing-cases.json").read_text(encoding="utf-8"))


def close(a, b):
    return abs(a - b) < 1e-6


class TimingTests(unittest.TestCase):
    def test_shared_cases(self):
        for case in CASES["cases"]:
            with self.subTest(case["name"]):
                plan = case["plan"]
                self.assertTrue(close(timing.plan_length(plan), case["length"]))
                for item in case["to_output"]:
                    got = timing.to_output(plan, item["asset_id"], item["second"])
                    self.assertEqual(len(got), len(item["expect"]), got)
                    for a, b in zip(got, item["expect"]):
                        self.assertTrue(close(a, b), (got, item["expect"]))
                for item in case["to_source"]:
                    got = timing.to_source(plan, item["second"])
                    expected = item["expect"]
                    if expected is None:
                        self.assertIsNone(got)
                        continue
                    self.assertIsNotNone(got)
                    self.assertEqual({k: v for k, v in got.items() if k not in ("source_time", "audio_time")},
                                     {k: v for k, v in expected.items() if k not in ("source_time", "audio_time")})
                    self.assertTrue(close(got["source_time"], expected["source_time"]))
                    if expected["audio_time"] is None:
                        self.assertIsNone(got["audio_time"])
                    else:
                        self.assertTrue(close(got["audio_time"], expected["audio_time"]))

    def test_subtitles_follow_the_cut_and_share_words(self):
        plan = {"segments": [
            {"asset_id": "a", "start": 0, "end": 4},
            {"asset_id": "a", "start": 10, "end": 16},
            {"asset_id": "a", "start": 2, "end": 5},
        ]}
        subtitle = {"id": "s1", "asset_id": "a", "start": 1, "end": 3, "text": "Voy a quitar",
                    "words": [{"text": "Voy", "start": 1, "end": 1.4}, {"text": "a", "start": 1.4, "end": 1.6},
                              {"text": "quitar", "start": 1.6, "end": 2.2}], "edited": False}
        cues = timing.project_subtitles(plan, [subtitle])
        self.assertEqual([(round(c["start"], 3), round(c["end"], 3)) for c in cues], [(1, 3), (10, 11)])
        self.assertEqual([w["text"] for w in cues[0]["words"]], ["Voy", "a", "quitar"])
        self.assertEqual([w["text"] for w in cues[1]["words"]], ["quitar"])
        self.assertAlmostEqual(cues[1]["words"][-1]["end"], 10.2, places=6)

    def test_shared_cuts_and_subtitles(self):
        shared = json.loads((Path(__file__).parent / "timing-cases.json").read_text(encoding="utf-8"))
        for case in shared["cut"]:
            self.assertEqual(timing.cut_segment(case["segment"], case["left"], case["right"]), case["expect"])
        for case in shared["subtitles"]:
            self.assertEqual(timing.project_subtitles(case["plan"], case["subtitles"]), case["expect"])


if __name__ == "__main__":
    unittest.main()
