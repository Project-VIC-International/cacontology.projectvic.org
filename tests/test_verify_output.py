"""Mutation checks against a small physical tree, including both versioned routes."""

import gzip
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from scripts.check_links import validate_site
from scripts.verify_output import DOWNLOADS, MANIFEST, ORIGIN, ROOT, tree_digest, verify_output


class OutputIntegrity(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.site = Path(temporary.name)
        self.current = self.module("3.2.0", "a" * 40)
        self.prior = self.module("3.1.0", "b" * 40)
        self.write(".nojekyll", "")
        self.write("CNAME", "cacontology.projectvic.org\n")
        for name in ("assets/site.css", "assets/site.js"):
            self.write(name, (ROOT / name).read_text(encoding="utf-8"))
        self.write("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {ORIGIN}/sitemap.xml\n")
        self.write("llms.txt", "# Crimes Against Children Ontology v3.2.0\n" + "".join(
            f"[{name}]({ORIGIN}/{name})\n" for name in ("ontologies.html", "entities.jsonl", "cacontology.ttl",
                                                       "openapi.json", "api/v1/index.json", "api/v1/catalog.json", MANIFEST)))
        turtle = f"@base <{ORIGIN}/ontology/core.ttl> .\n".encode() + (self.site / "3.2.0/index.ttl").read_bytes() + b"\n"
        self.write("cacontology.ttl", turtle)
        self.write("cacontology.ttl.gz", gzip.compress(turtle, mtime=0))
        iri = ORIGIN + "#Example"
        self.record = {"iri": iri, "label": "Example", "doc_url": ORIGIN + "/entity.html",
                       "comment": "An example", "type": "Class"}
        release = {"version": "3.2.0", "commit": self.current["commit"]}
        root = {"id": "root", "namespace": ORIGIN + "#"}
        row = dict(self.record, key="entity", url=ORIGIN + "/api/v1/terms/entity.json", deprecated=False)
        del row["comment"]
        refs = [{"url": ORIGIN + "/3.2.0/index.ttl", "sha256": self.current["files"][0]["sha256"]}]
        self.write("openapi.json", '{"openapi":"3.1.0"}')
        self.write("api/v1/index.json", json.dumps(dict(release, topics=[root])))
        self.write("api/v1/terms/entity.json", json.dumps(dict(release, **row, comment="An example", source_documents=refs)))
        self.write("api/v1/catalog.json", json.dumps(dict(release, terms=[row])))
        self.write("api/v1/topics/root.json", json.dumps(dict(release, terms=[row], **root)))
        self.write("entities.jsonl", json.dumps(self.record) + "\n")
        self.write("entity.html", f'<meta name="entity-iri" content="{iri}"><h1>Example</h1><code>{iri}</code>')
        self.write("index.html", '<script>var entityMap = {"Example":"entity.html"};</script>'
                   '<script src="assets/site.js"></script>')
        self.write("ontologies.html", "<h1>Modules</h1>")
        paths = [p.relative_to(self.site).as_posix() for p in self.site.rglob("*.html")]
        self.write("sitemap.xml", '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' +
                   "".join(f"<url><loc>{ORIGIN}/{p}</loc></url>" for p in paths) + "</urlset>")
        self.manifest = {"ontology": self.current, "previous_version_commit": self.prior["commit"],
                         "previous_ontology": self.prior,
                         "validation": {"html_pages": len(paths)}}
        self.seal()

    def write(self, name, content):
        path = self.site / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())

    def module(self, version, commit):
        body = f'<{ORIGIN}> <urn:version> "{version}" .\n'.encode()
        self.write(f"{version}/index.ttl", body)
        self.write(f"{version}/index.html", '<a href="index.ttl">Version data</a>')
        return {"commit": commit, "version": version, "files": [{"path": "ontology/core.ttl",
                "sha256": sha256(body).hexdigest(), "iri": ORIGIN, "version_iri": f"{ORIGIN}/{version}"}]}

    def seal(self):
        self.manifest["sha256"] = {p: sha256((self.site / p).read_bytes()).hexdigest() for p in DOWNLOADS}
        self.manifest["tree_sha256"] = tree_digest(self.site)
        self.write(MANIFEST, json.dumps(self.manifest))

    def check(self):
        return validate_site(self.site, [self.record], [MANIFEST])

    def test_valid_tree_and_manifest_exclusion(self):
        verify_output(self.site, self.manifest, self.prior)
        self.assertFalse(any(self.check().values()))
        self.write(MANIFEST, "{")
        self.assertEqual(tree_digest(self.site), self.manifest["tree_sha256"])
        self.assertTrue(self.check()["bad_output"])
        with self.assertRaises(ValueError):
            verify_output(self.site, self.manifest, self.prior)

    def test_independent_checks_reject_even_rehashed_bad_files(self):
        for name, corrupt in [
            ("sitemap.xml", "<broken"), ("sitemap.xml", (self.site / "sitemap.xml").read_text().replace(
                "/entity.html", "/phantom.html")),
            ("robots.txt", "anything"), ("llms.txt", "anything"), ("CNAME", "example.org\n"),
            ("cacontology.ttl", "garbage"), ("cacontology.ttl.gz", gzip.compress(b"wrong")),
            ("assets/site.css", "x"), ("assets/site.js", "x"), (".nojekyll", None),
            ("3.1.0/index.ttl", (self.site / "3.2.0/index.ttl").read_bytes()),
            ("3.2.0/index.ttl", (self.site / "3.1.0/index.ttl").read_bytes()),
            ("openapi.json", "{"), ("api/v1/topics/root.json", None),
            ("api/v1/terms/entity.json", "{}"), ("api/v1/catalog.json", '{"terms":[]}'),
        ]:
            with self.subTest(name=name):
                file = self.site / name
                original = file.read_bytes()
                if corrupt is None:
                    file.unlink()
                else:
                    self.write(name, corrupt)
                self.assertTrue(self.check()["bad_output"])
                self.seal()
                with self.assertRaises(ValueError):
                    verify_output(self.site, self.manifest, self.prior)
                self.write(name, original)
                self.seal()

    def test_extra_files_and_collisions(self):
        for name in ("extra.txt", "extra.html", "INDEX.HTML"):
            new = self.site / name
            if new.exists():  # On a case-insensitive filesystem the two names are one file.
                continue
            self.write(name, "unexpected")
            with self.assertRaises(ValueError):
                verify_output(self.site, self.manifest, self.prior)
            new.unlink()

    def test_api_source_must_match_module_bytes(self):
        name = "api/v1/terms/entity.json"
        term = json.loads((self.site / name).read_bytes())
        term["source_documents"][0]["sha256"] = "0" * 64
        self.write(name, json.dumps(term))
        self.seal()
        with self.assertRaisesRegex(ValueError, "module source"):
            verify_output(self.site, self.manifest, self.prior)

    def test_replaced_body_with_unchanged_metadata(self):
        before = (self.site / "entity.html").read_text(encoding="utf-8")
        self.write("entity.html", before.replace("<h1>Example", "<h1>Unrelated"))
        self.assertTrue(self.check()["bad_entities"])
        with self.assertRaises(ValueError):
            verify_output(self.site, self.manifest, self.prior)

    def test_fragment_map_needs_navigation_script(self):
        self.write("index.html", '<script>var entityMap = {"Example":"entity.html"};</script>')
        self.assertTrue(self.check()["bad_mappings"])
