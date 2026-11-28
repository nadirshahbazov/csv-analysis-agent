"""Five fixed data tools. Callers validate the whole plan before invoking them."""

import io
import re
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal, localcontext
from operator import eq, ge, gt, le, lt, ne

from .errors import AppError
from .ingestion import ISO_DATE, Dataset, convert, wire_value
from .schemas import (
    AggregateArgs,
    Chart,
    ChartArgs,
    ColumnConfiguration,
    Condition,
    DescribeArgs,
    FilterArgs,
    ImportOptions,
    Kind,
    QualityArgs,
)

NUMERIC = {"integer", "decimal"}
COMPARE = {"eq": eq, "ne": ne, "lt": lt, "lte": le, "gt": gt, "gte": ge}
CHART_LOCK = threading.Lock()


@dataclass(slots=True)
class View:
    indices: Sequence[int]
    missing_excluded: dict[str, int]


@dataclass(slots=True)
class Result:
    details: dict
    row_count: int
    view: View | None = None
    types: dict[str, Kind] | None = None
    rows: list[dict] | None = None
    omitted_rows: int = 0
    chart: Chart | None = None


def invalid(message: str) -> AppError:
    return AppError("invalid_plan", message, status_code=422)


def validate_columns(names: Sequence[str], kinds: dict[str, Kind]):
    if len(names) != len(set(names)):
        raise invalid("Column references must be unique.")
    unknown = set(names) - kinds.keys()
    if unknown:
        raise invalid(f"Unknown column: {', '.join(sorted(unknown))}.")


def _literal(value, kind: Kind):
    if kind == "boolean" and type(value) is bool:
        return value
    if kind == "integer" and type(value) is int and -(2**63) <= value < 2**63:
        return value
    if kind == "string" and isinstance(value, str) and len(value) <= 16_384:
        return value
    if kind in {"decimal", "date"} and isinstance(value, str) and len(value) <= 48:
        try:
            if kind == "date" and ISO_DATE.fullmatch(value):
                return date.fromisoformat(value)
            if kind == "decimal":
                return convert(value, "decimal", ImportOptions(decimal_separator="."))
        except ValueError:
            pass
    raise invalid(f"A filter value does not match its {kind} column.")


def validate_condition(condition: Condition, kinds: dict[str, Kind]):
    validate_columns([condition.column], kinds)
    kind = kinds[condition.column]
    if condition.operator == "contains" and kind != "string":
        raise invalid("contains works only with text columns.")
    if kind == "boolean" and condition.operator in {"lt", "lte", "gt", "gte"}:
        raise invalid("Boolean columns support equality, membership, and missing checks.")
    if condition.operator in {"is_null", "not_null"}:
        return None
    if condition.operator in {"in", "not_in"}:
        return {_literal(value, kind) for value in condition.value}
    return _literal(condition.value, kind)


def aggregate_types(args: AggregateArgs, kinds: dict[str, Kind]) -> dict[str, Kind]:
    validate_columns(args.group_by, kinds)
    types = {column: kinds[column] for column in args.group_by}
    for metric in args.metrics:
        if metric.id in types:
            raise invalid("Metric identifiers must be unique and distinct from grouping columns.")
        if metric.operation in {"count_rows", "count_nonnull", "nunique"}:
            kind = "integer"
        else:
            validate_columns([metric.column], kinds)
            kind = kinds[metric.column]
            if metric.operation in {"sum", "mean"} and kind not in NUMERIC:
                raise invalid(
                    f"Metric {metric.operation} requires a numeric column: {metric.column}."
                )
            if metric.operation in {"min", "max"} and kind == "boolean":
                raise invalid("Boolean columns do not support min and max.")
            if metric.operation == "mean":
                kind = "decimal"
        if metric.column is not None:
            validate_columns([metric.column], kinds)
        types[metric.id] = kind
    validate_columns([sort.column for sort in args.sort], types)
    return types


