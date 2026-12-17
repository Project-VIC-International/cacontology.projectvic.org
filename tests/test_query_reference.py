"""Exercise the offline agent queries with a small, synthetic local graph."""
from contextlib import redirect_stdout, redirect_stderr
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import query_reference as reference


HOTLINE = reference.ORIGIN + "/hotlines#"
DATA = f"""@prefix h: <{HOTLINE}> .
@prefix root: <{reference.ORIGIN}#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
<urn:source> owl:imports <https://example.invalid/never-fetch> .
h:nextStep rdfs:label "Next step"@en ; owl:inverseOf h:previousStep .
root:nextStep rdfs:label "Next step"@en .
h:forwarded skos:prefLabel "Forwarded to LEA"@en .
"""


class ReferenceQueries(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ttl = Path(temp.name) / "cacontology.ttl"
        self.ttl.write_bytes(DATA.encode())
        self.manifest = self.ttl.with_name("build-manifest.json")
        digest = hashlib.sha256(self.ttl.read_bytes()).hexdigest()
        self.manifest.write_text(json.dumps({"sha256": {"cacontology.ttl": digest}}), encoding="utf-8")

    def query(self, *args):
        output = io.StringIO()
        with redirect_stdout(output), patch("socket.socket.connect", side_effect=AssertionError("network")):
            reference.main([str(self.ttl), *args])
        return json.loads(output.getvalue())["results"]["bindings"]

    def test_verified_facts_preserve_rdf_types_and_language(self):
        rows = self.query("--iri", HOTLINE + "nextStep", "--manifest", str(self.manifest))
        self.assertEqual(len(rows), 2)
        values = {row["object"]["value"]: row["object"] for row in rows}
        self.assertEqual(values["Next step"]["xml:lang"], "en")
        self.assertEqual(values[HOTLINE + "previousStep"]["type"], "uri")
        self.assertEqual(len(self.query("--iri", reference.ORIGIN + "#nextStep")), 1)
        self.assertEqual(self.query("--iri", HOTLINE + "absent"), [])

    def test_case_insensitive_preferred_labels_and_limit(self):
        result = self.query("--label", "FORWARDED to")
        self.assertEqual([row["iri"]["value"] for row in result], [HOTLINE + "forwarded"])
        self.assertEqual(len(self.query("--label", "next")), 2)
        self.assertEqual(len(self.query("--label", "next", "--limit", "1")), 1)
        self.assertEqual(self.query("--label", 'next" } #'), [])

    def test_rejects_bad_manifest_before_parsing(self):
        self.ttl.write_bytes(b"damaged")
        for manifest in (self.manifest.read_text(encoding="utf-8"), "{", "{}"):
            self.manifest.write_text(manifest, encoding="utf-8")
            with self.subTest(manifest=manifest), redirect_stderr(io.StringIO()), \
                    patch.object(reference.Graph, "parse") as parse, self.assertRaises(SystemExit) as failure:
                self.query("--label", "next", "--manifest", str(self.manifest))
            self.assertNotEqual(failure.exception.code, 0)
            parse.assert_not_called()

    def test_only_local_files_and_bounded_predefined_queries(self):
        for arguments in (["--iri", "https://example.invalid/other"], ["--label", " "],
                          ["--label", "x", "--limit", "101"], ["--label", "x", "--limit", "0"],
                          ["--iri", HOTLINE + "nextStep", "--label", "x"],
                          ["--label", "x", "--manifest", "https://example.invalid/manifest"],
                          ["--label", "x", "--manifest", "//example.invalid/share/file"]):
            with self.subTest(args=arguments), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.query(*arguments)
