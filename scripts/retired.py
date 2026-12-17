"""Keep 3.1.0 shape bookmarks working without declaring retired IRIs."""

import json
from pathlib import Path
import re

from scripts.render import BASE, PREFIXES, REPOSITORY, page, write


MAPPING = Path(__file__).with_name("retired.json")
# Reviewed against the sh:NodeShape declarations in the 24 affected 3.1.0 modules.
MODULE_NAMES = {
    "abduction": "stranger-abduction",
    "athletic": "athletic-exploitation",
    "educational": "educational-exploitation",
    "physical": "physical-evidence",
}


def render_retired(output: Path, records: list[dict], version: str) -> dict[str, str]:
    """Reject conflicts before writing any historical notices into the staging tree."""
    retired = json.loads(MAPPING.read_text(encoding="utf-8"))
    current = {item["iri"] for item in records}
    names = {item["doc_url"].removeprefix(BASE).casefold() for item in records}
    for iri, name in retired.items():
        namespace, _, term = iri.partition("#")
        prefix = PREFIXES["prefixes"].get(namespace + "#")
        if (not prefix or not re.fullmatch(r"[A-Za-z0-9_.-]+", term)
                or not re.fullmatch(r"shape-[a-z0-9_.-]+\.html", name)
                or name != f"shape-{prefix}{term}.html".lower()):
            raise ValueError(f"Invalid historical shape mapping {iri} -> {name}")
        path = output / name
        if iri in current or name in names or path.exists() or path.is_symlink():
            raise ValueError(f"Historical shape conflicts with another page: {iri} -> {name}")
        names.add(name)

    for iri, name in retired.items():
        namespace, term = iri.split("#")
        module = namespace.removeprefix(BASE).removesuffix("/shapes")
        source = f"cacontology-{MODULE_NAMES.get(module, module)}-shapes.ttl"
        body = f"""<p class="eyebrow">Historical SHACL shape · v3.1.0</p>
<h1>{term}</h1>
<p class="iri"><code>{iri}</code></p>
<p class="notice">CAC Ontology v3.2.0 retired this shape identifier.</p>
<p>Review the original constraints before migrating a local validation profile.
This notice does not identify an equivalent shape.</p>
<p><a href="{REPOSITORY}/blob/v3.1.0/ontology/{source}">Original shape module in v3.1.0</a></p>
<p><a href="{REPOSITORY}/blob/v3.2.0/docs/reference-review.md">Reference review and migration guidance</a></p>"""
        write(output, name, page(f"Retired shape {term}", body, version))
    return retired
