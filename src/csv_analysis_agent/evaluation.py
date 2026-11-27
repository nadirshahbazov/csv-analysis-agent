"""Independent acceptance and held-out planning checks for the CSV agent."""

import codecs
import csv
import io
import json
import time
from collections.abc import Callable
from importlib.resources import files
from pathlib import Path

from pydantic import ValidationError

from .agent import analyze, execute_plan
from .errors import AppError
from .exports import export
from .ingestion import Dataset, import_dataset
from .schemas import Analysis, DatasetConfiguration, Plan

_DATA = files("csv_analysis_agent").joinpath("data")
_SALES = "sales.csv"
_QUESTION = "Check the staged analysis"


def _sample(name: str = _SALES, *, explicit: bool = True, raw: bytes | None = None) -> Dataset:
    config = None
    if explicit:
        schema = name.removesuffix(".csv") + ".schema.json"
        config = DatasetConfiguration.model_validate_json(_DATA.joinpath(schema).read_bytes())
    return import_dataset(_DATA.joinpath(name).read_bytes() if raw is None else raw, name, config)


def _step(tool: str, args: dict, *, name: str = "s1", ref: str = "dataset") -> dict:
    return {"id": name, "tool": tool, "args": {"input_ref": ref, **args}}


def _plan(dataset: Dataset, *steps: dict, **overrides: object) -> Plan:
    return Plan.model_validate(
        {
            "schema_version": "1.0",
            "dataset_fingerprint": dataset.fingerprint,
            "question": _QUESTION,
            "status": "ready",
            "steps": steps,
            **overrides,
        }
    )


def _run(dataset: Dataset, *steps: dict) -> Analysis:
    return execute_plan(dataset, _plan(dataset, *steps))


def _metric(operation: str, column: str | None = None, name: str = "value") -> dict:
    return {"id": name, "operation": operation, **({"column": column} if column else {})}


def _aggregate(*metrics: dict, group_by: tuple[str, ...] = (), ref: str = "dataset") -> dict:
    return _step(
        "aggregate",
        {"metrics": metrics, "group_by": group_by},
        name="aggregate_results",
        ref=ref,
    )


def _filter(column: str, operator: str, **operand: object) -> dict:
    return _step(
        "filter_rows",
        {"conditions": [{"column": column, "operator": operator, **operand}]},
        name="filtered",
    )


def _quality(dataset: Dataset, checks: list[str], **args: object) -> list[dict]:
    return (
        _run(dataset, _step("check_quality", {"checks": checks, **args}))
        .evidence[0]
        .details["observations"]
    )


def _records(result: Analysis) -> list[dict]:
    return result.tables[-1].model_dump(mode="json")["rows"]


def _equal(actual: object, expected: object) -> None:
    if actual != expected:
        raise AssertionError(f"Expected {expected!r}, observed {actual!r}")


