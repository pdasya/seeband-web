"""Find what separates the columns of a text, and whether its commas are decimal.

A comma is read as decimal only where it can be nothing else: between quotes, or where the columns
are separated by semicolons, tabs or spaces. A text whose commas could be either is refused, as
`100,5,45,3` read as four columns gives T = 100 and S = 45, which look fine.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

Separator = Literal["comma_or_space", "space", "semicolon"]
LayoutProblem = Literal["decimal_comma", "mixed_decimals", "thousands_comma"]
NumberedLine = tuple[int, str]

# Limits on what one line can cost, because a request can hold any text.
MAX_LINE_LENGTH = 2000
# Stands for a comma between quotes until the line is split. A Unicode noncharacter, so no text
# should hold it, and it is not white space to `\s`.
_QUOTED_COMMA = "\ufdd0"
_EMPTY = '""'
_QUOTED = re.compile(r'"([^"]*)"')
_COMMA_OR_SPACE = re.compile(r"\s*,\s*|\s+")
_SPACE = re.compile(r"\s+")
_TAB_OR_COMMA = re.compile(r"\s*[,\t]\s*")
_NAMED_COLUMN = re.compile(r"[^\s(\[]+(?:\s*[(\[][^)\]]*[)\]])?|\S+")
_STARTS_LIKE_A_NUMBER = re.compile(r"[+-]?\.?\d")
# In a field that is a number, so that a name such as `v1.0` in a row does not count.
_POINT_IN_NUMBER = re.compile(
    rf"(?<![^\s,;])[+-]?(?:\d[\d{_QUOTED_COMMA}]*\.\d*|\.\d+)(?:[eE][+-]?\d+)?(?![^\s,;])"
)
_TIGHT_COMMA = re.compile(r"\d,\d")
_SPACE_BY_COMMA = re.compile(r"\s,|,\s")
_SPACE_BETWEEN_NUMBERS = re.compile(r"\d\s+[+-]?[\d.]")
# Two neighbouring fields that one decimal number could be. Before an exponent, a first number has
# one digit, so that `300,1e-6,2e-5` stays three columns, and a later one up to three, as 12,5E-6.
_COULD_BE_ONE_NUMBER = re.compile(
    r"(?:(?<![^\s,])[+-]?(?:\d+,\d+|\d,\d+[eE][+-]?\d+)"
    r"|(?<=[\s,])[+-]?\d{1,3},\d+[eE][+-]?\d+)(?![^\s,])"
)
# A program with a decimal point writes 1250 as "1,250".
_QUOTED_NUMBER = re.compile(rf"(?<![\d.])[\d.]*{_QUOTED_COMMA}\d+")
_LIKE_THOUSANDS = re.compile(rf"[1-9]\d{{0,2}}{_QUOTED_COMMA}\d{{3}}")
# An integer is not written 00012, so such a field is the decimals of the number before it.
_ONLY_DECIMALS = re.compile(r"(?<![^\s,])[+-]?\d+,0\d")


@dataclass(frozen=True)
class ColumnLayout:
    separator: Separator
    problem: LayoutProblem | None = None
    problem_line: int | None = None


def protect_quoted_commas(line: str) -> str:
    """Return the line without the quotes around its fields, and with the commas in them marked.

    An empty field keeps its quotes until the split, so that white space cannot swallow it and move
    the fields after it.
    """
    if '"' not in line:
        return line
    return _QUOTED.sub(
        lambda match: match[1].replace(",", _QUOTED_COMMA) if match[1].strip() else _EMPTY, line
    )


def _unprotected(fields: list[str]) -> list[str]:
    return ["" if field == _EMPTY else field.replace(_QUOTED_COMMA, ",") for field in fields]


def _semicolon_fields(line: str) -> list[str]:
    return [field.strip() for field in line.rstrip("; \t").split(";")]


def split_fields(line: str, separator: Separator) -> list[str]:
    """Split a line of data. A separator at its end is ignored."""
    if separator == "semicolon":
        fields = _semicolon_fields(line)
    else:
        pattern = _SPACE if separator == "space" else _COMMA_OR_SPACE
        fields = pattern.split(line.rstrip(",").rstrip())
    return _unprotected(fields)


def split_header(line: str, separator: Separator) -> list[str]:
    """Split a header. Tabs and commas win over spaces, so that `T (K)` stays one column."""
    if separator == "semicolon" and ";" in line:
        fields = _semicolon_fields(line)
    else:
        line = line.rstrip(",").rstrip()
        if "," in line or "\t" in line:
            fields = _TAB_OR_COMMA.split(line)
        else:
            fields = _NAMED_COLUMN.findall(line)
    return [field.strip("\"'") for field in _unprotected(fields)]


def is_name_line(line: str) -> bool:
    separator: Separator = "semicolon" if ";" in line else "comma_or_space"
    return any(
        field and _STARTS_LIKE_A_NUMBER.match(field) is None
        for part in split_fields(line, separator)
        for field in _COMMA_OR_SPACE.split(part)
    )


def _mixed_decimals_line(lines: Sequence[NumberedLine], decimal_comma: str) -> int | None:
    """Return the first line by which the numbers have had both decimal signs."""
    comma = point = False
    for number, line in lines:
        comma = comma or decimal_comma in line or _QUOTED_COMMA in line
        point = point or _POINT_IN_NUMBER.search(line) is not None
        if comma and point:
            return number
    return None


def _checked(
    separator: Separator, lines: Sequence[NumberedLine], decimal_comma: str
) -> ColumnLayout:
    mixed = _mixed_decimals_line(lines, decimal_comma)
    return ColumnLayout(separator, None if mixed is None else "mixed_decimals", mixed)


def _header_counts_commas(lines: Sequence[NumberedLine], named_columns: int | None) -> bool:
    """Say if a row has the header's number of columns only where its commas separate them too."""
    return any(
        len(split_fields(line, "comma_or_space"))
        == named_columns
        != len(split_fields(line, "space"))
        for _, line in lines
    )


