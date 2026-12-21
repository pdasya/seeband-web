"""Checks a parse request, reads the text in the calculation pool and converts the outcome."""

import re
from functools import cache
from http import HTTPStatus

from seeband_core.data_parser import LoadedQuantity, ParsedTable, ParseIssue, parse_table, si_column
from seeband_core.demo_dataset import demo_table_text, load_demo_dataset
from seeband_core.interpolation import InterpolatedData, interpolation_grid_k
from seeband_core.model_interface import Measurement

from seeband_api.domains.parse.schemas import (
    ColumnRead,
    DemoNoise,
    DemoResponse,
    InterpolatedResponse,
    IssueResponse,
    MeasurementResponse,
    ParseRequest,
    ParseResponse,
)
from seeband_api.domains.parse.worker import FitRange, ParseOutcome, UnknownColumn, parse
from seeband_api.shared.calc_pool import ClientPool
from seeband_api.shared.errors import ApiError, ErrorDetail
from seeband_api.shared.json_values import finite_or_none
from seeband_api.shared.request_logging import log_calculation_failure

PREVIEW_ROWS = 10
# The core gives a warning per line of text before a table, and limits the other kinds.
MAX_PREAMBLE_WARNINGS = 100

# A line that starts like a number, after spaces or tabs. The parser reads such a line as a row, so
# counting them is a cheap upper bound on its rows that refuses a long text before the pool reads
# it. A row after other blanks goes uncounted, and the parser's own count still applies to it.
# A bare carriage return ends a line too, as for the parser.
_ROW_START = re.compile(r"(?:^|\r)[ \t]*[+-]?(?:\d|\.\d)", re.MULTILINE)


def _more_rows_than(text: str, limit: int) -> bool:
    """Whether the text certainly holds more rows than `limit`, stopping once it does."""
    for count, _ in enumerate(_ROW_START.finditer(text), start=1):
        if count > limit:
            return True
    return False


def _refuse(code: str, message: str, location: list[str | int]) -> ApiError:
    detail = ErrorDetail(location=["body", *location], code=code, message=message)
    return ApiError(
        HTTPStatus.UNPROCESSABLE_CONTENT, "invalid_parse_request", "Invalid request", [detail]
    )


def _issue(issue: ParseIssue) -> IssueResponse:
    return IssueResponse(
        code=issue.code, line=issue.line, column=issue.column, direction=issue.direction
    )


def _measurement(measurement: Measurement, loaded_as: LoadedQuantity) -> MeasurementResponse:
    temperature_k = measurement.temperature_k
    return MeasurementResponse(
        temperature_k=temperature_k.tolist(),
        values=measurement.values.tolist(),
        points=temperature_k.size,
        min_temperature_k=float(temperature_k.min()),
        max_temperature_k=float(temperature_k.max()),
        loaded_as=loaded_as,
    )


def _interpolated(data: InterpolatedData) -> InterpolatedResponse:
    return InterpolatedResponse(
        temperature_k=data.measurement.temperature_k.tolist(),
        values=finite_or_none(data.measurement.values),
        extrapolated=data.extrapolated,
        range_limited=data.range_limited,
        measured_points_in_range=data.measured_points_in_range,
        underdetermined=data.underdetermined,
    )


def _preview_si(table: ParsedTable, rows: int) -> list[list[float | None]]:
    """The first rows in SI, through the core, as only it holds the units."""
    converted: list[list[float] | None] = []
    for index in range(len(table.columns)):
        column = si_column(table, index, rows)
        converted.append(None if column is None else column.tolist())
    return [
        [None if values is None else values[row] for values in converted] for row in range(rows)
    ]


def to_parse_response(outcome: ParseOutcome) -> ParseResponse:
    table = outcome.table
    columns = table.columns
    row_count = len(table.lines)
    preview_rows = min(row_count, PREVIEW_ROWS)
    preamble = [issue for issue in table.warnings if issue.code == "preamble_skipped"]
    others = [issue for issue in table.warnings if issue.code != "preamble_skipped"]
    return ParseResponse(
        headers=list(table.headers) if table.headers is not None else None,
        column_count=table.column_count or len(table.headers or ()),
        row_count=row_count,
        preview=[[float(column[row]) for column in columns] for row in range(preview_rows)],
        preview_text=[[texts[row] for texts in table.texts] for row in range(preview_rows)],
        preview_si=_preview_si(table, preview_rows),
        mapping=[
            ColumnRead(
                column=column,
                role=role,
                unit=table.units.get(column),
                unit_source=table.unit_sources.get(column),
            )
            for column, role in table.mapping.items()
        ],
        measurements={
            quantity: _measurement(measurement, table.loaded_as[quantity])
            for quantity, measurement in table.measurements.items()
        },
        errors=[_issue(issue) for issue in table.errors],
        warnings=[_issue(issue) for issue in (*others, *preamble[:MAX_PREAMBLE_WARNINGS])],
        warnings_omitted=max(len(preamble) - MAX_PREAMBLE_WARNINGS, 0),
        interpolated={
            quantity: _interpolated(data) for quantity, data in outcome.interpolated.items()
        },
        interpolation_failed=list(outcome.interpolation_failed),
        interpolation_failure_reasons=dict(outcome.failure_reasons),
    )


async def parse_text(body: ParseRequest, pool: ClientPool, max_points: int) -> ParseResponse:
    fit_range = None
    if body.interpolate is not None:
        fit_range = FitRange(body.interpolate.min_temperature_k, body.interpolate.max_temperature_k)
        try:
            interpolation_grid_k(fit_range.min_temperature_k, fit_range.max_temperature_k)
        except ValueError as error:
            # The core's text here is fixed, and quotes no values.
            raise _refuse("invalid_interpolation_range", str(error), ["interpolate"]) from None
    if _more_rows_than(body.text, max_points):
        raise _refuse("too_many_rows", f"At most {max_points} rows", ["text"])
    mapping = None
    units = None
    if body.mapping is not None:
        mapping = {item.column: item.role for item in body.mapping}
        units = {item.column: item.unit for item in body.mapping if item.unit is not None}
    try:
        outcome = await pool.run(parse, body.text, body.expected, mapping, fit_range, units)
    except UnknownColumn:
        raise _refuse("unknown_column", "The text has no such column", ["mapping"]) from None
    # Only reading the text can say how many rows it holds, and its size limits that work.
    if len(outcome.table.lines) > max_points:
        raise _refuse("too_many_rows", f"At most {max_points} rows", ["text"])
    for failure_type in outcome.failure_types:
        log_calculation_failure(failure_type)
    return to_parse_response(outcome)


@cache
def demo_response() -> DemoResponse:
    dataset = load_demo_dataset()
    table = parse_table(demo_table_text(dataset))
    parsed = to_parse_response(ParseOutcome(table, {}, ()))
    return DemoResponse(
        **parsed.model_dump(),
        synthetic=dataset.synthetic,
        message_key=dataset.message_key,
        known_issues=list(dataset.known_issues),
        model=dataset.model,
        fit_mode=dataset.fit_mode,
        scattering=dataset.scattering,
        true_parameters=dict(dataset.true_parameters),
        noise=DemoNoise.model_validate(dict(dataset.noise)),
    )
