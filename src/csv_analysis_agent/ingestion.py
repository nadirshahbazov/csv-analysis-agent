"""Strict, bounded CSV decoding with immutable raw cells and explicit typed views."""

import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import PurePath

import pandas as pd

from .errors import AppError
from .schemas import DatasetConfiguration, ImportOptions, Kind

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 100_000
MAX_COLUMNS = 200
MAX_CELLS = 2_000_000
MAX_FIELD = 16_384
SUPPORTED_DELIMITERS = (",", ";", "\t")
INTEGER = re.compile(r"[+-]?(?:0|[1-9][0-9]*)\Z")
ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
LOCAL_DATE = re.compile(r"[0-9]{1,2}([./-])[0-9]{1,2}\1[0-9]{4}\Z")
DECIMAL_LOOKING = re.compile(r"[+-]?[0-9]+(?:[.,][0-9]+)+\Z")
ARCHIVE_SIGNATURES = (b"PK\x03\x04", b"PK\x05\x06", b"\x1f\x8b", b"BZh", b"\xfd7zXZ", b"7z\xbc\xaf")


def wire_value(value):
    if isinstance(value, Decimal):
        return format(value, "f")
    return value.isoformat() if isinstance(value, date) else value


def _limit_error(message: str) -> AppError:
    return AppError("input_limit", message, status_code=413)


def _records(
    text: str, delimiter: str, *, partial: bool = False
) -> Iterator[tuple[int, tuple[str, ...]]]:
    """Return strict CSV records; an empty tuple denotes a blank physical record."""
    field_chars: list[str] = []
    cells: list[str] = []
    state = "start"
    line = start_line = 1
    index = 0
    field_length = 0

    def append_char(char: str) -> None:
        nonlocal field_length
        field_length += len(char)
        if field_length > MAX_FIELD:
            raise _limit_error(f"Field exceeds {MAX_FIELD:,} characters near line {start_line}.")
        field_chars.append(char)

    def add_cell() -> None:
        nonlocal field_length
        if len(cells) == MAX_COLUMNS:
            raise _limit_error(f"CSV record at line {start_line} exceeds {MAX_COLUMNS} columns.")
        cells.append("".join(field_chars))
        field_chars.clear()
        field_length = 0

    while index < len(text):
        char = text[index]
        index += 1
        newline = char in "\r\n"
        if char == "\r" and index < len(text) and text[index] == "\n":
            char = "\r\n"
            index += 1
        if state == "quoted":
            if char == '"':
                if index < len(text) and text[index] == '"':
                    append_char('"')
                    index += 1
                else:
                    state = "closed"
            else:
                append_char(char)
                line += newline
        elif char == delimiter:
            add_cell()
            state = "start"
        elif newline:
            if cells or state != "start":
                add_cell()
            yield start_line, tuple(cells)
            cells.clear()
            state = "start"
            line += 1
            start_line = line
        elif state == "closed" or (char == '"' and state != "start"):
            raise AppError(
                "malformed_csv", f"Unexpected character or quote at line {line}.", status_code=422
            )
        elif char == '"':
            state = "quoted"
        else:
            state = "plain"
            append_char(char)
    if partial:
        return
    if state == "quoted":
        raise AppError(
            "malformed_csv",
            f"Unclosed quoted field starting near line {start_line}.",
            status_code=422,
        )
    if cells or state != "start":
        add_cell()
        yield start_line, tuple(cells)


def _delimiter(text: str) -> str:
    sample = text[:65_536]
    # A bounded sample can end inside a quoted multi-line record.
    partial = len(sample) < len(text)
    candidates: list[tuple[str, int]] = []
    for delimiter in SUPPORTED_DELIMITERS:
        widths = []
        try:
            for _, cells in _records(sample, delimiter, partial=partial):
                if cells:
                    widths.append(len(cells))
                if len(widths) >= 20:
                    break
        except AppError:
            continue
        if widths and widths[0] > 1:
            candidates.append((delimiter, sum(width == widths[0] for width in widths)))
    if not candidates:
        # A genuinely single-column CSV uses comma by convention. Preserve malformed
        # quoting diagnostics from the full parser.
        return ","
    best = max(score for _, score in candidates)
    chosen = [delimiter for delimiter, score in candidates if score == best]
    if len(chosen) != 1:
        raise AppError(
            "ambiguous_delimiter",
            "Multiple delimiters are plausible. Select comma, semicolon or tab.",
            status_code=422,
        )
    return chosen[0]


