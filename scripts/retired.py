"""Preserve historical routes without adding undeclared terms to the current catalog."""
from collections import defaultdict
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re

from rdflib import OWL, RDF, RDFS, SH, SKOS, URIRef

from scripts.inputs import ORIGIN
from scripts.render import BASE, PREFIXES, REPOSITORY, identifier, inventory, literal, page, search, write

MAPPING = Path(__file__).with_name("retired.json")
ROUTES = json.loads(Path(__file__).with_name("legacy-routes.json").read_text(encoding="utf-8"))
# Sorted <loc> paths joined by LF, without a trailing LF, in sitemap.xml from
# gh-pages commit 48a750eba14f99653a5d0ba2df3097a5762e8d9f. No legacy scripts are needed.
SITEMAP_SHA256 = "c5fd10772fe414a4eda784bb7cf393012e85a96aff5a57cdcc96393af089eb33"
VENDOR_DEMO = "static/libs/bootswatch3_2/simplex/index.html"
MODULE_NAMES = {
    "": "core",
    "abduction": "stranger-abduction",
    "athletic": "athletic-exploitation",
    "educational": "educational-exploitation",
    "physical": "physical-evidence",
}
UPSTREAM = {
    "https://ontology.caseontology.org/": ("CASE", "https://github.com/casework/CASE/tree/1.5.0/ontology"),
    "https://ontology.unifiedcyberontology.org/": ("UCO", "https://github.com/ucoProject/UCO/tree/1.5.0/ontology"),
    "http://purl.org/nemo/gufo#": ("gUFO", "https://nemo-ufes.github.io/gufo/"),
    "http://www.w3.org/2004/02/skos/core#": ("SKOS", "https://www.w3.org/TR/skos-reference/"),
}


def legacy_paths(previous_graph):
    """Reconstruct the old site from declarations plus the exceptional Ontospy routes."""
    paths = set(ROUTES["additional"]) | set(ROUTES["classes"])
    for iri in previous_graph.subjects(RDF.type, OWL.Ontology):
        for node in [iri, previous_graph.value(iri, OWL.versionIRI)]:
            paths.add((str(node).removeprefix(ORIGIN) + "/index.html").lstrip("/"))
    for item in inventory(previous_graph):
        subject = URIRef(item["iri"])
        if item["type"] != "Individual" and (subject, RDF.type, SKOS.ConceptScheme) not in previous_graph:
            paths.add(item["doc_url"].removeprefix(BASE))
    # These two missing URLs from #38 have their own generation and redirect tests.
    paths -= {"prop-cacontology-hotlinesnextstep.html", "prop-cacontology-hotlinespreviousstep.html"}
    if sha256("\n".join(sorted(paths)).encode()).hexdigest() != SITEMAP_SHA256:
        raise ValueError("Previous URL inventory does not match the pinned v3.1.0 sitemap")
    return paths - {VENDOR_DEMO}


def check_continuity(output, previous_graph):
    """Block any missing prior document, including those absent from the old JSONL catalog."""
    paths = legacy_paths(previous_graph)
    actual = {p.relative_to(output).as_posix() for p in output.rglob("*") if p.is_file() and p.stat().st_size}
    missing = paths - actual
    if missing:
        raise ValueError(f"Missing historical URLs ({len(missing)}): {sorted(missing)[:10]}")
    return len(paths)


def retired_shapes(previous_graph, current):
    """Account for named property shapes as well as node shapes, even in the root namespace."""
    expected = {
        str(node) for kind in (SH.NodeShape, SH.PropertyShape)
        for node in previous_graph.subjects(RDF.type, kind)
        if isinstance(node, URIRef) and str(node).startswith((BASE, ORIGIN + "#"))
    } - set(current)
    mapping = json.loads(MAPPING.read_text(encoding="utf-8"))
    if expected != mapping.keys():
        raise ValueError(f"Missing or unexpected retirement notices: {sorted(expected ^ mapping.keys())[:10]}")
    for iri, name in mapping.items():
        namespace, _, term = iri.partition("#")
        prefix = "cacontology" if namespace == ORIGIN else PREFIXES["prefixes"].get(namespace + "#")
        if (not prefix or not re.fullmatch(r"[A-Za-z0-9_.-]+", term)
                or name != f"shape-{prefix}{term}.html".lower()):
            raise ValueError(f"Invalid historical shape mapping {iri} -> {name}")
    return mapping


def _words(term):
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", term)


