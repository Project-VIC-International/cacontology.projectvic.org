"""Reader-facing labels, safe rendering and release navigation."""
import base64
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from rdflib import Graph, Literal, OWL, RDF, RDFS, SH, SKOS, URIRef
from rdflib.namespace import DCTERMS, XSD

from scripts import render as ui


class ReferenceRendering(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.graph = Graph()

    def text(self, file):
        return (self.root / file).read_text(encoding="utf-8")

    def test_markup_and_inline_redirect_policy(self):
        node = URIRef(ui.BASE + "hotlines#Test")
        dangerous = '<img src="probe" onerror="alert(1)"> & </script>'
        self.graph.add((node, RDF.type, OWL.Class))
        self.graph.add((node, RDFS.label, Literal(dangerous)))
        self.graph.add((node, RDFS.comment, Literal(dangerous)))
        self.graph.add((node, SKOS.scopeNote, Literal(dangerous)))
        records = ui.inventory(self.graph)
        ui.render_entities(self.graph, records, self.root, "3.2.0")
        body = self.text(records[0]["doc_url"].removeprefix(ui.BASE))
        self.assertIn("&lt;img src=&quot;probe&quot;", body)
        self.assertNotIn("<img", body)
        self.assertNotIn("<img", ui.entries(records))
        page = ui.page("Topic", "", "3.2.0", mapping={"example": dangerous})
        code = re.search("<script>(.*?)</script>", page)[1]
        digest = base64.b64encode(hashlib.sha256(code.encode()).digest()).decode()
        self.assertIn(f"script-src 'self' 'sha256-{digest}'", page)
        self.assertNotIn("unsafe-inline", page)
        self.assertNotIn("</script>", code)
        self.assertEqual(json.loads(code.removeprefix("var entityMap = ").removesuffix(";")), {"example": dangerous})

    def test_source_labels_flags_and_catalog_schema(self):
        term = URIRef(ui.BASE + "hotlines#status-forwarded")
        self.graph.add((term, RDF.type, SKOS.Concept))
        self.graph.add((term, SKOS.prefLabel, Literal("Forwarded to LEA", lang="en")))
        self.graph.add((term, OWL.deprecated, Literal(True)))
        records = ui.inventory(self.graph)
        self.assertEqual(records[0]["label"], "Forwarded to LEA")
        self.assertIn('data-search="Forwarded to LEA ', ui.entries(records))
        self.assertIn(">Deprecated<", ui.entries(records))
        self.assertEqual(set(json.loads(json.dumps(records))[0]), {"iri", "type", "label", "comment", "doc_url"})
        self.graph.add((term, RDFS.label, Literal("Explicit label")))
        self.assertEqual(ui.inventory(self.graph)[0]["label"], "Explicit label")

    def test_transitive_caution_and_literal_details(self):
        root = URIRef(ui.ORIGIN + "#nextStep")
        hotline = URIRef(ui.BASE + "hotlines#nextStep")
        self.graph.add((root, RDF.type, OWL.ObjectProperty))
        self.graph.add((hotline, RDF.type, OWL.TransitiveProperty))
        self.graph.add((hotline, DCTERMS.source, Literal("Report")))
        self.graph.add((hotline, SKOS.scopeNote, Literal("Use within this record.")))
        records = ui.inventory(self.graph)
        ui.render_entities(self.graph, records, self.root, "3.2.0")
        docs = {r["iri"]: self.text(r["doc_url"].removeprefix(ui.BASE)) for r in records}
        self.assertIn("Record each step separately", docs[str(hotline)])
        self.assertNotIn("Record each step separately", docs[str(root)])
        self.assertIn("does not declare", docs[str(root)])
        self.assertIn("owl:TransitiveProperty", docs[str(hotline)])
        self.assertLess(docs[str(hotline)].index("Use within this record."),
                        docs[str(hotline)].index("Show technical details"))
        self.assertNotIn("<small></small>", docs[str(hotline)])
        self.assertIn("^^xsd:integer", ui.render_term(self.graph, Literal(3, datatype=XSD.integer), {}))
        self.assertEqual(ui.entries(records).count(">Transitive<"), 1)

    def test_topic_cards_and_historical_links(self):
        topic, rule = "us/ncmec", "us/ncmec/shapes"
        active = URIRef(ui.BASE + topic + "#ReportShape")
        self.graph.add((active, RDF.type, SH.NodeShape))
        records = ui.inventory(self.graph)
        registry = {topic: {"label": "Cybertip reports", "comment": "Version 3.1.0."},
                    rule: {"label": "US NCMEC SHACL Shapes"}}
        former = {ui.BASE + rule + "#FormerShape": "retired.html"}
        ui.namespaces(self.root, records, registry, "3.2.0", home=True, retired=former)
        cards = self.text("ontologies.html")
        self.assertIn('<h2>Cybertip reports</h2>', cards)
        self.assertIn('aria-current="page"', cards)
        self.assertIn('href="#main"', cards)
        self.assertIn('<main id="main"', cards)
        self.assertIn('<nav aria-label="Primary">', cards)
        self.assertIn("1 term<", cards)
        self.assertNotIn(">0 terms", cards)
        self.assertNotIn("<h3>", cards)
        self.assertIn("CyberTipline", cards)
        self.assertIn('class="toolbar" hidden', cards)
        parent = self.text(topic + "/index.html")
        self.assertNotIn("Version 3.1.0.", parent)
        nested = self.text(rule + "/index.html")
        self.assertIn('href="../../../us/ncmec/"', nested)
        self.assertIn('href="../../../retired.html"', nested)
        self.assertIn('"FormerShape": "../../../retired.html"', nested)
        self.assertIn("retired-shapes.html", self.text("whats-new.html"))
        self.assertIn("retired-shapes.html", self.text("index.html"))
        ui.render_entities(self.graph, records, self.root, "3.2.0")
        term = self.text(records[0]["doc_url"].removeprefix(ui.BASE))
        self.assertIn("No description has been written", term)
        self.assertNotIn('<p class="lead"></p>', term)
