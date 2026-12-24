"""Editing with an agent on screen: pieces, silences, undo, orientation and frames."""
import time
import unittest
from pathlib import Path

from agntia import media, storage
import test_studio


class LiveTests(unittest.TestCase):
    setUpClass = test_studio.StudioTests.__dict__["setUpClass"]
    tearDownClass = test_studio.StudioTests.__dict__["tearDownClass"]
    setUp, tearDown = test_studio.StudioTests.setUp, test_studio.StudioTests.tearDown

    def finish(self, response):
        self.assertEqual(response.status_code, 200, response.text)
        job = response.json()
        deadline = time.monotonic() + 60
        while job["status"] in ("queued", "running") and time.monotonic() < deadline:
            time.sleep(.05)
            job = self.client.get(f"{self.base}/jobs/{job['id']}").json()
        self.assertEqual(job["status"], "done", job)
        return job

    def make(self, name, picture, sound):
        path = Path(self.fixture_dir.name) / name
        media.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", picture, "-f", "lavfi", "-i", sound, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)])
        return path

    def send(self, path, piece=20_000):
        body = path.read_bytes()
        up = self.client.post(f"{self.base}/uploads", json={"name": path.name, "size": len(body)}).json()
        at = 0
        while True:
            answer = self.client.put(f"{self.base}/uploads/{up['id']}/{at}", content=body[at:at + piece])
            self.assertEqual(answer.status_code, 200, answer.text)
            answer = answer.json()
            if "asset" in answer:
                return answer["asset"]
            at = answer["received"]

    def test_pieces_resume_and_reject_repeats(self):
        body = self.video.read_bytes()
        up = self.client.post(f"{self.base}/uploads", json={"name": "../movil.mp4", "size": len(body)}).json()
        url = f"{self.base}/uploads/{up['id']}"
        self.assertEqual(self.client.put(f"{url}/0", content=body[:1000]).json()["received"], 1000)
        self.assertEqual(self.client.put(f"{url}/0", content=body[:1000]).status_code, 409)
        self.assertEqual(self.client.get(url).json()["received"], 1000)
        self.assertEqual(self.client.put(f"{url}/1000", content=body[1000:] + b"x").status_code, 409)
        asset = self.client.put(f"{url}/1000", content=body[1000:]).json()["asset"]
        self.assertEqual((asset["name"], asset["width"], asset["height"]), ("movil.mp4", 160, 90))
        stored = storage.asset_path(self.pid, asset)
        self.assertEqual(stored.read_bytes(), body)
        self.assertEqual(self.client.post(f"{self.base}/uploads", json={"name": "a.exe", "size": 5}).status_code, 400)

    def test_silences_are_removed_and_undone(self):
        video = self.make("pausas.mp4", "testsrc=s=90x160:r=25:d=9", "aevalsrc='if(between(t,3,6),0,0.4*sin(2*PI*440*t))':s=48000:d=9")
        asset = self.send(video)
        revision = self.client.get(self.base).json()["revision"]
        job = self.finish(self.client.post(f"{self.base}/remove-silences", json={"revision": revision}))
        self.assertAlmostEqual(job["removed_seconds"], 2.8, delta=.2)
        live = self.client.get(f"{self.base}/live").json()
        cuts = live["project"]["plan"]["segments"]
        self.assertEqual(len(cuts), 2)
        self.assertAlmostEqual(cuts[0]["end"], 3.12, delta=.1)
        self.assertAlmostEqual(cuts[1]["start"], 5.88, delta=.1)
        self.assertTrue(live["can_undo"])
        self.assertEqual(self.client.post(f"{self.base}/remove-silences", json={"revision": revision}).status_code, 409)
        self.assertEqual(self.client.post(f"{self.base}/undo").json()["plan"]["segments"], [])
        self.assertEqual(self.client.post(f"{self.base}/undo").status_code, 409)
        self.assertEqual(asset["height"], 160)

    def test_phone_video_renders_vertical_and_frames_work(self):
        asset = self.send(self.make("vertical.mp4", "testsrc=s=90x160:r=25:d=2", "sine=440:d=2"))
        revision = self.client.get(self.base).json()["revision"]
        self.client.patch(self.base, json={"revision": revision, "settings": {"format": "auto"}, "plan": {"segments": [{"asset_id": asset["id"], "start": 0, "end": 1.5}], "clips": []}})
        job = self.finish(self.client.post(f"{self.base}/render", json={"mode": "preview"}))
        output = Path(self.fixture_dir.name) / "salida.mp4"
        output.write_bytes(self.client.get(job["outputs"][0]["url"]).content)
        details = media.probe(output)
        self.assertEqual((details["width"], details["height"]), (480, 854))
        frame = self.client.get(f"{self.base}/assets/{asset['id']}/frames/1.2")
        self.assertEqual((frame.status_code, frame.headers["content-type"]), (200, "image/jpeg"))
        self.assertEqual(self.client.get(f"{self.base}/assets/{asset['id']}/frames/nan").status_code, 404)


if __name__ == "__main__":
    unittest.main()
