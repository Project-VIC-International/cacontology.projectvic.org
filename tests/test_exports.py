"""Current merged Turtle and byte-for-byte module downloads."""

import gzip
import hashlib
import json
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
            "iri": iri,
            "version": version,
            "version_iri": f"{iri}/{version}",
        })
    return {"commit": "fixture", "version": version, "files": files}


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
        self.prior = b'<urn:old> <urn:version> "3.1.0" .'
        self.old = release("3.1.0", [("root", self.prior)])
        self.old["commit"] = exports.PREVIOUS_COMMIT
        self.lock = self.output / "previous.lock.json"
        self.lock.write_text(json.dumps(self.old), encoding="utf-8")
        lock = patch.object(exports, "PREVIOUS_LOCK", self.lock)
        lock.start()
        self.addCleanup(lock.stop)

    def build(self, name="stage", previous=None, previous_source=None):
        directory = self.output / name
        files = exports.publish_downloads(self.graph, Path("current"), self.source, directory,
                                          previous, previous_source)
        return {path: (directory / path).read_bytes() for path in files}

    def test_merged_round_trip_and_release_routes(self):
        built = self.build()
        self.assertEqual(built, self.build("repeat"))
        self.assertEqual(built["3.2.0/index.ttl"], self.blobs[0][1])
        self.assertEqual(built["hotlines/3.2.0/index.ttl"], self.blobs[1][1])
        self.assertIn(b'href="index.ttl"', built["hotlines/3.2.0/index.html"])
        self.assertIn(b'Current release', built["3.2.0/index.html"])
        self.assertIn(b'href="../../hotlines/"', built["hotlines/3.2.0/index.html"])
        self.assertIn(b'href="../../index.html"', built["hotlines/3.2.0/index.html"])
        self.assertNotIn(b'http-equiv="refresh"', built["3.2.0/index.html"])
        ttl = built["cacontology.ttl"]
        self.assertEqual(gzip.decompress(built["cacontology.ttl.gz"]), ttl)
        self.assertTrue(isomorphic(self.graph, Graph().parse(data=ttl, format="turtle")))

    def test_previous_documents_do_not_enter_current_graph(self):
        self.modules.side_effect = [self.modules.return_value, [("ontology/root.ttl", self.prior)]]
        with patch.object(exports, "load_ontology", return_value=(Graph(), self.old)) as check:
            files = self.build(previous=Path("prior"))
        check.assert_called_once_with(Path("prior"), self.lock)
        self.assertEqual(files["3.1.0/index.ttl"], self.prior)
        self.assertNotIn(self.prior, files["cacontology.ttl"])
        self.assertIn(b'Historical release', files["3.1.0/index.html"])
        self.assertIn(b'href="../3.2.0/"', files["3.1.0/index.html"])
        self.assertIn(b'href="../3.1.0/"', files["3.2.0/index.html"])
        self.assertNotIn(b'hotlines/3.1.0/', files["hotlines/3.2.0/index.html"])

    def test_preverified_old_release_still_checks_bytes(self):
        self.modules.side_effect = [self.modules.return_value, [("ontology/root.ttl", self.blobs[0][1])]]
        with patch.object(exports, "load_ontology") as load, self.assertRaisesRegex(ValueError, "Changed"):
            self.build(previous=Path("prior"), previous_source=self.old)
        load.assert_not_called()

    def test_rejects_history_without_checkout_or_with_drift(self):
        with self.assertRaisesRegex(ValueError, "source checkout"):
            self.build(previous_source=self.old)
        self.old["files"][0]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "pinned v3.1.0"):
            self.build(previous=Path("prior"), previous_source=self.old)
        self.assertFalse((self.output / "stage").exists())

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
