"""Static reference pages from explicit declarations. No third-party browser assets."""
from base64 import b64encode
from collections import Counter, defaultdict
from hashlib import sha256
from html import escape as esc
import json
from pathlib import Path
import re
from textwrap import shorten

from rdflib import BNode, Literal, OWL, RDF, RDFS, SH, SKOS, URIRef
from rdflib.namespace import DCTERMS, XSD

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


class _Entry(dict):
    """UI flags live outside the five public JSONL fields."""
    deprecated = False
    transitive = False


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
        entry = _Entry(
            iri=iri, type=kind, doc_url=BASE + filename,
            label=literal(graph, subject, RDFS.label) or literal(graph, subject, SKOS.prefLabel) or term,
            comment=literal(graph, subject, RDFS.comment) or literal(graph, subject, SKOS.definition),
        )
        entry.deprecated = any(str(v).lower() in {"true", "1"} for v in graph.objects(subject, OWL.deprecated))
        entry.transitive = OWL.TransitiveProperty in types
        records.append(entry)
    return records


def page(title, body, version, root="", entity=None, mapping=None, current=None, alternate=None):
    nav = [("ontologies.html", "Topics"), ("entities-az.html", "A–Z list"),
           ("entities-tree-classes.html", "Classes"), ("entities-tree-properties.html", "Properties"),
           ("entities-tree-shapes.html", "Checking rules"), ("entities-tree-concepts.html", "Concepts"),
           ("statistics.html", "Statistics")]
    links = []
    for path, name in nav:
        active = ' aria-current="page"' if current == path else ""
        links.append(f'<a href="{root}{path}"{active}>{name}</a>')
    meta = f'<meta name="entity-iri" content="{esc(entity)}">' if entity else ""
    if alternate:
        meta += f'<link rel="alternate" type="application/json" href="{root}{esc(alternate)}">'
    redirect, digest, status = "", "", ""
    if mapping is not None:
        data = json.dumps(mapping, sort_keys=True).replace("<", "\\u003c")
        script = f"var entityMap = {data};"
        digest = " 'sha256-" + b64encode(sha256(script.encode()).digest()).decode() + "'"
        redirect = f'<script>{script}</script>'
        status = '<p id="fragment-status" role="status" hidden></p>'
    policy = ("default-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; "
              f"style-src 'self'; script-src 'self'{digest}")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<title>{esc(title)} · CAC Ontology {esc(version)}</title>{meta}
