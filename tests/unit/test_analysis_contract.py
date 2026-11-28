"""Test arithmetic, type and lineage details beyond the main acceptance fixture."""

import csv
import io

import pytest
from pydantic import ValidationError

from csv_analysis_agent.agent import analyze
from csv_analysis_agent.errors import AppError
from csv_analysis_agent.evaluation import (
    _aggregate,
    _filter,
    _metric,
    _quality,
    _records,
    _run,
    _step,
)
from csv_analysis_agent.exports import export
from csv_analysis_agent.ingestion import import_dataset
from csv_analysis_agent.schemas import DatasetConfiguration


def dataset(text, columns, **options):
    config = DatasetConfiguration.model_validate(
        {
            "import_options": options,
            "columns": [{"name": name, "type": kind} for name, kind in columns.items()],
        }
    )
    return import_dataset(text.encode(), "sample.csv", config)


def test_multiline_quotes_and_blank_records_are_distinct():
    source = b'key,note\r\nA,"first\r\n\r\nlast"\r\n\r\n,\r\nB,"comma, and ""quotes"""\r\n'
    profile = import_dataset(source, "multiline.csv").profile()
    assert profile["row_count"] == 3
    assert profile["skipped_blank_records"] == 1
    assert profile["preview"] == [
        {"key": "A", "note": "first\r\n\r\nlast"},
        {"key": "", "note": ""},
        {"key": "B", "note": 'comma, and "quotes"'},
    ]


def test_null_markers_are_explicit_and_raw_text_preserved():
    view = dataset(
        "order,note\nA,NA\nB,NULL\nC,\n",
        {"order": "string", "note": "string"},
        null_markers=["NA", ""],
    )
    assert view.profile()["preview"] == [
        {"order": "A", "note": "NA"},
        {"order": "B", "note": "NULL"},
        {"order": "C", "note": ""},
    ]
    assert view.typed["note"].tolist() == [None, "NULL", None]


@pytest.mark.parametrize("raw", [b"PK\x03\x04fake-archive", b"x\n\xff\n", b"x\n\x00\n"])
def test_unsupported_binary_input_is_rejected(raw):
    with pytest.raises(AppError) as failure:
        import_dataset(raw, "binary.csv")
    assert failure.value.status_code == 415


@pytest.mark.parametrize(
    "value",
    ["NaN", "Infinity", "7.0000000000001", "10000000000000000000000000000", "20.000,00"],
)
def test_invalid_decimal_not_silently_coerced(value):
    with pytest.raises(AppError) as failure:
        dataset(f'amount\n"{value}"\n', {"amount": "decimal"}, decimal_separator=".")
    assert failure.value.code == "type_conversion"
    assert failure.value.details["samples"][0]["value"] == value


def test_sums_avoid_overflow_and_preserve_different_decimal_scales():
    view = dataset(
        "units,amount\n"
        "9223372036854775807,9999999999999999999999999999\n"
        "9223372036854775807,9999999999999999999999999999\n"
        "0,0.000000000001\n",
        {"units": "integer", "amount": "decimal"},
        decimal_separator=".",
    )
    result = _run(
        view,
        _aggregate(
            _metric("sum", "units", "units_total"), _metric("sum", "amount", "amount_total")
        ),
    )
    assert _records(result) == [
        {
            "units_total": 18446744073709551614,
            "amount_total": "19999999999999999999999999998.000000000001",
        }
    ]


def test_means_round_half_even_and_disclose_rule():
    view = dataset(
        "region,amount\nA,0.0000005\nB,0.0000015\n",
        {"region": "string", "amount": "decimal"},
        decimal_separator=".",
    )
    result = _run(view, _aggregate(_metric("mean", "amount"), group_by=("region",)))
    assert _records(result) == [
        {"region": "A", "value": "0.000000"},
        {"region": "B", "value": "0.000002"},
    ]
    assert "ROUND_HALF_EVEN" in result.evidence[0].details["rounding"]


@pytest.mark.parametrize("operator", ["ne", "not_in"])
def test_negative_filters_exclude_missing_rows(operator):
    view = dataset("order,flag\nA,true\nB,\nC,false\n", {"order": "string", "flag": "boolean"})
    value = True if operator == "ne" else [True]
    result = _run(view, _filter("flag", operator, value=value))
    assert _records(result) == [{"order": "C", "flag": False}]


