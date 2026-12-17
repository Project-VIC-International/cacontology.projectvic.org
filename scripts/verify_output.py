"""Verify the bytes that will actually be served, independently of link resolution."""

import gzip
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET
import zlib

from scripts.inputs import ORIGIN


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "build-manifest.json"
DOWNLOADS = {"entities.jsonl", "cacontology.ttl", "cacontology.ttl.gz", "sitemap.xml"}
RESOURCES = {".nojekyll", "CNAME", "robots.txt", "llms.txt", "assets/site.js", "assets/site.css"}


def _hashes(output, api=None):
    files, seen = {}, set()
    for path in output.rglob("*"):
        name = path.relative_to(output).as_posix()
        if path.is_symlink() or any(c in name for c in "\r\n\\") or name.casefold() in seen:
            raise ValueError(f"Ambiguous or unsafe publication path: {name}")
        seen.add(name.casefold())
        if not path.is_dir() and name != MANIFEST:
            if not path.is_file():
                raise ValueError(f"Not a regular file: {name}")
            content = path.read_bytes()
            files[name] = sha256(content).hexdigest()
            if api is not None and name.endswith(".json"):
                api[name] = json.loads(content)
    return files


def _digest(hashes):
    # Match find . ... | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum
    result = sha256()
    for name in sorted(hashes):
        result.update(f"{hashes[name]}  ./{name}\n".encode("utf-8"))
    return result.hexdigest()


def tree_digest(output: Path) -> str:
    """Return the reproducible digest of the entire tree except the root manifest."""
    return _digest(_hashes(output))


def _check_api(output, source, api):
    """Derive the agent-facing routes from the audited catalog and release, including empty topics."""
    records = [json.loads(line) for line in (output / "entities.jsonl").read_text(encoding="utf-8").splitlines()]
    namespaces = {item["iri"] for item in source["files"]} | {r["iri"].partition("#")[0] for r in records}
    topics = {ns.removeprefix(ORIGIN).strip("/").replace("/", ".") or "root": ns + "#" for ns in namespaces}
    expected = {"api/v1/index.json", "api/v1/catalog.json", "openapi.json"}
    expected.update(f"api/v1/topics/{key}.json" for key in topics)
    modules = {item["version_iri"] + "/index.ttl": item["sha256"] for item in source["files"]}
    grouped = {namespace: set() for namespace in topics.values()}
    summaries = {}
    for row in records:
        slug = PurePosixPath(row["doc_url"]).stem
        route = f"api/v1/terms/{slug}.json"
        expected.add(route)
        grouped[row["iri"].partition("#")[0] + "#"].add(row["iri"])
        response = api.get(route)
        if not isinstance(response, dict) or any(
                response.get(k) != row[k] for k in ("iri", "label", "type", "doc_url", "comment")):
            raise ValueError(f"Missing or incorrect term response: {route}")
        if (response["key"] != slug or response["url"] != ORIGIN + "/" + route
                or not response["source_documents"] or any(
                    ref["url"] not in modules or modules[ref["url"]] != ref["sha256"]
                    for ref in response["source_documents"])):
            raise ValueError(f"Unverified term link or module source: {route}")
        summaries[row["iri"]] = {k: response[k] for k in ("iri", "label", "type", "doc_url", "key", "url", "deprecated")}
    if expected != api.keys():
        raise ValueError(f"Unexpected API routes: {sorted(expected ^ api.keys())[:10]}")
    if not isinstance(api["openapi.json"], dict) or not str(api["openapi.json"].get("openapi")).startswith("3."):
        raise ValueError("Missing OpenAPI 3 description")
    for name, obj in api.items():
        if not isinstance(obj, dict) or not obj:
            raise ValueError(f"Invalid or empty API document: {name}")
        if (name != "openapi.json"
                and (obj.get("version"), obj.get("commit")) != (source["version"], source["commit"])):
            raise ValueError(f"Incorrect release metadata: {name}")
    index = api["api/v1/index.json"]["topics"]
    if len(index) != len(topics) or {t["id"] for t in index} != topics.keys():
        raise ValueError("Incorrect API topic index")
    catalog = api["api/v1/catalog.json"]["terms"]
    if len(catalog) != len(records) or {r["iri"]: r for r in catalog} != summaries:
        raise ValueError("API catalog omits or adds terms")
    for key, namespace in topics.items():
        topic = api[f"api/v1/topics/{key}.json"]
        terms = topic["terms"]
        if (topic["id"] != key or topic["namespace"] != namespace or len(terms) != len(grouped[namespace])
                or {t["iri"]: t for t in terms} != {iri: summaries[iri] for iri in grouped[namespace]}):
            raise ValueError(f"Incorrect terms or metadata in topic: {key}")