<link rel="service-desc" type="application/vnd.oai.openapi+json" href="{root}openapi.json">
<link rel="stylesheet" href="{root}assets/site.css">{redirect}
<script defer src="{root}assets/site.js"></script></head>
<body><a class="skip-link" href="#main">Skip to main content</a>
<header><div class="wrap"><a class="brand" href="{root}index.html">Project VIC / CAC Ontology
<span class="version">v{esc(version)}</span></a><nav aria-label="Primary">{"".join(links)}</nav></div></header>
<main id="main" class="wrap" tabindex="-1">{status}{body}</main>
<footer><div class="wrap"><a href="https://www.projectvic.org/">Project VIC International</a>
<a href="{root}whats-new.html">What’s new in v{esc(version)}</a>
<a href="{root}cacontology.ttl">Data file</a> <a href="{root}entities.jsonl">Full list for software</a>
<a href="{root}agents.html">AI agents and API</a>
<a href="{root}build-manifest.json">Build details for technical staff</a></div></footer></body></html>
"""


def search(label):
    return (f'<div class="toolbar" hidden><input type="search" id="filter" aria-label="{esc(label)}" '
            f'placeholder="{esc(label)}"><span id="results" aria-live="polite"></span>'
            '<small>Press / to search and Esc to clear.</small></div>')


def identifier(iri):
    return (f'<div class="iri"><code>{esc(iri)}</code>'
            f'<button type="button" data-copy="{esc(iri)}" hidden>Copy link for technical staff</button></div>')


def entries(items, root=""):
    rows = []
    for item in sorted(items, key=lambda r: (r["label"].casefold(), r["iri"])):
        label, iri = esc(item["label"]), esc(item["iri"])
        url = root + item["doc_url"].removeprefix(BASE)
        kind = "Checking rule" if item["type"] == "Shape" else item["type"]
        flags = [name for name in ("Deprecated", "Transitive") if getattr(item, name.lower(), False)]
        badges = "".join(f' <span class="badge">{name}</span>' for name in flags)
        rows.append(f'<a class="entry" data-search="{label} {iri} {kind} {" ".join(flags)}" href="{esc(url)}">'
                    f'<span class="badge">{esc(kind)}</span><span><strong>{label}</strong>{badges}'
                    f'<small>{iri}</small></span></a>')
    return '<div class="entries">' + "\n".join(rows) + '</div>' if rows else ""


def topic(path, info):
    """Return a display title without changing the original source label."""
    name = info.get("label") or path or "Core terms"
    name = re.sub(r"^CAC (Ontology )?", "", name)
    name = re.sub(r" with gUFO (Integration|Validation)( - Phase \d+)?$", "", name)
    name = re.sub(r" Ontology\b", "", name).replace("Semantic Spine", "Basic categories")
    return name.replace("SHACL Shapes", "checking rules").replace("Bridge Module", "links")


def topic_description(path, info):
    # The upstream NCMEC comment ends with an obsolete release number.
    return {
        "us/ncmec": "U.S. CyberTipline reports to the National Center for Missing & Exploited Children.",
        "missing-child": "Record sightings, report times, AMBER Alert decisions, search areas and canvass results.",
        "communications": "Describe messages, signal an interpretation and cite the passages that support it.",
        "claims": "Separate what a tool detected from what the evidence supports about an action or a person.",
        "hotlines": "Follow hotline reports through intake, assessment and referral.",
        "forensics": "Describe digital evidence, collection, hash verification and custody transfers.",
        "core": "Basic categories shared across topics, including people, events, roles and time periods.",
        "": "Common terms for investigations, people, incidents, evidence and relationships.",
    }.get(path, info.get("comment", ""))


def parent_topic(path):
    if path == "shapes" or path.endswith(("/shapes", "/extended-shapes")):
        return path.rpartition("/")[0]
    return None


def topic_url(path):
    return path + "/" if path else "index.html#root-terms"


def module_cards(registry, groups, heading="h3"):
    cards = []
    for path in sorted(registry):
        record = registry[path]
        title = esc(topic(path, record))
        count = len(groups[path])
        description = topic_description(path, record)
        link = topic_url(path)
        parent = parent_topic(path)
        if not count and parent in registry:
            link = topic_url(parent)
            badge = "Rules on the main topic page"
            description = f'Find the checking rules under {topic(parent, registry[parent])}.'
        else:
            badge = f"{count:,} term" + ("" if count == 1 else "s")
        summary = f'<p>{esc(shorten(description, width=150, placeholder="…"))}</p>' if description else ""
        searchable = " ".join([record.get("label", ""), record.get("comment", ""), description])
        cards.append(f'<a class="card" data-search="{title} {esc(path)} {esc(searchable)}" href="{esc(link)}">'
                     f'<span class="badge">{badge}</span><{heading}>{title}</{heading}>{summary}</a>')
    return search("Type a word to find a topic") + '<div class="cards">' + "".join(cards) + '</div>'


def whats_new(output, version, historical):
    title = f"What’s new in v{version}"
    body = f"""<h1>{esc(title)}</h1>
