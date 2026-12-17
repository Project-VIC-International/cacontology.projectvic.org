"""Historical notices must remain distinct from the current CAC vocabulary."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rdflib import Graph, RDF, SH, URIRef

from scripts.render import BASE, inventory
from scripts.retired import MAPPING, render_retired


class RetiredShapeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.site = Path(temp.name)
        self.history = json.loads(MAPPING.read_text(encoding="utf-8"))

    def test_published_bookmarks_and_case_sensitive_iris(self):
        old = BASE + "taskforce#IcacTaskForceShape"
        current = BASE + "taskforce#ICACtaskForceShape"
        graph = Graph()
        graph.add((URIRef(current), RDF.type, SH.NodeShape))
        records = inventory(graph)
        retired = render_retired(self.site, records, "3.2.0")
        self.assertEqual(len(retired), 210)
        self.assertEqual(retired[old], "shape-cacontology-taskforceicactaskforceshape.html")
        self.assertNotEqual(records[0]["doc_url"], BASE + retired[old])
        self.assertEqual([row["iri"] for row in records], [current])
        self.assertEqual(len(list(self.site.glob("*.html"))), 210)
        for iri, name in retired.items():
            body = (self.site / name).read_text(encoding="utf-8")
            self.assertIn(iri, body)
            self.assertNotIn('name="entity-iri"', body)
            self.assertIn("/blob/v3.1.0/ontology/", body)
            self.assertIn("/blob/v3.2.0/docs/reference-review.md", body)
        example = self.site / retired[BASE + "abduction#AmberAlertShape"]
        self.assertIn("cacontology-stranger-abduction-shapes.ttl", example.read_text(encoding="utf-8"))

    def test_preflight_rejects_conflicts_before_writing(self):
        iri, name = list(self.history.items())[-1]
        for record in [{"iri": iri, "doc_url": BASE + "another.html"},
                       {"iri": BASE + "other#New", "doc_url": BASE + name}]:
            with self.assertRaisesRegex(ValueError, "conflicts"):
                render_retired(self.site, [record], "3.2.0")
            self.assertEqual(list(self.site.iterdir()), [])
        (self.site / name).write_text("existing", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "conflicts"):
            render_retired(self.site, [], "3.2.0")
        self.assertEqual(list(self.site.iterdir()), [self.site / name])
        self.assertEqual((self.site / name).read_text(encoding="utf-8"), "existing")

    def test_invalid_or_mismatched_legacy_path(self):
        iri = next(iter(self.history))
        for destination in ("../shape-unsafe.html", "shape-wrong.html"):
            with patch.object(Path, "read_text", return_value=json.dumps({iri: destination})):
                with self.assertRaisesRegex(ValueError, "Invalid historical"):
                    render_retired(self.site, [], "3.2.0")
        self.assertEqual(list(self.site.iterdir()), [])
