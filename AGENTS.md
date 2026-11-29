# AGENTS.md

Guidance for coding agents working in this repository.

`python-steronix` is the component `ha-lib` of the gate-control workflow
(FEAT-025): an async client of the integrations API, consumed by the Home
Assistant integration in `gate-control-dev/ha`. Specs and decisions live in
the `architecture` repository (`features/FEAT-025-home-assistant-integration/`).

## Commands

```bash
uv sync                                   # environment
uv run pytest                             # tests, with coverage
uv run ruff check . && uv run mypy src    # lint (as components.yaml names it)
uv run ruff format --check .
uv build                                  # sdist and wheel
```

## Rules

- **The contract** is `contract/openapi.<version>.yaml`, a copy of the
  `integrations-v<version>` tag of `gate-control-dev/api`. Never edit it; a
  new version is a new file, and `const.API_VERSION` and the contract tests
  follow it.
- **Never retry an open** on the library's own, and never follow a redirect.
- **HTTPS only**: `check_base_url` refuses anything else. Tests run a real
  HTTPS server (trustme); do not add a way around the check.
- **Never log or print the token**, and keep it out of `repr` and errors.
- Public API changes go into `CHANGELOG.md` and the README.
- Releases: bump `__version__` in `src/steronix/__init__.py`, tag `v<version>`,
  publish a GitHub release; `release.yml` builds and uploads to PyPI through
  trusted publishing.
