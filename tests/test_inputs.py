"""Offline Git fixtures for the release inventory and input gate (issue #35)."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from rdflib import OWL, RDF, URIRef

from scripts.inputs import load_ontology, ORIGIN


ROOT = Path(__file__).resolve().parents[1]
VERSION = "3.2.0"


def module(name):
    return f"""@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix {name}: <{ORIGIN}/{name}#> .
<{ORIGIN}/{name}> a owl:Ontology ;
    owl:versionInfo "{VERSION}" ;
    owl:versionIRI <{ORIGIN}/{name}/{VERSION}> .
{name}:Example a owl:Class .
""".encode()


class ReleaseInputs(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.repo, *args], text=True).strip()

    def commit(self):
        self.git("add", "ontology")
        self.git("-c", "user.email=test@example.org", "-c", "user.name=Fixture",
                 "commit", "-qm", "Synthetic ontology", "--no-gpg-sign")
        return self.git("rev-parse", "HEAD")

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.git("init", "-q")
        self.git("config", "core.autocrlf", "false")
        self.folder = self.repo / "ontology"
        self.folder.mkdir()
        self.first = self.folder / "a.ttl"
        self.first.write_bytes(module("a"))
        (self.folder / "b.ttl").write_bytes(module("b"))
        self.sha = self.commit()
        self.lock = self.repo / "ontology.lock.json"

    def candidate(self):
        return subprocess.run(
            [sys.executable, ROOT / "scripts" / "inputs.py", self.repo, VERSION],
            capture_output=True, text=True,
        )

    def make_lock(self):
        run = self.candidate()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.lock.write_text(run.stdout, encoding="utf-8")
        return json.loads(run.stdout)

    def test_complete_reproducible_input_and_windows_checkout(self):
        pin = self.make_lock()
        self.assertEqual(pin["commit"], self.sha)
        self.assertEqual([entry["path"] for entry in pin["files"]],
                         ["ontology/a.ttl", "ontology/b.ttl"])
        self.assertEqual(pin["files"][0]["sha256"], hashlib.sha256(module("a")).hexdigest())
        self.first.write_bytes(module("a").replace(b"\n", b"\r\n"))
        graph, facts = load_ontology(self.repo, self.lock)
        self.assertEqual(facts, pin)
        self.assertEqual(pin, self.make_lock())
        for name in ("a", "b"):
            self.assertIn((URIRef(f"{ORIGIN}/{name}#Example"), RDF.type, OWL.Class), graph)

    def test_missing_extra_and_locally_edited_sources(self):
        self.make_lock()
        self.first.unlink()
        with self.assertRaisesRegex(ValueError, "Missing"):
            load_ontology(self.repo, self.lock)
        self.first.write_bytes(module("a") + b"\n")
        with self.assertRaisesRegex(ValueError, "Local edits"):
            load_ontology(self.repo, self.lock)
        (self.folder / "c.ttl").write_bytes(module("c"))
        with self.assertRaisesRegex(ValueError, "unexpected"):
            load_ontology(self.repo, self.lock)

    def test_pinned_commit_inventory_digest_and_version(self):
        pin = self.make_lock()
        for change, message in (
            ({"commit": "0" * 40}, "checkout"),
            ({"files": pin["files"][:1]}, "inventory"),
            ({"files": [pin["files"][0] | {"sha256": "0" * 64}, pin["files"][1]]}, "digests"),
            ({"version": "3.1.0"}, "Expected version"),
        ):
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                self.lock.write_text(json.dumps(pin | change), encoding="utf-8")
                load_ontology(self.repo, self.lock)

    def test_invalid_committed_module_fails_without_partial_output(self):
        pin = self.make_lock()
        for content, message in (
            (b"<broken", "Cannot parse"),
            (module("b"), "Duplicate ontology"),
            (module("a").replace(b"3.2.0", b"3.1.0"), "Expected version"),
            (module("a") + f"<{ORIGIN}/a> owl:imports <{ORIGIN}/lost/3.2.0> .".encode(),
             "Unresolved CAC import"),
        ):
            with self.subTest(message):
                self.first.write_bytes(content)
                pin["commit"] = self.commit()
                self.lock.write_text(json.dumps(pin), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, message):
                    load_ontology(self.repo, self.lock)
                run = self.candidate()
                self.assertNotEqual(run.returncode, 0)
                self.assertEqual(run.stdout, "")
                self.assertIn(message, run.stderr)
