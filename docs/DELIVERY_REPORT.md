# Delivery report

Version `v0.1.0`. Verified application code commit `13b16953cf3a5c1494560507ab79d119e25836b1`.
See [evaluation](EVALUATION.md) for the fixture methodology and specific results.

| Requirement | Workflow | Implementation under `src/csv_analysis_agent/` | Verification | Observed result |
| --- | --- | --- | --- | --- |
| B C01–C24 | Import options, data types, quality and exact computation | `ingestion.py, tools.py, planner.py` | C01–C24 and unit cases | Passed |
| B C25–C28 | Charts, spreadsheet exports and inert untrusted text | `tools.py, exports.py, static/app.js` | C25–C28 and Chromium evidence | Passed |
| B C29–C31 | Graph validation, bounded model errors and tool controls | `schemas.py, agent.py, provider.py` | C29–C31 and controlled transport tests | Passed |
| B C32 | Dataset ownership, CSRF, expiry and cascading deletion | `storage.py, app.py, web.py` | C32 and API/Chromium tests | Passed |
| B §8 held-out | Supported English/German planning, unsupported and ambiguous questions | `planner.py` | 12 additional questions | Passed |
| A §§4, 7–8 | Reproducible distribution and ordinary quality checks | `pyproject.toml`, `uv.lock`, `.github/workflows/ci.yml` | Frozen dependencies, Ruff, pytest, sdist/wheel and fresh wheel install | Passed |
| A §§5, 7 | Real provider adapter and response validation | `provider.py` | Controlled compatible HTTP responses and errors | Passed with simulated transport |
| A §§4, 10 | Local container packaging | `Dockerfile`, `compose.yaml`, `scripts/container-smoke.sh` | Nonroot startup, health, domain API, demo and shutdown | Passed |
| A §§9–10 | Public repository and versioned release | GitHub | Creation, push, public clone, Actions and release publication | See the [repository](https://github.com/nadirshahbazov/csv-analysis-agent), [workflow](https://github.com/nadirshahbazov/csv-analysis-agent/actions/workflows/ci.yml) and [release](https://github.com/nadirshahbazov/csv-analysis-agent/releases/tag/v0.1.0). |

## Observed checks

- Offline core: passed with synthetic data.
- Pytest: 80 of 80 passed, including 3 Chromium workflows. Browser tests used real Chromium against a locally running server.
- Evaluation: 32 of 32 required deterministic/negative cases and 12 of 12 held-out planning cases. Recorded results apply to the supported fixture scope.
- Ruff lint and formatting: passed.
- Distribution: built a wheel and source distribution. Installed the wheel into a clean
  virtual environment outside the checkout and exercised its demo, a fresh input,
  health endpoint, packaged browser assets and OpenAPI schema.
- Clean source checkout: Passed in a fresh clone of the local Git repository. Public-clone evidence is recorded in the release notes.
- Docker: Passed. The Docker build used a trusted CA supplied as a BuildKit
  secret because this environment's HTTPS proxy uses an additional trust root.
- Live provider: not run — no authorized provider available.
- GitHub Actions: See the [CI run history](https://github.com/nadirshahbazov/csv-analysis-agent/actions/workflows/ci.yml) for commit-level results.
- Secret review: Gitleaks and inspection of tracked paths. Synthetic examples and
  screenshots are the only application data included.

The local web server is intended for loopback use. See the
[implementation specification](IMPLEMENTATION_SPEC.md) for limits and
[provider documentation](PROVIDERS.md) for live data handling.
