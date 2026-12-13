import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from agntia import cinematic_extraction as clips, media, storage

class ExtractionTests(unittest.TestCase):
    def test_reject_gap_and_overlap(self):
        for intervals in [
            [{"start":0,"end":1},{"start":2,"end":3}],
            [{"start":0,"end":2},{"start":1,"end":3}],
            [{"start":0,"end":2}],
        ]:
            with self.assertRaises(ValueError):
                clips.validate_intervals(intervals, 3)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_real_extraction_and_retry(self):
        with tempfile.TemporaryDirectory() as d, patch.object(storage, "DATA", Path(d)):
            p = storage.create("source")
            aid = "a"*32
            folder = storage.project_dir(p["id"]) / "media"
            folder.mkdir()
            source = folder / "test.mp4"
            media.run(["ffmpeg","-v","error","-y","-f","lavfi","-i",
                "testsrc2=s=320x240:r=25:d=4","-f","lavfi","-i","sine=frequency=440:duration=4",
                "-c:v","libx264","-c:a","aac","-shortest",str(source)])
            sha = storage.fingerprint(source)
            duration = media.probe(source)["duration"]
            asset = {"id":aid,"name":"test.mp4","stored_name":"test.mp4","sha256":sha}
            detection = {"source_sha256":sha,"algorithm":"test",
                "shots":[{"start":0,"end":2},{"start":2,"end":duration}]}
            first = clips.extract(p["id"],asset,detection)
            self.assertEqual(len(first),2)
            for record in first:
                self.assertTrue(record["media"]["has_audio"])
                self.assertTrue((clips.clip_dir(record["id"]) / "thumbnail.jpg").is_file())
            with patch.object(media,"run",wraps=media.run) as run:
                second = clips.extract(p["id"],asset,detection)
                self.assertFalse(any(call.args[0][0]=="ffmpeg" for call in run.call_args_list))
            self.assertEqual(first,second)
            self.assertEqual(len(clips.list_clips(p["id"],aid)),2)
            self.assertEqual(storage.fingerprint(source),sha)
