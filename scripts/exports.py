"""Publish release documents and a reproducible, verified merged Turtle graph."""

from collections import Counter
import gzip
import hashlib
from html import escape
import json
from pathlib import Path
import re

from rdflib import BNode, Graph
from rdflib.compare import to_isomorphic

from scripts.inputs import ORIGIN, _modules, load_ontology
from scripts.render import page


PREVIOUS_COMMIT = "93de063951b758dd68a27611638c177fcf910eab"
PREVIOUS_LOCK = Path(__file__).resolve().parents[1] / "previous.lock.json"


def _signature(graph: Graph):
    """Compare RDF independently of parser-assigned blank-node labels.

    Canonicalizing thousands of unrelated, similar SHACL structures together
    is expensive. Split only at named nodes, preserving each boundary triple
    and the multiplicity of otherwise identical blank-node components.
    """
    ground, seen = set(), set()
    components = Counter()
    for triple in graph:
        start = next((v for v in triple if isinstance(v, BNode)), None)
        if start is None:
            ground.add(triple)
            continue
        if start in seen:
            continue
        component = Graph(bind_namespaces="none")
        pending = [start]
        while pending:
            node = pending.pop()
            if node in seen:
                continue
            seen.add(node)
            for pattern in ((node, None, None), (None, None, node)):
                for edge in graph.triples(pattern):
                    component.add(edge)
                    pending.extend(v for v in edge if isinstance(v, BNode) and v not in seen)
        components[to_isomorphic(component).graph_digest()] += 1
    return ground, components


def _landing(route: str, current: str, counterparts: dict[str, str]) -> str:
    """Offer both editions of this specific module without redirecting people to code."""
    path, _, version = route.rpartition("/")
    root = "../" * len(route.split("/"))
    topic = path.replace("-", " ").replace("/", " · ").title() if path else "CAC Ontology core"
    status = "Current release" if version == current else "Historical release"
    heading = f"{topic} · v{version}"
    reference = path + "/" if path else "index.html"
    body = (
        f'<p class="eyebrow">{status}</p><h1>{escape(heading)}</h1>'
        f'<p class="lead">This page preserves the original data file for this topic in version '
        f'{escape(version)}. The reference site describes version {escape(current)}.</p>'
        f'<p><a class="button" href="{root}{escape(reference)}">Read the current reference</a></p>'
        '<p><a href="index.ttl">Data file for software tools (Turtle)</a></p>'
    )
    if path in counterparts:
        other = counterparts[path]
        body += (f'<p><a href="{root}{escape(other)}/">View this topic in version '
                 f'{escape(other.split("/")[-1])}</a></p>')
    return page(f"{status} · {heading}", body, current, root=root)


def _routes(release):
    return {item["iri"].removeprefix(ORIGIN).strip("/"): item["version_iri"].removeprefix(ORIGIN + "/")
            for item in release["files"]}


def _documents(repo: Path, source: dict, output: Path, required: list[str], current: str,
               counterparts: dict[str, str]) -> dict[str, bytes]:
    """Preserve the original bytes at every declared version IRI."""
    inventory = {entry["path"]: entry for entry in source["files"]}
    if not inventory or len(inventory) != len(source["files"]):
        raise ValueError("Missing or duplicate release files")
    files = dict(_modules(repo, source["commit"]))
    if files.keys() != inventory.keys():
        raise ValueError("Release files differ from the validated inventory")
    for name, content in files.items():
        item = inventory[name]
        if hashlib.sha256(content).hexdigest() != item["sha256"]:
            raise ValueError(f"Changed release file: {name}")
        iri = item["version_iri"]
        if (not re.fullmatch(re.escape(ORIGIN) + r"(?:/[A-Za-z0-9_-]+)*/\d+\.\d+\.\d+", iri)
                or iri != f"{item['iri']}/{source['version']}"):
            raise ValueError(f"Invalid release path: {iri}")
        route = iri.removeprefix(ORIGIN + "/")
        folder = output / route
        folder.mkdir(parents=True, exist_ok=False)
        (folder / "index.ttl").write_bytes(content)
        (folder / "index.html").write_text(_landing(route, current, counterparts),
                                           encoding="utf-8", newline="\n")
        required.extend([f"{route}/index.html", f"{route}/index.ttl"])
    return files


def publish_downloads(graph: Graph, repo_path: Path, source: dict, output: Path,
                      previous_repo: Path | None = None, previous_source: dict | None = None) -> list[str]:
    """Write into the private build directory. Only the current release enters the dump."""
    if previous_repo is None and previous_source is not None:
        raise ValueError("Historical inventory requires its source checkout")
    if previous_repo is not None:
        if previous_source is None:
            _, previous_source = load_ontology(previous_repo, PREVIOUS_LOCK)
        if (previous_source["commit"] != PREVIOUS_COMMIT or previous_source["version"] != "3.1.0"
                or previous_source != json.loads(PREVIOUS_LOCK.read_text(encoding="utf-8"))):
            raise ValueError("Historical input differs from the pinned v3.1.0 inventory")
    counterparts = _routes(previous_source) if previous_source else {}
    current = source["version"]
    required = []
    chunks = []
    for name, content in _documents(repo_path, source, output, required, current, counterparts).items():
        # A Turtle directive applies from its position to the next redefinition.
        # Reset base per module and retain each source's own prefix declarations.
        chunks.append(f"@base <{ORIGIN}/{name}> .\n".encode() + content.removeprefix(b"\xef\xbb\xbf"))
    turtle = b"\n\n".join(chunks) + b"\n"
    parsed = Graph().parse(data=turtle, format="turtle")
    if len(parsed) != len(graph) or _signature(parsed) != _signature(graph):
        raise ValueError("Merged Turtle differs from the validated source graph")
    (output / "cacontology.ttl").write_bytes(turtle)
    (output / "cacontology.ttl.gz").write_bytes(gzip.compress(turtle, compresslevel=9, mtime=0))
    required.extend(["cacontology.ttl", "cacontology.ttl.gz"])

    if previous_repo is not None:
        _documents(previous_repo, previous_source, output, required, current, _routes(source))
    return required
