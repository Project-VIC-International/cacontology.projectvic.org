"""Use identical public GETs for the staged Pages rehearsal and the live deployment."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

PUBLIC = "https://cacontology.projectvic.org"


def verify(root, origin):
    expected = json.loads((root / "build-manifest.json").read_bytes())
    revision = expected["generator_commit"]

    def fetch(path):
        local = (root / path).read_bytes()
        url = f"{origin}/{path}?rev={revision}"
        request = Request(url, headers={"Accept-Encoding": "identity", "Cache-Control": "no-cache"})
        with urlopen(request, timeout=15) as response:
            if (response.status != 200 or response.geturl() != url or
                    response.read(len(local) + 1) != local):
                raise ValueError(f"Incorrect published document: {path}")
            if path.endswith(".json") and response.headers.get_content_type() != "application/json":
                raise ValueError(f"Incorrect JSON media type: {path}")
        print(f"GET verified {path}")
        if path.endswith(".json"):
            return json.loads(local)

    def follow(item):
        url = item["url"]
        if not url.startswith(PUBLIC + "/api/v1/") or ".." in url or not url.endswith(".json"):
            raise ValueError("Unexpected API link")
        return fetch(urlsplit(url).path.lstrip("/"))

    manifest = fetch("build-manifest.json")
    if manifest["generator_dirty"] or manifest["tree_sha256"] != expected["tree_sha256"]:
        raise ValueError("Unverified source or site digest")
    for path in ("index.html", "llms.txt", "robots.txt", "CNAME", ".nojekyll", "entities.jsonl",
                 "sitemap.xml", "assets/site.js", "assets/site.css", "3.1.0/index.ttl", "3.2.0/index.ttl",
                 "shape-cacontology-strangerabductionmethodshape.html", "retired-shapes.html",
                 "prop-cacontology-hotlinesnextstep.html", "prop-cacontology-hotlinespreviousstep.html",
                 "missing-child/index.html", "agents.html", "openapi.json", "api/v1/catalog.json"):
        fetch(path)
    index = fetch("api/v1/index.json")
    topic = follow(next(t for t in index["topics"] if t["id"] == "hotlines"))
    term = follow(next(r for r in topic["terms"] if r["iri"] == PUBLIC + "/hotlines#nextStep"))
    inverse = follow(term["properties"]["http://www.w3.org/2002/07/owl#inverseOf"][0])
    if (not term["transitive"] or inverse["iri"] != PUBLIC + "/hotlines#previousStep" or
            any(d["commit"] != manifest["ontology"]["commit"] for d in (index, topic, term, inverse))):
        raise ValueError("Inconsistent release or relationship in the API")
    print(f"Verified public agent lookup and inverse relationship for {term['iri']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if args.live:
        verify(args.directory, PUBLIC)
    else:
        handler = partial(SimpleHTTPRequestHandler, directory=str(args.directory))
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                verify(args.directory, f"http://127.0.0.1:{server.server_port}")
            finally:
                server.shutdown()
                thread.join()
