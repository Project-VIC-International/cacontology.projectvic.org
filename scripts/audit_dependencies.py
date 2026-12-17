"""Check both bootstrap and runtime locks before installing anything."""
from datetime import date
import json
from pathlib import Path
import re
import sys
import time
from urllib.request import Request, urlopen

END_OF_SUPPORT = {(3, 13): date(2029, 10, 1), (3, 14): date(2030, 10, 1)}
ROOT = Path(__file__).resolve().parents[1]


def get(url, accept="application/json"):
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers={"Accept": accept}), timeout=30) as response:
                return json.load(response)
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def audit(name, version, digest):
    project = get(f"https://pypi.org/simple/{name}/", "application/vnd.pypi.simple.v1+json")
    if project["project-status"]["status"] != "active":
        raise ValueError(f"Inactive project: {name}")
    release = get(f"https://pypi.org/pypi/{name}/json")
    if release["info"]["version"] != version or release["info"]["yanked"]:
        raise ValueError(f"Review the latest stable {name} release: {release['info']['version']}")
    alerts = [item["id"] for item in release["vulnerabilities"] if not item.get("withdrawn")]
    if alerts:
        raise ValueError(f"{name} {version} has advisories: {alerts}")
    if not any(f["packagetype"] == "bdist_wheel" and not f["yanked"] and
               f["digests"]["sha256"] == digest for f in release["urls"]):
        raise ValueError(f"Unknown or withdrawn wheel: {name}")
    print(f"{name} {version} active, latest stable wheel verified, no current PyPI advisories")


def main():
    runtime = sys.version_info[:2]
    if (runtime not in END_OF_SUPPORT or date.today() >= END_OF_SUPPORT[runtime]
            or sys.version_info.releaselevel != "final"):
        raise SystemExit("Use a supported stable Python 3.13 or 3.14 interpreter")
    packages = set()
    for lock in ("bootstrap.txt", "requirements.txt"):
        for line in (ROOT / lock).read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            pin = re.fullmatch(r"([a-z0-9-]+)==([0-9.]+) --hash=sha256:([0-9a-f]{64})", line)
            if not pin or pin[1] in packages:
                raise ValueError(f"Expected a unique hash-locked wheel in {lock}")
            packages.add(pin[1])
            audit(*pin.groups())
    if packages != {"pip", "rdflib", "pyparsing"}:
        raise ValueError(f"Review the dependency inventory: {packages}")


if __name__ == "__main__":
    main()
