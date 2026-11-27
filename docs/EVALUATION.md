# Evaluation

The offline evaluation uses independently specified fixtures and expected results.
Run it from a source checkout with Python 3.12 and the locked dependencies.

```sh
uv sync --frozen --group dev
uv run python evals/run.py
uv run csv-agent evaluate --suite evals/cases.json --output artifacts/evaluation.json
```

The runner writes individual case identifiers, expected outcomes, observed results,
modes and a summary to JSON. It exits nonzero when a required case fails.

| Set | Observed on 27 November 2026 |
| --- | --- |
| Analysis, import, security and negative-provider cases C01–C32 | 32 of 32 passed |
| Additional held-out offline planning questions | 12 of 12 passed |
| Real provider | Not run — no authorized provider available |

The eight order rows in [sales.csv](../examples/sales.csv) contribute exact regional
totals of AZ 100.00 and DE 70.00. The known total is 170.00, with one missing
amount excluded. The seven present amounts give a mean of 24.285714 under the
documented rounding rule. Labels were authored from the synthetic inputs and
specified semantics before comparison with the tool. Also included are
decimal-comma data, malformed CSV, input limits, large numerical values, invalid
plans, Excel formula prefixes and isolated mock provider failures.

Held-out questions assess whether the documented offline planner selects the
right operation or requests clarification. Transport tests exercise failure
paths without model credentials. These fixture outcomes measure deterministic
behavior within the supported scope. They provide no live semantic accuracy,
provider reliability or universal safety statistic.
