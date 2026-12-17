"""Read the pinned CAC Turtle sources, or prepare a lock for a reviewed release."""

import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess

from rdflib import Graph, Literal, OWL, RDF, URIRef


ORIGIN = "https://cacontology.projectvic.org"
DEFAULT_LOCK = Path(__file__).resolve().parents[1] / "ontology.lock.json"


def _git(repo: Path, *args: str, data: bytes = b"") -> bytes:
    return subprocess.run(
        ["git", "-C", str(repo), *args], input=data, stdout=subprocess.PIPE, check=True
    ).stdout


def _modules(repo: Path, commit: str):
    """Read raw blobs once. Allow LF to CRLF checkout conversion, never other edits."""
    tree = _git(repo, "ls-tree", "-r", "-z", commit, "--", "ontology")
    blobs = {}
    for entry in tree.decode().split("\0"):
        if not entry.endswith(".ttl"):
            continue
        meta, name = entry.split("\t", 1)
        mode, kind, oid = meta.split()
        if mode not in {"100644", "100755"} or kind != "blob":
            raise ValueError(f"Not a regular source file: {name}")
        blobs[name] = oid

    folder = repo / "ontology"
    paths = {p.relative_to(repo).as_posix() for p in folder.rglob("*.ttl")}
    if not blobs or paths != blobs.keys() or folder.is_symlink():
        raise ValueError(f"Missing or unexpected ontology inputs: {sorted(paths ^ blobs.keys())}")

    # Use one Git process for all the files on both Windows and POSIX.
    names = sorted(blobs)
    ids = "".join(blobs[name] + "\n" for name in names).encode()
    stream = io.BytesIO(_git(repo, "cat-file", "--batch", data=ids))
    for name in names:
        oid, kind, size = stream.readline().decode().split()
        content = stream.read(int(size))
        if oid != blobs[name] or kind != "blob" or stream.read(1) != b"\n":
            raise ValueError(f"Failed to read Git blob for {name}")
        path = repo / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Not a regular source file: {name}")
        checkout = path.read_bytes()
        if checkout != content and checkout != content.replace(b"\n", b"\r\n"):
            raise ValueError(f"Local edits to ontology input: {name}")
        yield name, content


def _read_release(repo: Path, version: str, expected_commit: str | None = None):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Expected an ontology release version such as 3.2.0")
    commit = _git(repo, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    if expected_commit is not None and commit != expected_commit:
        raise ValueError(f"Ontology checkout is {commit}, expected {expected_commit}")

    merged, files, versions = Graph(), [], set()
    # Keep statement provenance outside the RDF graph. A shape can be declared
    # in a different file from the term whose namespace it shares.
    merged.source_paths = {}
    for name, content in _modules(repo, commit):
        module = Graph(bind_namespaces="none")
        try:
            module.parse(data=content, format="turtle", publicID=f"{ORIGIN}/{name}")
        except Exception as exc:
            raise ValueError(f"Cannot parse required ontology input {name}: {exc}") from exc

        declarations = list(module.subjects(RDF.type, OWL.Ontology))
        if len(declarations) != 1 or not isinstance(declarations[0], URIRef):
            raise ValueError(f"Expected one named owl:Ontology in {name}")
        iri = declarations[0]
        if not re.fullmatch(re.escape(ORIGIN) + r"(?:/[A-Za-z0-9_-]+)*", str(iri)):
            raise ValueError(f"Invalid ontology IRI in {name}: {iri}")
        version_iri = URIRef(f"{iri}/{version}")
        if (list(module.objects(iri, OWL.versionInfo)) != [Literal(version)]
                or list(module.objects(iri, OWL.versionIRI)) != [version_iri]):
            raise ValueError(f"Expected version {version} and {version_iri} in {name}")
        if version_iri in versions:
            raise ValueError(f"Duplicate ontology declaration in {name}: {iri}")
        versions.add(version_iri)
        files.append({
            "path": name, "sha256": hashlib.sha256(content).hexdigest(),
            "iri": str(iri), "version": version, "version_iri": str(version_iri),
        })
        for subject in set(module.subjects()):
            if isinstance(subject, URIRef):
                merged.source_paths.setdefault(str(subject), []).append(name)
        for prefix, ns in module.namespaces():
            merged.bind(prefix, ns, override=False)
        merged += module

    for imported in merged.objects(None, OWL.imports):
        if str(imported).startswith(ORIGIN + "/") and imported not in versions:
            raise ValueError(f"Unresolved CAC import: {imported}")
    return merged, {"commit": commit, "version": version, "files": files}


def load_ontology(repo_path: Path, lock_path: Path = DEFAULT_LOCK) -> tuple[Graph, dict]:
    """Verify source identity, completeness, syntax and versions before returning any data."""
    locked = json.loads(lock_path.read_text(encoding="utf-8"))
    if not re.fullmatch(r"[0-9a-f]{40}", locked["commit"]):
        raise ValueError("The ontology lock requires a full Git commit ID")
    graph, source = _read_release(repo_path, locked["version"], locked["commit"])
    if source != locked:
        raise ValueError("Ontology inventory, digests or declarations differ from the lock")
    return graph, source


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Print a candidate lock for a reviewed release")
    parser.add_argument("repo", type=Path)
    parser.add_argument("version", help="Release version without the v prefix")
    args = parser.parse_args()
    _, inventory = _read_release(args.repo, args.version)
    print(json.dumps(inventory, indent=2))
