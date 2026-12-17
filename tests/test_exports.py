"""Current merged Turtle and byte-for-byte module downloads."""

import gzip
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from rdflib import Graph
from rdflib.compare import isomorphic

from scripts import exports


def release(version, blobs):
    files = []
    for name, content in blobs:
        iri = exports.ORIGIN + ("" if name == "root" else "/" + name)
        files.append({
            "path": f"ontology/{name}.ttl",
            "sha256": hashlib.sha256(content).hexdigest(),
            "version_iri": f"{iri}/{version}",
        })
    return {"commit": "fixture", "files": files}


class Downloads(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.output = Path(tmp.name)
        self.blobs = [
            ("root", b'@prefix x: <urn:a:> .\nx:root x:link [ x:note "A" ] .'),
            ("hotlines", b'@prefix x: <urn:b:> .\nx:nextStep x:link [ x:note "B" ] .'),
        ]
        self.source = release("3.2.0", self.blobs)
        self.graph = Graph()
        for _, content in self.blobs:
            self.graph += Graph().parse(data=content, format="turtle")
        modules = patch.object(exports, "_modules")
        self.modules = modules.start()
        self.addCleanup(modules.stop)
        self.modules.return_value = [(f"ontology/{name}.ttl", data) for name, data in self.blobs]

    def build(self, name="stage", previous=None):
        directory = self.output / name
        files = exports.publish_downloads(self.graph, Path("current"), self.source, directory, previous)
        return {path: (directory / path).read_bytes() for path in files}

    def test_merged_round_trip_and_release_routes(self):
        built = self.build()
        self.assertEqual(built, self.build("repeat"))
        self.assertEqual(built["3.2.0/index.ttl"], self.blobs[0][1])
        self.assertEqual(built["hotlines/3.2.0/index.ttl"], self.blobs[1][1])
        self.assertIn(b'href="index.ttl"', built["hotlines/3.2.0/index.html"])
        self.assertIn(b'0;url=index.ttl', built["3.2.0/index.html"])
        ttl = built["cacontology.ttl"]
        self.assertEqual(gzip.decompress(built["cacontology.ttl.gz"]), ttl)
        self.assertTrue(isomorphic(self.graph, Graph().parse(data=ttl, format="turtle")))

    def test_previous_documents_do_not_enter_current_graph(self):
        prior = b'<urn:old> <urn:version> "3.1.0" .'
        old = release("3.1.0", [("root", prior)])
        self.modules.side_effect = [self.modules.return_value, [("ontology/root.ttl", prior)]]
        with patch.object(exports, "_read_release", return_value=(Graph(), old)) as check:
            files = self.build(previous=Path("prior"))
        check.assert_called_once_with(Path("prior"), "3.1.0", exports.PREVIOUS_COMMIT)
        self.assertEqual(files["3.1.0/index.ttl"], prior)
        self.assertNotIn(prior, files["cacontology.ttl"])

    def test_rejects_changed_source(self):
        self.source["files"][0]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "Changed release file"):
            self.build()

    def test_rejects_wrong_graph_even_with_equal_size(self):
        self.graph = Graph().parse(data=self.blobs[0][1].replace(b'"A"', b'"C"'), format="turtle")
        self.graph += Graph().parse(data=self.blobs[1][1], format="turtle")
        with self.assertRaisesRegex(ValueError, "differs"):
            self.build()

    def test_rejects_nonlocal_path(self):
        self.source["files"][0]["version_iri"] = f"{exports.ORIGIN}/../3.2.0"
        with self.assertRaisesRegex(ValueError, "Invalid release path"):
            self.build()