def _require(condition: object, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _error(action: Callable, status: int | None = None) -> AppError:
    try:
        action()
    except AppError as error:
        if status is not None:
            _equal(error.status_code, status)
        _require(error.code, "The application error has no machine-readable code.")
        return error
    raise AssertionError("Invalid input was accepted.")


def _revision_error(action: Callable, status: int, value: str) -> None:
    error = _error(action, status)
    reported = json.dumps(error.details, default=str, ensure_ascii=False) + str(error)
    _require(value in reported, f"Expected offending value {value!r} in the diagnostics.")


def _outcome_values(expected: dict, column: str, operation: str) -> None:
    result = _run(_sample(), _aggregate(_metric(operation, column)))
    _equal(_records(result), [{"value": expected["value"]}])
    details = result.evidence[-1].details
    _equal(details["missing_counts"], [{"value": expected["missing"]}])
    _equal(details["denominators"], [{"value": expected["present"]}])


def _group_totals(expected: dict, group: str) -> None:
    result = _run(_sample(), _aggregate(_metric("sum", "amount", "total"), group_by=(group,)))
    _equal(_records(result), expected["rows"])
    _equal(result.evidence[-1].details["row_counts"], expected["row_counts"])


def _filtered_orders(expected: dict, column: str, operator: str, value: str) -> None:
    result = _run(
        _sample(),
        _filter(column, operator, value=value),
        _aggregate(_metric("count_rows", name="count"), _metric("sum", "amount"), ref="filtered"),
    )
    _equal(result.evidence[0].row_count, len(expected["orders"]))
    preview = result.tables[0].model_dump(mode="json")["rows"]
    _equal([row["order_id"] for row in preview], expected["orders"])
    _equal(_records(result), [{"count": len(expected["orders"]), "value": expected["sum"]}])
    _equal(result.evidence[-1].details["missing_counts"][0]["value"], expected["missing"])


def _base_profile(expected: dict) -> None:
    dataset = _sample()
    result = _run(dataset, _step("describe_dataset", {}))
    profile = result.evidence[0].details
    _equal(profile["row_count"], expected["rows"])
    _equal(profile["column_count"], expected["columns"])
    _equal(dataset.fingerprint, expected["fingerprint"])


def _missing(expected: dict) -> None:
    observations = _quality(_sample(), ["missing"])
    actual = {item["column"]: item["row_refs"] for item in observations if item["count"]}
    _equal(actual, expected)
    _equal(sum(item["count"] for item in observations), 3)


def _duplicate_counts(expected: dict, *, append: bool = False) -> None:
    raw = _DATA.joinpath(_SALES).read_bytes()
    if append:
        raw += raw.splitlines(keepends=True)[2]
    observations = _quality(
        _sample(raw=raw),
        ["full_row_duplicates", "key_duplicates"],
        key_columns=["order_id"],
    )
    _equal(
        sum(item["count"] for item in observations if item["check"] == "full_row_duplicates"),
        expected["duplicates"],
    )
    if append:
        # The order identifier matters independently of whether the full row was repeated.
        key_conflicts = [item for item in observations if item["check"] == "key_duplicates"]
        _require(key_conflicts and key_conflicts[0]["count"], "No declared-key duplicate observed.")
        _equal(key_conflicts[0]["count"], expected["key_conflicts"])


def _distinct_customers(expected: dict) -> None:
    result = _run(_sample(), _aggregate(_metric("nunique", "customer")))
    _equal(_records(result), [{"value": expected["nonnull_distinct"]}])


def _zero_and_null(expected: dict) -> None:
    result = _run(
        _sample(),
        _filter("order_id", "in", value=list(expected)),
        _aggregate(_metric("sum", "amount"), group_by=("order_id",), ref="filtered"),
    )
    _equal({row["order_id"]: row["value"] for row in _records(result)}, expected)


def _empty_or_null(expected: dict, *, empty: bool) -> None:
    result = _run(
        _sample(),
        _filter("order_id", "eq", value="absent" if empty else "O6"),
        _aggregate(
            _metric("sum", "amount", "sum"), _metric("mean", "amount", "mean"), ref="filtered"
        ),
    )
    _equal(_records(result), [{"sum": expected["sum"], "mean": expected["mean"]}])
    if empty:
        _equal(result.evidence[0].row_count, expected["rows"])
        _equal(len(result.charts), expected["charts"])

        empty_bar = _step(
            "make_chart",
            {"kind": "bar", "x": "region", "y": "value"},
            name="chart",
            ref="aggregate_results",
        )
        failure = _error(
            lambda: _run(
                _sample(),
                _filter("order_id", "eq", value="absent"),
                _aggregate(_metric("sum", "amount"), group_by=("region",), ref="filtered"),
                empty_bar,
            ),
            422,
        )
        _equal(failure.code, "chart_unavailable")
    else:
        details = result.evidence[-1].details
        _equal(details["denominators"], [{"sum": expected["present"], "mean": expected["present"]}])
        _equal(
            details["missing_counts"], [{"sum": expected["missing"], "mean": expected["missing"]}]
        )
        _require(result.warnings, "All-null aggregation produced no warning.")


def _translations(expected: dict) -> None:
    dataset = _sample()
    english = analyze(dataset, "What is the total amount by region?")
    german = analyze(dataset, "Was ist die Summe von amount nach region?")
    _equal(english.status, "ready")
    _equal(_records(english), _records(german))
    _equal([row["region"] for row in _records(english)], expected["regions"])
    metric = english.evidence[-1].arguments["metrics"][0]["id"]
    _equal([row[metric] for row in _records(english)], expected["amounts"])


def _unknown_column(expected: dict) -> None:
    result = analyze(_sample(), "What is the total amount by nowhere?")
    _equal(result.status, expected["status"])
    _equal(result.execution.tool_calls, expected["calls"])
    _require(result.explanation, "Missing actionable clarification.")


def _bom(expected: dict) -> None:
    raw = codecs.BOM_UTF8 + _DATA.joinpath(_SALES).read_bytes()
    profile = _sample(raw=raw).profile()
    _equal(profile["columns"][0]["name"], expected["first_header"])
    _equal(profile["preview"][-1]["notes"], expected["notes"])


def _locale(expected: dict) -> None:
    typed = _sample("sales.de.csv")
    auto = _sample("sales.de.csv", explicit=False).profile()
    result = _run(typed, _aggregate(_metric("sum", "amount")))
    _equal(_records(result), [{"value": expected["sum"]}])
    proposed = next(item for item in auto["columns"] if item["name"] == "amount")
    _equal(proposed["type"], expected["auto_type"])
    _equal(auto["preview"][0]["amount"], "1.234,50")
    _equal(auto["needs_schema_review"], True)
    _equal(
        analyze(_sample("sales.de.csv", explicit=False), "Sum the amount").status,
        "needs_clarification",
    )
    _error(
        lambda: _run(_sample("sales.de.csv", explicit=False), _aggregate(_metric("sum", "amount"))),
        422,
    )


def _literal_strings(expected: dict) -> None:
    dataset = import_dataset(b"identifier,notes\n00123,NA\n", "identifiers.csv")
    profile = dataset.profile()
    _equal(
        profile["preview"][0], {"identifier": expected["identifier"], "notes": expected["notes"]}
    )
    _equal(sum(column["null_count"] for column in profile["columns"]), expected["missing"])


def _malformed(expected: dict) -> None:
    for raw in (b"id,id\n1,2\n", b'id,note\n1,"unclosed\n', b"id,note\n1,2,3\n"):
        error = _error(lambda: import_dataset(raw, "malformed.csv"), expected["status"])
        _require(str(error) or error.details, "Malformed-file error has no location or context.")


def _invalid_types(expected: dict) -> None:
    schema = DatasetConfiguration.model_validate(
        {
            "import_options": {"delimiter": ";", "decimal_separator": "."},
            "columns": [{"name": "date", "type": "date"}, {"name": "amount", "type": "decimal"}],
        }
    )
    _revision_error(
        lambda: import_dataset(b"date;amount\n01/02/2026;2.20\n", "invalid-date.csv", schema),
        expected["status"],
        "01/02/2026",
    )
    _revision_error(
        lambda: import_dataset(
            b"date;amount\n2026-02-01;2.20\n2026-02-02;2,30\n", "mixed.csv", schema
        ),
        expected["status"],
        "2,30",
    )


def _limits(expected: dict) -> None:
    for raw in (
        b"x\n" + b"1" * (5 * 1024 * 1024),
        b"x\n" + b"1\n" * 100001,
        b"a,b\n" + b"1," + b"j" * 16385 + b"\n",
    ):
        _error(lambda: import_dataset(raw, "too-large.csv"), expected["status"])


def _bar(dataset: Dataset, group: str, amount: str) -> Analysis:
    return _run(
        dataset,
        _aggregate(_metric("sum", amount), group_by=(group,)),
        _step(
            "make_chart",
            {"kind": "bar", "x": group, "y": "value"},
            name="chart",
            ref="aggregate_results",
        ),
    )


def _bar_chart(expected: dict) -> None:
    result = _bar(_sample(), "region", "amount")
    chart = result.charts[0]
    _equal(chart.labels, expected["labels"])
    _equal([float(value) for value in chart.values], expected["values"])
    rows = list(csv.DictReader(io.StringIO(export(result, "csv").decode("utf-8-sig"))))
    _equal([row["region"] for row in rows], expected["labels"])
    _equal([float(row["value"]) for row in rows], expected["values"])
    _require(export(result, "png").startswith(b"\x89PNG\r\n\x1a\n"), "Expected a generated PNG.")


def _too_many_bars(expected: dict) -> None:
    raw = b"group,value\n" + b"".join(f"Group-{index:02d},1\n".encode() for index in range(21))
    schema = DatasetConfiguration.model_validate(
        {"columns": [{"name": "group", "type": "string"}, {"name": "value", "type": "integer"}]}
    )
    _error(
        lambda: _bar(import_dataset(raw, "groups.csv", schema), "group", "value"),
        expected["status"],
    )


def _export_safety(expected: dict) -> None:
    string_values = [expected["formula"], expected["full_width"], expected["html"]]
    source = io.StringIO()
    writer = csv.writer(source)
    writer.writerow(["note", "value"])
    writer.writerows((note, expected["negative"]) for note in string_values)
    schema = DatasetConfiguration.model_validate(
        {"columns": [{"name": "note", "type": "string"}, {"name": "value", "type": "integer"}]}
    )
    dataset = import_dataset(source.getvalue().encode(), "safe-export.csv", schema)
    result = _run(dataset, _aggregate(_metric("min", "value"), group_by=("note",)))
    raw = json.loads(export(result, "json"))
    rows = raw["tables"][0]["rows"]
    _equal({row["note"] for row in rows}, set(string_values))
    sheet_rows = list(csv.DictReader(io.StringIO(export(result, "csv").decode("utf-8-sig"))))
    notes = {row["note"] for row in sheet_rows}
    _require(expected["formula"] not in notes, "Whitespace-prefixed formula remained executable.")
    _require(expected["full_width"] not in notes, "Full-width formula prefix remained executable.")
    _equal({row["value"] for row in sheet_rows}, {str(expected["negative"])})
    md = export(result, "md").decode()
    _require(expected["html"] not in md, "Markdown includes raw uploaded HTML.")


def _strict_plan(expected: dict) -> None:
    dataset = _sample()
    invalid_steps = [
        _step("open_file", {"path": "secret.txt"}),
        _step("describe_dataset", {"unexpected": True}),
        _step(
            "filter_rows",
            {"conditions": [{"column": "units", "operator": "eq", "value": 1, "unknown": 0}]},
        ),
    ]
    accepted = 0
    for step in invalid_steps:
        try:
            _plan(dataset, step)
        except ValidationError:
            continue
        accepted += 1
    _equal(accepted, expected["accepted"])


def _invalid_graph(expected: dict) -> None:
    dataset = _sample()
    attempts = [
        (_step("describe_dataset", {}, ref="s2"), _step("describe_dataset", {}, name="s2")),
        (_step("describe_dataset", {}), _step("describe_dataset", {})),
        (_aggregate(_metric("count_rows")), _step("describe_dataset", {}, ref="aggregate_results")),
    ]
    for steps in attempts:
        failure = _error(lambda: _run(dataset, *steps), 422)
        _equal(failure.details["execution"]["tool_calls"], 0)
    stale = _plan(dataset, _step("describe_dataset", {}), dataset_fingerprint="sha256:" + "0" * 64)
    failure = _error(lambda: execute_plan(dataset, stale), expected["stale_status"])
    _equal(failure.details["execution"]["tool_calls"], 0)


def _held_out(dataset: Dataset, case: dict) -> None:
    result = analyze(dataset, case["question"])
    _equal(result.status, case["status"])
    _equal([evidence.operation for evidence in result.evidence], case["operations"])
    if expected := case.get("table_assertion"):
        args = result.evidence[-1].arguments
        metric = args["metrics"][0]
        _equal(metric["column"], expected["column"])
        _equal(metric["operation"], expected["operation"])
        _equal(args["group_by"], expected.get("group_by", []))
        _equal(_records(result)[0][metric["id"]], expected["value"])


def _mock_provider(handler: Callable, *, max_calls: int = 4):
    import httpx

    from .provider import Provider, Settings

    return Provider(
        Settings(
            provider="openai_compatible",
            base_url="http://127.0.0.1:9080/v1",
            model="fixture-only",
        ),
        max_calls=max_calls,
        transport=httpx.MockTransport(handler),
    )


def _untrusted_cell(expected: dict) -> None:
    import httpx

    dataset = _sample(
        raw=_DATA.joinpath(_SALES)
        .read_bytes()
        .replace(b"missing customer", expected["marker"].encode())
    )
    question = "How many rows are there?"
    plan = _plan(dataset, _aggregate(_metric("count_rows")), question=question)
    seen = []

    def handler(request):
        _equal(request.url.path, "/v1/chat/completions")
        messages = json.loads(request.content)["messages"]
        _require(
            expected["marker"] not in json.dumps(messages), "A raw cell was sent to the provider."
        )
        seen.append(messages)
        # The explanation must fall back to verified evidence if a schema is violated.
        content = (
            plan.model_dump_json(exclude_unset=True) if len(seen) == 1 else '{"unrelated": true}'
        )
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    result = analyze(dataset, question, mode="openai_compatible", provider=_mock_provider(handler))
    _equal(result.mode, "openai_compatible")
    _equal(result.status, "ready")
    _equal(result.execution.tool_calls, expected["tool_calls"])
    _equal(result.execution.model_calls, 2)
    _equal(_records(result), [{"value": 8}])
    _require(result.warnings, "The invalid live explanation was not disclosed.")


def _provider_failures(expected: dict) -> None:
    import httpx

    from .schemas import Explanation

    dataset = _sample()
    question = "How many rows are there?"

    def malformed(request):
        return httpx.Response(200, text="Incomplete JSON response")

    def timeout(request):
        raise httpx.ReadTimeout("This timeout detail is synthetic.", request=request)

    provider = _mock_provider(malformed, max_calls=expected["max_total_calls"])
    invalid_error = _error(
        lambda: analyze(dataset, question, mode=expected["mode"], provider=provider), 502
    )
    _require(
        1 <= provider.calls <= expected["max_plan_calls"],
        "Planning attempts exceeded the initial call plus two permitted repairs.",
    )
    _require(
        "Incomplete JSON response" not in str(invalid_error), "Raw provider output was exposed."
    )
    provider = _mock_provider(timeout, max_calls=expected["max_total_calls"])
    timeout_error = _error(
        lambda: analyze(dataset, question, mode=expected["mode"], provider=provider), 504
    )
    _require(
        provider.calls <= expected["max_total_calls"], "Retries exceeded the model-call budget."
    )
    _require("synthetic" not in str(timeout_error), "Raw provider timeout details were exposed.")
    provider = _mock_provider(malformed, max_calls=1)
    _error(lambda: provider.complete([], Explanation), 502)
    exhausted = _error(lambda: provider.complete([], Explanation), 502)
    _equal(exhausted.code, "PROVIDER_BUDGET_EXHAUSTED")
    _equal(provider.calls, 1)


def _sessions(expected: dict) -> None:
    from fastapi.testclient import TestClient

    from .app import create_app

    now = time.monotonic()

    def clock() -> float:
        return now

    app = create_app(clock=clock)
    url = "http://127.0.0.1:8000"
    with TestClient(app, base_url=url) as member, TestClient(app, base_url=url) as other:
        a = member.post("/api/v1/sessions")
        b = other.post("/api/v1/sessions")
        _require(a.is_success and b.is_success, "Could not start isolated local sessions.")
        token = {"X-CSRF-Token": a.json()["csrf_token"]}
        created = member.post("/api/v1/examples/sales", headers=token)
        _require(created.is_success, f"Could not load example ({created.status_code}).")
        dataset_id = created.json()["dataset_id"]
        path = f"/api/v1/datasets/{dataset_id}"
        analysis = member.post(
            "/api/v1/analyses",
            headers=token,
            json={
                "dataset_id": dataset_id,
                "question": "What is the total amount by region?",
                "mode": "demo",
            },
        )
        _require(analysis.is_success, "Could not create analysis.")
        answer = f"/api/v1/analyses/{analysis.json()['analysis_id']}"
        download = answer + "/export?format=json"
        _require(
            member.get(download).is_success, "Could not download the analysis before deletion."
        )
        for resource in (path, answer, download):
            _equal(other.get(resource).status_code, expected["missing_status"])
        _equal(member.delete(path, headers=token).status_code, expected["deleted_status"])
        for resource in (path, answer, download):
            _equal(member.get(resource).status_code, expected["missing_status"])
        created = member.post("/api/v1/examples/sales", headers=token)
        _require(created.is_success, "Could not create dataset before expiry.")
        expiring = f"/api/v1/datasets/{created.json()['dataset_id']}"
        now += 1801
        _equal(member.get(expiring).status_code, expected["missing_status"])


_CASE_CHECKS = {
    "C01": _base_profile,
    "C02": lambda expected: _outcome_values(expected, "amount", "sum"),
    "C03": lambda expected: _outcome_values(expected, "amount", "mean"),
    "C04": lambda expected: _outcome_values(expected, "units", "sum"),
    "C05": lambda expected: _group_totals(expected, "region"),
    "C06": lambda expected: _group_totals(expected, "product"),
    "C07": lambda expected: _filtered_orders(expected, "status", "eq", "paid"),
    "C08": lambda expected: _filtered_orders(expected, "status", "eq", "pending"),
    "C09": _missing,
    "C10": _duplicate_counts,
    "C11": lambda expected: _duplicate_counts(expected, append=True),
    "C12": _distinct_customers,
    "C13": _zero_and_null,
    "C14": lambda expected: _empty_or_null(expected, empty=True),
    "C15": lambda expected: _empty_or_null(expected, empty=False),
    "C16": lambda expected: _filtered_orders(expected, "date", "gte", "2026-01-05"),
    "C17": _translations,
    "C18": _unknown_column,
    "C19": _bom,
    "C20": _locale,
    "C21": _literal_strings,
    "C22": _malformed,
    "C23": _invalid_types,
    "C24": _limits,
    "C25": _bar_chart,
    "C26": _too_many_bars,
    "C27": _export_safety,
    "C28": _untrusted_cell,
    "C29": _strict_plan,
    "C30": _invalid_graph,
    "C31": _provider_failures,
    "C32": _sessions,
}


def _report_case(case: dict, category: str, check: Callable, mode: str) -> dict:
    label = case.get("title", case.get("question", ""))
    report = {"id": case["id"], "title": label, "category": category, "mode": mode, "passed": True}
    try:
        check()
    except Exception as error:
        report.update(passed=False, error=f"{type(error).__name__}: {error}")
    return report


def run_suite(suite_path: Path | str | None = None) -> dict:
    """Run the offline cases, controlled provider simulations and held-out questions."""
    if suite_path is None:
        suite = json.loads(_DATA.joinpath("evaluation_cases.json").read_text(encoding="utf-8"))
    else:
        suite = json.loads(Path(suite_path).read_text(encoding="utf-8"))
    if suite.get("schema_version") != "1.0":
        raise ValueError("Evaluation suite requires schema_version 1.0.")

    cases = []
    for case in suite["deterministic"]:
        check = _CASE_CHECKS[case["id"]]
        mode = "mock-http" if case["id"] in {"C28", "C31"} else "demo"
        cases.append(_report_case(case, "deterministic", lambda: check(case["expected"]), mode))
    dataset = _sample()
    for case in suite["held_out_planning"]:
        cases.append(
            _report_case(case, "held_out_planning", lambda: _held_out(dataset, case), "demo")
        )
    summary = {}
    for category in ("deterministic", "held_out_planning"):
        matches = [case for case in cases if case["category"] == category]
        summary[category] = {
            "passed": sum(case["passed"] for case in matches),
            "total": len(matches),
        }
    return {"schema_version": "1.0", "real_provider_calls": 0, "summary": summary, "cases": cases}
