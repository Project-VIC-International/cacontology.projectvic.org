"""Exercise the static publication checks with a miniature, offline documentation tree."""

import json
from pathlib import Path
import tempfile
import unittest

from scripts.check_links import ORIGIN, validate_site


class CheckLinksTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.site = Path(temp.name)
        self.entities = []
        for path, term, filename in [
            ("", "Root", "root.html"),
            ("hotlines", "nextStep", "prop-hotlinenextstep.html"),
            ("hotlines", "previousStep", "prop-hotlinepreviousstep.html"),
            ("us/ncmec/shapes", "ReportShape", "shape-report.html"),
        ]:
            iri = ORIGIN + ("/" + path if path else "") + "#" + term
            self.entities.append(dict(iri=iri, doc_url=ORIGIN + "/" + filename,
                                      type="Example", label=term, comment="Synthetic"))
            self.write(filename, f'<meta name="entity-iri" content="{iri}"><a href="{iri}">IRI</a>')
        self.catalog(self.entities[::-1])
        self.write("site.css", "body {}")
        self.write("site.js", "void 0")
        self.write("index.html", self.redirect({"Root": "root.html"}) +
                   '<a href="/us/ncmec/shapes/#ReportShape">shape</a>'
                   '<a href="//external.example/path">external</a>'
                   '<a href="https://example.org#other">external</a>'
                   '<link href="site.css?v=2">')
        self.write("hotlines/index.html", self.redirect({
            "nextStep": "../prop-hotlinenextstep.html",
            "previousStep": "../prop-hotlinepreviousstep.html",
        }) + '<script src="/site.js"></script><a href="#nextStep">next</a>')
        self.nested = "us/ncmec/shapes/index.html"
        self.nested_map = self.redirect({"ReportShape": "../../../shape-report.html"})
        self.write(self.nested, self.nested_map + '<a href="../../../index.html">back</a>'
                   '<a href="/hotlines#previous%53tep">step</a><h1 id="title">Hi</h1>'
                   '<a href="?q=abc#title">title</a>')

    @staticmethod
    def redirect(entries):
        return "<script>var entityMap = " + json.dumps(entries) + ";</script>"

    def write(self, name, content):
        path = self.site / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(content, encoding="utf-8")

    def catalog(self, rows):
        self.write("entities.jsonl", "".join(json.dumps(row) + "\n" for row in rows))

    def validate(self):
        return validate_site(self.site, self.entities, ["index.html", "site.css"])

    def test_complete_site(self):
        report = self.validate()
        self.assertFalse(any(report.values()), report)

    def test_missing_hotline_documents(self):
        for filename in ("prop-hotlinenextstep.html", "prop-hotlinepreviousstep.html"):
            with self.subTest(filename=filename):
                doc = self.site / filename
                original = doc.read_text(encoding="utf-8")
                doc.unlink()
                self.assertIn(filename, self.validate()["missing_documents"])
                self.write(filename, original)

    def test_misrouted_entity_document(self):
        self.write("prop-hotlinenextstep.html", (self.site / "prop-hotlinepreviousstep.html").read_text())
        self.assertIn("nextStep", self.validate()["bad_entities"][0])

    def test_missing_namespace(self):
        (self.site / self.nested).unlink()
        report = self.validate()
        self.assertIn(self.nested, report["missing_documents"])
        self.assertIn("index.html -> /us/ncmec/shapes/#ReportShape", report["broken_links"])

    def test_corrupted_redirects(self):
        for script in (
            "no redirects",
            self.redirect({}),
            self.redirect({"ReportShape": "../../../root.html"}),
            self.redirect({"ReportShape": "../../shape-report.html"}),
            self.redirect({"ReportShape": "/shape-report.html", "Other": "/root.html"}),
            self.redirect({"ReportShape": "https://example.org/shape-report.html"}),
            self.nested_map + self.nested_map,
            '<script>var entityMap = {"ReportShape":"/x","ReportShape":"/shape-report.html"};</script>',
            "<script>var entityMap = {oops};</script>",
        ):
            with self.subTest(script=script):
                self.write(self.nested, script)
                self.assertTrue(self.validate()["bad_mappings"])

    def test_broken_internal_links(self):
        for link in ("../../index.html", "/hotlines#missing", ORIGIN + "#Unknown", "///missing",
                     "https://cacontology.projectvic.org/wrong.css", "/Site.css", "/%ff",
                     "javascript:void(0)", "data:text/html,unexpected", "/root.html/", "#missing"):
            with self.subTest(link=link):
                self.write(self.nested, self.nested_map + f'<a href="{link}">link</a>')
                self.assertEqual(self.validate()["broken_links"], [f"{Path(self.nested)} -> {link}"])

    def test_no_inline_data_asset(self):
        self.write("extra.html", '<img src="DATA:image/gif;base64,AA==">')
        self.assertEqual(["extra.html -> DATA:image/gif;base64,AA=="], self.validate()["broken_links"])

    def test_missing_asset_and_empty_required_file(self):
        (self.site / "site.js").unlink()
        self.write("site.css", "")
        report = self.validate()
        self.assertIn("site.css", report["missing_documents"])
        self.assertIn(f"{Path('hotlines/index.html')} -> /site.js", report["broken_links"])

    def test_catalog_must_match(self):
        for rows in ([], self.entities[:-1], self.entities * 2,
                     [dict(row, comment="different") for row in self.entities]):
            with self.subTest(count=len(rows)):
                self.catalog(rows)
                self.assertTrue(self.validate()["bad_entities"])
        self.write("entities.jsonl", "not valid JSON")
        self.assertTrue(self.validate()["bad_entities"])

    def test_empty_inventory_cannot_certify_empty_catalog(self):
        self.entities.clear()
        self.catalog([])
        self.assertIn("empty entity inventory", self.validate()["bad_entities"])

    def test_filename_collision(self):
        self.entities[0]["doc_url"] = self.entities[1]["doc_url"]
        self.catalog(self.entities)
        self.assertIn("duplicate", self.validate()["bad_entities"][0])
