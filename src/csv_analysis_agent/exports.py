"""Typed lossless JSON, spreadsheet-oriented CSV, escaped Markdown and PNG."""

import csv
import io
import re
import unicodedata

from .errors import AppError
from .schemas import Analysis, Table

MEDIA_TYPES = {
    "json": "application/json",
    "csv": "text/csv",
    "md": "text/markdown",
    "png": "image/png",
}
SPREADSHEET_NOTE = (
    "CSV prefixes dangerous text cells and headers with an apostrophe. "
    "Use JSON to retain original values and types."
)


def _spreadsheet_safe(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value)
    i = 0
    while i < len(normalized) and (
        normalized[i].isspace() or unicodedata.category(normalized[i]).startswith("C")
    ):
        i += 1
    if (i and any(char in "\t\r\n" for char in normalized[:i])) or normalized[i : i + 1] in {
        "=",
        "+",
        "-",
        "@",
    }:
        return "'" + value
    return value


def _csv(table: Table) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow([_spreadsheet_safe(column.name) for column in table.columns])
    for row in table.rows:
        writer.writerow(
            [
                _spreadsheet_safe(value)
                if isinstance(value, str) and column.type == "string"
                else value
                for column in table.columns
                for value in [row[column.name]]
            ]
        )
    return buffer.getvalue().encode("utf-8")


MARKDOWN_META = re.compile(r"([\x5c`*_{}\[\]()#+.!|~=>-])")


def _md(value) -> str:
    text = "null" if value is None else str(value)
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = text.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    return MARKDOWN_META.sub(r"\\\1", text)


def markdown(analysis: Analysis) -> bytes:
    mode = "Offline rules" if analysis.mode == "demo" else "Live AI"
    sections = [
        "# CSV analysis",
        f"Mode — {mode}",
        f"Question — {_md(analysis.question)}",
        _md(analysis.explanation),
    ]
    if analysis.facts:
        sections.append(
            "\n".join(
                f"- **{_md(item.label)}** — {_md(item.value)} (evidence `{item.evidence_id}`)"
                for item in analysis.facts
            )
        )
    for index, table in enumerate(analysis.tables, start=1):
        columns = [column.name for column in table.columns]
        lines = [
            f"## Table {index}",
            f"Evidence `{table.evidence_id}`",
            "| " + " | ".join(map(_md, columns)) + " |",
            "| " + " | ".join("---" for _ in columns) + " |",
        ]
        lines.extend(
            "| " + " | ".join(_md(row[column]) for column in columns) + " |" for row in table.rows
        )
        if table.omitted_rows:
            lines.append(f"\nOmitted rows or groups — {table.omitted_rows:,}")
        sections.append("\n".join(lines))
    if analysis.charts:
        sections.append(
            "## Charts\n\n"
            + "\n".join(
                f"- {_md(chart.title)} ({chart.kind}, evidence `{chart.evidence_id}`, {chart.missing_count} missing)"
                for chart in analysis.charts
            )
        )
    if analysis.warnings:
        sections.append(
            "## Warnings\n\n" + "\n".join(f"- {_md(warning)}" for warning in analysis.warnings)
        )
    if analysis.evidence:
        sections.append(
            "## Evidence\n\n"
            + "\n".join(
                f"- `{item.id}` · {_md(item.operation)} · {item.row_count:,} rows"
                for item in analysis.evidence
            )
        )
    return ("\n\n".join(sections) + "\n").encode()


def export(analysis: Analysis, format: str, item_id: str | None = None) -> bytes:
    if format not in MEDIA_TYPES:
        raise AppError("invalid_export", "Choose JSON, CSV, Markdown or PNG.", status_code=422)
    if format == "json":
        return (analysis.model_dump_json(indent=2) + "\n").encode()
    if format == "md":
        return markdown(analysis)
    items = analysis.tables if format == "csv" else analysis.charts
    if item_id is None:
        item = items[-1] if items else None
    else:
        item = next((entry for entry in items if entry.id == item_id), None)
    if item is None:
        raise AppError(
            "export_unavailable",
            f"No matching {format.upper()} result is available.",
            status_code=404,
        )
    return _csv(item) if format == "csv" else item.png
