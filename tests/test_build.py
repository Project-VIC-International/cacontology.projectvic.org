"""Exercise the complete publication path with a tiny committed ontology."""
import json
import os
import sys
import hashlib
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
cac:previousStep a owl:ObjectProperty .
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
        self.assertEqual(manifest["validation"]["entities"], 4)
        index = (self.out / "hotlines/index.html").read_text(encoding="utf-8")
        for term in ["nextStep", "previousStep"]:
            page = f"prop-cacontology-hotlines{term.lower()}.html"
            self.assertIn(f'"{term}": "../{page}"', index)
            self.assertIn(f"hotlines#{term}", (self.out / page).read_text(encoding="utf-8"))
            alias = self.out / f"prop-hotline{term.lower()}.html"
            self.assertIn("url=" + page, alias.read_text(encoding="utf-8"))
            root = self.out / f"prop-cacontology{term.lower()}.html"
            self.assertIn(f"projectvic.org#{term}", root.read_text(encoding="utf-8"))
            self.assertNotEqual(root.read_bytes(), (self.out / page).read_bytes())

    def test_missing_historical_release_fails_before_swap(self):
        self.build()
        before = (self.out / "build-manifest.json").read_bytes()
        result = subprocess.run([sys.executable, str(site.ROOT / "scripts/generate_docs.py"),
                                 "--source", str(self.repo), "--output", str(self.out)],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--previous", result.stderr)
        self.assertEqual(before, (self.out / "build-manifest.json").read_bytes())

    def test_complete_output_is_deterministic(self):
        code = ("from scripts.generate_docs import build; from pathlib import Path; "
                "import sys; build(Path(sys.argv[1]),Path(sys.argv[2]),lock=Path(sys.argv[3]))")
        trees = []
        for seed, zone, locale in (("0", "UTC", "C"), ("987", "America/New_York", "C.UTF-8")):
            subprocess.run([sys.executable, "-c", code, str(self.repo), str(self.out), str(self.lock)],
                           cwd=site.ROOT, env=dict(os.environ, PYTHONHASHSEED=seed, TZ=zone, LC_ALL=locale),
                           check=True, stdout=subprocess.PIPE)
            trees.append({p.relative_to(self.out): hashlib.sha256(p.read_bytes()).digest()
                          for p in self.out.rglob("*") if p.is_file()})
        self.assertEqual(*trees)

    def test_agent_can_follow_topic_term_and_inverse(self):
        self.build()
        def read(url):
            self.assertTrue(url.startswith(site.SITE_BASE_NS))
            return json.loads((self.out / url.removeprefix(site.SITE_BASE_NS)).read_text(encoding="utf-8"))
        index = read(site.SITE_BASE_NS + "api/v1/index.json")
        self.assertEqual(read(index["openapi"])["info"]["version"], "3.2.0")
        topic = read(next(t["url"] for t in index["topics"] if t["id"] == "hotlines"))
        term = read(next(r["url"] for r in topic["terms"] if r["iri"].endswith("#nextStep")))
        self.assertTrue(term["transitive"])
        self.assertEqual(term["source_documents"][0]["sha256"], self.build()["ontology"]["files"][0]["sha256"])
        inverse = term["properties"]["http://www.w3.org/2002/07/owl#inverseOf"][0]
        self.assertEqual(read(inverse["url"])["iri"], site.SITE_BASE_NS + "hotlines#previousStep")
        self.assertEqual(read(inverse["url"])["referenced_by"][0]["url"], term["url"])
        root = read(next(t["url"] for t in index["topics"] if t["id"] == "root"))
        self.assertFalse(read(root["terms"][0]["url"])["transitive"])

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