def _shape_notices(output, shapes, version, previous_graph):
    groups = defaultdict(list)
    for iri, name in sorted(shapes.items()):
        namespace, term = iri.split("#")
        topic = namespace.removeprefix(ORIGIN).strip("/")
        module = topic.removesuffix("/shapes")
        source = f"cacontology-{MODULE_NAMES.get(module, module)}-shapes.ttl"
        route = f"{module}/shapes" if module else "shapes"
        label = literal(previous_graph, URIRef(iri), RDFS.label) or _words(term)
        label = label.removesuffix(" Shape") + " (former checking rule)"
        topic_link = topic + "/" if topic else "index.html#root-terms"
        body = f"""<p class="eyebrow">Old link from version 3.1.0</p>
<h1>{escape(label)}</h1>
<p class="notice">Version 3.2.0 no longer uses this name for a checking rule.
Review the original rule before changing how you check older records.</p>
<p><a href="{escape(topic_link)}">Current topic</a> · <a href="entities-az.html">Search all terms</a>
· <a href="retired-shapes.html">All former rules</a> · <a href="index.html">Home</a></p>
<details><summary>For technical staff</summary>{identifier(iri)}
<p>This notice does not identify an equivalent SHACL shape.</p>
<p><a href="{escape(route)}/3.1.0/index.ttl">Local 3.1.0 data file</a></p>
<p><a href="{REPOSITORY}/blob/v3.1.0/ontology/{escape(source)}">Original source on GitHub</a></p>
<p><a href="{REPOSITORY}/blob/v3.2.0/docs/reference-review.md">Migration guidance on GitHub</a></p></details>"""
        write(output, name, page(label, body, version))
        groups[topic].append(f'<li data-search="{escape(label)} {escape(iri)}">'
                             f'<a href="{name}">{escape(label)}</a> <code>{escape(term)}</code></li>')
    body = (f'<h1>Former checking rules</h1><p>These {len(shapes)} names from version 3.1.0 '
            'are no longer in the current vocabulary.</p>' + search("Find an older checking rule"))
    for topic, items in sorted(groups.items()):
        title = topic.replace("-", " ").replace("/", " / ").title() or "Root topic"
        body += f'<section data-group><h2>{escape(title)}</h2><ul>{"".join(items)}</ul></section>'
    write(output, "retired-shapes.html", page("Former checking rules", body, version))


def render_retired(output: Path, records: list[dict], version: str, previous_graph) -> dict[str, str]:
    """Return historical CAC fragment destinations, separately from active declarations."""
    current = {item["iri"]: item["doc_url"].removeprefix(BASE) for item in records}
    shapes = retired_shapes(previous_graph, current)
    names = {name.casefold() for name in current.values()}
    for name in [*shapes.values(), *ROUTES["classes"], "retired-shapes.html"]:
        path = output / name
        if (not re.fullmatch(r"[a-z0-9_.-]+\.html", name) or name in names or
                path.exists() or path.is_symlink()):
            raise ValueError(f"Historical page conflicts with another page: {name}")
        names.add(name)
    _shape_notices(output, shapes, version, previous_graph)
    notices = dict(shapes)
    for name, iri in ROUTES["classes"].items():
        old = URIRef(iri)
        if (None, None, old) not in previous_graph:
            raise ValueError(f"Cannot substantiate historical reference {iri}")
        if iri in current:
            if (old, RDF.type, SKOS.ConceptScheme) not in previous_graph:
                raise ValueError(f"Unexpected historical concept alias {iri}")
            target = escape(current[iri])
            write(output, name, '<!doctype html><html lang="en"><head><meta charset="utf-8">'
                  f'<meta http-equiv="refresh" content="0;url={target}"><title>Classification scheme</title>'
                  f'</head><body><a href="{target}">Open classification scheme</a></body></html>')
            continue
        if iri.startswith((ORIGIN + "#", BASE)):
            if (old, None, None) in previous_graph:
                raise ValueError(f"Expected only a historical reference to {iri}")
            notices[iri] = name
            title = _words(iri.split("#")[-1])
            body = (f'<h1>{escape(title)}</h1><p class="notice">Version 3.1.0 referred to this name '
                    'without defining it. There is no current CAC definition at this address.</p>'
                    f'{identifier(iri)}<p><a href="{REPOSITORY}/blob/v3.2.0/docs/reference-review.md">'
                    'Migration guidance on GitHub</a></p>')
        else:
            family, source = next((v for prefix, v in UPSTREAM.items() if iri.startswith(prefix)))
            title = f"Historical {family} reference"
            body = (f'<h1>{title}</h1><p>Version 3.1.0 referenced this external name. '
                    'Check the original vocabulary for its status and meaning before using it.</p>'
                    f'<p class="iri"><code>{escape(iri)}</code></p><p><a href="{source}">'
                    f'Open the {family} reference on its own site</a></p>')
        write(output, name, page(title, body + '<p><a href="entities-az.html">Search current CAC terms</a></p>', version))
    return notices