def describe_dataset(dataset: Dataset, view: View, args: DescribeArgs) -> Result:
    columns = args.columns or list(dataset.columns)
    frame = dataset.typed.iloc[view.indices]
    kinds = dataset.kinds
    profile = []
    for name in columns:
        values = frame[name].tolist()
        known = [value for value in values if value is not None]
        numeric = kinds[name] in NUMERIC and known
        profile.append(
            {
                "name": name,
                "type": kinds[name],
                "null_count": len(values) - len(known),
                "min": wire_value(min(known)) if numeric else None,
                "max": wire_value(max(known)) if numeric else None,
            }
        )
    return Result(
        {
            "row_count": len(view.indices),
            "column_count": len(columns),
            "columns": profile,
            "skipped_blank_records": dataset.skipped_blank_records,
        },
        len(view.indices),
        types={name: kinds[name] for name in columns},
        rows=dataset.preview(view.indices[: args.preview_limit], columns),
        omitted_rows=max(0, len(view.indices) - args.preview_limit),
    )


def _test(value, operation, operand) -> bool:
    if operation == "is_null":
        return value is None
    if operation == "not_null":
        return value is not None
    if value is None:
        return False
    if operation == "in":
        return value in operand
    if operation == "not_in":
        return value not in operand
    if operation == "contains":
        return operand in value
    return COMPARE[operation](value, operand)


def filter_rows(dataset: Dataset, view: View, args: FilterArgs) -> Result:
    kinds = dataset.kinds
    values = [dataset.typed[condition.column].tolist() for condition in args.conditions]
    operands = [validate_condition(condition, kinds) for condition in args.conditions]
    rules = list(zip(args.conditions, values, operands, strict=True))
    matches = all if args.combination == "all" else any
    indices = [
        index
        for index in view.indices
        if matches(
            _test(cells[index], condition.operator, operand) for condition, cells, operand in rules
        )
    ]
    missing_excluded = dict(view.missing_excluded)
    if len(rules) == 1 and rules[0][0].operator == "not_null":
        current_column = rules[0][0].column
        missing_excluded[current_column] = (
            missing_excluded.get(current_column, 0) + len(view.indices) - len(indices)
        )
    return Result(
        {
            "matched_count": len(indices),
            "input_rows": len(view.indices),
            "row_refs": [index + 1 for index in indices[: args.preview_limit]],
            "null_comparison": "Missing values match only is_null.",
            "excluded_missing": missing_excluded,
        },
        len(indices),
        View(indices, missing_excluded),
        types=kinds,
        rows=dataset.preview(indices[: args.preview_limit], dataset.columns),
        omitted_rows=max(0, len(indices) - args.preview_limit),
    )


def _metric_value(operation, known, count):
    if operation == "count_rows":
        return count
    if operation == "count_nonnull":
        return len(known)
    if operation == "nunique":
        return len(set(known))
    if not known:
        return None
    if operation == "min":
        return min(known)
    if operation == "max":
        return max(known)
    with localcontext() as context:
        context.prec = 60
        total = sum(known)
        if operation == "sum":
            return total
        mean = Decimal(total) / len(known)
        return mean.quantize(Decimal("0.000001"), rounding=ROUND_HALF_EVEN)


