"""Static reference pages from explicit declarations. No third-party browser assets."""
from collections import Counter, defaultdict
from html import escape as esc
import json
from pathlib import Path
import re

from rdflib import BNode, Literal, OWL, RDF, RDFS, SH, SKOS, URIRef

from scripts.inputs import ORIGIN

BASE = ORIGIN + "/"
REPOSITORY = "https://github.com/Project-VIC-International/CAC-Ontology"
PREFIXES = json.loads(Path(__file__).with_name("legacy-prefixes.json").read_text(encoding="utf-8"))
KINDS = {
    "Class": ("class", "Classes", "entities-tree-classes.html"),
    "Property": ("prop", "Properties", "entities-tree-properties.html"),
    "Shape": ("shape", "Shapes", "entities-tree-shapes.html"),
    "Concept": ("concept", "Concepts", "entities-tree-concepts.html"),
    "Individual": ("individual", "Individuals", "individuals.html"),
}
PROPERTIES = {RDF.Property, OWL.ObjectProperty, OWL.DatatypeProperty, OWL.AnnotationProperty,
              OWL.TransitiveProperty, OWL.FunctionalProperty, OWL.InverseFunctionalProperty,
              OWL.SymmetricProperty, OWL.AsymmetricProperty, OWL.ReflexiveProperty, OWL.IrreflexiveProperty}


def write(root, path, content):
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(content, encoding="utf-8", newline="\n")


def literal(graph, subject, predicate):
    values = [v for v in graph.objects(subject, predicate) if isinstance(v, Literal)]
    return str(min(values, default="", key=lambda v: (v.language != "en", str(v))))


def classify(types):
    if types & {OWL.Class, RDFS.Class}:
        return "Class"
    if types & PROPERTIES:
        return "Property"
    if types & {SH.NodeShape, SH.PropertyShape}:
        return "Shape"
    if types & {SKOS.Concept, SKOS.ConceptScheme}:
        return "Concept"
    return "Individual"