def test_contains_is_literal_and_combination_is_explicit():
    view = dataset("order,note\nA,[x]\nB,xx\nC,none\n", {"order": "string", "note": "string"})
    result = _run(
        view,
        _step(
            "filter_rows",
            {
                "combination": "any",
                "conditions": [
                    {"column": "note", "operator": "contains", "value": "[x]"},
                    {"column": "order", "operator": "eq", "value": "C"},
                ],
            },
        ),
    )
    assert [row["order"] for row in _records(result)] == ["A", "C"]


def test_filter_values_do_not_coerce_boolean_to_integer():
    view = dataset("units\n1\n", {"units": "integer"})
    with pytest.raises(AppError, match="integer"):
        _run(view, _filter("units", "eq", value=True))
    with pytest.raises(ValidationError, match="forbids value"):
        _run(view, _filter("units", "is_null", value=None))


def test_explicit_null_group_sort_and_top_limit():
    view = dataset(
        "region,units\nB,2\n,9\nA,2\nC,1\n",
        {"region": "string", "units": "integer"},
    )
    result = _run(
        view,
        _step(
            "aggregate",
            {
                "group_by": ["region"],
                "metrics": [_metric("sum", "units")],
                "sort": [{"column": "region", "direction": "desc"}],
                "top_n": 3,
            },
        ),
    )
    assert _records(result) == [
        {"region": "C", "value": 1},
        {"region": "B", "value": 2},
        {"region": "A", "value": 2},
    ]
    assert result.tables[0].omitted_rows == 1
    grouped = _run(view, _aggregate(_metric("count_rows"), group_by=("region",)))
    assert _records(grouped)[-1] == {"region": None, "value": 1}


def test_group_cardinality_limit_fails_even_with_top_n():
    text = "region,units\n" + "".join(f"G{index},1\n" for index in range(501))
    view = dataset(text, {"region": "string", "units": "integer"})
    with pytest.raises(AppError) as failure:
        _run(
            view,
            _step(
                "aggregate",
                {
                    "group_by": ["region"],
                    "metrics": [_metric("sum", "units")],
                    "sort": [{"column": "value", "direction": "desc"}],
                    "top_n": 1,
                },
            ),
        )
    assert failure.value.code == "group_limit"


def test_quality_separates_missing_key_from_a_duplicate():
    view = dataset(
        "order,channel\nA,Web\nA,Web\n,Web\n,Web\n",
        {"order": "string", "channel": "string"},
    )
    findings = _quality(view, ["key_duplicates", "constant_columns"], key_columns=["order"])
    by_check = {finding["check"]: finding for finding in findings}
    assert by_check["key_duplicates"]["row_refs"] == [2]
    assert by_check["missing_key"]["row_refs"] == [3, 4]
    assert any(item["column"] == "channel" and item["count"] == 4 for item in findings)


def test_schema_rejection_preserves_previous_fingerprint_and_diagnostics():
    initial = import_dataset(b"order,units\nA,1\nB,unknown\n", "types.csv")
    fingerprint = initial.fingerprint
    failure_schema = DatasetConfiguration.model_validate(
        {"columns": [{"name": "order", "type": "string"}, {"name": "units", "type": "integer"}]}
    )
    with pytest.raises(AppError, match="schema"):
        initial.reconfigure(failure_schema)
    assert initial.fingerprint == fingerprint
    assert initial.typed["units"].tolist() == ["1", "unknown"]
    failures = _quality(initial, ["type_errors"])[0]
    assert failures["samples"][0]["value"] == "unknown"
    assert failures["row_refs"] == [2]
    success_schema = failure_schema.model_copy(
        update={
            "import_options": failure_schema.import_options.model_copy(
                update={"null_markers": ["", "unknown"]}
            )
        }
    )
    revised = initial.reconfigure(success_schema)
    assert revised.fingerprint != fingerprint
    assert revised.typed["units"].tolist() == [1, None]
    assert _quality(revised, ["type_errors"])[0]["count"] == 0


