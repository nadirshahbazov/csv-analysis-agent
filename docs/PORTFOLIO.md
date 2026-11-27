# Project demonstration

CSV Analysis Agent imports one CSV, answers supported analytical questions, and links each computed fact to the operation and rows that support it. It runs on your computer in a browser or from the command line.

See [architecture](ARCHITECTURE.md) for the validation boundaries and
[evaluation](EVALUATION.md) for the measured fixture results.

## Two-minute walkthrough

Load the sales sample, point out the typed schema and three missing cells, then ask for
regional totals. Open the trace to show the grouped sum and one excluded amount.
Ask for the chart and download JSON and PNG. Delete the dataset and show the cleared view.

The sample runs with `csv-agent serve` and the default offline configuration.
