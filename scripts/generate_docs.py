"""Build a complete, checked CAC documentation tree before replacing any previous output."""
import argparse
from collections import Counter, defaultdict
import hashlib
from html import escape
from importlib.metadata import version as installed
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rdflib import OWL, RDF, RDFS, SKOS, URIRef

from scripts.check_links import validate_site
from scripts.exports import PREVIOUS_COMMIT, publish_downloads
from scripts.inputs import DEFAULT_LOCK, ORIGIN, load_ontology
from scripts.render import (BASE as SITE_BASE_NS, KINDS, entries, inventory, literal,
                            namespaces, page, render_entities, search, write)


def generate_namespace_indices(graph, output_dir, module_registry=None):
    """Standalone namespace generation, including the nested paths from PR #36."""
    records = inventory(graph)
    namespaces(output_dir, records, module_registry or {}, "", home=False)
    return records


def validate_iri_resolution(graph, output_dir):
    return validate_site(output_dir, inventory(graph), [])


def tree(graph, records, kind):
    relation = {"Class": RDFS.subClassOf, "Property": RDFS.subPropertyOf,
                "Concept": SKOS.broader}.get(kind)
    if relation is None:
        return ""
    by_iri = {item["iri"]: item for item in records}
    children = defaultdict(list)
    roots = []
    for iri in by_iri:
        parents = [str(p) for p in graph.objects(URIRef(iri), relation) if str(p) in by_iri]
        if not parents:
            roots.append(iri)
        for parent in parents:
            children[parent].append(iri)
    expanded = set()

    def branch(iri):
        item = by_iri[iri]
        url = item["doc_url"].removeprefix(SITE_BASE_NS)
        link = f'<a href="{url}">{escape(item["label"])}</a>'
        if iri in expanded or not children[iri]:
            return f'<li>{link}</li>'
        expanded.add(iri)
        nested = "".join(branch(child) for child in sorted(children[iri]))
        return f'<li><details><summary>{link}</summary><ul>{nested}</ul></details></li>'

    if not children:
        return ""
    forest = "".join(branch(iri) for iri in sorted(roots))
    forest += "".join(branch(iri) for iri in sorted(children) if iri not in expanded)
    return '<details><summary>Browse hierarchy</summary><ul class="tree">' + forest + '</ul></details>'


def write_indexes(graph, output, records, source):
    version = source["version"]
    totals = Counter(r["type"] for r in records)
    pages = ["entities-az.html", "statistics.html"]
    write(output, pages[0], page("Entities A–Z", "<h1>Entities A–Z</h1>" +
          search("Find a label, identifier or namespace") + entries(records), version))
    stats = (f'<h1>Statistics</h1><p>{len(source["files"])} modules · {len(graph):,} triples · '
             f'{len(records):,} named entities</p><table><thead><tr><th>Category</th>'
             '<th>Named entities</th></tr></thead><tbody>')
    for kind, (_, title, file) in KINDS.items():
        group = [r for r in records if r["type"] == kind]
        body = (f'<h1>{title}</h1>' + tree(graph, group, kind) +
                search(f"Filter {title.lower()}") + entries(group))
        write(output, file, page(title, body, version))
        stats += f'<tr><td><a href="{file}">{title}</a></td><td>{totals[kind]:,}</td></tr>'
        pages.append(file)
    write(output, pages[1], page("Statistics", stats + "</tbody></table>", version))
    return pages


