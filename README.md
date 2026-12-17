# CAC Ontology documentation

This is the source for [cacontology.projectvic.org](https://cacontology.projectvic.org). The reference is built from [CAC Ontology v3.2.0](https://github.com/Project-VIC-International/CAC-Ontology/releases/tag/v3.2.0). Each build uses 103 pinned Turtle modules. No case examples are needed.

## Browse the reference

Search the [entity catalog](https://cacontology.projectvic.org/entities-az.html) for a label or IRI. A namespace page such as [Hotlines](https://cacontology.projectvic.org/hotlines/) also accepts fragments such as `#nextStep`. The linked document includes the term's definition, assertions, and references. Without JavaScript, follow the term links in the namespace index.

The site publishes `entities.jsonl`, `cacontology.ttl`, `cacontology.ttl.gz`, `sitemap.xml`, `robots.txt`, `llms.txt` and `build-manifest.json`. Version IRIs for 3.2.0 and 3.1.0 resolve to a directory with a landing page and `index.ttl` containing the original module bytes. The merged download contains only 3.2.0. Historical shape notices preserve old links without including those terms in the current catalog.

## Reproduce a release

Use a clean checkout, Git and a fresh environment with **stable Python 3.13 or 3.14**. Run the following commands from this repository's root. CI uses the latest patch of both interpreters. The dependency audit needs PyPI connectivity and fails closed if support status, versions, advisories or wheel hashes cannot be checked.

```sh
python scripts/audit_dependencies.py
python -m pip install --only-binary=:all: --require-hashes -r bootstrap.txt
python -m pip install --only-binary=:all: --require-hashes -r requirements.txt
python -m pip check
python -m unittest discover -s tests -v
```

The tests use temporary local fixtures. For a full build, check out just the ontology trees. No GitHub credentials are needed for these public reads.

```sh
git clone --filter=blob:none --no-checkout --depth 1 --branch v3.2.0 https://github.com/Project-VIC-International/CAC-Ontology.git ontology-repo
git -C ontology-repo sparse-checkout set --no-cone /ontology/
git -C ontology-repo checkout --detach 9040e533a270878464416b319623297dccfc846d
git clone --filter=blob:none --no-checkout --depth 1 --branch v3.1.0 https://github.com/Project-VIC-International/CAC-Ontology.git previous-release
git -C previous-release sparse-checkout set --no-cone /ontology/
git -C previous-release checkout --detach 93de063951b758dd68a27611638c177fcf910eab
python scripts/generate_docs.py --source ontology-repo --previous previous-release
python -m http.server 8000 --bind 127.0.0.1 --directory docs
```

Open [the local site](http://127.0.0.1:8000/). Use `--output` with a new folder for a separate build. A local run without `--previous` omits historical documents and notices. Keep both inputs for publication.

## Review and publication

1. For the next release, verify the tag and commit. Generate a candidate inventory with `python scripts/inputs.py ontology-repo 3.2.0`, substituting the new version. Compare every change before updating [ontology.lock.json](ontology.lock.json) and the exact source commits in the [build action](.github/actions/build/action.yml). Review namespace filenames, removed declarations and prior version IRIs.
2. Review updates to the two lock files against PyPI and package support policies. The audit requires the latest active stable distribution, a matching unwithdrawn wheel and no open PyPI advisories. Investigate any failure before updating hashes. Review the upstream release and full commit ID for each GitHub Action.
3. [CI](.github/workflows/deploy_docs.yml) runs on PRs, pushes to this repository's main branch, manual dispatch and weekly verification. Ontology repository pushes do not trigger deployment. A new release requires updating the lock in a PR.
4. Both interpreters build the complete site. The checks reject invalid inputs, broken links, wrong or missing term documents, incomplete namespace maps and catalog drift. The two builds must agree on the full output digest except for the interpreter-specific manifest. See the manifest for generator and ontology commits, input SHA-256 values, versions and validation counts.
5. Only a main push or manual run on current main can publish. The publication job rebuilds the validated source and checks its digest before replacing the single generated `gh-pages` snapshot. The workflow checks the custom domain and the live manifest. To roll back, revert the source change through review and rebuild from main.

## Storage

Validation keeps its output on the temporary runner. There is no full-site debug upload, package cache, release attachment or daily rebuild. GitHub Pages uses the current `gh-pages` tree and its own short-lived deployment artifact. Keep that infrastructure intact. Legacy Actions archives named `docs` from completed deployments are redundant and can expire or be removed separately after review.

The source vocabulary and license are maintained in [CAC-Ontology](https://github.com/Project-VIC-International/CAC-Ontology).
