"""Exercise the complete publication path with a tiny committed ontology."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import generate_docs as site
from scripts.inputs import _read_release
from scripts.check_links import validate_site

TTL = """@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix hotline: <https://cacontology.projectvic.org/hotlines#> .
@prefix cac: <https://cacontology.projectvic.org#> .
<https://cacontology.projectvic.org> a owl:Ontology ;
    owl:versionInfo "3.2.0" ; owl:versionIRI <https://cacontology.projectvic.org/3.2.0> .
cac:nextStep a owl:ObjectProperty .
hotline:nextStep a owl:TransitiveProperty ; owl:inverseOf hotline:previousStep .
hotline:previousStep a owl:TransitiveProperty .
"""


class Build(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.out = self.repo / "docs"
        self.lock = self.repo / "lock.json"
        (self.repo / "ontology").mkdir()
        self.ttl = self.repo / "ontology" / "tiny.ttl"
        self.ttl.write_text(TTL, encoding="utf-8")
        for args in [["init", "-q"], ["add", "ontology"], ["-c", "user.name=Test",
                     "-c", "user.email=test@example.org", "commit", "-qm", "Fixture"]]:
            subprocess.run(["git", "-C", str(self.repo), *args], check=True)
        self.lock.write_text(json.dumps(_read_release(self.repo, "3.2.0")[1]), encoding="utf-8")

    def build(self):
        return site.build(self.repo, self.out, lock=self.lock)

    def test_hotline_properties_and_reproducible_manifest(self):
        self.assertEqual(self.build(), self.build())
        manifest = json.loads((self.out / "build-manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["ontology"], json.loads(self.lock.read_text(encoding="utf-8")))
        self.assertRegex(manifest["generator_commit"], r"^[a-f0-9]{40}$")
        self.assertEqual(manifest["validation"]["entities"], 3)
        index = (self.out / "hotlines/index.html").read_text(encoding="utf-8")
        for term in ["nextStep", "previousStep"]:
            page = f"prop-cacontology-hotlines{term.lower()}.html"
            self.assertIn(f'"{term}": "../{page}"', index)
            self.assertIn(f"hotlines#{term}", (self.out / page).read_text(encoding="utf-8"))
            alias = self.out / f"prop-hotline{term.lower()}.html"
            self.assertIn("url=" + page, alias.read_text(encoding="utf-8"))
        self.assertTrue((self.out / "prop-cacontologynextstep.html").exists())

    def test_failure_preserves_last_good_site(self):
        self.build()
        sentinel = self.out / "last-good"
        sentinel.write_text("untouched", encoding="utf-8")
        for missing in ["hotlines/index.html", "prop-cacontology-hotlinesnextstep.html", "assets/site.js"]:
            def remove_then_check(root, *args):
                (root / missing).unlink()
                return validate_site(root, *args)
            with self.subTest(missing=missing), patch.object(site, "validate_site", remove_then_check):
                with self.assertRaises(ValueError):
                    self.build()
                self.assertTrue(sentinel.exists())
        self.ttl.write_text("not valid Turtle", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.build()
        self.assertTrue(sentinel.exists())
