"""Continuity checks independent of the number of rows in the retirement ledger."""
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urljoin

from rdflib import Graph, RDF, SH, SKOS, URIRef

from scripts.inputs import ORIGIN
from scripts.render import BASE, inventory, namespaces
from scripts import retired


class RetiredShapeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.site = Path(folder.name)
        self.old = Graph()
        self.ledger = self.site / "fixture.json"
        self.nested = BASE + "educational/shapes#OldRule"
        self.root = ORIGIN + "#OldRootRule"
        self.previous_case = BASE + "taskforce#IcacTaskForceShape"
        self.current_case = BASE + "taskforce#ICACtaskForceShape"
        self.unchanged = BASE + "abduction#UntouchedRule"
        for iri in [self.previous_case, self.root, self.unchanged]:
            self.old.add((URIRef(iri), RDF.type, SH.NodeShape))
        self.old.add((URIRef(self.nested), RDF.type, SH.PropertyShape))
        graph = Graph()
        for iri in [self.current_case, self.unchanged]:
            graph.add((URIRef(iri), RDF.type, SH.NodeShape))
        self.source = BASE + "detection#COPINEClassificationScheme"
        graph.add((URIRef(self.source), RDF.type, SKOS.ConceptScheme))
        self.records = inventory(graph)
        self.expected = {
            self.nested: "shape-cacontology-educational-shapesoldrule.html",
            self.root: "shape-cacontologyoldrootrule.html",
            self.previous_case: "shape-cacontology-taskforceicactaskforceshape.html",
        }
        self.ledger.write_text(json.dumps(self.expected), encoding="utf-8")
        self.enterContext(patch.object(retired, "MAPPING", self.ledger))
        self.referenced = ORIGIN + "#ChildSexualExploitation"
        self.outside = "https://ontology.unifiedcyberontology.org/uco/action/Crime"
        self.old.add((URIRef(self.source), RDF.type, SKOS.ConceptScheme))
        for iri in [self.referenced, self.outside, self.source]:
            self.old.add((URIRef(self.previous_case), SH.targetClass, URIRef(iri)))
        self.enterContext(patch.object(retired, "ROUTES", {"classes": {
            "class-reference.html": self.referenced, "class-external.html": self.outside,
            "class-concept.html": self.source}}))

    def render(self):
        return retired.render_retired(self.site, self.records, "3.2.0", self.old)

    def test_notice_set_comes_from_pinned_input_graph(self):
        for missing in [self.nested, self.root, self.previous_case]:
            available = dict(self.expected)
            del available[missing]
            self.ledger.write_text(json.dumps(available), encoding="utf-8")
            with self.subTest(missing=missing), self.assertRaisesRegex(ValueError, "retirement notices"):
                self.render()
        self.assertEqual(list(self.site.iterdir()), [self.ledger])

    def test_retired_links_resolve_at_root_and_nested_depths(self):
        notices = self.render()
        self.assertEqual(notices, self.expected | {self.referenced: "class-reference.html"})
        namespaces(self.site, self.records, {"": {}}, "3.2.0", home=True, retired=notices)
        for iri, name in notices.items():
            namespace, term = iri.split("#")
            module = namespace.removeprefix(ORIGIN).strip("/")
            html = (self.site / module / "index.html").read_text(encoding="utf-8")
            mapping = json.loads(re.search(r"var entityMap = (.*);", html)[1])
            self.assertEqual(urljoin(namespace + "/", mapping[term]), BASE + name)
            self.assertIn(f'href="{mapping[term]}"', html)  # Also reachable without JavaScript.
            body = (self.site / name).read_text(encoding="utf-8")
            self.assertIn(iri, body)
            self.assertNotIn('name="entity-iri"', body)
        old_name = self.expected[self.previous_case]
        self.assertNotIn(BASE + old_name, [r["doc_url"] for r in self.records])
        directory = (self.site / "retired-shapes.html").read_text(encoding="utf-8")
        self.assertIn(self.nested, directory)
        self.assertNotIn(self.referenced, directory)
        self.assertIn("shapes/3.1.0/index.ttl", (self.site / self.expected[self.root]).read_text(encoding="utf-8"))

    def test_external_mentions_are_not_local_declarations(self):
        self.render()
        external = (self.site / "class-external.html").read_text(encoding="utf-8")
        self.assertIn(self.outside, external)
        self.assertNotIn('name="entity-iri"', external)
        alias = (self.site / "class-concept.html").read_text(encoding="utf-8")
        self.assertIn("url=concept-cacontology-detectioncopineclassificationscheme.html", alias)
        self.assertIn("without defining", (self.site / "class-reference.html").read_text(encoding="utf-8"))

    def test_collision_and_invalid_paths_fail_before_overwriting(self):
        name = self.expected[self.nested]
        (self.site / name).write_text("existing", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "conflicts"):
            self.render()
        self.assertEqual((self.site / name).read_text(encoding="utf-8"), "existing")
        for path in ["../shape-unsafe.html", "shape-wrong.html"]:
            self.ledger.write_text(json.dumps(self.expected | {self.nested: path}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Invalid historical"):
                self.render()

    def test_missing_prior_route_aborts_publication(self):
        with patch.object(retired, "legacy_paths", return_value={"prior.html"}):
            with self.assertRaisesRegex(ValueError, "Missing historical URLs"):
                retired.check_continuity(self.site, self.old)
            (self.site / "prior.html").write_text("fixture", encoding="utf-8")
            self.assertEqual(retired.check_continuity(self.site, self.old), 1)
