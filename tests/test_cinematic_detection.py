import shutil
import tempfile
import unittest
from pathlib import Path
from agntia import cinematic_detection as shots, media

class ShotDetectionTests(unittest.TestCase):
    def test_partition_covers_source(self):
        result = shots.partition(10, [0, 0.1, 2, 2.1, 5, 9.9, 10], 0.25)
        self.assertEqual([(r["start"],r["end"]) for r in result], [(0,2),(2,5),(5,10)])
        self.assertEqual(sum(r["duration"] for r in result),10)

    def test_no_candidates(self):
        self.assertEqual(len(shots.partition(0.1, [], 0.25)),1)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_real_hard_cut(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "source.mp4"
            media.run(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=black:s=320x240:r=25:d=2",
                "-f","lavfi","-i","color=white:s=320x240:r=25:d=2",
                "-filter_complex","[0:v][1:v]concat=n=2:v=1:a=0[v]","-map","[v]","-c:v","libx264",str(path)])
            result = shots.detect(path, shots.DetectionOptions())
            self.assertEqual(len(result["shots"]),2)
            self.assertAlmostEqual(result["shots"][1]["start"],2,delta=0.05)
