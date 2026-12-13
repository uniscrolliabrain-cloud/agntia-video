import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from agntia import cinematic_search as search, cinematic_extraction as library, cinematic_pipeline as pipeline, storage

class LibraryTests(unittest.TestCase):
    def test_search_and_collections(self):
        with tempfile.TemporaryDirectory() as d, patch.object(storage,"DATA",Path(d)):
            p=storage.create("Biblioteca")
            for cid,title in [("a"*32,"Iluminación dorada"),("b"*32,"Bosque verde")]:
                library.clip_dir(cid).mkdir(parents=True)
                library.write_record({"id":cid,"media":{"duration":4},"sources":[{"project_id":p["id"],"asset_id":"c"*32,"name":"video.mp4"}],
                    "cinematography":{"title":title,"axes":{"lighting":title},"tags":[title]}})
            result=search.search(search.Search(query="iluminacion dorada",pid=p["id"]))
            self.assertEqual(result["total"],1)
            self.assertEqual(result["items"][0]["clip"]["id"],"a"*32)
            collection=search.save_collection(search.CollectionInput(name="Selección",clip_ids=["b"*32,"b"*32]))
            self.assertEqual(collection["clip_ids"],["b"*32])
            self.assertEqual(search.search(search.Search(collection=collection["id"]))["total"],1)
            with self.assertRaises(ValueError):
                search.Search(axes={"invalid":"value"})

    def test_batch_continues_after_failure(self):
        with tempfile.TemporaryDirectory() as d, patch.object(storage,"DATA",Path(d)):
            p=storage.create("Batch")
            folder=storage.project_dir(p["id"])/"media"
            folder.mkdir()
            ids=["a"*32,"b"*32]
            for aid in ids:
                path=folder/aid
                path.write_bytes(aid.encode())
                p["assets"].append({"id":aid,"has_video":True,"stored_name":aid,"sha256":storage.fingerprint(path)})
            storage.write(p)
            with patch.object(pipeline.detection,"detect",side_effect=[ValueError("broken"),{"shots":[]}]), patch.object(library,"extract",return_value=[{"id":"c"*32}]):
                result=pipeline.run(p["id"],pipeline.Batch(asset_ids=ids))
            self.assertEqual(result["batch_status"],"partial")
            self.assertEqual([x["status"] for x in result["results"]],["error","done"])
            self.assertEqual(result["clip_count"],1)
