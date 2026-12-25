"""Efectos, títulos e imágenes, y los fallos encontrados al revisar el editor en directo."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from agntia import app as server, captions, changes, media, storage, timing
from agntia.models import Plan, slice_plan


def pixel(path: Path, second: float, x: float, y: float) -> tuple[int, int, int]:
    import subprocess
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(second), "-i", str(path), "-frames:v", "1", "-vf",
                          f"crop=8:8:iw*{x}-4:ih*{y}-4,scale=1:1:flags=area,format=rgb24", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    return tuple(raw[:3])


class EffectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = tempfile.TemporaryDirectory()
        root = Path(cls.fixture.name)
        cls.video, cls.image = root / "gris.mp4", root / "logo.png"
        media.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=0x606060:s=320x180:r=25:d=8", "-f", "lavfi", "-i", "sine=440:duration=8",
                   "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(cls.video)])
        media.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:s=100x100", "-frames:v", "1", str(cls.image)])

    @classmethod
    def tearDownClass(cls):
        cls.fixture.cleanup()

    def setUp(self):
        self.data = tempfile.TemporaryDirectory()
        self.patch = patch.object(storage, "DATA", Path(self.data.name))
        self.patch.start()
        self.client = TestClient(server.app)
        self.pid = self.client.post("/api/projects", json={"name": "x"}).json()["id"]
        self.base = f"/api/projects/{self.pid}"
        self.asset = self.upload(self.video)

    def tearDown(self):
        self.wait()
        self.patch.stop()
        self.data.cleanup()

    def upload(self, path):
        with path.open("rb") as file:
            answer = self.client.post(self.base + "/upload", files={"file": (path.name, file)})
        self.assertEqual(answer.status_code, 200, answer.text)
        return answer.json()

    def wait(self):
        deadline = time.monotonic() + 60
        while any(j["status"] in ("queued", "running") for j in self.client.get(self.base + "/jobs").json()) and time.monotonic() < deadline:
            time.sleep(.05)

    def edit(self, plan, status=200, **more):
        answer = self.client.patch(self.base, json={"revision": storage.read(self.pid)["revision"], "plan": {"clips": [], **plan}, **more})
        self.assertEqual(answer.status_code, status, answer.text)
        return answer.json()

    def cut(self, start, end, **more):
        return {"asset_id": self.asset["id"], "start": start, "end": end, **more}

    def render(self):
        job = self.client.post(self.base + "/render", json={"mode": "preview"}).json()
        while job["status"] in ("queued", "running"):
            time.sleep(.05)
            job = self.client.get(f"{self.base}/jobs/{job['id']}").json()
        self.assertEqual(job["status"], "done", job)
        return storage.DATA / "projects" / self.pid / "renders" / job["outputs"][0]["url"].split("/")[-2] / "podcast.mp4"

    def test_render_applies_speed_color_fades_title_and_image(self):
        logo = self.upload(self.image)
        self.assertTrue(logo["is_image"])
        self.edit({"segments": [self.cut(0, 4, speed=2, color={"brightness": 1.5, "contrast": 1, "saturation": 1}),
                                self.cut(4, 6, zoom={"start": 1, "end": 1.4, "x": 0, "y": 0}, fade_out=1, fade_color="white")],
                   "overlays": [{"id": "logo", "kind": "image", "asset_id": logo["id"], "start": 0.5, "end": 1.5, "x": 0.5, "y": 0.5, "size": 20, "fade": False},
                                {"id": "t", "kind": "text", "text": "{\\an1}HOLA", "start": 2.2, "end": 2.8, "x": 0.5, "y": 0.5, "size": 200, "fade": False}]})
        path = self.render()
        self.assertAlmostEqual(media.probe(path)["duration"], 4, delta=0.12)
        self.assertAlmostEqual(pixel(path, 0.2, .1, .1)[0], 0x60 * 1.5, delta=6)
        self.assertAlmostEqual(pixel(path, 2.1, .1, .1)[0], 0x60, delta=6)
        red = pixel(path, 1, .5, .5)
        self.assertTrue(red[0] > 200 and red[1] < 60, red)
        self.assertLess(pixel(path, 1.8, .5, .5)[0], 0xb0, "la imagen ya no está")
        self.assertGreater(pixel(path, 3.92, .1, .1)[0], 220, "termina en blanco")
        self.assertNotIn("{\\an1}", captions.titles_ass(Plan.model_validate(storage.read(self.pid)["plan"]).overlays[1:], 854, 480))

    def test_images_are_never_a_cut_and_titles_stay_inside(self):
        logo = self.upload(self.image)
        self.edit({"segments": [{"asset_id": logo["id"], "start": 0, "end": 2}]}, status=400)
        self.edit({"segments": [self.cut(0, 2)], "overlays": [{"kind": "text", "text": "x", "start": 1, "end": 5}]}, status=400)
        self.edit({"segments": [self.cut(0, 2)], "overlays": [{"kind": "image", "asset_id": self.asset["id"], "start": 0, "end": 1}]}, status=400)
        self.wait()
        self.assertEqual(self.client.get(f"{self.base}/assets/{logo['id']}/preview/image").headers["content-type"], "image/png")
        self.assertEqual(self.client.get(f"{self.base}/assets/{self.asset['id']}/preview/image").status_code, 404)

    def test_titles_follow_the_picture_when_cuts_change(self):
        title = {"id": "t", "kind": "text", "text": "Título", "start": 5, "end": 6}
        self.edit({"segments": [self.cut(0, 8)], "overlays": [title]})
        plan = storage.read(self.pid)["plan"]
        moved = self.edit({**plan, "segments": [self.cut(0, 1), self.cut(4, 8)]})["plan"]["overlays"]
        self.assertEqual((moved[0]["start"], moved[0]["end"]), (2, 3))
        steps = storage.read(self.pid)["changes"][-1]["steps"]
        self.assertEqual([s["type"] for s in steps], ["remove", "overlays_follow"])
        gone = self.edit({**storage.read(self.pid)["plan"], "segments": [self.cut(0, 1)]})["plan"]["overlays"]
        self.assertEqual(gone, [])

    def test_effect_and_overlay_steps_are_exact(self):
        before = {"plan": Plan.model_validate({"segments": [self.cut(0, 4), self.cut(4, 8)]}).model_dump(), "settings": {}}
        after = {"plan": Plan.model_validate({"segments": [self.cut(0, 4), self.cut(4, 8, speed=1.5)], "overlays": [{"id": "t", "text": "Hola", "start": 0, "end": 1}]}).model_dump(), "settings": {}}
        made = changes.steps(before, after)
        self.assertEqual([(s["type"], s["text"]) for s in made], [("overlay_add", "Pongo el título «Hola»"), ("effect", "Pongo el corte a velocidad 1,5×")])
        self.assertEqual(changes.apply(before, made), after)

    def test_cutting_a_piece_keeps_zoom_speed_fades_and_voice_in_place(self):
        piece = timing.cut_segment({"asset_id": "a", "start": 2, "end": 10, "speed": 2, "audio_id": "b", "audio_start": 1, "fade_in": .5, "fade_out": .5,
                                    "zoom": {"start": 1, "end": 2, "x": .5, "y": .5}}, 1, 4)
        self.assertEqual((piece["start"], piece["end"], piece["audio_start"], piece["fade_in"], piece["fade_out"]), (4, 10, 3, 0, .5))
        self.assertEqual((piece["zoom"]["start"], piece["zoom"]["end"]), (1.25, 2))
        clip = slice_plan(Plan.model_validate({"segments": [self.cut(0, 8, speed=2)]}), 1, 3)
        self.assertEqual((clip.segments[0].start, clip.segments[0].end), (2, 6))

    def test_beat_adjustment_is_one_undoable_change(self):
        self.edit({"segments": [self.cut(0, 3.9), self.cut(4, 7)]}, settings={"music": {"asset_id": self.asset["id"]}})
        with storage.LOCK:
            p = storage.read(self.pid)
            p["assets"][0]["beats"] = {"times": [i * .5 for i in range(16)], "bpm": 120}
            storage.write(p)
        before = p["plan"]
        answer = self.client.post(self.base + "/snap-beats", json={"revision": p["revision"]}, headers={"x-change-group": "g", "x-change-actor": "agent"}).json()
        self.assertEqual(answer["changed"], 1)
        self.assertEqual([(c["group"], c["tool"]) for c in storage.read(self.pid)["changes"]][-1], ("g", "match_beats"))
        self.client.post(self.base + "/undo")
        self.assertEqual(storage.read(self.pid)["plan"], before)

    def speaker(self, pause=0.0):
        class Speaker(captions.Transcriber):
            runs = 0

            def available(self):
                return True

            def transcribe(self, path, language, on_block, cancelled):
                Speaker.runs += 1
                for index in range(6):
                    if cancelled():
                        raise ValueError("Cancelado")
                    on_block({"start": index, "end": index + .8, "words": [{"text": f"palabra{index}", "start": index, "end": index + .8}]})
                    time.sleep(pause)
        return Speaker()

    def test_stopping_captions_does_not_leave_them_incomplete(self):
        self.edit({"segments": [self.cut(0, 8)]})
        voice = self.speaker(.25)
        with patch.object(captions, "TRANSCRIBER", voice):
            self.client.post(self.base + "/captions", json={})
            time.sleep(.6)
            self.client.post(self.base + "/cancel")
            self.wait()
            self.assertLess(len(storage.read(self.pid)["plan"]["subtitles"] or []), 6)
            self.client.post(self.base + "/captions", json={})
            self.wait()
        self.assertEqual((len(storage.read(self.pid)["plan"]["subtitles"]), type(voice).runs), (6, 2))

    def test_captions_undo_in_one_go_and_are_burned_in_the_video(self):
        self.edit({"segments": [self.cut(0, 8)]})
        with patch.object(captions, "TRANSCRIBER", self.speaker()), patch.object(storage, "CHANGES", 4):
            self.client.post(self.base + "/captions", json={})
            self.wait()
        self.assertEqual(len(storage.read(self.pid)["plan"]["subtitles"]), 6)
        self.assertIn("palabra3", self.render().with_suffix(".ass").read_text(encoding="utf-8"))
        self.client.post(self.base + "/undo")
        p = storage.read(self.pid)
        self.assertEqual((p["plan"]["subtitles"], p["settings"]["subtitles"], len(p["plan"]["segments"])), (None, "off", 1))

    def test_stop_ends_a_running_ffmpeg(self):
        from agntia import jobs
        job = jobs.submit(self.pid, "x", lambda progress: media.run(["ffmpeg", "-v", "error", "-re", "-f", "lavfi", "-i", "testsrc=d=30", "-f", "null", "-"]))
        time.sleep(.5)
        started = time.monotonic()
        jobs.cancel(self.pid)
        self.wait()
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual(jobs.get_job(self.pid, job["id"])["message"], "Cancelado")


if __name__ == "__main__":
    unittest.main()
