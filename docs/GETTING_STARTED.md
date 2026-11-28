# Getting started with CSV Analysis Agent

## Run locally in offline mode

1. **Install.** With Git, Python 3.12, and uv installed, run these commands in a terminal. If you already have the repository, run the last command from its folder. [Install uv](https://docs.astral.sh/uv/getting-started/installation/)

   ```sh
   git clone https://github.com/nadirshahbazov/csv-analysis-agent.git
   cd csv-analysis-agent
   uv sync --frozen --no-dev
   ```

2. **Start the server.** Run the following command from the same folder. Wait for the terminal to show `Uvicorn running on http://127.0.0.1:8000`. Keep it open while you use the app. Press **Ctrl+C** when finished.

   ```sh
   uv run --frozen --no-dev csv-agent serve
   ```

3. **Use the app.** Copy `http://127.0.0.1:8000` into a browser on the computer
   running the server. If you started it on a remote machine, use a browser
   there or run the setup on your computer. The page shows **CSV Analysis Agent**
   in **Offline rules** mode, which requires no API key. Select **Load example**,
   choose **Chart the total amount by region** under **Sample questions**, then
   select **Run analysis**. The chart and table show **AZ 100.00** and **DE 70.00**.
   Open **Operation trace and evidence** to see how the totals were calculated.

### If the page does not open

Check the address in the startup terminal. Add `/healthz` to that address to
check the connection. The running app returns `{"status":"ok"}`. If startup
reports that port 8000 is in use, run the command below and open
`http://127.0.0.1:8010` after it starts.

```sh
uv run --frozen --no-dev csv-agent serve --port 8010
```

For example, run CSV Analysis Agent on 8000, Requirements-to-Tasks Agent on
8001, and SQL Code Review Agent on 8002 if those ports are free.

## Try the CLI demo

For a command-line demonstration, run this from the repository folder. The demo writes local files and exits.

```sh
uv run --frozen --no-dev csv-agent demo --output-dir ./artifacts/demo
```

## Deutsches Beispiel

Wähle in der App **Load example** und stelle die Frage `Summe von amount nach region`. Klicke auf **Run analysis**, um die Summen **AZ 100.00** und **DE 70.00** zu sehen. Weitere Fragen sind `Wie viele Zeilen?` und `Zeige Zeilen mit status = pending`.

```sh
uv run --frozen --no-dev csv-agent ask examples/sales.csv --schema examples/sales.schema.json \
  --question "Summe von amount nach region" --mode demo --format json
```

Beim Import eigener CSV-Dateien bleiben Spalten zunächst Text. Wähle im Bereich **Review schema** die Datentypen, das Dezimaltrennzeichen und das Datumsformat. Die unterstützten Dateigrenzen stehen im Abschnitt [Supported inputs and limits](#supported-inputs-and-limits).

## CLI and HTTP

```sh
uv run csv-agent profile examples/sales.csv --schema examples/sales.schema.json
uv run csv-agent ask examples/sales.csv --schema examples/sales.schema.json \
  --question "What is the total amount by region?" --mode demo --format json
uv run csv-agent evaluate --suite evals/cases.json --output ./artifacts/evaluation.json
```

Run `uv run csv-agent --help` for commands and `--help` on a subcommand for
its options. Add `/docs` to the running server address for its OpenAPI
documentation.

CLI exits with 0 on success, 1 for a failed evaluation or unexpected error,
2 for invalid input, 3 for an unsupported question or clarification, and 4 for
a provider failure. JSON mode sends parseable JSON to standard output.

## Docker

```sh
docker compose up --build
```

Compose publishes the app on loopback port 8000 of the Docker host. Use a
different host port when the Python server or another app already uses 8000.
Pass `--port` to the Python CLI or set `HOST_PORT` for Compose. Open
`http://127.0.0.1:8000` on the Docker host once Compose reports startup,
adjusting the port if needed.

## Live AI

Configure `LLM_PROVIDER=openai_compatible`, `LLM_BASE_URL`, `LLM_MODEL` and,
when required, `LLM_API_KEY` in the server process environment. Choose a model
supported by your provider. Keep the key out of browser forms. See
[provider setup and verification](PROVIDERS.md).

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
browser dependencies are missing. See [contributing](../CONTRIBUTING.md) for the
container smoke command.

[Tool contract](TOOLS.md) · [Evaluation](EVALUATION.md) · [Specification](IMPLEMENTATION_SPEC.md) · [Demo script](PORTFOLIO.md) · [Back to the project](../README.md)
