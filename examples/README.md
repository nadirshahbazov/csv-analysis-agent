# CSV examples

All rows are synthetic. The files can be uploaded in the browser or passed to the CLI.

| File | What it demonstrates | Schema |
| --- | --- | --- |
| [sales.csv](sales.csv) | Eight sales records, exact decimal amounts, three missing cells and a formula-like text cell | [sales.schema.json](sales.schema.json) |
| [sales.de.csv](sales.de.csv) | Semicolon delimiter, decimal comma, thousands dot, German dates and leading-zero identifiers | [sales.de.schema.json](sales.de.schema.json) |
| [sales-demo.csv](sales-demo.csv) | Six hundred seeded records across four regions with deliberate missing cells and cancelled sales | [sales.schema.json](sales.schema.json) |

The app bundles the first dataset. Use **Load example** in the browser, or run the CLI against a local file.

```sh
uv run csv-agent ask examples/sales.csv --schema examples/sales.schema.json \
  --question "What is the total amount by region?" --mode demo --format json
```

The total for AZ is 100.00 across three records. The total for DE is 70.00 across five records. One DE record has a missing amount.

```sh
uv run csv-agent ask examples/sales.de.csv --schema examples/sales.de.schema.json \
  --question "Summe von amount nach region" --mode demo --format json
```

The locale-specific fixture has known totals of 0.25 for AT and 1,234.50 for DE. One DE record has a missing amount. The identifiers `0001`, `0002` and `0003` remain text. The `NA` note is literal text under the supplied schema.

See [questions.json](questions.json) for working English and German questions. The evaluation catalogue has separate planning questions. Regenerate the larger fixture with `uv run python examples/generate_demo.py`.
