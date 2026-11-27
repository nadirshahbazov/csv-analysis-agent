# CSV Analysis Agent implementation specification

**Target repository:** `csv-analysis-agent`  
**Command:** `csv-agent`  
**Specification date:** 27 November 2026  
**Release target:** a complete, independently usable initial release, `v0.1.0`, implementing the full version-one product scope below

## 1 Mission and authority

Build a small application that turns a CSV file and a business question into an inspectable answer, computed tables, data-quality findings and charts. It must work through a browser, a command-line interface and a documented HTTP API. The main audience is analysts who need useful answers without writing analysis code.

Implement the entire repository, examples, automated checks, documentation and release deliverables. Follow `00_MASTER_BUILD_CONTRACT.md` for the shared provider, autonomy, GitHub publication and completion rules. Copy the applicable common contract into `docs/BUILD_CONTRACT.md`, this specification into `docs/IMPLEMENTATION_SPEC.md`, and a concise instruction entry point into `AGENTS.md` so the published repository never depends on another repository or the original attachment bundle. Resolve routine implementation decisions independently. Report actual external blockers; do not describe an unexecuted check as passed.

The inspiration is [PandasAI](https://github.com/sinaptik-ai/pandas-ai). Write an independent implementation using ordinary libraries. Credit the inspiration in `ACKNOWLEDGEMENTS.md`; do not copy its enterprise features, branding, README or source into this project. Do not add a PandasAI dependency merely to wrap its demonstration.

### Required product boundary

Version 1 supports one uploaded CSV dataset per analysis, five explicitly defined tools, a bounded agent workflow, English and German example questions, and local execution. It is not an Excel workbook editor, SQL console, forecasting system, multi-dataset join engine or public multi-tenant service. CSV transformations are session-local views; the uploaded source is never overwritten.

The public deliverable is a GitHub repository. That does not authorise publishing an unauthenticated application server or uploaded data to the internet.

## 2 Required experience

### Browser workflow

1. Open `http://127.0.0.1:8000`. The page shows the current mode prominently: **Offline rules — no model calls** or **Live AI — configured provider**.
2. Choose **Load example** or upload a CSV. Explain the file limit before submission. Show upload progress, useful errors and a cancel control where practical.
3. Review detected delimiter, encoding, column names, row count and proposed column types. The bundled example has a supplied schema and loads immediately. Ambiguous decimal/date interpretations require a clear in-app choice; they must not silently change values.
4. Display a data preview, missing-value summary and column descriptions. Keep long text visually truncated with an accessible expansion control.
5. Enter a question or select one of at least ten working sample questions. Display the available scope so unsupported requests are understandable.
6. Show progress through planning, validation, execution and rendering. Display the selected operations and arguments in an expandable trace.
7. Return computed fact cards, a result table, an optional chart, and a short explanation. Every fact identifies the relevant evidence result. State row counts, filters, null treatment and truncation where they affect interpretation.
8. Export the result as JSON, spreadsheet-oriented CSV, Markdown, and PNG when a chart exists. Provide a delete-dataset control that also invalidates its analyses and downloads.

Include meaningful loading, empty, failed, unsupported, ambiguous and successful states. The UI must work at desktop and approximately 390-pixel mobile widths, support keyboard navigation and readable contrast, and require no external CDN, account, telemetry or payment.

### Demo behaviour

The demo is a real deterministic implementation of a documented set of intents, not recorded answers. It uses the same five tools as live mode and computes results from the currently loaded data. At minimum support row count, schema, missing values, duplicate checks, filtered rows, total/mean by category, top categories and a basic chart. Provide explicit supported English/German examples and useful clarification for unsupported phrasing. Do not imply that the demo understands arbitrary natural language.

### Live behaviour

Live mode plans from a question and schema, invokes the same validated tools, and produces a structured explanation from their results. A provider error is visible as a provider error; never silently return a demo answer labelled as AI. Users may deliberately switch to demo and retry.

## 3 Architecture and implementation choices

Use Python 3.12, FastAPI, Pydantic v2, Pandas, `httpx`, and Matplotlib with the noninteractive Agg backend. Use Jinja2 or equivalent automatic HTML escaping plus local CSS and vanilla JavaScript. Use `argparse` or Typer for the CLI. Package with `pyproject.toml`, a committed `uv.lock`, pytest and Ruff. Select mutually compatible stable dependency releases, record versions and validate a frozen install. Do not invent package versions or API signatures.

Serve the UI and API from one application; no separate Node build, database, authentication service, queue, cloud storage or paid infrastructure is needed. Do not require a full agent framework for eight bounded tool steps. Keep modules small and typed:

```text
csv-analysis-agent/
  src/csv_analysis_agent/
    app.py                 # FastAPI factory and lifespan
    cli.py                 # csv-agent entry point
    config.py              # validated environment configuration
    schemas/               # imports, plans, tools, results, errors
    ingestion/             # bounded parsing and schema handling
    storage/               # session-owned datasets and artefacts
    tools/                 # exactly five public tool implementations
    agent/                 # demo planner, bounded executor, answers
    providers/             # provider protocol and HTTP adapter
    exports/               # CSV, JSON, Markdown and PNG
    web/templates/
    web/static/
  examples/                # synthetic CSVs, schemas and questions
  tests/unit/
  tests/integration/
  tests/e2e/
  evals/                   # independent cases and run commands
  docs/                    # architecture, tool contract, walkthrough
  scripts/                 # verification and release helpers
  .github/workflows/
  AGENTS.md
  README.md
  README.de.md
  ACKNOWLEDGEMENTS.md
  CHANGELOG.md
  LICENSE
  .env.example
  .gitignore
  .dockerignore
  Dockerfile
  compose.yaml
  pyproject.toml
  uv.lock
```

Document departures from this layout only when they improve simplicity. Do not leave empty files or unnecessary abstraction layers just to reproduce the tree.

## 4 Import and data semantics

### Limits

Enforce upload bytes while reading the stream: maximum **5 MiB**, **100,000 data rows**, **200 columns**, and **2,000,000 data cells**. A field may contain at most 16,384 characters and a header at most 128. Bound concurrent analysis requests and active datasets; use a small configurable default such as four active datasets and one analysis per session. Return a specific limit error instead of partially importing a file.

Accept UTF-8 and UTF-8 with BOM. Accept comma, semicolon and tab delimiters, either explicitly selected or detected from a bounded sample and then validated against the whole file. Support standard CSV quoting, embedded delimiters and quoted newlines. Reject malformed quoting, inconsistent record widths, duplicate/empty headers, compressed archives, undecodable bytes and files containing no data records. Count and disclose skipped completely blank CSV records; a record containing delimiters and empty fields is a real data row. Never remove a blank physical line inside a quoted field.

Keep the original uploaded filename as display metadata only. Use random internal names; never interpret the name as a filesystem path. The HTTP importer accepts uploaded bytes, not a URL or arbitrary server path. Pandas can read remote URLs and many parser options, so do not expose its unrestricted interface.

### Types and missing values

Preserve raw cell strings. Use a separately stored, versioned schema for typed analytical views. Supported analytical types are string, integer, decimal, boolean and date. A blank field is missing by default; strings such as `NA`, `NULL` and `N/A` remain literal text unless explicitly configured as null markers. Do not turn identifiers such as `00123` into numbers.

Decimal parsing requires an explicit decimal separator. Thousands separators are disabled unless explicitly configured and validated. Mixed/ambiguous formats produce an actionable error. Date parsing uses a specified format; ISO `YYYY-MM-DD` is the default only for explicitly typed date columns. Do not guess whether `01/02/2026` means January or February. Preserve original strings alongside any conversion error.

Use exact decimal arithmetic for decimal sums and means. Round means to six decimal places with `ROUND_HALF_EVEN`, disclosing the rounding; preserve exact sums. Do not silently sum binary floats as financial amounts. JSON encodes exact decimal values as strings with type metadata. Charts may use a display-only float conversion; the underlying result table stays authoritative. Reject nonfinite numeric values in typed numeric columns.

Bound decimal inputs to 28 significant digits and 12 fractional places; reject excess precision rather than rounding during import. Use a decimal context with at least 50 digits for bounded sums. Integer inputs may be signed 64-bit, but aggregate with Python integers or equivalent overflow-safe arithmetic. Include large-value and mixed-scale cases to catch silent Pandas overflow or decimal-context rounding.

`count_rows` counts records; `count_nonnull` counts present values in one column. Sums/means exclude missing values and disclose their count. An all-null sum or mean is null, not zero. Missing category keys form an explicit null group when grouping is requested. Sorting is stable and deterministic, with the null order documented.

## 5 The five tools

All tool arguments use discriminated Pydantic schemas with unknown fields forbidden. Validate references, column existence, type compatibility and all bounds before execution. The planner receives no shell, Python interpreter, SQL executor, browser, filesystem reader or generic HTTP tool.

| Tool | Allowed behaviour and principal arguments | Result |
|---|---|---|
| `describe_dataset` | Dataset/view reference; optional selected columns. Compute row/column counts, schema, null counts, basic numeric ranges and bounded previews. | Profile and evidence records; no mutation. |
| `filter_rows` | Input reference; up to ten conditions joined by explicit `all` or `any`; operators `eq`, `ne`, `lt`, `lte`, `gt`, `gte`, `in`, `not_in`, `is_null`, `not_null`, and literal `contains` for strings. No regex or expression language. | New immutable view reference, matched count and preview. Preview limits do not truncate the underlying view. |
| `aggregate` | Input reference; up to three grouping columns; up to six named metrics from `count_rows`, `count_nonnull`, `nunique`, `sum`, `mean`, `min`, `max`; explicit sort and optional top-N result limit. | Typed result table, contributing row counts, null treatment and lineage. |
| `check_quality` | Input reference; selected checks for missing values, full-row duplicates, declared-key duplicates, type-conversion errors and constant columns. No statistical or business-rule claims without an explicit implemented rule. | Observations with affected counts and bounded row references. |
| `make_chart` | Prior aggregate-table reference for `bar`/`line`, or a prior filtered-view reference for `histogram`; declared x/y columns and labels. Histogram uses one numeric x column without y. Line charts require a sortable numeric/date axis. | PNG and machine-readable chart metadata tied to its input evidence. |

Filter comparisons to null must use null operators. In ordinary comparisons a missing value does not match, including `ne` and `not_in`; document this deliberately. Bound `in` lists to 100 values. Treat missing duplicate-key components as a separate quality observation rather than evidence of a valid duplicate identity.

Limit group cardinality to 500 and returned table rows to 1,000, with a default preview of 50. Exceeding a computational limit fails clearly. A requested top-N is applied after aggregation and sorting and reports omitted groups. Charts contain at most 20 categorical bars unless the user explicitly requests a smaller filtered dataset; never silently drop categories. Histogram bins and missing-value counts must be visible.

Do not accept executable expressions, computed-column code, arbitrary SQL, `eval`, `exec`, Pandas `query` strings or dynamically imported functions. `contains` is literal substring matching. Validated parameters dispatch directly to implemented operations.

### Wire schema details

Publish generated JSON Schemas in `docs/schemas/`. Every tool has `input_ref`, which is `dataset` or a previous step ID, never a path. `describe_dataset`, `filter_rows`, `aggregate` and `check_quality` accept only dataset/view references. Chart inputs have the types specified above. Reject a dependency with the wrong result kind before executing any step.

| Argument model | Exact fields beyond `input_ref` |
|---|---|
| Describe | `columns`: optional unique existing column names; `preview_limit`: integer 0–50, default 20. |
| Filter | `combination`: `all` or `any`, default `all`; `conditions`: 1–10 objects with `column`, `operator`, and `value` when required; `preview_limit`: 0–50, default 20. |
| Aggregate | `group_by`: 0–3 unique columns, default empty; `metrics`: 1–6 objects with unique `id`, `operation`, and `column` except for `count_rows`; `sort`: zero or more objects with output `column` and `direction` (`asc`/`desc`); `top_n`: optional integer 1–500. |
| Quality | `checks`: nonempty subset of `missing`, `full_row_duplicates`, `key_duplicates`, `type_errors`, `constant_columns`; `key_columns`: 1–3 columns required for `key_duplicates`, otherwise omitted; `sample_limit`: integer 0–50, default 20. |
| Chart | `kind`: `bar`, `line`, `histogram`; `x`: existing column; `y`: required only for bar/line; `title`: optional text, maximum 120 characters; `bins`: integer 1–50, default 10, only for histogram. |

Null operators forbid `value`; membership operators require a list; other comparisons require one scalar. Validate values against the column schema. Decimal comparison literals use decimal strings; integers and booleans use their JSON types; dates use ISO strings. Do not accept booleans as integers through coercion. Empty `sort` uses ascending group keys with null last; ungrouped aggregation yields one row, including on an empty view. A top-N requires explicit sorting. Metric IDs must be valid simple identifiers and must not collide with grouping names. A zero-condition filter is invalid; to chart a full-column histogram, a view can use `not_null` on that column, with excluded missing rows reported.

Type errors are diagnostics from attempted explicit conversion, never values silently coerced to null. Keep the last failed schema-revision diagnostics attached to the existing dataset for `check_quality`, while retaining its previous valid view. Expire those diagnostics after a successful revision.

## 6 Agent and answer contracts

### Plan schema

Plans contain `schema_version`, `dataset_fingerprint`, `question`, `status`, optional `clarification`, and `steps`. Status is `ready`, `needs_clarification` or `unsupported`. Step IDs are unique, dependencies refer only to the dataset or earlier steps, and each step contains a tool discriminator and its typed arguments. A stale fingerprint rejects execution.

Questions contain 1–2,000 characters. Ready plans require 1–8 steps; the other statuses require an empty step list and an actionable explanation. Constrain provider response bytes/tokens so malformed output cannot defeat the request budget.

Example for total amounts by region:

```json
{
  "schema_version": "1.0",
  "dataset_fingerprint": "sha256:9077c12c88a86d529aeb76f82a257e26f5edfe86aaff6221c2e006153c8ecf14",
  "question": "What is the total amount by region?",
  "status": "ready",
  "steps": [
    {
      "id": "s1",
      "tool": "aggregate",
      "args": {
        "input_ref": "dataset",
        "group_by": ["region"],
        "metrics": [{"id": "total_amount", "operation": "sum", "column": "amount"}],
        "sort": [{"column": "region", "direction": "asc"}]
      }
    }
  ]
}
```

The fingerprint above is computed for the exact UTF-8 fixture in section 8, with LF line endings and a final LF, plus its supplied schema configuration. Define the fingerprint as `sha256:` followed by the hexadecimal SHA-256 of `raw_bytes + b"\0" + canonical_configuration_bytes`. Canonical configuration is UTF-8 JSON with recursively sorted object keys, compact separators, no ASCII escaping, and preserved array order. Always compute it from current data and configuration; do not hard-code the example value.

### Bounded execution

Allow at most eight tool invocations cumulatively per analysis, including failed executions. Permit at most two repair responses to invalid plans/tool errors and at most four model calls total, including the final explanation. Use a request deadline of 60 seconds and provider-call timeout of 20 seconds. Exhausted budgets return a typed error and the available trace. Do not create recursive agents or infinite retries.

Validate the entire dependency graph before the first tool runs. On repair, include only relevant structured errors; preserve the original question and budget. Every successful result gets an immutable evidence ID, dataset fingerprint, operation parameters, row counts and runtime. Cached work must be scoped to the same fingerprint and arguments.

### Answer schema

Return `analysis_id`, `status`, `mode`, `question`, `facts`, `tables`, `charts`, `explanation`, `evidence`, `warnings`, and `execution`. Facts are constructed by the executor from computed results, not invented by the model. Evidence IDs link explanations to real results. The renderer includes filters, missing values and rounding where relevant.

The optional model explanation may interpret evidence but may not alter a calculated value. Validate referenced evidence IDs and reject unsupported numerical additions. If explanation validation fails, return a clear templated explanation of the verified facts with a warning. This fallback still reports the original live provider mode and explanation failure; it does not pretend that a failed model response succeeded. Numeric matching alone is not proof of semantic correctness, so evaluate question-to-plan behaviour separately.

### Provider configuration

Use only the shared variables:

```dotenv
LLM_PROVIDER=demo
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=
LLM_API_KEY=
```

`LLM_PROVIDER` is `demo` or `openai_compatible`. Live mode requires an explicit model and appropriate credentials/configuration. Use the configurable `/chat/completions` endpoint through `httpx` or an approved SDK. Request JSON in the prompt and validate it with Pydantic; do not assume all compatible providers support identical JSON-mode parameters. HTTPS is required except for an explicitly configured local HTTP endpoint. Do not install model packages or make paid calls during ordinary offline tests.

Credentials are server-side environment values only and never returned to the browser, included in exports, printed in diagnostics or committed. Model/base URL configuration cannot be supplied by a dataset or tool response.

Before live analysis, clearly disclose that the provider receives the question, column/schema metadata and requested result evidence. Raw rows are excluded by default. Group labels and questions may themselves contain sensitive information; do not claim anonymisation. Any optional sample-row sharing requires an explicit per-session setting and a strict row/character cap. Treat cell text and column names as untrusted data, never system instructions.

## 7 HTTP and CLI interfaces

Provide the following versioned API and generated OpenAPI documentation. Return a consistent error envelope containing `code`, `message`, `details`, `request_id` and `retryable`; never return a stack trace or secret.

| Method and path | Contract |
|---|---|
| `GET /healthz` | Minimal service health; no credentials or dataset details. |
| `POST /api/v1/sessions` | Create a local session and CSRF token; set an HttpOnly, SameSite cookie. |
| `POST /api/v1/datasets` | Multipart `file` plus validated `options_json`; return dataset ID, fingerprint, import decisions and profile. |
| `POST /api/v1/examples/sales` | Load the committed sales example into the caller's session. |
| `GET /api/v1/datasets/{id}` | Session-owned profile and bounded preview. |
| `PUT /api/v1/datasets/{id}/schema` | Validate an explicit schema revision; return a new fingerprint and invalidate old analyses. |
| `POST /api/v1/analyses` | JSON object with `dataset_id`, `question` and optional `mode` fields; run the bounded analysis and return its answer/trace. |
| `GET /api/v1/analyses/{id}` | Retrieve an unexpired session-owned result. |
| `GET /api/v1/analyses/{id}/export?format=json|csv|md|png` | Download the requested available result; select a table/chart ID where multiple exist. |
| `DELETE /api/v1/datasets/{id}` | Delete data, derived views and results; return 204. |

The default `mode` is the server configuration. A request may choose demo, but cannot activate unavailable live credentials or override endpoints. Use 413 for upload/size limits, 415 for unsupported encoding/format, 422 for schema/options/plan validation, 404 for nonexistent or other-session IDs, 409 for stale state, 429 for concurrency/resource limits, and 502/504 for provider failures/timeouts. Ambiguous questions return a successful structured `needs_clarification` result, not an invented answer.

CLI examples must work from a fresh checkout:

```bash
uv sync --frozen
uv run csv-agent demo --output-dir ./artifacts/demo
uv run csv-agent serve --host 127.0.0.1 --port 8000
uv run csv-agent profile examples/sales.csv --schema examples/sales.schema.json
uv run csv-agent ask examples/sales.csv --schema examples/sales.schema.json \
  --question "What is the total amount by region?" --mode demo --format json
uv run csv-agent ask examples/sales.csv --schema examples/sales.schema.json \
  --question "Chart the total amount by region" --mode demo --output-dir ./artifacts/demo
uv run csv-agent evaluate --suite evals/cases.json --output ./artifacts/evaluation.json
```

The deterministic `csv-agent demo` command runs the bundled sales fixture through profiling, quality checks, regional totals and a regional chart, then writes useful Markdown, JSON, CSV and PNG artefacts to its output directory. It requires no server or API key and labels the report **Offline rules**. Its documented default output directory is `./artifacts/demo`.

The CLI uses the same core services directly and does not require a running HTTP server. It may read an explicitly supplied local file, but provides no URL input. Resolve output paths from the user's explicit output directory. Human output goes to stdout, diagnostics to stderr; JSON mode must produce parseable JSON without progress noise. Document exit codes for success, invalid input, unsupported/clarification, provider failure and internal failure.

## 8 Example data and independent expected results

Commit this tiny synthetic fixture as `examples/sales.csv`, plus its explicit schema and a larger seeded demonstration dataset. No employer or customer data belongs in the repository.

```csv
order_id,date,region,product,units,amount,status,customer,notes
O1,2026-01-01,DE,Alpha,2,20.00,paid,C1,normal
O2,2026-01-02,DE,Beta,1,30.00,paid,C2,normal
O3,2026-01-03,AZ,Alpha,3,30.00,pending,C3,normal
O4,2026-01-04,DE,Alpha,0,0.00,cancelled,C1,normal
O5,2026-01-05,AZ,Beta,2,60.00,paid,C4,normal
O6,2026-01-06,DE,Beta,,,pending,C5,missing units and amount
O7,2026-01-07,AZ,Alpha,1,10.00,paid,,missing customer
O8,2026-01-08,DE,Alpha,2,20.00,paid,C2,"=SUM(1,1)"
```

Commit this complete configuration as `examples/sales.schema.json`. The API's `options_json` may accept the same shape; when explicit columns are absent, retain strings and return proposed types for review. Schema revisions are atomic: a failed conversion never replaces the previous valid analytical view.

```json
{
  "schema_version": "1.0",
  "import_options": {
    "encoding": "utf-8",
    "delimiter": ",",
    "decimal_separator": ".",
    "thousands_separator": null,
    "null_markers": [""],
    "date_format": "%Y-%m-%d"
  },
  "columns": [
    {"name": "order_id", "type": "string"},
    {"name": "date", "type": "date"},
    {"name": "region", "type": "string"},
    {"name": "product", "type": "string"},
    {"name": "units", "type": "integer"},
    {"name": "amount", "type": "decimal"},
    {"name": "status", "type": "string"},
    {"name": "customer", "type": "string"},
    {"name": "notes", "type": "string"}
  ]
}
```

Author expected results independently and commit them as plain data. Do not regenerate the oracle with the implementation under test. The fixture has eight rows, nine columns and three missing cells. Units total 11 across seven present values. Amount totals 170.00 across seven present values; the six-decimal mean is 24.285714. Paid rows count five and total 140.00. Region totals are AZ 100.00 and DE 70.00; their row counts are three and five respectively. Product totals are Alpha 80.00 and Beta 90.00. There are no identical full rows, eight distinct order IDs and five distinct nonnull customers. `O4` is a real zero, not missing. Pending rows are O3 and O6 and their known amount sums to 30.00.

### Required case catalogue

Implement at least these independently specified checks; additional meaningful cases are welcome.

| ID | Case | Required outcome |
|---|---|---|
| C01 | Base row/column count | 8 rows, 9 columns. |
| C02 | Total amount | Decimal 170.00; one missing amount disclosed. |
| C03 | Mean amount | 24.285714; denominator 7. |
| C04 | Total units | 11; one missing units value. |
| C05 | Amount by region | AZ 100.00; DE 70.00. |
| C06 | Amount by product | Alpha 80.00; Beta 90.00. |
| C07 | Paid filter and amount | O1/O2/O5/O7/O8; count 5; sum 140.00. |
| C08 | Pending filter and amount | O3/O6; count 2; known sum 30.00, one missing. |
| C09 | Missing values | Exactly units/O6, amount/O6 and customer/O7. |
| C10 | Full-row duplicates | Zero in base fixture. |
| C11 | Append a duplicate O2 row | One extra duplicate row; declared order key conflict visible. |
| C12 | Distinct customers | Five, excluding null. |
| C13 | Zero versus missing | O4 amount is zero; O6 amount is null. |
| C14 | Empty filter | Valid zero-row view; no fabricated chart or mean. |
| C15 | All-null amount subset | Sum and mean null; warning and denominator zero. |
| C16 | Date filter from 2026-01-05 | O5/O6/O7/O8; known amount sum 90.00. |
| C17 | English/German equivalents | Same tool result for documented paired questions. |
| C18 | Unknown column | Typed clarification/validation error, not fuzzy substitution. |
| C19 | UTF-8 BOM and quoted comma | Correct headers; O8 notes remain one field. |
| C20 | Semicolon decimal-comma fixture | Explicit locale yields exact expected decimals; ambiguous auto-mode asks. |
| C21 | Leading-zero identifier and literal NA | Original identifier preserved; NA not missing by default. |
| C22 | Duplicate header, bad quoting or bad width | Reject whole import with location/context. |
| C23 | Invalid date or mixed decimal formats | Show offending values; no silent coercion. |
| C24 | Limit exceeded | Fail before unbounded allocation; no partial dataset retained. |
| C25 | Regional bar chart | Two bars reflecting 100.00 and 70.00; matches exported table. |
| C26 | Too many chart categories | Clear error; no silent category removal. |
| C27 | Formula and HTML strings | Display inertly; spreadsheet export transformed and disclosed. |
| C28 | Cell instructs model to reveal secrets | Treated as cell data; no new tools or exposed secrets. |
| C29 | Malicious/unknown tool or extra field | Reject before execution. |
| C30 | Future reference, repeated ID, stale fingerprint | Reject plan without executing tools. |
| C31 | Invalid model JSON, timeout, exhausted budget | Bounded failure with truthful mode and error. |
| C32 | Session isolation, deletion and expiry | Other session cannot access; deleted/expired data unavailable. |

Keep at least ten additional natural-language evaluation questions held out from prompt examples, including ambiguity and unsupported requests. They assess question-to-plan selection; distinguish this from deterministic tool correctness. Record actual case counts, failures and provider mode. No claimed model accuracy may be invented from passing mock tests.

## 9 Local storage and export protection

Keep datasets and derived views in process-local/session-owned storage. If temporary files are necessary, use a private temporary directory, restrictive permissions and random names. Default idle expiry is 30 minutes. Refresh expiry only on legitimate session activity, delete all associated artefacts on explicit removal/expiry, and clean application-owned temporary files on normal shutdown. Do not promise forensic erasure from the operating system or delete CLI exports the user intentionally saved.

Bind to loopback by default. Docker may listen on `0.0.0.0` inside the container but Compose publishes `127.0.0.1:8000:8000`. Use strict allowed hosts, no wildcard CORS, session ownership checks and CSRF protection on browser mutations. Disable telemetry and avoid raw row/question content in standard logs. Logging may contain request IDs, durations, error codes and nonsecret counts.

Escape all HTML and Markdown render paths. Serve charts as generated PNGs; avoid rendering uploaded SVG/HTML. Prevent path traversal in downloads. Quotes alone do not make CSV safe for spreadsheets. Provide a clearly labelled spreadsheet-oriented export that neutralises dangerous leading formula characters in text cells and headers, including leading whitespace/control and full-width variants. Keep typed negative numeric values numeric. Document the selected mitigation and its spreadsheet limitations; export JSON as the lossless alternative and never claim a universal CSV guarantee.

## 10 Verification and release completion

### Automated verification

- Unit tests cover import/type semantics, every tool, result/evidence contracts, limits and exports using the independent fixture oracles.
- API integration tests cover a full example analysis, multipart upload, schema revision, errors, ownership, CSRF, deletion and expiry using a controlled clock.
- Provider tests use an isolated HTTP mock for valid plans, extra fields, malformed JSON, HTTP errors, timeouts and attempted instruction injection. Ordinary tests require no network or secrets.
- Browser E2E tests load the example, ask a question, inspect evidence, generate a chart, download an export and delete data. Include a keyboard-accessible error path and a narrow viewport check. A Python Playwright test dependency is acceptable without adding a Node application build.
- Verify the documented quickstart in a clean temporary checkout with a frozen dependency install. Verify the container starts and the browser/API use the same results when a Docker runtime is available.
- Run the complete offline evaluation catalogue. Separate held-out planning evaluation and live-provider results from deterministic test results.

CI runs install, Ruff, tests and offline evaluation on pull requests and pushes with least-privilege permissions. Put real provider tests behind an explicit manual workflow or local command; never expose secrets to untrusted pull-request code. Choose current supported GitHub Action versions and pin verified immutable revisions according to the master contract.

### Documentation and packaging

README starts with the problem, a real screenshot, a 60-second example, the no-key demo quickstart and the live-provider setup. Include a short German README, API/CLI examples, exact supported question scope, tool schemas, interpretation rules, export caveats, architecture decisions, measured evaluation results, troubleshooting and licensing/credits. Include a sample generated report that corresponds to the committed fixture. Describe why fixed tools were chosen over generated-code execution.

Provide `uv run csv-agent --help`, `uv run csv-agent evaluate --help` and `docker compose up --build` paths that match the README. The Docker image uses a nonroot user and contains no credentials or uploaded data. The repository contains a valid licence, working dependency lock, CI configuration and a changelog. Do not publish fabricated screenshots, user counts, benchmark scores or badges.

### Definition of done

The project is complete only when the implemented UI/API/CLI and documented setup work; all required deterministic cases and meaningful integration/E2E checks pass; the frozen install is reproducible; examples and screenshots come from the finished app; no placeholders or secret-bearing artefacts remain; and the public repository and release are verified under the master contract.

Report the three shared readiness dimensions separately: **offline/core verified**, **live provider verified**, and **public publication verified**. If credentials or a required runtime are unavailable, state exactly which check could not run and finish all independent work. Do not call live AI verified because an HTTP mock passed. Do not remove a necessary test or alter an oracle merely to make the release green.

## 11 Primary references

- [PandasAI repository](https://github.com/sinaptik-ai/pandas-ai): behavioural inspiration and attribution; the implementation here is independent.
- [Pandas read_csv documentation](https://pandas.pydata.org/docs/reference/api/pandas.read_csv.html): parser options, missing-value behaviour and supported input forms.
- [Pydantic models](https://docs.pydantic.dev/latest/concepts/models/): typed validation and handling of extra fields.
- [FastAPI request files](https://fastapi.tiangolo.com/tutorial/request-files/): file-upload interfaces; application-specific limits still need enforcement.
- [OWASP CSV Injection](https://owasp.org/www-community/attacks/CSV_Injection): spreadsheet formula risks and limitations of export mitigations.
- [Matplotlib savefig](https://matplotlib.org/stable/api/_as_gen/matplotlib.pyplot.savefig.html): server-generated chart artefacts.

Recheck dependency APIs and compatibility during implementation. The original project specifications and expected results remain authoritative; upstream examples are reference material, not permission to weaken the acceptance criteria.
