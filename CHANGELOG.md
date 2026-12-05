# Changelog

## Unreleased

### Dependencies
- Raise the certifi and idna minimums to 2026.10.18 and 3.15 (transitive dependencies of Requests and other packages).
- Raise the Requests minimum from 2.31.0 to 2.33.1, incorporating fixes through that release (Dependabot #30).
- Raise the Ontodocs minimum from 1.2.0 to 1.2.2 (Dependabot #31).
- Keep the existing Django compatibility range and other dependency constraints unchanged; the Django major upgrade is not part of this batch.
- Raise the documentation workflow and local setup to Python 3.12, and raise the Django minimum from 3.2 to 6.1.3 (Dependabot #39; this is a security update). Django 6.1 requires Python 3.12.
- Raise the Ontospy, RDFLib, Robot Framework, and Requests minimums to the versions already resolved by a fresh install (Dependabot #42, #29, #40, #41).
- Bump actions/checkout and actions/setup-python from v6 to v7, keeping the repository's major-tag pin style (Dependabot #33, #34).
