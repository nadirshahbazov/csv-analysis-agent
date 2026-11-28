"""Offline question grammar. Unrecognized requests yield a usable clarification."""

import re

from pydantic import ValidationError

from .errors import AppError
from .ingestion import Dataset, convert, wire_value
from .schemas import Plan
from .tools import NUMERIC, validate_condition

SAMPLE_QUESTIONS = (
    "How many rows?",
    "Describe the dataset",
    "Show missing values",
    "Check full-row duplicates",
    "Check duplicate keys by order_id",
    "Show rows where status = paid",
    "What is the total amount by region?",
    "What is the mean amount by product?",
    "Top 2 region by total amount",
    "Chart the total amount by region",
    "Histogram of units",
    "Wie viele Zeilen?",
    "Summe von amount nach region",
    "Zeige Zeilen mit status = pending",
)

OPERATIONS = {
    "total": ("sum", "total"),
    "sum": ("sum", "total"),
    "summe": ("sum", "total"),
    "mean": ("mean", "average"),
    "average": ("mean", "average"),
    "durchschnitt": ("mean", "average"),
    "distinct": ("nunique", "distinct"),
    "minimum": ("min", "minimum"),
    "maximum": ("max", "maximum"),
    "count": ("count_nonnull", "present"),
    "anzahl": ("count_nonnull", "present"),
}
OPERATORS = {"=": "eq", "!=": "ne", "<": "lt", "<=": "lte", ">": "gt", ">=": "gte"}


class Clarification(ValueError):
    """A recognized question needs more precise input."""


def _unquote(part: str, delimiters: str = "'\"") -> str:
    if len(part) > 1 and part[0] == part[-1] and part[0] in delimiters:
        return part[1:-1]
    return part


def _column(dataset: Dataset, part: str) -> str:
    part = part.strip()
    if part in dataset.columns:
        return part
    part = _unquote(part, "`'\"")
    if part in dataset.columns:
        return part
    matches = [column for column in dataset.columns if column.casefold() == part.casefold()]
    if len(matches) != 1:
        raise Clarification(f'Choose an exact column name for "{part[:100]}".')
    return matches[0]


def _step(steps: list[dict], tool: str, **args) -> str:
    reference = f"s{len(steps) + 1}"
    steps.append({"id": reference, "tool": tool, "args": args})
    return reference


def _filter(dataset: Dataset, text: str) -> dict:
    match = re.fullmatch(r"(.+?)\s*(<=|>=|!=|=|<|>)\s*(.+)", text)
    null_operator = re.fullmatch(r"(.+?)\s+is\s+(not\s+)?(?:null|missing)", text, re.IGNORECASE)
    if null_operator:
        column = _column(dataset, null_operator[1])
        return {"column": column, "operator": "not_null" if null_operator[2] else "is_null"}
    contains = re.fullmatch(r"(.+?)\s+(?:contains|enthält)\s+(.+)", text, re.IGNORECASE)
    if contains:
        return {
            "column": _column(dataset, contains[1]),
            "operator": "contains",
            "value": _unquote(contains[2]),
        }
    if not match:
        raise Clarification("Give a filter such as where status = paid or where amount is missing.")
    column = _column(dataset, match[1])
    value = _unquote(match[3].strip())
    kind = dataset.kinds[column]
    if kind != "string":
        # Filters always use ISO dates and dot-decimal literals, even for locale-specific sources.
        from .schemas import ImportOptions

        try:
            value = wire_value(convert(value, kind, ImportOptions(decimal_separator=".")))
        except ValueError:
            raise Clarification(f'Use a valid {kind} value for "{column}".') from None
    return {"column": column, "operator": OPERATORS[match[2]], "value": value}


def _aggregate_plan(dataset, query, source, steps, chart_kind) -> bool:
    top = re.fullmatch(r"top\s+(\d{1,3})\s+(.+?)\s+(?:by|nach)\s+(.+)", query, re.IGNORECASE)
    limit = None
    group_by = []
    if top:
        limit = int(top[1])
        if not 1 <= limit <= 500:
            raise Clarification("Top-N must be between 1 and 500.")
        group_by = [_column(dataset, top[2])]
        query = top[3]
    grouping = re.fullmatch(r"(.+?)\s+(?:by|nach)\s+(.+)", query, re.IGNORECASE)
    if grouping and not top:
        query = grouping[1]
        group_by = [_column(dataset, part) for part in grouping[2].split(",")]
    summary = re.fullmatch(
        rf"({'|'.join(OPERATIONS)})\s+(?:(?:of|von|the)\s+)?(.+)",
        query,
        re.IGNORECASE,
    )
    count_rows = query.casefold() in {
        "rows",
        "row count",
        "number of rows",
        "records",
        "zeilenanzahl",
    }
    metric = {"id": "rows", "operation": "count_rows"}
    if summary:
        operation, name = OPERATIONS[summary[1].casefold()]
        column = _column(dataset, summary[2])
        if operation in {"sum", "mean"} and dataset.kinds[column] not in NUMERIC:
            raise Clarification(f'Set "{column}" to integer or decimal under Review schema first.')
        metric = {"id": name, "operation": operation, "column": column}
    elif not count_rows:
        if chart_kind:
            column = _column(dataset, query)
            if dataset.kinds[column] not in NUMERIC:
                raise Clarification(
                    f'Choose a numeric chart measure. Review the type of "{column}".'
                )
            metric = {"id": "total", "operation": "sum", "column": column}
        else:
            return False
    while metric["id"] in group_by:
        metric["id"] += "_value"
    sort = [{"column": metric["id"], "direction": "desc"}] if top else []
    aggregate_ref = _step(
        steps,
        "aggregate",
        input_ref=source,
        group_by=group_by,
        metrics=[metric],
        sort=sort,
        top_n=limit,
    )
    if chart_kind:
        if len(group_by) != 1:
            raise Clarification(
                "Name one grouping column after by or nach for a bar or line chart."
            )
        if chart_kind == "line" and dataset.kinds[group_by[0]] not in {
            "integer",
            "decimal",
            "date",
        }:
            raise Clarification("Choose a numeric or date x column for a line chart.")
        _step(
            steps,
            "make_chart",
            input_ref=aggregate_ref,
            kind=chart_kind,
            x=group_by[0],
            y=metric["id"],
        )
    return True