def aggregate(dataset: Dataset, view: View, args: AggregateArgs) -> Result:
    kinds = dataset.kinds
    types = aggregate_types(args, kinds)
    groups: dict[tuple, list[int]] = {}
    if args.group_by:
        columns = [dataset.typed[name].tolist() for name in args.group_by]
        for index in view.indices:
            key = tuple(column[index] for column in columns)
            groups.setdefault(key, []).append(index)
            if len(groups) > 500:
                raise AppError(
                    "group_limit",
                    "Grouping exceeded 500 groups. Filter the input first.",
                    status_code=422,
                )
    else:
        groups[()] = list(view.indices)
    rows = []
    metric_values = {
        m.column: dataset.typed[m.column].tolist() for m in args.metrics if m.column is not None
    }
    for key, indices in groups.items():
        result = dict(zip(args.group_by, key, strict=True))
        missing = {}
        denominators = {}
        for metric in args.metrics:
            known = []
            if metric.column is not None:
                values = metric_values[metric.column]
                known = [values[i] for i in indices if values[i] is not None]
                missing[metric.id] = len(indices) - len(known)
                denominators[metric.id] = len(known)
            else:
                denominators[metric.id] = len(indices)
            result[metric.id] = _metric_value(metric.operation, known, len(indices))
        rows.append((result, len(indices), missing, denominators))
    ordered = [(sort.column, sort.direction) for sort in args.sort]
    # Group-key tie break, even when sorting by a metric. Nulls come last in both directions.
    ordered.extend((key, "asc") for key in args.group_by if all(key != name for name, _ in ordered))
    for name, direction in reversed(ordered):
        present = [row for row in rows if row[0][name] is not None]
        null = [row for row in rows if row[0][name] is None]
        rows = sorted(present, key=lambda row: row[0][name], reverse=direction == "desc") + null
    returned = rows[: args.top_n] if args.top_n else rows
    omitted = len(rows) - len(returned)
    used_mean = any(metric.operation == "mean" for metric in args.metrics)
    return Result(
        {
            "groups": len(rows),
            "omitted_groups": omitted,
            "row_counts": [row[1] for row in returned],
            "missing_counts": [row[2] for row in returned],
            "denominators": [row[3] for row in returned],
            "null_treatment": "Missing metrics are excluded; missing group keys form a group.",
            "rounding": "Means rounded to six places using ROUND_HALF_EVEN." if used_mean else None,
        },
        len(view.indices),
        types=types,
        rows=[{key: wire_value(value) for key, value in row[0].items()} for row in returned],
        omitted_rows=omitted,
    )


def _observation(check, column, row_refs, sample_limit, *, count=None):
    return {
        "check": check,
        "column": column,
        "count": len(row_refs) if count is None else count,
        "row_refs": [index + 1 for index in row_refs[:sample_limit]],
    }


def check_quality(dataset: Dataset, view: View, args: QualityArgs) -> Result:
    observations = []
    indices = view.indices
    sample = args.sample_limit
    for check in args.checks:
        if check in {"missing", "constant_columns"}:
            for name in dataset.columns:
                values = dataset.typed[name].tolist()
                if check == "missing":
                    rows = [i for i in indices if values[i] is None]
                else:
                    rows = [i for i in indices if values[i] is not None]
                    if len({values[i] for i in rows}) != 1:
                        continue
                observations.append(_observation(check, name, rows, sample))
        elif check == "type_errors":
            diagnostics = dataset.diagnostics
            affected_rows = []
            samples = []
            count = 0
            if diagnostics:
                affected_rows = [index for index in indices if index in diagnostics.counts_by_row]
                count = sum(diagnostics.counts_by_row[index] for index in affected_rows)
                membership = set(affected_rows)
                samples = [item for item in diagnostics.samples if item["row"] - 1 in membership][
                    :sample
                ]
            observation = _observation(check, None, affected_rows, sample, count=count)
            observation["samples"] = samples
            observation["truncated"] = count > len(samples)
            observations.append(observation)
        else:
            seen = set()
            duplicates = []
            missing_keys = []
            components = [dataset.typed[name].tolist() for name in args.key_columns or []]
            for i in indices:
                key = tuple(values[i] for values in components) if components else dataset.rows[i]
                if components and None in key:
                    missing_keys.append(i)
                elif key in seen:
                    duplicates.append(i)
                else:
                    seen.add(key)
            key_description = ", ".join(args.key_columns or []) or None
            observations.append(_observation(check, key_description, duplicates, sample))
            if components:
                observations.append(
                    _observation("missing_key", key_description, missing_keys, sample)
                )
    return Result(
        {"observations": observations, "row_refs_are_one_based_data_rows": True}, len(indices)
    )


