# CSV Analysis Agent

Analyze a CSV and trace each result back to the operations and rows behind it.

![CSV Analysis Agent displaying a chart and table of regional totals from the synthetic sales sample](docs/screenshots/regional-totals.png)

*The sales sample returns totals of 100.00 for AZ and 70.00 for DE. The chart, result table, and export controls share the same analysis.*

## Inspect data quality

![Column profiles and a missing-value result in the CSV Analysis Agent](docs/screenshots/data-quality.png)

*The same eight-row sample has three missing cells. The column profile shows one missing value each in `units`, `amount`, and `customer`.*

[Setup guide](docs/GETTING_STARTED.md) · [Deutsch](README.de.md)

## About the analysis

**Offline rules** uses typed filters, counts, sums, and other deterministic operations without an API key. The result includes a trace and supports JSON, CSV, and Markdown exports, plus PNG for charts. An optional Live AI mode uses a configured provider.

[Tool contract](docs/TOOLS.md) · [Architecture](docs/ARCHITECTURE.md) · [Evaluation](docs/EVALUATION.md) · [Sample report](examples/sales-report.md) · [Delivery report](docs/DELIVERY_REPORT.md)

This independent MIT-licensed implementation draws inspiration from PandasAI. [Original project](https://github.com/sinaptik-ai/pandas-ai) · [Acknowledgements](ACKNOWLEDGEMENTS.md)
