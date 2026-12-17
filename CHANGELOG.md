# Changelog

## CAC Ontology 3.2.0 documentation

- Pin 103 ontology and shape modules and keep 3.1.0 version document routes. Publish a source and validation manifest with each build.
- Resolve nested namespaces and all named CAC terms, including the two transitive Hotline properties. Verify 6,451 prior sitemap URLs and preserve all 269 former shape links.
- Provide a public OpenAPI description, topic and term JSON, source hashes, machine-readable relationships and local SPARQL examples.
- Explain definitions and checking rules in a reader-first interface with keyboard navigation, accessible search, source links and version landing pages.
- Generate static reference pages directly with RDFLib and local CSS and JavaScript. Remove the Ontospy, Ontodocs, Django, Requests and Robot Framework dependency chains.
- Require both Python 3.13 and 3.14, audited wheel locks and matching outputs. Stop on source, document, IRI and link errors before replacing a good deployment. Rehearse publication from the generated Git snapshot and verify the live version, agent lookups and historical files.
- Remove daily deployment and full-site debug uploads. Verify weekly and publish only from validated main builds.

## Before the 3.2.0 migration

### Dependencies
- Raise the certifi and idna minimums to 2026.10.18 and 3.15 (transitive dependencies of Requests and other packages).
- Raise the Requests minimum from 2.31.0 to 2.34.2 (first raised to 2.33.1 by Dependabot #30).
- Raise the Ontodocs minimum from 1.2.0 to 1.2.2 (Dependabot #31).
- Keep the existing Django compatibility range and other dependency constraints unchanged; the Django major upgrade is not part of this batch.
- Raise the documentation workflow and local setup to Python 3.12, and raise the Django minimum from 3.2 to 6.1.3 (Dependabot #39; this is a security update). Django 6.1 requires Python 3.12.
- Raise the Ontospy, RDFLib, Robot Framework, and Requests minimums to the versions already resolved by a fresh install (Dependabot #42, #29, #40, #41).
- Bump actions/checkout and actions/setup-python from v6 to v7, keeping the repository's major-tag pin style (Dependabot #33, #34).