def _short_label(value):
    label = "Missing" if value is None else str(value)
    label = re.sub(r"[\x00-\x1f\x7f]", " ", label)
    return label if len(label) <= 65 else label[:62] + "…"


def _numeric(value):
    return None if value is None else float(value)


def _chart_error(message):
    return AppError("chart_unavailable", message, status_code=422)


def make_chart(dataset: Dataset, source: Result, args: ChartArgs, evidence_id: str) -> Result:
    title = args.title or f"{args.y or args.x}{' by ' + args.x if args.y else ''}"
    with CHART_LOCK:
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure

        figure = Figure(figsize=(8.5, 4.25), layout="constrained", facecolor="#f8fafc")
        axes = figure.subplots()
        axes.set_title(_short_label(title), loc="left", pad=12)
        axes.set_xlabel(_short_label(args.x))
        axes.set_ylabel(_short_label(args.y or "Records"))
        axes.grid(axis="y", alpha=0.2)
        labels = []
        values = []
        edges = []
        if args.kind == "histogram":
            view = source.view
            column = dataset.typed[args.x].tolist()
            known = [float(column[i]) for i in view.indices if column[i] is not None]
            if not known:
                raise _chart_error("No nonmissing numeric values are available for a histogram.")
            missing_count = len(view.indices) - len(known) + view.missing_excluded.get(args.x, 0)
            counts, bins, _ = axes.hist(known, bins=args.bins, color="#14776d", edgecolor="#f8fafc")
            values, edges = [int(value) for value in counts], [float(value) for value in bins]
        else:
            source_rows = source.rows or []
            if args.kind == "bar" and len(source_rows) > 20:
                raise _chart_error(
                    "Bar charts support up to 20 rows. Filter or explicitly sort and limit the aggregate."
                )
            if args.kind == "line":
                kind = source.types[args.x]
                x_type = date.fromisoformat if kind == "date" else Decimal
                source_rows = sorted(
                    (row for row in source_rows if row[args.x] is not None),
                    key=lambda row: x_type(row[args.x]),
                )
            known_rows = [row for row in source_rows if row[args.y] is not None]
            if not known_rows:
                raise _chart_error("No nonmissing aggregate values are available to chart.")
            missing_count = len(source.rows or []) - len(known_rows)
            labels = ["Missing" if row[args.x] is None else str(row[args.x]) for row in known_rows]
            values = [row[args.y] for row in known_rows]
            y = [_numeric(value) for value in values]
            if args.kind == "bar":
                axes.bar(range(len(labels)), y, color="#14776d")
                axes.set_xticks(
                    range(len(labels)), list(map(_short_label, labels)), rotation=35, ha="right"
                )
            else:
                x_converter = date.fromisoformat if source.types[args.x] == "date" else float
                axes.plot(
                    [x_converter(label) for label in labels],
                    y,
                    color="#14776d",
                    marker="o",
                    markersize=3,
                )
        # Mathtext is disabled so arbitrary CSV labels cannot be interpreted as math.
        for text in figure.findobj(match=lambda artist: hasattr(artist, "set_parse_math")):
            text.set_parse_math(False)
        png = io.BytesIO()
        FigureCanvasAgg(figure).print_png(png)
    chart = Chart(
        id=evidence_id,
        evidence_id=evidence_id,
        kind=args.kind,
        x=args.x,
        y=args.y,
        title=title,
        labels=labels,
        values=values,
        bins=edges,
        missing_count=missing_count,
        png=png.getvalue(),
    )
    return Result(
        {
            "source_ref": args.input_ref,
            "kind": args.kind,
            "missing_count": missing_count,
            "plotted_values": len(values),
            "source_omitted_rows": source.omitted_rows,
            "bins": edges,
        },
        source.row_count,
        chart=chart,
    )


def type_columns(types: dict[str, Kind]) -> list[ColumnConfiguration]:
    return [ColumnConfiguration(name=name, type=kind) for name, kind in types.items()]
