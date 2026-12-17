"""Run two fixed, read-only SPARQL queries against a local CAC Turtle download."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

from rdflib import Graph, Literal, URIRef
from rdflib.exceptions import ParserError


ORIGIN = "https://cacontology.projectvic.org"
FACTS = """
SELECT ?predicate ?object WHERE {
    ?subject ?predicate ?object .
} ORDER BY STR(?predicate) STR(?object) LIMIT 100
"""
LABELS = """
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
SELECT DISTINCT ?iri ?label WHERE {
    ?iri rdfs:label|skos:prefLabel ?label .
    FILTER(isIRI(?iri) && CONTAINS(LCASE(STR(?label)), LCASE(?text)))
} ORDER BY LCASE(STR(?label)) STR(?iri) LIMIT 100
"""


def local_file(value):
    if value.replace("\\", "/").startswith("//") or re.match(r"^[A-Za-z][\w+.-]*://", value):
        raise argparse.ArgumentTypeError("Supply a local file, not a URL or network share")
    path = Path(value)
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"Missing local file: {path}")
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("turtle", type=local_file, help="Path to cacontology.ttl")
    parser.add_argument("--manifest", type=local_file, help="Verify against a local build-manifest.json")
    parser.add_argument("--limit", type=int, default=20, help="Rows to return (1–100, default 20)")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--iri", help="Show asserted predicate/object pairs for a CAC IRI")
    mode.add_argument("--label", help="Find a case-insensitive substring of a label or preferred label")
    args = parser.parse_args(argv)
    if sys.version_info[:2] not in {(3, 13), (3, 14)} or sys.version_info.releaselevel != "final":
        parser.error("Use a stable Python 3.13 or 3.14 interpreter")
    if not 1 <= args.limit <= 100:
        parser.error("--limit must be between 1 and 100")
    if args.iri is not None:
        if not re.fullmatch(re.escape(ORIGIN) + r"(?:/[A-Za-z0-9._-]+)*(?:#[A-Za-z0-9._-]+)?", args.iri):
            parser.error("--iri must be a complete CAC ontology IRI")
        query, bindings = FACTS, {"subject": URIRef(args.iri)}
    else:
        if not args.label.strip():
            parser.error("--label must include search text")
        query, bindings = LABELS, {"text": Literal(args.label.strip())}

    try:
        data = args.turtle.read_bytes()
        if args.manifest:
            expected = json.loads(args.manifest.read_text(encoding="utf-8"))["sha256"]["cacontology.ttl"]
            if hashlib.sha256(data).hexdigest() != expected:
                parser.error("Turtle SHA-256 does not match the build manifest")
        # Parse the checked bytes directly. Nothing in the graph, including owl:imports
        # and embedded SHACL rules, is dereferenced or executed.
        graph = Graph().parse(data=data, format="turtle", publicID=ORIGIN + "/")
        results = graph.query(query, initBindings=bindings)
        payload = json.loads(results.serialize(format="json"))
        del payload["results"]["bindings"][args.limit:]
        print(json.dumps(payload))
    except (OSError, ValueError, KeyError, TypeError, ParserError, SyntaxError) as error:
        parser.error(f"Cannot query the local release: {error}")


if __name__ == "__main__":
    main()
