# Analysis tools and question patterns

The tools share the [Plan schema](schemas/Plan.json). Each step refers to `dataset` or the identifier of an earlier step with a matching result kind. The whole graph is validated before the first tool invocation. Column names, metric identifiers, literal types and cardinality are checked by the same executor in both modes.

| Operation | Accepts | Returns |
|---|---|---|
| [Describe dataset](schemas/DescribeArgs.json) | Dataset or view, selected columns, preview limit | Schema, counts, nulls, numeric ranges and preview |
| [Filter rows](schemas/FilterArgs.json) | Dataset or view, up to ten conditions combined with `all` or `any` | Immutable matching row indices and a bounded preview |
| [Aggregate](schemas/AggregateArgs.json) | Dataset or view, up to three grouping keys and six metrics | Typed table and per-group denominator, missing and input counts |
| [Check quality](schemas/QualityArgs.json) | Dataset or view, explicit check names and optional keys | Affected counts and bounded original row references |
| [Make chart](schemas/ChartArgs.json) | Aggregate for bar/line, filtered numeric view for histogram | Generated PNG plus chart metadata and source evidence |

Typed filters use JSON integers and booleans, dot-decimal strings, ISO dates, and exact strings. `contains` is literal. Missing values match only explicit null checks, including when the operand is `ne` or `not_in`. Missing keys form a group. Sorts use ascending grouping keys as deterministic tie-breakers and put null values last in either direction.

Sums retain exact decimal scale and aggregate integer values with Python integers. Means exclude missing values and use six-place half-even rounding. All-null sums and means are null. Integer, decimal and boolean calculations use the typed view. Decimal values in JSON are strings, as indicated by the table's column types. The browser preserves the digits of integers outside JavaScript's safe range. Chart rendering uses a display-only numerical conversion and the associated table remains authoritative.

Quality row references start at one for data records, excluding the header and physically blank records. Full-row duplicate checks compare raw field strings. Key checks compare typed values and report incomplete key components separately. Failed type conversions leave the previous valid view in place and retain affected-row counts and bounded diagnostic samples until a successful schema revision. Filtered quality checks count every failed cell in the selected rows, even if its error sample was omitted.

## Offline question patterns

Replace column names and values with exact names and literals from the current dataset. Use the displayed case when two column names differ only by case. The grammar accepts common English and German variants.

| Work | Example |
|---|---|
| Count rows | `How many rows?` or `Wie viele Zeilen?` |
| Inspect columns | `Describe the dataset` |
| Find missing fields | `Show missing values` |
| Check duplicate records | `Check full-row duplicates` |
| Check duplicate identifiers | `Check duplicate keys by order_id` |
| Filter values | `Show rows where status = paid` |
| Filter null values | `Show rows where amount is missing` |
| Compute aggregates | `Mean amount`, `Sum units`, `Distinct customer` |
| Group aggregates | `Total amount by region` or `Summe von amount nach region` |
| Sort and limit groups | `Top 2 region by total amount` |
| Generate a bar chart | `Chart the total amount by region` |
| Generate a line chart | `Line chart total amount by date` |
| Generate a histogram | `Histogram of units` |

Filter suffixes can also follow aggregates, such as `Total amount where status = paid`. The API-compatible tool supports compound filters and memberships that the offline grammar does not parse. A question that the grammar cannot interpret returns a structured clarification or unsupported response.

## Download formats

Use `GET /api/v1/analyses/{id}/export?format=json|csv|md|png` within the owning session. An optional `item_id` selects the table or chart; the last result of that kind is the default. Browser downloads link each visible result to its own export. PNG is available for computed charts.

Spreadsheet CSV prefixes dangerous text headers and values with an apostrophe after checking leading whitespace and control characters, including full-width variants. Typed negative numbers are kept as numbers. Some spreadsheet import modes can undo prefixes, and formulas may remain hazardous if the prefixes are stripped. JSON retains the original result values, nulls, and type metadata.
