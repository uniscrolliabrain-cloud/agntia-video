"""Base solida: colas, material ligero, registro de cambios, borrado, subtitulos y ASS."""
import json
import os
import stat
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from agntia import captions, jobs, materials, media, storage
import test_studio


def make_video(path: Path, picture="testsrc=s=160x90:r=25:d=3", sound="sine=440:duration=3", duration=None):
    args = ["ffmpeg", "-v", "error", "-y"]
    if picture:
        args += ["-f", "lavfi", "-i", picture]
    if sound:
        args += ["-f", "lavfi", "-i", sound]
    args += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-threads", "1"]
    if sound:
        args += ["-c:a", "aac"]
    if picture and sound:
        args += ["-shortest"]
    args += [str(path)]
    media.run(args)
    return path


class EditingTests(unittest.TestCase):
    setUpClass = test_studio.StudioTests.__dict__["setUpClass"]
    tearDownClass = test_studio.StudioTests.__dict__["tearDownClass"]
    setUp, tearDown = test_studio.StudioTests.setUp, test_studio.StudioTests.tearDown

    def upload(self, path, name=None):
        with path.open("rb") as handle:
            response = self.client.post(self.base + "/upload", files={"file": (name or path.name, handle)})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def finish(self, response):
        self.assertEqual(response.status_code, 200, response.text)
        job = response.json()
        deadline = time.monotonic() + 90
        while job["status"] in ("queued", "running") and time.monotonic() < deadline:
            time.sleep(.05)
            job = self.client.get(f"{self.base}/jobs/{job['id']}").json()
        self.assertEqual(job["status"], "done", job)
        return job

    def wait_materials(self, asset_id):
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            asset = next(a for a in storage.read(self.pid)["assets"] if a["id"] == asset_id)
            prepared = asset.get("prepared") or {}
            if all(prepared.get(kind) in ("ready", "error") for kind in materials.KINDS):
                return prepared
            time.sleep(.05)
        self.fail("El material ligero no terminó")

    def plan(self, segments, subtitles=None, captions=None):
        p = storage.read(self.pid)
        plan = {"segments": segments, "clips": []}
        if subtitles is not None:
            plan["subtitles"] = subtitles
        if captions is not None:
            plan["captions"] = captions
        response = self.client.patch(self.base, json={"revision": p["revision"], "plan": plan})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    # --- Paso 3: dos colas ---
    def test_background_queue_does_not_block_main_and_dedupes(self):
        gate = threading.Event(), threading.Event(), threading.Event()
        started = threading.Event()
        background = []

        def slow(marker):
            def work(progress):
                started.set()
                gate[marker].wait(10)
                return {"marker": marker}
            return work

        first = jobs.submit(self.pid, "bg", slow(0), lane="background", dedupe="mismo")
        again = jobs.submit(self.pid, "bg", slow(0), lane="background", dedupe="mismo")
        self.assertEqual(first["id"], again["id"], "el mismo archivo no se prepara dos veces")
        started.wait(5)
        for marker in (1, 2):
            background.append(jobs.submit(self.pid, "bg", slow(marker), lane="background"))
        main = jobs.submit(self.pid, "main", lambda progress: {"main": True})
        deadline = time.monotonic() + 5
        while main["id"] not in [j["id"] for j in jobs.JOBS.values() if j["status"] == "done"] and time.monotonic() < deadline:
            time.sleep(.02)
        self.assertEqual(jobs.get_job(self.pid, main["id"])["status"], "done", "la principal acaba aunque haya tres copias pendientes")
        gate[0].set()
        gate[1].set()
        for job in [first] + background:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and jobs.get_job(self.pid, job["id"])["status"] != "done":
                time.sleep(.02)
            self.assertEqual(jobs.get_job(self.pid, job["id"])["status"], "done")

    # --- Paso 7: material ligero ---
    def test_light_materials_for_rotated_silent_audio_and_variable_fps(self):
        root = Path(self.fixture_dir.name)
        rotated_source = make_video(root / "rot-source.mp4", "testsrc=s=160x90:r=25:d=3", None)
        rotated = root / "rotada.mp4"
        media.run(["ffmpeg", "-v", "error", "-y", "-display_rotation", "90", "-i", str(rotated_source), "-c", "copy", str(rotated)])
        silent = make_video(root / "muda.mp4", "testsrc=s=160x90:r=25:d=2", None)
        audio_only = make_video(root / "voz.wav", None, "sine=440:duration=2")
        vfr = root / "vfr.mp4"
        media.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=160x90:r=25:d=2",
                   "-f", "lavfi", "-i", "sine=440:duration=2", "-vf", "fps=10", "-fps_mode", "vfr",
                   "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(vfr)])
        for path in (rotated, silent, audio_only, vfr):
            with self.subTest(file=path.name):
                asset = self.upload(path)
                prepared = self.wait_materials(asset["id"])
                self.assertEqual([prepared[k] for k in materials.KINDS], ["ready", "ready", "ready"], prepared)
                proxy = materials.material_path(self.pid, asset["id"], "proxy")
                info = media.probe(proxy)
                self.assertLess(abs(info["duration"] - asset["duration"]), 0.04, (info["duration"], asset["duration"]))
                if asset["has_video"]:
                    self.assertEqual(min(info["width"], info["height"]), 480)
                    self.assertEqual(asset["width"] > asset["height"], info["width"] > info["height"])
                if asset["has_audio"]:
                    wave = materials.material_path(self.pid, asset["id"], "wave").read_bytes()
                    self.assertEqual(len(wave), round(asset["duration"] * 50))
                    self.assertGreater(max(wave), 10)
                else:
                    self.assertEqual(materials.material_path(self.pid, asset["id"], "wave").read_bytes(), b"")
                strip = materials.material_path(self.pid, asset["id"], "strip")
                self.assertEqual(strip.read_bytes()[:2], b"\xff\xd8", "la tira es un JPEG")
                meta = prepared["strip_meta"]
                self.assertLessEqual(meta["count"], 300)
                self.assertGreaterEqual(meta["frame_width"], 2)
                self.assertLessEqual(max(meta["frame_width"], meta["frame_height"]), 160)
        # Un fallo de material deja estado error y no impide editar.
        asset = self.upload(make_video(root / "fallo.mp4", "testsrc=s=160x90:r=25:d=2", "sine=440:duration=2"))
        self.wait_materials(asset["id"])
        with patch.object(materials, "make_strip", side_effect=RuntimeError("sin tira")):
            with patch.object(materials, "make_proxy", side_effect=RuntimeError("sin copia")):
                prepared = materials.prepare_asset(self.pid, asset["id"])
        self.assertEqual((prepared["proxy"], prepared["wave"], prepared["strip"]), ("error", "ready", "error"))
        self.assertIn("errors", prepared)
        saved = self.plan([{"asset_id": asset["id"], "start": 0, "end": 1}])
        self.assertEqual(saved["plan"]["segments"][0]["end"], 1)

    def test_preview_route_range_and_unknown_kinds(self):
        asset = self.upload(make_video(Path(self.fixture_dir.name) / "rango.mp4", "testsrc=s=160x90:r=25:d=2", "sine=440:duration=2"))
        self.wait_materials(asset["id"])
        base = f"{self.base}/assets/{asset['id']}/preview"
        response = self.client.get(base + "/proxy", headers={"Range": "bytes=0-99"})
        self.assertEqual(response.status_code, 206)
        self.assertEqual(len(response.content), 100)
        self.assertTrue(response.headers["content-range"].startswith("bytes 0-99/"))
        self.assertEqual(self.client.get(base + "/wave").status_code, 200)
        self.assertEqual(self.client.get(base + "/strip").status_code, 200)
        self.assertEqual(self.client.get(base + "/media").status_code, 404)
        self.assertEqual(self.client.get(self.base + "/assets/" + "f" * 32 + "/preview/proxy").status_code, 404)
        self.assertEqual(self.client.get("/api/projects/bad/assets/" + asset["id"] + "/preview/proxy").status_code, 400)

    # --- Paso 4: borrar sin sustos ---
    def test_delete_only_the_named_project_and_reject_active_jobs(self):
        keep = storage.create("Se queda")
        keep_media = storage.project_dir(keep["id"]) / "media"
        keep_media.mkdir(parents=True)
        (keep_media / "original.bin").write_bytes(b"vale")
        other = storage.create("Se va")
        folder = storage.project_dir(other["id"])
        self.assertEqual(self.client.delete(f"/api/projects/{other['id']}").status_code, 200)
        self.assertFalse(folder.exists())
        self.assertTrue((keep_media / "original.bin").exists())
        self.assertEqual(self.client.delete("/api/projects/" + "a" * 32).status_code, 404)
        self.assertEqual(self.client.delete("/api/projects/not-an-id").status_code, 400)
        gate = threading.Event()
        active = jobs.submit(other["id"], "slow", lambda progress: gate.wait(5))
        # El proyecto borrado no existe: comprobamos el rechazo en uno nuevo con trabajo vivo.
        third = storage.create("Con trabajo")
        active = jobs.submit(third["id"], "slow", lambda progress: gate.wait(5))
        deadline = time.monotonic() + 5
        while jobs.get_job(third["id"], active["id"])["status"] == "queued" and time.monotonic() < deadline:
            time.sleep(.02)
        response = self.client.delete(f"/api/projects/{third['id']}")
        self.assertEqual(response.status_code, 400)
        self.assertIn("trabajo en marcha", response.json()["detail"])
        self.assertTrue(storage.project_dir(third["id"]).exists())
        gate.set()
        deadline = time.monotonic() + 5
        while jobs.get_job(third["id"], active["id"])["status"] != "done" and time.monotonic() < deadline:
            time.sleep(.02)

    def test_preview_cleanup_keeps_last_preview_and_all_exports(self):
        asset = self.upload(make_video(Path(self.fixture_dir.name) / "limpia.mp4", "testsrc=s=160x90:r=25:d=2", "sine=440:duration=2"))
        self.plan([{"asset_id": asset["id"], "start": 0, "end": 1.5}])
        original = storage.asset_path(self.pid, asset)
        renders = storage.project_dir(self.pid) / "renders"
        groups = []
        for mode in ("preview", "preview", "export", "export"):
            job = self.finish(self.client.post(self.base + "/render", json={"mode": mode}))
            groups.append(job["outputs"][0]["url"].split("/")[-2])
            time.sleep(.02)
        remaining = sorted(folder.name for folder in renders.iterdir())
        self.assertEqual(remaining, sorted([groups[1], groups[2], groups[3]]), "ultima vista previa y todas las exportaciones")
        self.assertTrue(original.exists(), "los originales no se tocan")
        self.assertFalse((renders / groups[0]).exists())

    # --- Paso 13 y 16: registro, reinicio, limite y deshacer encargo ---
    def test_change_log_headers_restart_limit_and_group_undo(self):
        asset = self.upload(make_video(Path(self.fixture_dir.name) / "cambios.mp4", "testsrc=s=160x90:r=25:d=4", "sine=440:duration=4"))
        headers = {"x-change-actor": "agent", "x-change-group": "g1", "x-change-tool": "trim"}
        p = storage.read(self.pid)
        first_step = self.client.patch(self.base, headers=headers, json={"revision": p["revision"],
            "plan": {"segments": [{"asset_id": asset["id"], "start": 0, "end": 3}], "clips": []}})
        self.assertEqual(first_step.status_code, 200, first_step.text)
        response = self.client.patch(self.base, headers=headers, json={"revision": first_step.json()["revision"], "settings": {"fit": "crop"}})
        self.assertEqual(response.status_code, 200, response.text)
        self.plan([{"asset_id": asset["id"], "start": 0, "end": 2}])
        # El registro vive en project.json: sigue tras simular un reinicio.
        jobs.JOBS.clear()
        changes = self.client.get(self.base + "/changes?after=0").json()
        self.assertEqual(len(changes["changes"]), 3)
        self.assertEqual([(c["actor"], c["group"], c["tool"]) for c in changes["changes"][:3]],
                         [("agent", "g1", "trim"), ("agent", "g1", "trim"), ("person", changes["changes"][2]["group"], "edit")])
        self.assertTrue(all(c["steps"] for c in changes["changes"]))
        first = changes["changes"][0]
        self.assertEqual((first["before_revision"], first["after_revision"]), (1, 2))
        self.assertEqual(self.client.get(self.base + "/changes?after=1").json()["cursor"], 3)
        # Sin cabeceras validas -> persona y grupo nuevo.
        p = storage.read(self.pid)
        bad = self.client.patch(self.base, headers={"x-change-actor": "admin", "x-change-group": "../x"}, json={"revision": p["revision"], "settings": {"format": "vertical"}}).json()
        last = self.client.get(self.base + "/changes?after=3").json()["changes"][-1]
        self.assertEqual(last["actor"], "person")
        self.assertNotEqual(last["group"], "../x")
        # Limite de 50.
        for index in range(55):
            value = 0.1 + index * 0.01
            self.client.patch(self.base, json={"revision": bad["revision"], "settings": {"music": {"volume": min(1, value)}}})
            bad["revision"] += 1
        stored = storage.read(self.pid)
        self.assertEqual(len(stored["changes"]), 50)
        self.assertEqual(stored["change_seq"], 59)
        self.assertEqual([c["seq"] for c in stored["changes"]], list(range(10, 60)))
        # Deshacer un encargo de tres herramientas deja el montaje como al principio.
        fresh = storage.create("Encargo")
        pid = fresh["id"]
        base = f"/api/projects/{pid}"
        # Segundo proyecto con su propio video
        folder = storage.project_dir(pid) / "media"
        folder.mkdir(parents=True)
        source = Path(self.fixture_dir.name) / "cambios.mp4"
        shutil_video = folder / "v.mp4"
        shutil_video.write_bytes(source.read_bytes())
        from agntia import media as media_module
        meta = media_module.probe(shutil_video)
        asset_id = "a" * 32
        with storage.LOCK:
            project = storage.read(pid)
            project["assets"].append({"id": asset_id, "name": "v.mp4", "stored_name": "v.mp4", "sha256": storage.fingerprint(shutil_video),
                                      "role": "dialogue", **meta, "prepared": {"proxy": "ready", "wave": "ready", "strip": "ready"}})
            storage.write(project)
        initial = {"asset_id": asset_id, "start": 0, "end": 4}
        group = "encargo-1"
        agent_headers = {"x-change-actor": "agent", "x-change-group": group}
        revision = 0
        for body in (
            {"plan": {"segments": [initial], "clips": []}},
            {"plan": {"segments": [{"asset_id": asset_id, "start": 0, "end": 2}, {"asset_id": asset_id, "start": 3, "end": 4}], "clips": []}},
            {"settings": {"fit": "crop"}, "plan": {"segments": [{"asset_id": asset_id, "start": 0, "end": 2}, {"asset_id": asset_id, "start": 3, "end": 4}],
                                                   "clips": [], "subtitles": [{"id": "s1", "asset_id": asset_id, "start": 0.5, "end": 1, "text": "Hola", "words": [], "edited": False}]}},
        ):
            answer = self.client.patch(base, headers=agent_headers, json={"revision": revision, **body})
            self.assertEqual(answer.status_code, 200, answer.text)
            revision = answer.json()["revision"]
        # Un cambio posterior: sin force, 409; con force, se pierde y queda avisado.
        later = self.client.patch(base, json={"revision": revision, "settings": {"format": "vertical"}})
        revision = later.json()["revision"]
        conflict = self.client.post(f"{base}/changes/{group}/undo", json={"revision": revision})
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["error"], "later_changes")
        undone = self.client.post(f"{base}/changes/{group}/undo", json={"revision": revision, "force": True})
        self.assertEqual(undone.status_code, 200, undone.text)
        restored = undone.json()
        self.assertEqual(restored["plan"]["segments"], [])
        self.assertEqual(restored["settings"]["fit"], "contain")
        self.assertEqual(restored["revision"], revision + 1)
        history = self.client.get(base + "/changes?after=0").json()["changes"]
        self.assertEqual(history[-1]["tool"], "undo_group")
        self.assertEqual(history[-1]["actor"], "person")
        # Aplicar: guarda visto sin cambiar la revision.
        applied = self.client.post(f"{base}/changes/{group}/apply", json={"revision": restored["revision"]})
        self.assertEqual(applied.status_code, 200)
        self.assertEqual(storage.read(pid)["revision"], restored["revision"])
        self.assertIn(group, storage.read(pid)["seen_groups"])
        self.assertEqual(self.client.post(f"{base}/changes/nope/undo", json={"revision": restored["revision"]}).status_code, 404)

    def test_legacy_history_json_still_undoes(self):
        old = storage.create("Antiguo")
        pid = old["id"]
        with storage.LOCK:
            p = storage.read(pid)
            p["plan"] = {"segments": [{"asset_id": "a" * 32, "start": 0, "end": 1}], "clips": []}
            p["revision"] = 2
            storage.write(p)
            (storage.project_dir(pid) / "history.json").write_text(json.dumps([{"plan": {"segments": [], "clips": []}, "settings": p["settings"]}]), encoding="utf-8")
        answer = self.client.post(f"/api/projects/{pid}/undo")
        self.assertEqual(answer.status_code, 200, answer.text)
        self.assertEqual(answer.json()["plan"]["segments"], [])

    # --- Paso 17, 18, 19 y 20: subtitulos ---
    def test_grouping_and_ass_escape_and_templates(self):
        words = [
            {"text": "Hola", "start": 0.0, "end": 0.3}, {"text": "mundo", "start": 0.3, "end": 0.9}, {"text": "esto", "start": 0.9, "end": 1.3},
            {"text": "sigue", "start": 1.3, "end": 1.7}, {"text": "en", "start": 1.7, "end": 1.9}, {"text": "la", "start": 1.9, "end": 2.1},
            {"text": "misma", "start": 2.1, "end": 2.4}, {"text": "frase", "start": 2.4, "end": 2.8}, {"text": "larga", "start": 2.8, "end": 3.2},
            {"text": "silencio", "start": 3.8, "end": 4.2}, {"text": "fin.", "start": 4.2, "end": 4.4}, {"text": "Otra", "start": 4.45, "end": 4.7},
        ]
        blocks = captions.group_words(words)
        for block in blocks:
            self.assertLessEqual(len(block["words"]), 7)
            lines = block["text"].split("\n")
            self.assertLessEqual(len(lines), 2)
            self.assertTrue(all(len(line) <= 42 for line in lines))
            self.assertGreaterEqual(block["end"] - block["start"], 0.49)
        for left, right in zip(blocks, blocks[1:]):
            self.assertLessEqual(left["end"], right["start"] + 1e-6)
        # La pausa y el punto cortan.
        self.assertTrue(any(abs(block["end"] - 3.2) < 0.05 or block["start"] >= 2.8 for block in blocks))
        self.assertIn("fin.", blocks[-2]["text"] + blocks[-1]["text"])
        cues = [{"start": 0.2, "end": 1.0, "text": "{\\b1}hack\nlinea", "words": []},
                {"start": 1.0, "end": 2.0, "text": "Palabra a palabra", "words": [{"text": "Palabra", "start": 1.0, "end": 1.4}, {"text": "a", "start": 1.4, "end": 1.6}, {"text": "palabra", "start": 1.6, "end": 2.0}]}]
        clean = captions.ass(cues, captions.CaptionStyle(template="clean"), 1080, 1920)
        self.assertNotIn("{\\b1}", clean)
        self.assertIn("(／b1)hack", clean)
        self.assertIn("\\Nlinea", clean)
        highlight = captions.ass(cues, captions.CaptionStyle(template="highlight", position="top", color="#ffcc00"), 1080, 1920)
        self.assertIn("BorderStyle", highlight)
        self.assertIn("Style: Default,DejaVu Sans", highlight)
        self.assertRegex(highlight, r",3,\d+,0,8,24,24,\d+,1")
        self.assertIn("&H0000CCFF".upper(), highlight)
        word = captions.ass(cues, captions.CaptionStyle(template="word"), 1080, 1920)
        self.assertIn("\\kf40}Palabra", word)
        self.assertNotIn("Dialogue: 0,0:00:02.00,0:00:02.00", captions.ass([{"start": 2, "end": 2, "text": "x"}], captions.CaptionStyle(), 1080, 1920))

    def test_fake_transcriber_progressive_cache_and_edited_protection(self):
        asset = self.upload(make_video(Path(self.fixture_dir.name) / "voz.mp4", "testsrc=s=160x90:r=25:d=6", "sine=440:duration=6"))
        self.plan([{"asset_id": asset["id"], "start": 0, "end": 6}])
        gate, release = threading.Event(), threading.Event()
        calls = []

        class Fake(captions.Transcriber):
            name = "fake-test"

            def available(self):
                return True

            def transcribe(self, path, language, on_block, cancelled):
                calls.append(language)
                on_block({"start": 0.2, "end": 1.0, "words": [{"text": "Hola", "start": 0.2, "end": 0.5}, {"text": "mundo", "start": 0.5, "end": 1.0}]})
                gate.set()
                release.wait(5)
                if cancelled():
                    raise ValueError("Cancelado")
                on_block({"start": 2.0, "end": 3.0, "words": [{"text": "Segunda", "start": 2.0, "end": 2.4}, {"text": "frase", "start": 2.4, "end": 3.0}]})

        with patch.object(captions, "TRANSCRIBER", Fake()):
            headers = {"x-change-actor": "agent", "x-change-group": "captions-1", "x-change-tool": "captions"}
            started = self.client.post(self.base + "/captions", headers=headers, json={"language": "es"})
            self.assertEqual(started.status_code, 200, started.text)
            job_id = started.json()["id"]
            self.assertTrue(gate.wait(10))
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and not storage.read(self.pid)["plan"].get("subtitles"):
                time.sleep(.03)
            current = storage.read(self.pid)
            self.assertTrue(current["plan"].get("subtitles"), "los subtitulos se ven antes de terminar la transcripcion")
            running = self.client.get(f"{self.base}/jobs/{job_id}").json()
            self.assertEqual(running["status"], "running")
            release.set()
            done = self.finish(TestResponse(started))
            self.assertEqual(done["added"], 2)
            project = storage.read(self.pid)
            subtitles = project["plan"]["subtitles"]
            self.assertEqual([s["text"] for s in subtitles], ["Hola mundo", "Segunda frase"])
            for sub in subtitles:
                self.assertEqual(sub["asset_id"], asset["id"])
                self.assertFalse(sub["edited"])
                self.assertTrue(all(w["end"] > w["start"] for w in sub["words"]))
                self.assertTrue(all(a["start"] <= b["start"] for a, b in zip(sub["words"], sub["words"][1:])))
                self.assertGreaterEqual(sub["end"] - sub["start"], 0.49)
            changes = [c for c in self.client.get(self.base + "/changes?after=0").json()["changes"] if c["tool"] == "captions"]
            self.assertGreaterEqual(len(changes), 2)
            self.assertTrue(all(c["group"] == "captions-1" and c["actor"] == "agent" for c in changes))
            self.assertTrue(all(step["type"] == "caption_add" for c in changes for step in c["steps"]), [c["steps"] for c in changes])
            # Corregir uno a mano; al repetir, manda lo corregido y no se duplica.
            p = storage.read(self.pid)
            fixed = [{**s, "text": "Hola mundo corregido", "edited": True} if i == 0 else s for i, s in enumerate(subtitles)]
            saved = self.client.patch(self.base, json={"revision": p["revision"], "plan": {"segments": p["plan"]["segments"], "clips": [], "subtitles": fixed}})
            self.assertEqual(saved.status_code, 200, saved.text)
            again = self.finish(self.client.post(self.base + "/captions", headers=headers, json={"language": "es"}))
            self.assertEqual(again["added"], 0)
            self.assertEqual(len(calls), 1, "la cache evita transcribir dos veces")
            texts = [s["text"] for s in storage.read(self.pid)["plan"]["subtitles"]]
            self.assertIn("Hola mundo corregido", texts)
            self.assertEqual(len(texts), 2)

    def test_captions_unavailable_reports_instead_of_inventing(self):
        asset = self.upload(make_video(Path(self.fixture_dir.name) / "sinmodelo.mp4", "testsrc=s=160x90:r=25:d=2", "sine=440:duration=2"))
        self.plan([{"asset_id": asset["id"], "start": 0, "end": 2}])
        with patch.object(captions, "TRANSCRIBER", None):
            job = self.client.post(self.base + "/captions", json={"language": "es"}).json()
            deadline = time.monotonic() + 20
            while job["status"] in ("queued", "running") and time.monotonic() < deadline:
                time.sleep(.05)
                job = self.client.get(f"{self.base}/jobs/{job['id']}").json()
        self.assertEqual(job["status"], "error")
        self.assertIn("no está disponible", job["message"])
        self.assertIsNone(storage.read(self.pid)["plan"].get("subtitles"))
        # Un archivo sin voz no devuelve frases inventadas.
        fake = type("Silencioso", (captions.Transcriber,), {"name": "silencio", "available": lambda self: True,
                    "transcribe": lambda self, path, language, on_block, cancelled: None})()
        with patch.object(captions, "TRANSCRIBER", fake):
            again = self.finish(self.client.post(self.base + "/captions", json={"language": "es"}))
            self.assertEqual(again["added"], 0)
        self.assertIsNone(storage.read(self.pid)["plan"].get("subtitles"))

    def test_subtitles_survive_reorder_and_corrected_text_exports_in_ass(self):
        asset = self.upload(make_video(Path(self.fixture_dir.name) / "frases.mp4", "testsrc=s=160x90:r=25:d=6", "sine=440:duration=6"))
        subtitles = [{"id": "s1", "asset_id": asset["id"], "start": 1.0, "end": 2.5, "text": "Voy a dejar",
                      "words": [{"text": "Voy", "start": 1.0, "end": 1.4}, {"text": "a", "start": 1.4, "end": 1.6}, {"text": "dejar", "start": 1.6, "end": 2.2}], "edited": True},
                     {"id": "s2", "asset_id": asset["id"], "start": 4.0, "end": 5.0, "text": "Segunda", "words": [], "edited": False}]
        saved = self.plan([{"asset_id": asset["id"], "start": 0, "end": 6}], subtitles=subtitles)
        p = storage.read(self.pid)
        p["settings"]["subtitles"] = "original"
        p["settings"]["caption_style"] = {**p["settings"]["caption_style"], "template": "highlight", "color": "#ffcc00"}
        storage.write(p)
        # Reordenar y recortar: los subtitulos siguen ligados al archivo original.
        reordered = self.plan([{"asset_id": asset["id"], "start": 3, "end": 6}, {"asset_id": asset["id"], "start": 0, "end": 3}], subtitles=storage.read(self.pid)["plan"]["subtitles"])
        self.assertEqual([s["id"] for s in reordered["plan"]["subtitles"]], ["s1", "s2"])
        self.assertEqual(reordered["plan"]["subtitles"][0]["text"], "Voy a dejar")
        cues = media.timeline_cues(storage.read(self.pid), media.Plan.model_validate(storage.read(self.pid)["plan"]))
        self.assertEqual([(round(c["start"], 3), round(c["end"], 3)) for c in cues], [(1.0, 2.0), (4.0, 5.5)])
        job = self.finish(self.client.post(self.base + "/render", json={"mode": "preview"}))
        output = job["outputs"][0]
        srt = self.client.get(output["srt"]).text
        self.assertIn("Voy a dejar", srt)
        ass = self.client.get(output["ass"]).text
        self.assertIn("Voy a dejar", ass)
        self.assertIn("BorderStyle", ass)
        self.assertIn(",3,", ass)
        mkv = self.client.get(output["url"])
        self.assertEqual(mkv.status_code, 200)

    def test_old_montage_with_captions_converts_keeping_corrected_text(self):
        asset = self.upload(make_video(Path(self.fixture_dir.name) / "antiguo.mp4", "testsrc=s=160x90:r=25:d=4", "sine=440:duration=4"))
        # Montaje anterior a la campana: captions en tiempo de montaje, sin subtitles.
        old = storage.create("Antiguo con texto")
        pid = old["id"]
        folder = storage.project_dir(pid) / "media"
        folder.mkdir(parents=True)
        name = "antiguo.mp4"
        (folder / name).write_bytes((Path(self.fixture_dir.name) / "antiguo.mp4").read_bytes())
        meta = media.probe(folder / name)
        with storage.LOCK:
            project = storage.read(pid)
            project["assets"] = [{"id": "b" * 32, "name": name, "stored_name": name, "sha256": storage.fingerprint(folder / name),
                                  "role": "dialogue", **meta}]
            project["plan"] = {"segments": [{"asset_id": "b" * 32, "start": 0, "end": 4}], "clips": [],
                               "captions": [{"start": 1, "end": 2, "text": "Texto corregido a mano"}]}
            project["revision"] = 3
            storage.write(project)
        base = f"/api/projects/{pid}"
        answer = self.client.patch(base, json={"revision": 3, "plan": {"segments": [{"asset_id": "b" * 32, "start": 1, "end": 3}], "clips": [], "captions": None}})
        self.assertEqual(answer.status_code, 200, answer.text)
        plan = answer.json()["plan"]
        self.assertEqual(len(plan["subtitles"]), 1)
        self.assertEqual(plan["subtitles"][0]["text"], "Texto corregido a mano")
        self.assertAlmostEqual(plan["subtitles"][0]["start"], 0, delta=1.1)
        cues = media.timeline_cues(storage.read(pid), media.Plan.model_validate(plan))
        self.assertEqual([cue["text"] for cue in cues], ["Texto corregido a mano"])


class TestResponse:
    """Envuelve un job ya lanzado para reutilizar finish()."""

    def __init__(self, response):
        self.status_code = response.status_code
        self.text = response.text
        self._job = response.json()

    def json(self):
        return self._job


if __name__ == "__main__":
    unittest.main()