@pytest.mark.parametrize(("sample_limit", "row_refs"), [(0, []), (1, [52]), (2, [52, 53])])
def test_filtered_conversion_error_count_does_not_depend_on_sample(sample_limit, row_refs):
    raw = b"group,amount,units\n" + b"other,invalid,invalid\n" * 51 + b"selected,bad,bad\n" * 2
    initial = import_dataset(raw, "filtered-diagnostics.csv")
    schema = DatasetConfiguration.model_validate(
        {
            "columns": [
                {"name": "group", "type": "string"},
                {"name": "amount", "type": "integer"},
                {"name": "units", "type": "integer"},
            ]
        }
    )
    with pytest.raises(AppError, match="schema"):
        initial.reconfigure(schema)
    result = _run(
        initial,
        _filter("group", "eq", value="selected"),
        _step(
            "check_quality",
            {"checks": ["type_errors"], "sample_limit": sample_limit},
            ref="filtered",
        ),
    )
    (observation,) = result.evidence[-1].details["observations"]
    assert observation["count"] == 4
    assert observation["row_refs"] == row_refs
    assert observation["samples"] == []
    assert observation["truncated"] is True


def test_demo_uses_exact_column_case_and_avoids_aggregate_output_name_collision():
    fixture = dataset(
        "total,amount,Amount\nwest,3,5\neast,10,2\n",
        {"total": "string", "amount": "integer", "Amount": "integer"},
    )
    assert _records(analyze(fixture, "Total Amount")) == [{"total": 7}]
    assert _records(analyze(fixture, "Top 1 total by total amount")) == [
        {"total": "east", "total_value": 10}
    ]


@pytest.mark.parametrize("comparison", ["= James'", """contains "James'" """])
def test_demo_preserves_literal_apostrophe_in_filter_operand(comparison):
    fixture = dataset("label\nJames'\nJames\n", {"label": "string"})
    assert _records(analyze(fixture, f"Show rows where label {comparison}")) == [
        {"label": "James'"}
    ]


def test_histogram_counts_whole_filtered_view_and_discloses_missing_rows():
    view = dataset("id,units\nA,1\nB,2\nC,3\nD,\n", {"id": "string", "units": "integer"})
    filter_step = _filter("units", "not_null")
    filter_step["args"]["preview_limit"] = 1
    chart_step = _step(
        "make_chart", {"kind": "histogram", "x": "units", "bins": 2}, name="chart", ref="filtered"
    )
    result = _run(view, filter_step, chart_step)
    chart = result.charts[0]
    assert result.tables[0].omitted_rows == 2
    assert sum(chart.values) == 3
    assert len(chart.bins) == 3
    assert chart.missing_count == 1


def test_line_chart_sorts_dates_and_preserves_source_table_values():
    view = dataset(
        "date,units\n2026-05-11,1\n2026-05-07,2\n2026-05-08,3\n",
        {"date": "date", "units": "integer"},
    )
    result = _run(
        view,
        _aggregate(_metric("sum", "units"), group_by=("date",)),
        _step(
            "make_chart",
            {"kind": "line", "x": "date", "y": "value"},
            name="chart",
            ref="aggregate_results",
        ),
    )
    assert result.charts[0].labels == ["2026-05-07", "2026-05-08", "2026-05-11"]
    assert result.charts[0].values == [2, 3, 1]
    by_id = {evidence.id: evidence for evidence in result.evidence}
    assert all(fact.evidence_id in by_id for fact in result.facts)
    assert all(item.dataset_fingerprint == view.fingerprint for item in result.evidence)


@pytest.mark.parametrize(
    "raw",
    [
        (",".join(f"c{i}" for i in range(201)) + "\n" + ",".join("0" for _ in range(201))).encode(),
        (",".join(f"c{i}" for i in range(200)) + "\n" + ("," * 199 + "\n") * 10001).encode(),
    ],
    ids=["201-columns", "2-million-plus-cells"],
)
def test_import_rejects_excess_columns_and_cells(raw):
    config = DatasetConfiguration.model_validate({"import_options": {"delimiter": ","}})
    with pytest.raises(AppError) as failure:
        import_dataset(raw, "too-wide.csv", config)
    assert failure.value.status_code == 413
    assert failure.value.code == "input_limit"


def test_spreadsheet_protects_headers_and_leading_control_characters():
    text = io.StringIO()
    writer = csv.writer(text)
    risk_header = "　＠memo"
    risk_value = "\t＝1+2"
    writer.writerow([risk_header, "amount"])
    writer.writerow([risk_value, "-2.00"])
    view = dataset(
        text.getvalue(), {risk_header: "string", "amount": "decimal"}, decimal_separator="."
    )
    result = _run(view, _step("describe_dataset", {}))
    sheet = list(csv.reader(io.StringIO(export(result, "csv").decode())))
    assert sheet == [["'" + risk_header, "amount"], ["'" + risk_value, "-2.00"]]
    assert _records(result) == [{risk_header: risk_value, "amount": "-2.00"}]