def inventory(graph):
    """Keep public filenames independent of Turtle prefix rebindings across modules."""
    bindings = {str(ns): p for p, ns in graph.namespaces()}
    bindings.update(PREFIXES["prefixes"])
    bindings[ORIGIN + "#"] = "cacontology"
    used = set()
    records = []
    for subject in sorted(set(graph.subjects()), key=str):
        if not isinstance(subject, URIRef) or not str(subject).startswith((BASE, ORIGIN + "#")):
            continue
        iri = str(subject)
        namespace, mark, term = iri.partition("#")
        if not mark:
            if (subject, RDF.type, OWL.Ontology) not in graph:
                raise ValueError(f"Unrecognized non-fragment IRI: {iri}")
            continue
        types = set(graph.objects(subject, RDF.type))
        if not types or not re.fullmatch(r"[A-Za-z0-9_.-]+", term):
            raise ValueError(f"Missing type or invalid identifier: {iri}")
        module = namespace[len(BASE):]
        if module and not re.fullmatch(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*", module):
            raise ValueError(f"Invalid namespace path: {namespace}")
        prefix = bindings.get(namespace + "#") or "cacontology-" + module.replace("/", "-")
        kind = classify(types)
        filename = PREFIXES["overrides"].get(iri, f"{KINDS[kind][0]}-{prefix}{term}.html".lower())
        if not re.fullmatch(r"[a-z0-9_.-]+\.html", filename) or filename in used:
            raise ValueError(f"Invalid or duplicate entity filename: {filename}")
        used.add(filename)
        records.append({"iri": iri, "type": kind, "label": literal(graph, subject, RDFS.label) or term,
                        "comment": literal(graph, subject, RDFS.comment) or literal(graph, subject, SKOS.definition),
                        "doc_url": BASE + filename})
    return records


def page(title, body, version, root="", entity=None, mapping=None):
    nav = [("ontologies.html", "Modules"), ("entities-az.html", "A–Z"),
           ("entities-tree-classes.html", "Classes"), ("entities-tree-properties.html", "Properties"),
           ("entities-tree-shapes.html", "Shapes"), ("statistics.html", "Statistics")]
    links = "".join(f'<a href="{root}{path}">{name}</a>' for path, name in nav)
    meta = f'<meta name="entity-iri" content="{esc(entity)}">' if entity else ""
    redirect = ""
    if mapping is not None:
        data = json.dumps(mapping, sort_keys=True).replace("<", "\\u003c")
        redirect = f'<script>var entityMap = {data};</script>'
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} · CAC Ontology {esc(version)}</title>{meta}
<link rel="stylesheet" href="{root}assets/site.css">{redirect}
<script defer src="{root}assets/site.js"></script></head>
<body><header><div class="wrap"><a class="brand" href="{root}index.html">Project VIC / CAC Ontology
<span class="version">v{esc(version)}</span></a><nav>{links}</nav></div></header>
<main class="wrap">{body}</main>
<footer><div class="wrap"><a href="https://www.projectvic.org/">Project VIC International</a>
<a href="{REPOSITORY}/releases/tag/v{version}">Release notes</a>
<a href="{root}cacontology.ttl">Turtle</a> <a href="{root}entities.jsonl">Entity catalog</a>
<a href="{root}build-manifest.json">Build manifest</a></div></footer></body></html>
"""


def search(label):
    return (f'<div class="toolbar"><input type="search" id="filter" aria-label="{esc(label)}" '
            f'placeholder="{esc(label)}"><span id="results" aria-live="polite"></span></div>')


def entries(items, root=""):
    rows = []
    for item in sorted(items, key=lambda r: (r["label"].casefold(), r["iri"])):
        label, iri = esc(item["label"]), esc(item["iri"])
        url = root + item["doc_url"].removeprefix(BASE)
        rows.append(f'<a class="entry" data-search="{label} {iri}" href="{url}">'
                    f'<span class="badge">{item["type"]}</span><span><strong>{label}</strong>'
                    f'<small>{iri}</small></span></a>')
    return '<div class="entries">' + "\n".join(rows) + '</div>'


def module_cards(registry, groups):
    cards = []
    for path in sorted(registry):
        record = registry[path]
        title = esc(record.get("label") or path or "Core ontology")
        link = path + "/" if path else "index.html#root-terms"
        cards.append(f'<a class="card" data-search="{title} {path}" href="{link}">'
                     f'<span class="badge">{len(groups[path]):,} terms</span><h3>{title}</h3>'
                     f'<p>/{path}</p></a>')
    return search("Filter modules by name or namespace") + '<div class="cards">' + "".join(cards) + '</div>'


def namespaces(output, records, registry, version, home=False, retired=None):
    groups = defaultdict(list)
    for item in records:
        path = item["iri"].split("#")[0].removeprefix(ORIGIN).strip("/")
        groups[path].append(item)
    former = defaultdict(dict)
    for iri, filename in (retired or {}).items():
        namespace, name = iri.split("#")
        former[namespace.removeprefix(ORIGIN).strip("/")][name] = filename
    modules = sorted(set(registry) | set(groups) | set(former))
    for path in modules:
        if not path and not home:
            continue
        root = "../" * len(path.split("/")) if path else ""
        items = groups[path]
        mapping = {r["iri"].split("#")[1]: root + r["doc_url"].removeprefix(BASE) for r in items}
        mapping.update({term: root + name for term, name in former[path].items()})
        info = registry.get(path, {})
        title = info.get("label") or path or "Crimes Against Children Ontology"
        if not path:
            title = "Crimes Against Children Ontology"
            totals = Counter(r["type"] for r in records)
            stats = "".join(f'<a href="{file}"><strong>{totals[kind]:,}</strong><span>{label}</span></a>'
                            for kind, (_, label, file) in KINDS.items())
            body = f"""<section class="hero"><p class="eyebrow">Project VIC International · Reference v{version}</p>
