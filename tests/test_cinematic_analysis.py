import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from agntia import cinematic_analysis as analysis, cinematic_extraction as library, storage

def sample():
    return {"title":"Plano de prueba","summary":"Un objeto se mueve",
        "axes":{k:"no determinable" for k in analysis.Axes.model_fields},
        "subjects":["objeto"],"actions":["movimiento"],"setting":"estudio",
        "style":"minimalista","mood":"tranquilo","palette":["azul"],
        "audio":"sin voz","artifacts":[],"tags":["objeto"],"suggested_uses":["B-roll"],
        "recreation_prompt":"Un objeto en estudio","uncertainty":[]}

class CinematicAnalysisTests(unittest.TestCase):
    def test_strict_card(self):
        data = sample()
        self.assertEqual(analysis.Card.model_validate(data).title, data["title"])
        del data["axes"]["camera"]
        with self.assertRaises(ValueError):
            analysis.Card.model_validate(data)

    def test_provider_payload(self):
        response = {"candidates":[{"content":{"parts":[{"thought":True,"text":"ignore"},{"text":json.dumps(sample())}]}}]}
        self.assertEqual(analysis.response_card(response).title,"Plano de prueba")
        with self.assertRaises(ValueError):
            analysis.response_card({})

    def test_human_edit_and_no_paid_call(self):
        with tempfile.TemporaryDirectory() as d, patch.object(storage,"DATA",Path(d)):
            cid = "a"*32
            folder = library.clip_dir(cid)
            folder.mkdir(parents=True)
            source = folder / "clip.mp4"
            source.write_bytes(b"fixture")
            library.write_record({"id":cid,"media_sha256":storage.fingerprint(source),
                "sources":[],"cinematography":None,"analysis_status":"pending"})
            edited = analysis.edit(cid,analysis.Card.model_validate(sample()))
            self.assertEqual(edited["analysis"]["origin"],"human")
            with patch.object(analysis.providers,"request_json") as request:
                self.assertEqual(analysis.analyze(cid),edited)
                request.assert_not_called()
            self.assertEqual(source.read_bytes(),b"fixture")