def _check_downloads(output, hashes, source, previous, api):
    expected = RESOURCES | DOWNLOADS | api.keys()
    chunks = []
    for release in (source, previous):
        if release is None:
            continue
        for item in release["files"]:
            folder = item["version_iri"].removeprefix(ORIGIN + "/")
            file = f"{folder}/index.ttl"
            if (file in expected or hashes.get(file) != item["sha256"]
                    or f"{folder}/index.html" not in hashes):
                raise ValueError(f"Missing or incorrect version document: {file}")
            expected.add(file)
            if release is source:
                body = (output / file).read_bytes().removeprefix(b"\xef\xbb\xbf")
                chunks.append(f"@base <{ORIGIN}/{item['path']}> .\n".encode() + body)
    resources = {name for name in hashes if not name.endswith(".html")}
    if expected != resources:
        raise ValueError(f"Resource inventory mismatch: {sorted(expected ^ resources)}")
    # The generator already proves graph equivalence. Verify the assembled and
    # compressed bytes against the locked current modules again after staging.
    turtle = b"\n\n".join(chunks) + b"\n"
    if sha256(turtle).hexdigest() != hashes["cacontology.ttl"]:
        raise ValueError("Merged Turtle differs from the locked modules")
    with gzip.open(output / "cacontology.ttl.gz") as compressed:
        if compressed.read(len(turtle) + 1) != turtle:
            raise ValueError("Compressed Turtle differs from the merged graph")


def _check_metadata(output, hashes, manifest):
    if (output / ".nojekyll").read_bytes() != b"":
        raise ValueError("Expected an empty .nojekyll marker")
    if (output / "CNAME").read_text(encoding="utf-8") != ORIGIN.removeprefix("https://") + "\n":
        raise ValueError("Unexpected Pages domain")
    for asset in ("assets/site.js", "assets/site.css"):
        content = (ROOT / asset).read_text(encoding="utf-8").encode("utf-8")
        if not content.strip() or hashes[asset] != sha256(content).hexdigest():
            raise ValueError(f"Staged asset does not match source: {asset}")
    robots = (output / "robots.txt").read_text(encoding="utf-8").splitlines()
    if robots != ["User-agent: *", "Allow: /", f"Sitemap: {ORIGIN}/sitemap.xml"]:
        raise ValueError("Unexpected robots.txt policy")
    guide = (output / "llms.txt").read_text(encoding="utf-8")
    if not guide.startswith(f"# Crimes Against Children Ontology v{manifest['ontology']['version']}\n"):
        raise ValueError("Incorrect reference guide version")
    for name in ("ontologies.html", "entities.jsonl", "cacontology.ttl", MANIFEST, "openapi.json",
                 "api/v1/index.json", "api/v1/catalog.json"):
        if f"]({ORIGIN}/{name})" not in guide:
            raise ValueError(f"llms.txt missing {name}")

    sitemap = ET.parse(output / "sitemap.xml").getroot()
    ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    urls = [entry.findtext(ns + "loc") for entry in sitemap]
    expected = {f"{ORIGIN}/{name}" for name in hashes if name.endswith(".html")}
    if (sitemap.tag != ns + "urlset" or len(urls) != len(expected) or set(urls) != expected
            or any(entry.tag != ns + "url" or len(entry.findall(ns + "loc")) != 1 for entry in sitemap)
            or manifest["validation"]["html_pages"] != len(urls)):
        raise ValueError("Sitemap does not enumerate the exact HTML tree")


def verify_output(output: Path, manifest: dict, previous_source: dict | None) -> None:
    """Check the final on-disk tree against the expected manifest and locked inputs."""
    try:
        raw = (output / MANIFEST).read_bytes()
        previous_commit = previous_source["commit"] if previous_source else None
        if (json.loads(raw) != manifest or manifest.get("previous_ontology") != previous_source
                or manifest.get("previous_version_commit") != previous_commit):
            raise ValueError("Incorrect build manifest or previous version commit")
        api = {}
        hashes = _hashes(output, api)
        _check_api(output, manifest["ontology"], api)
        _check_downloads(output, hashes, manifest["ontology"], previous_source, api)
        _check_metadata(output, hashes, manifest)
        for name in DOWNLOADS:
            if manifest["sha256"][name] != hashes[name]:
                raise ValueError(f"Unexpected published hash: {name}")
        if _digest(hashes) != manifest["tree_sha256"]:
            raise ValueError("Published tree digest mismatch")
    except (KeyError, TypeError, OSError, EOFError, ET.ParseError, zlib.error) as exc:
        raise ValueError(f"Invalid published output: {exc}") from exc
