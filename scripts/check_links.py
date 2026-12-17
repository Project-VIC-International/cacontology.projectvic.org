"""Audit a staged, static CAC documentation site without requesting external URLs."""

from collections import defaultdict
from functools import lru_cache
from html.parser import HTMLParser
import json
from pathlib import Path
import posixpath
import re
from urllib.parse import unquote, urlsplit

from scripts.verify_output import verify_output


HOST = "cacontology.projectvic.org"
ORIGIN = "https://" + HOST
ENTITY_MAP = re.compile(r"\bvar\s+entityMap\s*=\s*({[^\r\n]*?})\s*;")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key!r}")
        result[key] = value
    return result


class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = set()
        self.anchors = set()
        self.entities = []
        self.maps = []
        self.in_script = False
        self.in_heading = False
        self.heading = []
        self.scripts = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "base":
            raise ValueError("unexpected <base> changes relative link resolution")
        for attr in ("href", "src", "poster"):
            if attr in attrs:
                self.links.add(attrs[attr] or "")
        if attrs.get("id"):
            self.anchors.add(attrs["id"])
        if tag == "a" and attrs.get("name"):
            self.anchors.add(attrs["name"])
        if tag == "meta":
            if attrs.get("name") == "entity-iri":
                self.entities.append(attrs.get("content"))
            if (attrs.get("http-equiv") or "").lower() == "refresh":
                url = re.search(r";\s*url\s*=\s*(.+)", attrs.get("content") or "", re.I)
                if url:
                    self.links.add(url[1].strip("\"' "))
        if tag == "script":
            self.in_script = True
            if attrs.get("src"):
                self.scripts.add(attrs["src"])
        if tag == "h1":
            self.in_heading = True

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_script = False
        if tag == "h1":
            self.in_heading = False

    def handle_data(self, data):
        if self.in_script:
            self.maps.extend(ENTITY_MAP.findall(data))
        if self.in_heading:
            self.heading.append(data)


def _read_catalog(path, expected, errors):
    pending = dict(expected)
    try:
        with path.open(encoding="utf-8") as stream:
            for line_no, line in enumerate(stream, 1):
                item = json.loads(line, object_pairs_hook=_unique_object)
                if not isinstance(item, dict) or not isinstance(item.get("iri"), str):
                    raise ValueError(f"invalid entry on line {line_no}")
                if item != pending.pop(item["iri"], None):
                    errors.append(f"entities.jsonl line {line_no} differs or repeats {item['iri']}")
    except (OSError, ValueError) as exc:
        errors.append(f"entities.jsonl: {exc}")
        return
    errors.extend(f"entities.jsonl missing {iri}" for iri in sorted(pending))


