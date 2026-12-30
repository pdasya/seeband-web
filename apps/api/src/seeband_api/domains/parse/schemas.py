"""Request and response models of `POST /api/parse`, with the contract's examples."""

from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, Field, model_validator
from seeband_core.data_parser import Direction, IssueCode, LoadedQuantity, Role, Unit, UnitSource
from seeband_core.interpolation import InterpolationFailure
from seeband_core.model_interface import Quantity

from seeband_api.shared.request_checks import bounded

# About 50000 rows of 40 characters, which take about 0.2 s, or 500000 very short rows, about 1.4 s.
# The example files are under 2 KB.
MAX_TEXT_CHARACTERS = 2_000_000

PositiveFloat = Annotated[float, Field(gt=0, allow_inf_nan=False, strict=True)]


class ColumnRole(BaseModel):
    """What a column holds, and the unit its values are written in. Columns count from 0.

    In a request, `unit` is a user's choice, and without it the column's header unit, or SI,
    applies. In an answer it is the unit the column was read in. `input-data.md` of the core lists
    the units of each quantity.
    """

    column: Annotated[int, Field(ge=0, strict=True)]
    role: Role
    unit: Unit | None = None


class ColumnRead(ColumnRole):
    """A column as the parser read it. `unit_source` says where its unit came from: `chosen` by the
    request, named by the column's `header`, or SI by `default`, as nothing named one. It is left
    out where `unit` is, as with errors."""

    unit_source: UnitSource | None = None


class InterpolationRange(BaseModel):
    min_temperature_k: PositiveFloat
    max_temperature_k: PositiveFloat

    @model_validator(mode="after")
    def _range_is_ordered(self) -> Self:
        if self.min_temperature_k >= self.max_temperature_k:
            raise ValueError("min_temperature_k must be below max_temperature_k")
        return self


class ParseRequest(BaseModel):
    """A text to read, as the client read it from a file or table.

    `expected` names the quantity of a file meant to hold one, and `conductivity` reads its values
    as sigma, which comes back as the resistivity 1/sigma. `mapping` replaces the suggested columns
    with a user's choice, and the text is sent again each time, as the API keeps nothing.
    `interpolate` asks for each quantity on a grid within this range and its measured range.
    """

    text: Annotated[str, Field(max_length=MAX_TEXT_CHARACTERS)]
    expected: LoadedQuantity | None = None
    # A line holds at most 2000 characters, so a text has at most 1000 columns.
    mapping: Annotated[list[ColumnRole], *bounded(1000)] | None = None
    interpolate: InterpolationRange | None = None

    @model_validator(mode="after")
    def _columns_are_distinct(self) -> Self:
        columns = [item.column for item in self.mapping or ()]
        if len(set(columns)) != len(columns):
            raise ValueError("A mapping names each column once")
        return self


class IssueResponse(BaseModel):
    """A problem in the data, as a code a client translates, in `input-data.md` of the core.

    `line` counts every line of the text from 1, and `column` from 0. `direction` says, for
    `implausible_magnitude`, whether the largest |value| is `above` the quantity's upper limit or
    `below` its lower one. No issue carries a measured value.
    """

    code: IssueCode
    line: int | None = None
    column: int | None = None
    direction: Direction | None = None


class MeasurementResponse(BaseModel):
    """Measured data sorted by temperature, in V/K, ohm m or m^3/C, and its size and range.

    `loaded_as` is what the text held: the quantity itself, or `conductivity` for a resistivity
    that the core computed as 1/sigma from a column of sigma. Its interpolation, fits and RMSE all
    use that resistivity.
    """

    temperature_k: list[float]
    values: list[float]
    points: int
    min_temperature_k: float
    max_temperature_k: float
    loaded_as: LoadedQuantity


class InterpolatedResponse(BaseModel):
    """A quantity on the interpolation grid. `null` marks a value that is not finite.

    `range_limited` means the requested range extends beyond this quantity's measured range.
    `extrapolated` is retained for compatibility and is false for new server results.
    `measured_points_in_range` counts source points in the requested range; zero can occur between
    sparse measurements. `underdetermined` means that the data do not set the polynomial.
    """

    temperature_k: list[float]
    values: list[float | None]
    extrapolated: bool
    range_limited: bool
    measured_points_in_range: int
    underdetermined: bool


class ParseResponse(BaseModel):
    """What the text holds. A file with problems is still a 200, with a preview and its `errors`.

    `measurements` is empty with any `errors`. `headers` is left out when no header matches the
    columns. `column_count` is 0 when neither a row nor a header sets it. `preview` holds the first
    rows that could be read, in the order of the text and as read, and `row_count` all of them.
    `preview_text` holds the same values exactly as the text writes them, such as `2E+2`, for a
    user to compare with the file. `preview_si` holds the same rows in SI, with `null` for a
    column with no role or no unit: with `errors`, only a unit the request chose is kept.
    `mapping` is the suggestion or the user's choice, and with no readable rows, always the
    suggestion. `warnings`
    holds every kind, with at most 100 `preamble_skipped`, and `warnings_omitted` counts the rest.
    `interpolation_failed` names quantities that could not be interpolated, and
    `interpolation_failure_reasons` says why for each: `no_overlap` (the fit range and the measured
    range do not overlap), `overlap_too_short` (under 20 K, or under 40 K where the data narrow the
    range, which would give one grid point) or `fit_failed` (the polynomial could not be fitted).
    """

    headers: list[str] | None = None
    column_count: int
    row_count: int
    preview: list[list[float]]
    preview_text: list[list[str]]
    preview_si: list[list[float | None]]
    mapping: list[ColumnRead]
    measurements: dict[Quantity, MeasurementResponse]
    errors: list[IssueResponse]
    warnings: list[IssueResponse]
    warnings_omitted: int
    interpolated: dict[Quantity, InterpolatedResponse]
    interpolation_failed: list[Quantity]
    interpolation_failure_reasons: dict[Quantity, InterpolationFailure]