def demo_plan(dataset: Dataset, question: str) -> Plan:
    """Recognize a bounded English/German grammar without guessing unknown column names."""
    fields = {
        "schema_version": "1.0",
        "dataset_fingerprint": dataset.fingerprint,
        "question": question,
    }
    query = question.strip().rstrip("?!.").strip()
    if not query:
        return Plan(
            **fields,
            status="needs_clarification",
            steps=[],
            clarification="Enter a short analysis question.",
        )
    query = re.sub(
        r"^(?:what is (?:the )?|calculate (?:the )?|was ist (?:die |der )?|"
        r"zeige (?:die |den |das )(?=(?:summe|durchschnitt|anzahl)\b))",
        "",
        query,
        flags=re.I,
    )
    suffix = re.fullmatch(r"(.+?)\s+(?:where|mit)\s+(.+)", query, re.IGNORECASE)
    steps: list[dict] = []
    source = "dataset"
    try:
        if suffix:
            query = suffix[1]
            from .schemas import Condition

            condition = _filter(dataset, suffix[2])
            validate_condition(Condition.model_validate(condition), dataset.kinds)
            source = _step(steps, "filter_rows", input_ref=source, conditions=[condition])
        lower = query.casefold()
        quality = {
            "show missing values": "missing",
            "missing values": "missing",
            "where are values missing": "missing",
            "fehlende werte": "missing",
            "zeige fehlende werte": "missing",
            "check full-row duplicates": "full_row_duplicates",
            "are there duplicate rows": "full_row_duplicates",
            "duplicate rows": "full_row_duplicates",
            "duplikate": "full_row_duplicates",
            "check type errors": "type_errors",
            "check constant columns": "constant_columns",
        }
        describe = {
            "describe the dataset",
            "describe dataset",
            "schema",
            "list the columns and their types",
            "show columns",
            "zeige spalten",
            "beschreibe den datensatz",
        }
        counts = {
            "how many rows",
            "how many rows are there",
            "how many records are there",
            "row count",
            "count rows",
            "count records",
            "how many records",
            "wie viele zeilen",
            "wie viele zeilen gibt es",
            "anzahl zeilen",
        }
        key_duplicates = re.fullmatch(r"(?:check )?duplicate keys by (.+)", query, flags=re.I)
        histogram = re.fullmatch(r"histogram(?: of| von)?\s+(.+)", query, flags=re.I)
        chart = re.fullmatch(
            r"(line chart|bar chart|chart|plot|diagramm|zeichne)\s+(?:the\s+)?(.+)",
            query,
            flags=re.I,
        )
        if lower in quality:
            _step(steps, "check_quality", input_ref=source, checks=[quality[lower]])
        elif lower in describe:
            _step(steps, "describe_dataset", input_ref=source)
        elif lower in counts:
            _step(
                steps,
                "aggregate",
                input_ref=source,
                metrics=[{"id": "rows", "operation": "count_rows"}],
            )
        elif (
            lower in {"show rows", "filter rows", "list rows", "zeige zeilen"}
            and source != "dataset"
        ):
            pass
        elif key_duplicates:
            keys = [_column(dataset, name) for name in key_duplicates[1].split(",")]
            _step(
                steps,
                "check_quality",
                input_ref=source,
                checks=["key_duplicates"],
                key_columns=keys,
            )
        elif histogram:
            column = _column(dataset, histogram[1])
            if dataset.kinds[column] not in NUMERIC:
                raise Clarification(
                    f'Set "{column}" to integer or decimal to chart its distribution.'
                )
            reference = _step(
                steps,
                "filter_rows",
                input_ref=source,
                conditions=[{"column": column, "operator": "not_null"}],
                preview_limit=0,
            )
            _step(steps, "make_chart", input_ref=reference, kind="histogram", x=column)
        elif chart:
            _aggregate_plan(
                dataset,
                chart[2],
                source,
                steps,
                "line" if chart[1].casefold() == "line chart" else "bar",
            )
        elif not _aggregate_plan(dataset, query, source, steps, None):
            status = (
                "needs_clarification"
                if lower in {"show rows", "list rows", "filter rows", "zeige zeilen", "chart"}
                else "unsupported"
            )
            return Plan(
                **fields,
                status=status,
                steps=[],
                clarification="Use a listed question pattern, such as Show rows where status = paid or Total amount by region.",
            )
        return Plan(**fields, status="ready", steps=steps)
    except (Clarification, AppError) as exc:
        return Plan(**fields, status="needs_clarification", steps=[], clarification=str(exc)[:800])
    except ValidationError:
        return Plan(
            **fields,
            status="needs_clarification",
            steps=[],
            clarification="Use one to three distinct grouping or key columns.",
        )