def validate_site(output_dir: Path, entities: list[dict], required_paths: list[str],
                  retired: dict[str, str] | None = None) -> dict[str, list[str]]:
    """Compare generated pages, redirects and catalog to an independent entity inventory.

    The caller must reject publication if any result list is nonempty. Resolve
    local links against the referring document, including nested directories.
    Use a case-sensitive index even when the build filesystem ignores case.
    """
    broken, missing, bad_maps, bad_entities = [], [], [], []
    files = set()
    for path in output_dir.rglob("*"):
        if path.is_symlink():
            missing.append(f"unexpected symlink {path.relative_to(output_dir)}")
        elif path.is_file() and path.stat().st_size:
            files.add(path.relative_to(output_dir).as_posix())

    @lru_cache(maxsize=32768)
    def resolve(directory, link):
        """Return (site path, fragment), None for external references."""
        try:
            url = urlsplit(link.strip())
            if url.scheme and url.scheme not in ("https", "http"):
                if url.scheme in ("mailto", "tel", "urn"):
                    return None
                return "", ""
            if url.netloc and url.hostname != HOST:
                return None
            path = unquote(url.path, errors="strict") or "/"
            fragment = unquote(url.fragment, errors="strict")
        except ValueError:
            return "", ""
        # URL path navigation stops at the site root. Directory URLs always
        # require an index document, even if the slash is supplied by Pages.
        name = posixpath.normpath(posixpath.join("/" + directory, path)).lstrip("/")
        if name not in files or path.endswith("/"):
            name = posixpath.join(name, "index.html")
        return name, fragment

    required = {Path(p).as_posix() for p in required_paths}
    catalog, documents = {}, {}
    expected_maps = defaultdict(dict)
    if not entities:
        bad_entities.append("empty entity inventory")
    for item in entities:
        iri, url = item["iri"], item["doc_url"]
        namespace, _, term = iri.partition("#")
        if not term or (namespace != ORIGIN and not namespace.startswith(ORIGIN + "/")):
            bad_entities.append(f"invalid entity IRI {iri}")
            continue
        if not url.startswith(ORIGIN + "/") or not url.endswith(".html"):
            bad_entities.append(f"invalid document URL {url}")
            continue
        doc = url[len(ORIGIN) + 1:]
        if iri in catalog or doc in documents:
            bad_entities.append(f"duplicate entity or target {iri} -> {doc}")
        catalog[iri] = item
        documents[doc] = iri
        directory = namespace.removeprefix(ORIGIN).strip("/")
        expected_maps[posixpath.join(directory, "index.html")][term] = doc
    # Notices for retired terms remain reachable by historic IRI but never
    # appear as declarations in the current vocabulary or catalog.
    for iri, doc in (retired or {}).items():
        namespace, term = iri.split("#")
        directory = namespace.removeprefix(ORIGIN).strip("/")
        expected_maps[posixpath.join(directory, "index.html")][term] = doc
        required.add(doc)
    _read_catalog(output_dir / "entities.jsonl", catalog, bad_entities)
    missing.extend(sorted((required | documents.keys() | expected_maps.keys()) - files))

    # A fresh build has a preliminary manifest. When checking an already built
    # directory, verify its published digest as well as the semantic checks.
    full_site = "build-manifest.json" in required or "sitemap.xml" in files
    output_errors = []
    if full_site:
        try:
            manifest = json.loads((output_dir / "build-manifest.json").read_text(encoding="utf-8"),
                                  object_pairs_hook=_unique_object)
            if not isinstance(manifest, dict) or not manifest.get("ontology"):
                raise ValueError("missing release metadata")
            if "tree_sha256" in manifest or "sha256" in manifest:
                verify_output(output_dir, manifest, manifest.get("previous_ontology"))
        except (OSError, ValueError) as exc:
            output_errors.append(f"build-manifest.json: {exc}")

    anchors, fragments = {}, set()
    for name in sorted(files):
        if not name.endswith(".html"):
            continue
        source = Path(name)
        directory = posixpath.dirname(name)
        page = _Page()
        try:
            html = (output_dir / source).read_text(encoding="utf-8")
            page.feed(html)
            page.close()
        except (OSError, ValueError) as exc:
            missing.append(f"{source}: {exc}")
            continue
        if name in documents and page.entities != [documents[name]]:
            bad_entities.append(f"{source}: expected entity-iri {documents[name]}")
        if full_site and name in documents:
            iri = documents[name]
            if "".join(page.heading) != catalog[iri]["label"] or f"<code>{iri}</code>" not in html:
                bad_entities.append(f"{source}: missing or incorrect heading or visible IRI for {iri}")
        anchors[name] = page.anchors
        if name in expected_maps or page.maps:
            if full_site and not any(resolve(directory, src) == ("assets/site.js", "") for src in page.scripts):
                bad_maps.append(f"{source}: missing namespace navigation script")
            try:
                if len(page.maps) != 1:
                    raise ValueError("expected exactly one entityMap")
                mapping = json.loads(page.maps[0], object_pairs_hook=_unique_object)
                expected = expected_maps.get(name, {})
                for key in sorted(expected.keys() | mapping.keys()):
                    value = mapping.get(key)
                    if (key not in expected or not isinstance(value, str) or not value
                            or resolve(directory, value) != (expected[key], "")):
                        bad_maps.append(f"{source}#{key} -> {value!r}, expected {expected.get(key)!r}")
                    else:
                        anchors[name].add(key)
            except ValueError as exc:
                bad_maps.append(f"{source}: {exc}")
        for link in sorted(page.links):
            if link.strip().startswith(("#", "?")) or not link.strip():
                target = name, unquote(link.strip().partition("#")[2])
            else:
                target = resolve(directory, link)
            if target is None:
                continue
            path, fragment = target
            if path not in files:
                broken.append(f"{source} -> {link}")
            elif fragment and path.endswith(".html"):
                fragments.add((name, link, path, fragment))
    for name, link, target, fragment in sorted(fragments):
        if fragment not in anchors.get(target, set()):
            broken.append(f"{Path(name)} -> {link}")
    return {"broken_links": broken, "missing_documents": missing,
            "bad_mappings": bad_maps, "bad_entities": bad_entities, "bad_output": output_errors}