def _read(raw: bytes, options: ImportOptions):
    if len(raw) > MAX_BYTES:
        raise _limit_error("This file exceeds the 5 MiB upload limit.")
    if raw.startswith(ARCHIVE_SIGNATURES):
        raise AppError("unsupported_format", "Upload an uncompressed text CSV.", status_code=415)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AppError(
            "unsupported_encoding", "Save the CSV as UTF-8 and upload it again.", status_code=415
        ) from exc
    if "\x00" in text:
        raise AppError("unsupported_format", "The CSV contains binary data.", status_code=415)
    delimiter = options.delimiter or _delimiter(text)
    header = ()
    rows = []
    skipped = 0
    for line, cells in _records(text, delimiter):
        if not cells:
            skipped += 1
            continue
        if not header:
            if any(not x.strip() for x in cells) or len(cells) != len(set(cells)):
                raise AppError(
                    "invalid_header",
                    f"Headers at line {line} must be nonempty and unique.",
                    status_code=422,
                )
            if any(len(x) > 128 for x in cells):
                raise _limit_error("Column headers must contain at most 128 characters.")
            header = cells
            continue
        if len(cells) != len(header):
            raise AppError(
                "invalid_width",
                f"Line {line} has {len(cells)} fields; expected {len(header)}.",
                status_code=422,
            )
        if len(rows) >= MAX_ROWS or (len(rows) + 1) * len(header) > MAX_CELLS:
            raise _limit_error("The CSV exceeds 100,000 rows or 2,000,000 cells.")
        rows.append(cells)
    if not rows:
        raise AppError(
            "empty_dataset", "Supply a header and at least one data record.", status_code=422
        )
    encoding = "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"
    return header, tuple(rows), skipped, delimiter, encoding


def _decimal(value: str, options: ImportOptions) -> Decimal:
    if options.decimal_separator is None:
        raise ValueError("Select the decimal separator before converting decimals.")
    separator = re.escape(options.decimal_separator)
    integer_part = r"[0-9]+"
    if options.thousands_separator is not None:
        thousands = re.escape(options.thousands_separator)
        integer_part = rf"(?:[0-9]+|[0-9]{{1,3}}(?:{thousands}[0-9]{{3}})+)"
    if not re.fullmatch(rf"[+-]?{integer_part}(?:{separator}[0-9]+)?", value):
        raise ValueError("Invalid decimal for the selected separators.")
    normalized = value
    if options.thousands_separator is not None:
        normalized = normalized.replace(options.thousands_separator, "")
    number = Decimal(normalized.replace(options.decimal_separator, "."))
    parts = number.as_tuple()
    if len(parts.digits) > 28 or parts.exponent < -12:
        raise ValueError("Decimals support 28 significant digits and up to 12 fractional places.")
    return number


def convert(value: str, kind: Kind, options: ImportOptions):
    if kind == "string":
        return value
    if kind == "decimal":
        return _decimal(value, options)
    if kind == "integer":
        if not INTEGER.fullmatch(value) or len(value.lstrip("+-")) > 19:
            raise ValueError("Use a signed 64-bit integer without leading zeroes.")
        parsed = int(value)
        if not -(2**63) <= parsed < 2**63:
            raise ValueError("The integer exceeds the signed 64-bit range.")
        return parsed
    if kind == "boolean":
        if value.lower() not in {"true", "false"}:
            raise ValueError("Boolean values must be true or false.")
        return value.lower() == "true"
    try:
        parsed_date = datetime.strptime(value, options.date_format).date()
    except ValueError:
        raise ValueError("Date does not match the specified format or is invalid.") from None
    if options.date_format == "%Y-%m-%d" and not ISO_DATE.fullmatch(value):
        raise ValueError("Use the ISO date format YYYY-MM-DD.")
    return parsed_date


def _proposal(values: list[str]) -> Kind:
    if not values:
        return "string"
    if all(value.lower() in {"true", "false"} for value in values):
        return "boolean"
    if all(INTEGER.fullmatch(value) for value in values):
        return "integer"
    if all(ISO_DATE.fullmatch(value) or LOCAL_DATE.fullmatch(value) for value in values):
        return "date"
    if all(INTEGER.fullmatch(value) or DECIMAL_LOOKING.fullmatch(value) for value in values):
        return "decimal"
    return "string"


@dataclass(frozen=True, slots=True)
class ConversionDiagnostics:
    counts_by_row: dict[int, int]
    samples: list[dict]


class TypeConversionError(AppError):
    def __init__(self, diagnostics: ConversionDiagnostics):
        self.diagnostics = diagnostics
        super().__init__(
            "type_conversion",
            "Some values do not match the schema. Inspect the samples and adjust the type or locale.",
            status_code=422,
            details={
                "count": sum(diagnostics.counts_by_row.values()),
                "samples": diagnostics.samples,
            },
        )