<h1>{title}</h1><p class="lead">Explore the vocabulary for documenting investigations, digital evidence and child safeguarding. Trace each term to its namespace, definition and validation rules.</p>
<div class="actions"><a class="button" href="entities-az.html">Browse all {len(records):,} terms</a>
<a class="button secondary" href="cacontology.ttl.gz">Download Turtle (.gz)</a></div></section>
<div class="stats">{stats}</div>
<h2>Release guides</h2><p class="actions">""" + " · ".join(
                f'<a href="{REPOSITORY}/blob/v{version}/docs/{slug}.md">{label}</a>'
                for slug, label in [("missing-child", "Missing-child response"), ("analytic-claims", "Analytic claims"),
                                    ("safeguarding", "Safeguarding"), ("validation", "Validation"),
                                    ("example-migration", "Migration")])
            body += '</p><h2>Ontology modules</h2>' + module_cards(registry, groups)
            body += '<h2 id="root-terms">Root namespace</h2>'
        else:
            body = (f'<p class="eyebrow"><a href="{root}index.html">Back to Main Documentation</a></p>'
                    f'<h1>{esc(title)}</h1><p class="lead">{esc(info.get("comment", ""))}</p>')
        body += f'<p class="iri"><code>{ORIGIN}{"/" + path if path else ""}#</code></p>'
        if info.get("version_iri"):
            body += f'<p><a href="{root}{info["version_iri"].removeprefix(BASE)}/index.ttl">Module Turtle · v{version}</a></p>'
        shape_path = path + "/shapes" if path else "shapes"
        if shape_path in registry:
            body += f'<p><a href="{root}{shape_path}/">SHACL shapes module</a></p>'
        if path and path.endswith("/shapes") and path[:-7] in registry:
            body += f'<p><a href="{root}{path[:-7]}/">Vocabulary module</a></p>'
        if path and len(items) > 10:
            body += search("Filter terms in this namespace")
        if not items:
            body += '<p>No terms use this exact namespace. Consult the module source for its declarations.</p>'
        body += entries(items, root)
        write(output, f"{path}/index.html" if path else "index.html",
              page(title, body, version, root, mapping=mapping))
    if home:
        write(output, "ontologies.html", page("Ontology modules", "<h1>Ontology modules</h1>" +
                                            module_cards(registry, groups), version))
    return [f"{path}/index.html" for path in modules if path]


def render_term(graph, term, links, trail=()):
    if isinstance(term, BNode):
        if term in trail or len(trail) > 30:
            raise ValueError("Cyclic or too deeply nested blank-node expression")
        parts = [f'<dt>{render_term(graph, p, links)}</dt><dd>{render_term(graph, v, links, trail + (term,))}</dd>'
                 for p, v in graph.predicate_objects(term)]
        return '<dl class="details">' + "".join(sorted(parts)) + '</dl>'
    text = esc(str(term))
    if isinstance(term, Literal):
        suffix = "@" + term.language if term.language else "^^" + str(term.datatype) if term.datatype else ""
        return (f'<pre>{text}</pre>' if "\n" in text else text) + f' <small>{esc(suffix)}</small>'
    if str(term) in links:
        return f'<a href="{links[str(term)]}">{text.rsplit("#", 1)[-1]}</a>'
    if text.startswith(("http://", "https://")) and not text.startswith(ORIGIN):
        return f'<a href="{text}">{text}</a>'
    return f'<code>{text}</code>'


def render_entities(graph, records, output, version):
    links = {r["iri"]: r["doc_url"].removeprefix(BASE) for r in records}
    for record in records:
        iri = record["iri"]
        node = URIRef(iri)
        module = iri.split("#")[0].removeprefix(ORIGIN).strip("/")
        path = module + "/" if module else "index.html#root-terms"
        title = esc(record["label"])
        fields = []
        for prop in sorted(set(graph.predicates(node)), key=str):
            values = sorted(render_term(graph, v, links) for v in graph.objects(node, prop))
            fields.append(f'<dt>{render_term(graph, prop, links)}</dt><dd>' + '<br>'.join(values) + '</dd>')
        deprecated = any(str(v).lower() in ("true", "1") for v in graph.objects(node, OWL.deprecated))
        note = '<p class="notice">Deprecated in the source ontology.</p>' if deprecated else ""
        body = f"""<p class="eyebrow"><a href="{path}">{module or 'Root namespace'}</a> / {record["type"]}</p>
<h1>{title}</h1>{note}<p class="lead">{esc(record["comment"])}</p>
<div class="iri"><code>{esc(iri)}</code><button type="button" data-copy="{esc(iri)}">Copy IRI</button></div>
<h2>Declaration</h2><dl class="details">{"".join(fields)}</dl>"""
        incoming = sorted({(str(p), str(s)) for s, p in graph.subject_predicates(node) if str(s) in links})
        if incoming:
            body += "<h2>Referenced by</h2><ul>" + "".join(
                f'<li><a href="{links[s]}">{esc(s.split("#")[-1])}</a> · {esc(p.split("#")[-1])}</li>'
                for p, s in incoming) + "</ul>"
        write(output, links[iri], page(record["label"], body, version, entity=iri))
    # The older generator also chose the short prefix when combining files in a different order.
    aliases = []
    for name in ("nextStep", "previousStep"):
        iri = BASE + "hotlines#" + name
        if iri in links:
            alias = f"prop-hotline{name.lower()}.html"
            if alias in links.values():
                raise ValueError(f"Alias conflicts with a declared term: {alias}")
            target = links[iri]
            write(output, alias, f'<!doctype html><meta charset="utf-8"><title>{name}</title>'
                  f'<meta http-equiv="refresh" content="0;url={target}"><a href="{target}">{name}</a>')
            aliases.append(alias)
    return aliases