<p>Investigators can now record when a child was last seen, when a report arrived and how a search ended.
A separate record for each lead or alert decision helps teams follow up.
Reviewers can link a reading of a message or a finding about media to the evidence behind it.
The new safeguarding terms can describe a child acting under coercion without assigning blame.</p>
<p>Some older checking rules have changed or no longer appear under their old names.</p>
<p><a href="entities-az.html">Search all current terms</a></p>"""
    if historical:
        body += '<p><a href="retired-shapes.html">Find an older checking rule</a></p>'
    body += '<h2>Data files for software tools</h2><ul>'
    for release in [version, "3.1.0"]:
        if (output / release / "index.html").is_file():
            body += f'<li><a href="{esc(release)}/">Core document for v{esc(release)}</a></li>'
    body += ('<li><a href="cacontology.ttl.gz">Download all current modules (compressed Turtle)</a></li></ul>'
             f'<p><a href="{REPOSITORY}/releases/tag/v{esc(version)}">Full release notes on GitHub</a></p>')
    write(output, "whats-new.html", page(title, body, version))


def homepage(records, registry, groups, version, retired):
    explanations = {"Class": "Kinds of things or events", "Property": "Details and relationships",
                    "Shape": "Rules for checking records", "Concept": "Terms for a shared idea",
                    "Individual": "Specific entries in the vocabulary"}
    totals = Counter(r["type"] for r in records)
    stats = "".join(f'<a href="{file}"><strong>{totals[kind]:,}</strong><span>{label}</span>'
                    f'<small>{explanations[kind]}</small></a>' for kind, (_, label, file) in KINDS.items())
    guides = [
        ("user_doc", "User guide", "Start here to learn how the vocabulary fits together."),
        ("glossary", "Glossary", "Look up unfamiliar words and abbreviations."),
        ("missing-child", "Missing-child response", "Record reports, alerts and search results."),
        ("analytic-claims", "Analytic claims & communications", "Review media and message findings against evidence."),
        ("safeguarding", "Safeguarding", "Document people, roles and protective measures."),
        ("validation", "Validation", "Check the structure of records before exchanging them."),
        ("example-migration", "Migration", "Review changes to example data before updating tools."),
    ]
    body = f"""<section class="hero"><p class="eyebrow">Project VIC International · Reference v{esc(version)}</p>