@dataclass(slots=True)
class Dataset:
    raw: bytes
    filename: str
    rows: tuple[tuple[str, ...], ...]
    typed: pd.DataFrame
    configuration: DatasetConfiguration
    fingerprint: str
    delimiter: str
    encoding: str
    skipped_blank_records: int
    proposals: dict[str, Kind]
    diagnostics: ConversionDiagnostics | None = None

    @property
    def columns(self) -> tuple[str, ...]:
        return tuple(self.typed.columns)

    @property
    def kinds(self) -> dict[str, Kind]:
        return dict(zip(self.columns, self.typed.attrs["kinds"], strict=True))

    def preview(
        self, indices: Sequence[int], columns: Sequence[str], *, raw: bool = False
    ) -> list[dict]:
        if raw:
            positions = [self.columns.index(column) for column in columns]
            return [
                dict(zip(columns, (self.rows[i][j] for j in positions), strict=True))
                for i in indices
            ]
        values = (
            self.typed.loc[:, list(columns)].iloc[list(indices)].itertuples(index=False, name=None)
        )
        return [dict(zip(columns, map(wire_value, row), strict=True)) for row in values]

    def profile(self) -> dict:
        columns = []
        for name, kind in self.kinds.items():
            values = self.typed[name].tolist()
            known = [value for value in values if value is not None]
            metadata = {
                "name": name,
                "type": kind,
                "proposed_type": self.proposals[name],
                "null_count": len(values) - len(known),
                "min": None,
                "max": None,
            }
            if kind in {"integer", "decimal"} and known:
                metadata.update(min=wire_value(min(known)), max=wire_value(max(known)))
            columns.append(metadata)
        return {
            "filename": self.filename,
            "row_count": len(self.rows),
            "column_count": len(self.columns),
            "columns": columns,
            "preview": self.preview(range(min(20, len(self.rows))), self.columns, raw=True),
            "delimiter": self.delimiter,
            "encoding": self.encoding,
            "skipped_blank_records": self.skipped_blank_records,
            "schema": self.configuration.model_dump(mode="json"),
            "needs_schema_review": self.configuration.columns is None,
        }

    def reconfigure(self, configuration: DatasetConfiguration) -> "Dataset":
        try:
            return import_dataset(self.raw, self.filename, configuration)
        except TypeConversionError as exc:
            self.diagnostics = exc.diagnostics
            raise


def _typed(rows, header, configuration):
    options = configuration.import_options
    names_and_kinds = {column.name: column.type for column in configuration.columns or []}
    if configuration.columns is not None and (
        len(names_and_kinds) != len(configuration.columns) or set(names_and_kinds) != set(header)
    ):
        raise AppError(
            "invalid_schema",
            "Supply one type for each CSV column, without duplicate or unknown names.",
            status_code=422,
        )
    data: dict[str, list] = {}
    kinds = []
    proposals = {}
    null_markers = set(options.null_markers)
    samples = []
    error_counts: Counter[int] = Counter()
    for index, name in enumerate(header):
        kind = names_and_kinds.get(name, "string")
        kinds.append(kind)
        proposals[name] = _proposal(
            [row[index] for row in rows[:2000] if row[index] not in null_markers]
        )
        converted = []
        for number, row in enumerate(rows, start=1):
            value = row[index]
            try:
                converted.append(None if value in null_markers else convert(value, kind, options))
            except ValueError as exc:
                error_counts[number - 1] += 1
                if len(samples) < 50:
                    samples.append(
                        {"row": number, "column": name, "value": value[:256], "message": str(exc)}
                    )
        data[name] = converted
    if error_counts:
        raise TypeConversionError(ConversionDiagnostics(dict(error_counts), samples))
    frame = pd.DataFrame(data, dtype=object)
    frame.attrs["kinds"] = kinds
    return frame, proposals


def import_dataset(
    raw: bytes, filename: str, configuration: DatasetConfiguration | None = None
) -> Dataset:
    configuration = configuration or DatasetConfiguration()
    header, rows, skipped, delimiter, encoding = _read(raw, configuration.import_options)
    frame, proposals = _typed(rows, header, configuration)
    canonical = json.dumps(
        configuration.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    fingerprint = "sha256:" + hashlib.sha256(raw + b"\x00" + canonical.encode()).hexdigest()
    basename = PurePath(filename.replace("\\", "/")).name
    name = "".join(char for char in basename if char.isprintable()).strip()[:128] or "dataset.csv"
    return Dataset(
        raw, name, rows, frame, configuration, fingerprint, delimiter, encoding, skipped, proposals
    )
