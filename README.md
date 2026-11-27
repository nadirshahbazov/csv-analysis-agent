# CSV Analysis Agent

CSV Analysis Agent imports one CSV, answers supported analytical questions, and links each computed fact to the operation and rows that support it. It runs on your computer in a browser or from the command line.

![CSV Analysis Agent showing the built-in example](docs/screenshots/workflow.png)

## Start in offline mode

Install Python 3.12 and [uv](https://docs.astral.sh/uv/), then run from this repository.

```sh
uv sync --frozen
uv run csv-agent serve --host 127.0.0.1 --port 8000
```

Open [the local application](http://127.0.0.1:8000). The default **Offline rules**
mode uses deterministic logic and requires no API key. **Live AI** is optional.

Select **Load example** and ask “What is the total amount by region?”
The eight-row synthetic sales file returns **AZ 100.00** and **DE 70.00**, with one
missing amount. Ask “Chart the total amount by region” for a PNG and inspect the
analysis trace before exporting the table. In German, try “Wie viele Zeilen gibt es?”

For a command-line demonstration that writes no data to the server:

```sh
uv run csv-agent demo --output-dir ./artifacts/demo
```

## CLI and HTTP

```sh
uv run csv-agent profile examples/sales.csv --schema examples/sales.schema.json
uv run csv-agent ask examples/sales.csv --schema examples/sales.schema.json \
  --question "What is the total amount by region?" --mode demo --format json
uv run csv-agent evaluate --suite evals/cases.json --output ./artifacts/evaluation.json
```

Run `uv run csv-agent --help` for commands and `--help` on a subcommand for
its options. The running app provides [local OpenAPI documentation](http://127.0.0.1:8000/docs)
and [health](http://127.0.0.1:8000/healthz).

CLI exits with 0 on success, 1 for a failed evaluation or unexpected error,
2 for invalid input, 3 for an unsupported question or clarification, and 4 for
a provider failure. JSON mode sends parseable JSON to standard output.

## Docker

```sh
docker compose up --build
```

Compose publishes to loopback on port 8000. If running all three portfolio
apps together, keep the CSV agent on 8000, use 8001 for requirements, and
8002 for SQL. Pass `--port` to the CLI or set `HOST_PORT` for Compose.

## Live AI

Configure `LLM_PROVIDER=openai_compatible`, `LLM_BASE_URL`, `LLM_MODEL` and,
when required, `LLM_API_KEY` in the server process environment. Choose a model
supported by your provider. Keep the key out of browser forms. See
[provider setup and verification](docs/PROVIDERS.md).

## Supported inputs and limits

Uploads are limited to 5 MiB, 100,000 data rows, 200 columns and 2,000,000 cells.
UTF-8 CSV may use commas, semicolons or tabs. Review type suggestions and specify
a schema for decimal or date analysis. Decimal sums are exact and means round
to six fractional places. JSON retains typed values and source evidence. Spreadsheet
CSV prefixes unsafe text cells, including headers, to reduce formula interpretation.

Offline planning recognizes documented English and German forms for counts, schema,
missing values, duplicates, literal filters, totals, means, grouped rankings and charts.
The planner asks for a supported phrasing when it cannot resolve an intent or column.

## Verification and design

```sh
uv sync --frozen --group dev
uv run playwright install chromium
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run python evals/run.py
uv build
```

On Linux, add `--with-deps` to the Playwright install command when system
browser dependencies are missing. See [contributing](CONTRIBUTING.md) for the
container smoke command.

[Architecture](docs/ARCHITECTURE.md) · [Evaluation](docs/EVALUATION.md) ·
[Delivery report](docs/DELIVERY_REPORT.md) · [Specification](docs/IMPLEMENTATION_SPEC.md) ·
[Demo script](docs/PORTFOLIO.md) · [German guide](README.de.md) · [Tool contract](docs/TOOLS.md) · [Sample report](examples/sales-report.md) · [Acknowledgements](ACKNOWLEDGEMENTS.md)

The independent MIT-licensed implementation draws inspiration from [PandasAI](https://github.com/sinaptik-ai/pandas-ai).