<h1>Crimes Against Children Ontology</h1>
<p class="lead">Look up the words used to describe investigations, digital evidence and child protection.</p>
<div class="actions"><a class="button" href="entities-az.html">Browse all {len(records):,} terms</a>
<a class="button secondary" href="whats-new.html">What’s new in v{esc(version)}</a></div></section>
<p class="notice"><strong>New here?</strong> Start with a topic below, or open the
<a href="entities-az.html">A–Z list</a> and search for a word such as “report”.</p>
<p>Treat automated findings and hotline classifications as leads. Check the source before drawing conclusions.
Local procedures, including U.S. reporting and alert processes, vary by jurisdiction.</p>
<div class="stats">{stats}</div>
<h2>Guides on GitHub</h2><ul>"""
    body += "".join(f'<li><a href="{REPOSITORY}/blob/v{esc(version)}/docs/{slug}.md">{esc(label)}</a>'
                    f' — {esc(desc)}</li>' for slug, label, desc in guides)
    body += '</ul>'
    if retired:
        body += '<p><a href="retired-shapes.html">Look up older checking rules on this site</a></p>'
    body += '<p><a href="cacontology.ttl.gz">Download the data files (for software tools)</a></p>'
    return body + '<h2>Topics</h2>' + module_cards(registry, groups) + '<h2 id="root-terms">Core terms</h2>'


def namespaces(output, records, registry, version, home=False, retired=None):
    groups = defaultdict(list)
    for item in records:
        path = item["iri"].split("#")[0].removeprefix(ORIGIN).strip("/")
        groups[path].append(item)
    former = defaultdict(dict)
    for iri, filename in (retired or {}).items():
        namespace, name = iri.split("#")
        former[namespace.removeprefix(ORIGIN).strip("/")][name] = filename
    modules = sorted(set(registry) | set(groups) | set(former) | ({""} if home else set()))
    for path in modules:
        if not path and not home:
            continue
        root = "../" * len(path.split("/")) if path else ""
        items = groups[path]
        mapping = {r["iri"].split("#")[1]: root + r["doc_url"].removeprefix(BASE) for r in items}
        mapping.update({term: root + name for term, name in former[path].items()})
        info = registry.get(path, {})
        title = topic(path, info)
        if not path:
            title = "Crimes Against Children Ontology"
            body = homepage(records, registry, groups, version, retired)
        else:
            body = (f'<nav aria-label="Breadcrumb" class="eyebrow"><a href="{root}ontologies.html">Topics</a></nav>'
                    f'<h1>{esc(title)}</h1>')
            parent = parent_topic(path)
            if parent in registry:
                text = "Checking rules for this topic appear on" if not items else "See related terms on"
                body += (f'<p>{text} the <a href="{root}{esc(topic_url(parent))}">'
                         f'{esc(topic(parent, registry[parent]))}</a> page.</p>')
            if items and topic_description(path, info):
                body += f'<p class="lead">{esc(topic_description(path, info))}</p>'
        if info.get("version_iri"):
            route = info["version_iri"].removeprefix(BASE)
            body += f'<p><a href="{root}{esc(route)}/">Data file for software tools · v{esc(version)}</a></p>'
        shape_path = path + "/shapes" if path else "shapes"
        if shape_path in registry:
            body += f'<p><a href="{root}{esc(shape_path)}/">Checking rules for this topic</a></p>'
        body += '<details><summary>Show technical details</summary>'
        if info.get("label"):
            body += f'<p>{esc(info["label"])}</p>'
        body += identifier(ORIGIN + ("/" + path if path else "") + "#") + '</details>'
        if path and len(items) > 10:
            body += search("Type a word to search this topic")
        body += entries(items, root)
        if former[path]:
            body += f'<details><summary>Older names from v3.1.0 ({len(former[path])})</summary><ul>'
            body += "".join(f'<li><a href="{root}{esc(file)}">{esc(term)}</a></li>'
                            for term, file in sorted(former[path].items()))
            body += '</ul></details>'
        write(output, f"{path}/index.html" if path else "index.html",
              page(title, body, version, root, mapping=mapping,
                   alternate=("api/v1/topics/" + path.replace("/", ".") + ".json") if path else "api/v1/index.json"))
    if home:
        write(output, "ontologies.html", page("Topics", "<h1>Topics</h1>" +
                                            module_cards(registry, groups, "h2"), version, current="ontologies.html"))
        whats_new(output, version, bool(retired))
    return [f"{path}/index.html" for path in modules if path] + (["whats-new.html"] if home else [])


SHORT_NAMES = {"rdf": RDF, "rdfs": RDFS, "owl": OWL, "sh": SH,
               "skos": SKOS, "dcterms": DCTERMS, "xsd": XSD}


def compact(iri):
    for prefix, ns in SHORT_NAMES.items():
        if iri.startswith(str(ns)):
            return f"{prefix}:{iri[len(str(ns)):]}"
    return iri


def render_term(graph, term, links, trail=()):
    if isinstance(term, BNode):
        if term in trail or len(trail) > 30:
            raise ValueError("Cyclic or too deeply nested blank-node expression")
        parts = [f'<dt>{render_term(graph, p, links)}</dt><dd>{render_term(graph, v, links, trail + (term,))}</dd>'
                 for p, v in graph.predicate_objects(term)]
        return '<dl class="details">' + "".join(sorted(parts)) + '</dl>'
    value = str(term)
    text = esc(value)
    if isinstance(term, Literal):
        suffix = ""
        if term.language:
            suffix = f' <small>@{esc(term.language)}</small>'
        elif term.datatype:
            datatype = str(term.datatype)
            suffix = f' <small title="{esc(datatype)}">^^{esc(compact(datatype))}</small>'
        return (f'<pre>{text}</pre>' if "\n" in text else text) + suffix
    if value in links:
        return f'<a href="{esc(links[value])}" title="{text}">{text.rsplit("#", 1)[-1]}</a>'
    if value.startswith(("http://", "https://")) and not value.startswith(ORIGIN):
        return f'<a href="{text}" title="{text}">{esc(compact(value))}</a>'
    return f'<code>{text}</code>'


def reader_notes(graph, node, links, labels):
    """Expose source-backed context before the formal RDF details."""
    rows = []
    for predicate, heading in ((RDFS.subClassOf, "A kind of"), (SKOS.altLabel, "Also called"),
                               (SKOS.scopeNote, "When to use it"), (SKOS.editorialNote, "Editorial note"),
                               (DCTERMS.source, "Source"), (RDFS.seeAlso, "See also")):
        values = []
        for term in graph.objects(node, predicate):
            if isinstance(term, BNode):
                continue
            if isinstance(term, Literal):
                values.append(esc(str(term)))
            elif str(term) in links:
                values.append(f'<a href="{esc(links[str(term)])}">{esc(labels[str(term)])}</a>')
            else:
                values.append(render_term(graph, term, links))
        if values:
            rows.append(f"<dt>{heading}</dt><dd>" + " · ".join(sorted(values)) + "</dd>")
    return '<dl class="details">' + "".join(rows) + "</dl>" if rows else ""


def render_entities(graph, records, output, version):
    links = {r["iri"]: r["doc_url"].removeprefix(BASE) for r in records}
    labels = {r["iri"]: r["label"] for r in records}
    for record in records:
        iri = record["iri"]
        node = URIRef(iri)
        module = iri.split("#")[0].removeprefix(ORIGIN).strip("/")
        topic_name = module.replace("-", " ").replace("/", " / ").capitalize() or "Core terms"
        kind = "Checking rule" if record["type"] == "Shape" else record["type"]
        body = (f'<nav class="eyebrow" aria-label="Breadcrumb"><a href="{esc(topic_url(module))}">'
                f'{esc(topic_name)}</a> / {esc(kind)}</nav><h1>{esc(record["label"])}</h1>')
        if record.deprecated:
            body += '<p class="notice">Deprecated in the source ontology. Check the release guidance before use.</p>'
        description = record["comment"]
        if module == "bridge/gufo" and "prior axiom text" in description:
            description = "This entry records an older link between two names. See technical details for the original wording."
        if description:
            body += f'<p class="lead">{esc(description)}</p>'
        elif record["type"] == "Shape":
            body += '<p class="lead">No description has been written for this checking rule yet.</p>'
        if record.transitive:
            body += ('<p class="notice">This relationship is transitive. If A links to B and B links to C, '
                     'software can infer a link from A to C. That inference alone does not establish a direct '
                     'handoff. Record each step separately with its supporting evidence.</p>')
        elif iri in {ORIGIN + "#nextStep", ORIGIN + "#previousStep"}:
            body += '<p>The core vocabulary does not declare this relationship transitive.</p>'
        body += reader_notes(graph, node, links, labels)
        body += '<details><summary>Show technical details</summary>' + identifier(iri)
        fields = []
        for prop in sorted(set(graph.predicates(node)), key=str):
            values = sorted(render_term(graph, v, links) for v in graph.objects(node, prop))
            content = values[0] if len(values) == 1 else "<ul><li>" + "</li><li>".join(values) + "</li></ul>"
            fields.append(f'<dt>{render_term(graph, prop, links)}</dt><dd>{content}</dd>')
        body += '<h2>Declaration</h2><dl class="details">' + "".join(fields) + '</dl></details>'
        incoming = sorted({(str(p), str(s)) for s, p in graph.subject_predicates(node) if str(s) in links})
        if incoming:
            body += "<h2>Referenced by</h2><ul>" + "".join(
                f'<li><a href="{esc(links[s])}">{esc(labels[s])}</a> · '
                f'<span title="{esc(p)}">{esc(compact(p) if compact(p) != p else p.split("#")[-1].split("/")[-1])}</span></li>'
                for p, s in incoming) + "</ul>"
        json_path = "api/v1/terms/" + links[iri].removesuffix(".html") + ".json"
        body += f'<p><a href="{json_path}">Read this term as JSON</a></p>'
        write(output, links[iri], page(record["label"], body, version, entity=iri, alternate=json_path))
    # The older generator also chose the short prefix when combining files in a different order.
    aliases = []
    for name in ("nextStep", "previousStep"):
        iri = BASE + "hotlines#" + name
        if iri in links:
            alias = f"prop-hotline{name.lower()}.html"
            if alias in links.values():
                raise ValueError(f"Alias conflicts with a declared term: {alias}")
            target = esc(links[iri])
            write(output, alias, f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{name}</title>'
                  f'<meta http-equiv="refresh" content="0;url={target}"></head>'
                  f'<body><a href="{target}">{name}</a></body></html>')
            aliases.append(alias)
    return aliases
