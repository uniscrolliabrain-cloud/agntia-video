import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from agntia import cinematic_embeddings as embeddings, cinematic_extraction as library, cinematic_search as search, storage

def vector(i):
    return [1.0 if n==i else 0.0 for n in range(embeddings.DIMENSIONS)]

class EmbeddingTests(unittest.TestCase):
    def test_normalization(self):
        self.assertAlmostEqual(embeddings.similarity(vector(0),vector(1)),0)
        self.assertAlmostEqual(embeddings.similarity(vector(0),vector(0)),1)
        for invalid in [[],[0]*embeddings.DIMENSIONS,[float("nan")]*embeddings.DIMENSIONS]:
            with self.assertRaises(ValueError):
                embeddings.normalize(invalid)

    def test_index_cache_edit_and_retrieval(self):
        with tempfile.TemporaryDirectory() as d, patch.object(storage,"DATA",Path(d)):
            p=storage.create("Biblioteca")
            for cid,title in [("a"*32,"bosque"),("b"*32,"ciudad")]:
                library.clip_dir(cid).mkdir(parents=True)
                library.write_record({"id":cid,"media":{"duration":4},"sources":[{"project_id":p["id"],"asset_id":"c"*32,"name":"video.mp4"}],
                    "cinematography":{"title":title,"axes":{},"tags":[]}})
            a=library.read_clip("a"*32)
            b=library.read_clip("b"*32)
            model=embeddings.model()
            with patch.object(embeddings,"embed",side_effect=[vector(0),vector(1)]) as embed:
                self.assertEqual(embeddings.index(a,model),"indexed")
                self.assertEqual(embeddings.index(b,model),"indexed")
                self.assertEqual(embeddings.index(a,model),"cached")
                self.assertEqual(embed.call_count,2)
            with patch.object(embeddings,"query_vector",return_value=vector(0)):
                result=search.search(search.Search(query="naturaleza",mode="semantic"))
                self.assertEqual(result["items"][0]["clip"]["id"],a["id"])
                self.assertEqual(result["indexed"],2)
            a["cinematography"]["title"]="mar"
            library.write_record(a)
            self.assertIsNone(embeddings.cached(a,model))
            with patch.object(embeddings,"query_vector") as query:
                search.search(search.Search(query="mar"))
                query.assert_not_called()