def stage(repo, output, graph, source, generator_commit, previous=None):
    version = source["version"]
    records = inventory(graph)
    if not records:
        raise ValueError("Release has no named entities")
    registry = {}
    for info in source["files"]:
        node = URIRef(info["iri"])
        registry[str(node).removeprefix(ORIGIN).strip("/")] = {
            **info, "label": literal(graph, node, RDFS.label), "comment": literal(graph, node, RDFS.comment)}
    required = ["index.html", "ontologies.html", "entities.jsonl", "assets/site.css", "assets/site.js",
                "robots.txt", "llms.txt", "sitemap.xml", "CNAME", "build-manifest.json"]
    if (ROOT / "CNAME").read_text(encoding="utf-8").strip() != ORIGIN.split("//")[1]:
        raise ValueError("Custom domain does not match the public namespace")
    write(output, "CNAME", ORIGIN.split("//")[1] + "\n")
    write(output, ".nojekyll", "")
    for asset in ("site.css", "site.js"):
        write(output, f"assets/{asset}", (ROOT / "assets" / asset).read_text(encoding="utf-8"))
    required.extend(publish_downloads(graph, repo, source, output, previous))
    required.extend(render_entities(graph, records, output, version))
    from scripts.retired import render_retired
    retired = render_retired(output, records, version) if previous else {}
    required.extend(namespaces(output, records, registry, version, home=True, retired=retired))
    required.extend(write_indexes(graph, output, records, source))
    write(output, "entities.jsonl", "".join(json.dumps(r, sort_keys=True) + "\n" for r in records))
    write(output, "robots.txt", f"User-agent: *\nAllow: /\nSitemap: {SITE_BASE_NS}sitemap.xml\n")
    write(output, "llms.txt", f"""# Crimes Against Children Ontology v{version}

Project VIC International publishes the CAC vocabulary, shapes and term definitions.
Check the source and the scope of each term before drawing conclusions about a case.

- [Modules]({SITE_BASE_NS}ontologies.html)
- [Entity catalog]({SITE_BASE_NS}entities.jsonl)
- [Merged vocabulary and shapes]({SITE_BASE_NS}cacontology.ttl)
- [Build provenance]({SITE_BASE_NS}build-manifest.json)
""")
    sitemap = ET.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    for path in sorted(p.relative_to(output).as_posix() for p in output.rglob("*.html")):
        ET.SubElement(ET.SubElement(sitemap, "url"), "loc").text = SITE_BASE_NS + path
    ET.ElementTree(sitemap).write(output / "sitemap.xml", encoding="utf-8", xml_declaration=True)
    manifest = {
        "ontology": source, "generator_commit": generator_commit,
        "previous_version_commit": PREVIOUS_COMMIT if previous else None,
        "python": platform.python_version(),
        "dependencies": {name: installed(name) for name in ("rdflib", "pyparsing")},
        "validation": {"triples": len(graph), "entities": len(records),
                       "modules": len(registry), "retirement_notices": len(retired)},
    }
    write(output, "build-manifest.json", json.dumps(manifest, sort_keys=True))
    # Recompute the expected catalog from the input. Never trust the rendered output as its own oracle.
    errors = validate_site(output, inventory(graph), required, retired)
    for kind, failures in errors.items():
        if failures:
            raise ValueError(f"{kind} ({len(failures)}): {failures[:12]}")
    manifest["validation"].update({kind: len(values) for kind, values in errors.items()})
    manifest["validation"]["html_pages"] = len(sitemap)
    manifest["sha256"] = {name: hashlib.sha256((output / name).read_bytes()).hexdigest()
                          for name in ("entities.jsonl", "cacontology.ttl", "cacontology.ttl.gz", "sitemap.xml")}
    write(output, "build-manifest.json", json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    size = sum(p.stat().st_size for p in output.rglob("*") if p.is_file())
    if size >= 1_000_000_000:
        raise ValueError("Site exceeds the 1 GB publication limit")
    print(f"Validated {size:,} bytes. {manifest['validation']}")
    return manifest


def build(repo, output, previous=None, lock=DEFAULT_LOCK):
    if sys.version_info[:2] not in {(3, 13), (3, 14)} or sys.version_info.releaselevel != "final":
        raise SystemExit("Use a stable Python 3.13 or 3.14 release")
    if output.is_symlink() or output.exists() and not output.is_dir():
        raise ValueError("Expected a directory for the output")
    if output.exists() and any(output.iterdir()) and not (output / "build-manifest.json").is_file():
        raise ValueError("Use an empty output directory or a previous manifest-backed build")
    graph, source = load_ontology(repo, lock)
    sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".cac-build-") as directory:
        temporary = Path(directory)
        candidate, backup = temporary / "site", temporary / "previous"
        candidate.mkdir()
        result = stage(repo, candidate, graph, source, sha, previous)
        if output.exists():
            output.rename(backup)
        try:
            candidate.rename(output)
        except OSError:
            if backup.exists():
                backup.rename(output)
            raise
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(os.getenv("ONTOLOGY_REPO_PATH", "ontology-repo")))
    parser.add_argument("--previous", type=Path, help="Pinned v3.1.0 checkout for historical IRIs")
    parser.add_argument("--output", type=Path, default=ROOT / "docs")
    options = parser.parse_args()
    build(options.source, options.output, options.previous)
