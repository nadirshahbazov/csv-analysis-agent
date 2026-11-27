"""Offline and optional live CSV workflows without a running server."""

import argparse
import json
import sys
from pathlib import Path

import uvicorn
from pydantic import ValidationError

from .agent import analyze, execute_plan
from .app import example_data
from .errors import AppError
from .exports import export
from .ingestion import MAX_BYTES, import_dataset
from .provider import Provider, Settings
from .schemas import DatasetConfiguration, Plan


def parser() -> argparse.ArgumentParser:
    command = argparse.ArgumentParser(description="Analyze local CSV data through bounded tools.")
    sub = command.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="Start the loopback web application")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    demo = sub.add_parser("demo", help="Profile and chart synthetic sales in Offline rules mode")
    demo.add_argument("--output-dir", type=Path, default=Path("artifacts/demo"))
    profile = sub.add_parser("profile", help="Inspect a local CSV")
    ask = sub.add_parser("ask", help="Analyze a local CSV")
    for item in (profile, ask):
        item.add_argument("file", type=Path, help="Local CSV")
        item.add_argument("--schema", type=Path, help="Optional local JSON schema")
    ask.add_argument("--question", required=True)
    ask.add_argument("--mode", choices=["demo", "openai_compatible"])
    ask.add_argument("--format", choices=["json", "md"], default="md")
    ask.add_argument("--output-dir", type=Path)
    evaluate = sub.add_parser("evaluate", help="Run the independent offline acceptance suite")
    evaluate.add_argument("--suite", type=Path)
    evaluate.add_argument("--output", type=Path)
    return command


def _read_input(path: Path, schema: Path | None):
    try:
        config = None
        if schema is not None:
            with schema.open("rb") as handle:
                config = DatasetConfiguration.model_validate_json(handle.read(32_769))
        with path.open("rb") as handle:
            return import_dataset(handle.read(MAX_BYTES + 1), path.name, config)
    except OSError as exc:
        raise AppError(
            "unreadable_file",
            "Check that the supplied CSV and schema files are readable local files.",
            status_code=422,
        ) from exc
    except ValidationError as exc:
        raise AppError(
            "invalid_schema", "The supplied file does not match the import schema.", status_code=422
        ) from exc


def _artifacts(analysis, directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for kind in ("json", "md", "csv", "png"):
        if kind == "csv" and not analysis.tables or kind == "png" and not analysis.charts:
            continue
        (directory / f"analysis.{kind}").write_bytes(export(analysis, kind))


def _demo(directory: Path) -> int:
    data = example_data()
    plan = Plan.model_validate(
        {
            "schema_version": "1.0",
            "dataset_fingerprint": data.fingerprint,
            "question": "Profile the sales dataset, check quality and chart the total amount by region.",
            "status": "ready",
            "steps": [
                {"id": "profile", "tool": "describe_dataset", "args": {"input_ref": "dataset"}},
                {
                    "id": "quality",
                    "tool": "check_quality",
                    "args": {
                        "input_ref": "dataset",
                        "checks": ["missing", "full_row_duplicates", "key_duplicates"],
                        "key_columns": ["order_id"],
                    },
                },
                {
                    "id": "totals",
                    "tool": "aggregate",
                    "args": {
                        "input_ref": "dataset",
                        "group_by": ["region"],
                        "metrics": [{"id": "total_amount", "operation": "sum", "column": "amount"}],
                    },
                },
                {
                    "id": "chart",
                    "tool": "make_chart",
                    "args": {
                        "input_ref": "totals",
                        "kind": "bar",
                        "x": "region",
                        "y": "total_amount",
                        "title": "Sales amount by region",
                    },
                },
            ],
        }
    )
    summary = execute_plan(data, plan)
    _artifacts(summary, directory)
    print("Offline rules | Synthetic sales")
    print(summary.explanation)
    for row in summary.tables[-1].rows:
        print(f"{row['region']}: {row['total_amount']}")
    print(f"Reports and chart saved in {directory}")
    return 0


def _run(args) -> int:
    if args.command == "serve":
        uvicorn.run(
            "csv_analysis_agent.app:create_app",
            factory=True,
            host=args.host,
            port=args.port,
            access_log=False,
        )
        return 0
    if args.command == "demo":
        return _demo(args.output_dir)
    if args.command == "evaluate":
        from .evaluation import run_suite

        result = run_suite(args.suite)
        verdict = json.dumps(result, ensure_ascii=False, indent=2)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(verdict + "\n", encoding="utf-8")
        print(verdict)
        return 1 if any(not case["passed"] for case in result["cases"]) else 0
    data = _read_input(args.file, args.schema)
    if args.command == "profile":
        print(json.dumps(data.profile(), ensure_ascii=False, indent=2))
        return 0
    settings = Settings.from_env()
    mode = args.mode or settings.provider
    provider = (
        Provider(settings, max_calls=4, timeout_seconds=20, deadline_seconds=60)
        if mode == "openai_compatible" and settings.live_available
        else None
    )
    answer = analyze(data, args.question, mode, provider)
    if args.output_dir:
        _artifacts(answer, args.output_dir)
    print(export(answer, args.format).decode("utf-8"), end="")
    return 0 if answer.status == "ready" else 3


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        return _run(args)
    except AppError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 4 if exc.status_code in {502, 504} or exc.code == "provider_unavailable" else 2
    except OSError:
        print("Could not read or write the specified output path.", file=sys.stderr)
        return 2
    except Exception:
        print("The application encountered an internal error.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
