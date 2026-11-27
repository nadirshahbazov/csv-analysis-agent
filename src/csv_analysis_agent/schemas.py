"""Public import, plan and answer contracts."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, model_validator

Kind = Literal["string", "integer", "decimal", "boolean", "date"]
Mode = Literal["demo", "openai_compatible"]
Identifier = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,39}$")]
Ref = Annotated[str, Field(min_length=1, max_length=40)]
ColumnName = Annotated[str, Field(min_length=1, max_length=128)]
Value = StrictStr | StrictInt | StrictBool
Op = Literal["count_rows", "count_nonnull", "nunique", "sum", "mean", "min", "max"]
Check = Literal[
    "missing", "full_row_duplicates", "key_duplicates", "type_errors", "constant_columns"
]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ImportOptions(Contract):
    encoding: Literal["utf-8", "utf-8-sig"] = "utf-8"
    delimiter: Literal[",", ";", "\t"] | None = None
    decimal_separator: Literal[".", ","] | None = None
    thousands_separator: Literal[",", ".", " ", "'"] | None = None
    null_markers: list[Annotated[str, Field(max_length=128)]] = Field(
        default_factory=lambda: [""], max_length=25
    )
    date_format: Annotated[str, Field(min_length=1, max_length=48)] = "%Y-%m-%d"

    @model_validator(mode="after")
    def compatible_separators(self):
        if self.thousands_separator is not None and (
            self.decimal_separator is None or self.thousands_separator == self.decimal_separator
        ):
            raise ValueError("Thousands separators require a different explicit decimal separator.")
        if len(self.null_markers) != len(set(self.null_markers)):
            raise ValueError("Null markers must be unique.")
        return self


class ColumnConfiguration(Contract):
    name: ColumnName
    type: Kind


class DatasetConfiguration(Contract):
    schema_version: Literal["1.0"] = "1.0"
    import_options: ImportOptions = Field(default_factory=ImportOptions)
    columns: list[ColumnConfiguration] | None = Field(default=None, min_length=1, max_length=200)


class InputArgs(Contract):
    input_ref: Ref


class DescribeArgs(InputArgs):
    columns: list[ColumnName] | None = Field(default=None, min_length=1, max_length=200)
    preview_limit: StrictInt = Field(default=20, ge=0, le=50)


class Condition(Contract):
    column: ColumnName
    operator: Literal[
        "eq", "ne", "lt", "lte", "gt", "gte", "in", "not_in", "is_null", "not_null", "contains"
    ]
    value: Value | list[Value] | None = None

    @model_validator(mode="after")
    def check_operand(self):
        if self.operator in {"is_null", "not_null"}:
            if "value" in self.model_fields_set:
                raise ValueError("A null operator forbids value.")
        elif self.operator in {"in", "not_in"}:
            if not isinstance(self.value, list) or not 1 <= len(self.value) <= 100:
                raise ValueError("Membership operators require a list of 1 to 100 values.")
        elif self.value is None or isinstance(self.value, list):
            raise ValueError("This operator requires one scalar.")
        return self


class FilterArgs(InputArgs):
    combination: Literal["all", "any"] = "all"
    conditions: list[Condition] = Field(min_length=1, max_length=10)
    preview_limit: StrictInt = Field(default=20, ge=0, le=50)


class Metric(Contract):
    id: Identifier
    operation: Op
    column: ColumnName | None = None

    @model_validator(mode="after")
    def check_column(self):
        if self.operation == "count_rows" and "column" in self.model_fields_set:
            raise ValueError("count_rows does not take a column.")
        if self.operation != "count_rows" and self.column is None:
            raise ValueError("A metric column is required.")
        return self


class Sort(Contract):
    column: ColumnName
    direction: Literal["asc", "desc"]


class AggregateArgs(InputArgs):
    group_by: list[ColumnName] = Field(default_factory=list, max_length=3)
    metrics: list[Metric] = Field(min_length=1, max_length=6)
    sort: list[Sort] = Field(default_factory=list, max_length=9)
    top_n: StrictInt | None = Field(default=None, ge=1, le=500)

    @model_validator(mode="after")
    def require_sort(self):
        if self.top_n is not None and not self.sort:
            raise ValueError("Top-N requires an explicit sort.")
        return self


class QualityArgs(InputArgs):
    checks: list[Check] = Field(min_length=1, max_length=5)
    key_columns: list[ColumnName] | None = Field(default=None, min_length=1, max_length=3)
    sample_limit: StrictInt = Field(default=20, ge=0, le=50)

    @model_validator(mode="after")
    def require_keys(self):
        if ("key_duplicates" in self.checks) != (self.key_columns is not None):
            raise ValueError("key_columns must be supplied precisely when checking key_duplicates.")
        return self


class ChartArgs(InputArgs):
    kind: Literal["bar", "line", "histogram"]
    x: ColumnName
    y: ColumnName | None = None
    title: Annotated[str, Field(max_length=120)] | None = None
    bins: StrictInt = Field(default=10, ge=1, le=50)

    @model_validator(mode="after")
    def check_axis(self):
        if self.kind == "histogram":
            if "y" in self.model_fields_set:
                raise ValueError("Histogram accepts x only.")
        elif self.y is None or "bins" in self.model_fields_set:
            raise ValueError("Bar/line requires y. Bins are for histograms.")
        return self


class DescribeStep(Contract):
    id: Identifier
    tool: Literal["describe_dataset"]
    args: DescribeArgs


class FilterStep(Contract):
    id: Identifier
    tool: Literal["filter_rows"]
    args: FilterArgs


class AggregateStep(Contract):
    id: Identifier
    tool: Literal["aggregate"]
    args: AggregateArgs


class QualityStep(Contract):
    id: Identifier
    tool: Literal["check_quality"]
    args: QualityArgs


class ChartStep(Contract):
    id: Identifier
    tool: Literal["make_chart"]
    args: ChartArgs


Step = Annotated[
    DescribeStep | FilterStep | AggregateStep | QualityStep | ChartStep,
    Field(discriminator="tool"),
]


class Plan(Contract):
    schema_version: Literal["1.0"]
    dataset_fingerprint: Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]
    question: Annotated[str, Field(min_length=1, max_length=2000)]
    status: Literal["ready", "needs_clarification", "unsupported"]
    clarification: Annotated[str, Field(min_length=1, max_length=800)] | None = None
    steps: list[Step] = Field(max_length=8)

    @model_validator(mode="after")
    def check_steps(self):
        if self.status == "ready" and (not self.steps or self.clarification is not None):
            raise ValueError("Ready plans require steps and no clarification.")
        if self.status != "ready" and (self.steps or not self.clarification):
            raise ValueError("A non-ready plan requires a clarification and no steps.")
        return self


class Fact(Contract):
    label: str
    value: str | int | bool | None
    evidence_id: str


class Evidence(Contract):
    id: str
    step_id: str
    operation: str
    arguments: dict
    row_count: int
    runtime_ms: float
    dataset_fingerprint: str
    details: dict


class Table(Contract):
    id: str
    evidence_id: str
    columns: list[ColumnConfiguration]
    rows: list[dict]
    omitted_rows: int = 0


class Chart(Contract):
    id: str
    evidence_id: str
    kind: Literal["bar", "line", "histogram"]
    x: str
    y: str | None = None
    title: str
    labels: list[str] = Field(default_factory=list)
    values: list[str | int | None] = Field(default_factory=list)
    bins: list[float] = Field(default_factory=list)
    missing_count: int = 0
    png: bytes = Field(exclude=True)


class Execution(Contract):
    tool_calls: int = 0
    model_calls: int = 0
    trace: list[dict] = Field(default_factory=list)


class Analysis(Contract):
    analysis_id: str
    status: Literal["ready", "needs_clarification", "unsupported"]
    mode: Mode
    question: str
    facts: list[Fact] = Field(default_factory=list)
    tables: list[Table] = Field(default_factory=list)
    charts: list[Chart] = Field(default_factory=list)
    explanation: str
    evidence: list[Evidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    execution: Execution = Field(default_factory=Execution)


class Explanation(Contract):
    text: Annotated[str, Field(min_length=1, max_length=800)]
    evidence_ids: list[Annotated[str, Field(max_length=60)]] = Field(min_length=1, max_length=8)


class AnalysisRequest(Contract):
    dataset_id: Annotated[str, Field(min_length=1, max_length=64)]
    question: Annotated[str, Field(min_length=1, max_length=2000)]
    mode: Mode | None = None
