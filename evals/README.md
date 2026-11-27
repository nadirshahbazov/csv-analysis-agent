# CSV acceptance catalogue

Run the offline evaluation after the frozen development install.

```sh
uv run python evals/run.py --output artifacts/evaluation.json
```

The `expected` fields in [cases.json](cases.json) are independent assertions based on the synthetic inputs and the product specification. The evaluation runner reads them without regenerating values from the application. It returns exit status 1 if a check fails and writes a JSON report identifying each failed check.

C01–C32 exercise CSV parsing, exact arithmetic, missing and duplicate data, bounds, charts, safe export, plan validation, provider transport and local storage. C28 and C31 use HTTP mocks. Their outcomes describe controlled request construction and failure handling. P01–P12 separately test whether the offline question grammar maps held-out examples to the expected tools and results. Counts from these fixtures measure conformance to the stated cases.

Use [EVALUATION.md](../docs/EVALUATION.md) for observed release verification and coverage limits.