# The request for each example is in `PARSE_EXAMPLE_REQUESTS`, and a test compares them. The first
# is what the mock serves unless asked for another, with `Prefer: example=<name>`.
PARSE_EXAMPLE_REQUESTS: dict[str, dict[str, Any]] = {
    "clean": {
        "text": "T (K)\tS (V/K)\n300\t1.0e-4\n100\t2.0e-5\n200\t6.0e-5\n",
        "expected": "seebeck",
    },
    "with_errors": {"text": "T S\n100 1.0e-6\n200 x\n", "expected": "seebeck"},
    "interpolated": {
        "text": "T S\n100 1.0e-6\n130 2.0e-6\n160 3.0e-6\n",
        "interpolate": {"min_temperature_k": 100.0, "max_temperature_k": 160.0},
    },
}
_NO_INTERPOLATION: dict[str, Any] = {
    "interpolated": {},
    "interpolation_failed": [],
    "interpolation_failure_reasons": {},
}


def _t_s_mapping(source: str) -> list[dict[str, Any]]:
    return [
        {"column": 0, "role": "temperature", "unit": "K", "unit_source": source},
        {"column": 1, "role": "seebeck", "unit": "V/K", "unit_source": source},
    ]


PARSE_EXAMPLE_RESPONSES: dict[str, dict[str, Any]] = {
    "clean": {
        "headers": ["T (K)", "S (V/K)"],
        "column_count": 2,
        "row_count": 3,
        "preview": [[300.0, 1.0e-4], [100.0, 2.0e-5], [200.0, 6.0e-5]],
        "preview_text": [["300", "1.0e-4"], ["100", "2.0e-5"], ["200", "6.0e-5"]],
        "preview_si": [[300.0, 1.0e-4], [100.0, 2.0e-5], [200.0, 6.0e-5]],
        "mapping": _t_s_mapping("header"),
        "measurements": {
            "seebeck": {
                "temperature_k": [100.0, 200.0, 300.0],
                "values": [2.0e-5, 6.0e-5, 1.0e-4],
                "points": 3,
                "min_temperature_k": 100.0,
                "max_temperature_k": 300.0,
                "loaded_as": "seebeck",
            }
        },
        "errors": [],
        "warnings": [{"code": "few_rows"}, {"code": "unsorted_temperature", "column": 0}],
        "warnings_omitted": 0,
        **_NO_INTERPOLATION,
    },
    "with_errors": {
        "headers": ["T", "S"],
        "column_count": 2,
        "row_count": 1,
        "preview": [[100.0, 1.0e-6]],
        "preview_text": [["100", "1.0e-6"]],
        "preview_si": [[None, None]],
        "mapping": [{"column": 0, "role": "temperature"}, {"column": 1, "role": "seebeck"}],
        "measurements": {},
        "errors": [{"code": "not_numeric", "line": 3, "column": 1}],
        "warnings": [],
        "warnings_omitted": 0,
        **_NO_INTERPOLATION,
    },
    "interpolated": {
        "headers": ["T", "S"],
        "column_count": 2,
        "row_count": 3,
        "preview": [[100.0, 1.0e-6], [130.0, 2.0e-6], [160.0, 3.0e-6]],
        "preview_text": [["100", "1.0e-6"], ["130", "2.0e-6"], ["160", "3.0e-6"]],
        "preview_si": [[100.0, 1.0e-6], [130.0, 2.0e-6], [160.0, 3.0e-6]],
        "mapping": _t_s_mapping("default"),
        "measurements": {
            "seebeck": {
                "temperature_k": [100.0, 130.0, 160.0],
                "values": [1.0e-6, 2.0e-6, 3.0e-6],
                "points": 3,
                "min_temperature_k": 100.0,
                "max_temperature_k": 160.0,
                "loaded_as": "seebeck",
            }
        },
        "errors": [],
        "warnings": [{"code": "few_rows"}],
        "warnings_omitted": 0,
        "interpolated": {
            "seebeck": {
                "temperature_k": [100.0, 130.0, 160.0],
                "values": [1.0e-6, 2.0e-6, 3.0e-6],
                "extrapolated": False,
                "range_limited": False,
                "measured_points_in_range": 3,
                "underdetermined": True,
            }
        },
        "interpolation_failed": [],
        "interpolation_failure_reasons": {},
    },
}


class DemoNoise(BaseModel):
    """The noise added to the model's curves: V/K for S, and a relative size for rho and R_H."""

    seed: int
    seebeck_v_per_k: float
    resistivity_relative: float
    hall_relative: float


class DemoResponse(ParseResponse):
    """A parsed file, as from `POST /api/parse`, that is not a measurement of any material.

    A client must say so, by showing `message_key` through i18n wherever the data appear.
    `known_issues` names the errors of the model that the data carry. `model`, `fit_mode` and
    `scattering` say what generated them. `true_parameters` holds values of that model, in core
    units, and its other parameters were at the defaults of `GET /api/models`. They are a historical
    DPB point filled by E_F: `POST /api/dpb/migrate` turns it into one that `POST /api/calc` takes.
    """

    synthetic: Literal[True]
    message_key: str
    known_issues: list[str]
    model: str
    fit_mode: str
    scattering: str
    true_parameters: dict[str, float]
    noise: DemoNoise