def _quoted_commas_could_be_thousands(lines: Sequence[NumberedLine]) -> bool:
    quoted = [number for _, line in lines for number in _QUOTED_NUMBER.findall(line)]
    return bool(quoted) and all(_LIKE_THOUSANDS.fullmatch(number) for number in quoted)


def _commas_could_be_decimal(lines: Sequence[NumberedLine], named_columns: int | None) -> bool:
    """Say if the commas of a text with no decimal point may be decimal as well as separators."""
    if any(_ONLY_DECIMALS.search(line) for _, line in lines):
        return True
    counts = [len(split_fields(line, "comma_or_space")) for _, line in lines]
    if max(counts) <= 2:
        return False
    if {named_columns} == set(counts):
        return False
    return all(
        count <= 2 or _COULD_BE_ONE_NUMBER.search(line) is not None
        for count, (_, line) in zip(counts, lines, strict=True)
    )


def _spaced_layout(
    lines: Sequence[NumberedLine], named_columns: int | None, first_spaced: int
) -> ColumnLayout:
    layout = _checked("space", lines, ",")
    if layout.problem is None and (
        any(_SPACE_BY_COMMA.search(line) for _, line in lines)
        or _header_counts_commas(lines, named_columns)
    ):
        return ColumnLayout("space", "decimal_comma", first_spaced)
    return layout


def find_layout(
    data_lines: Sequence[NumberedLine], header: str | None, header_lists_units: bool = False
) -> ColumnLayout:
    """Return how the lines of data are laid out, or why their commas cannot be read.

    `header_lists_units` says that units are fields of the header, as in `T, K, S, uV/K`, so that
    its fields do not count the columns.
    """
    lines = [(number, line) for number, line in data_lines if len(line) <= MAX_LINE_LENGTH]
    if not lines:
        return ColumnLayout("comma_or_space")
    if _quoted_commas_could_be_thousands(lines):
        return ColumnLayout("comma_or_space", "thousands_comma")
    named_columns = (
        None
        if header is None or header_lists_units
        else len(split_header(header, "comma_or_space"))
    )
    if ";" in lines[0][1].rstrip("; \t"):
        return _checked("semicolon", lines, ",")
    spaced = [
        number
        for number, line in lines
        if _TIGHT_COMMA.search(line) and _SPACE_BETWEEN_NUMBERS.search(line.replace(", ", ","))
    ]
    if spaced:
        return _spaced_layout(lines, named_columns, spaced[0])
    layout = _checked("comma_or_space", lines, _QUOTED_COMMA)
    if layout.problem is not None:
        return layout
    has_points = any(_POINT_IN_NUMBER.search(line) for _, line in lines)
    if not has_points and _commas_could_be_decimal(lines, named_columns):
        return ColumnLayout("comma_or_space", "decimal_comma")
    return layout
