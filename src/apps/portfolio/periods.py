"""
Employment periods: real dates in the database, the familiar "Sept 2025 – Present" text on the site.

A date can be known to the month ("Sept 2025") or only to the year ("2023"), so each end of a
period carries a precision. `format_period()` turns dates into text; `parse_period()` reads the
text the dashboard has always sent back into dates, so older clients keep working.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

MONTH = "month"
YEAR = "year"
PRECISIONS = [(MONTH, "Month"), (YEAR, "Year")]

MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sept", "Oct", "Nov", "Dec"]
_MONTH_LOOKUP = {
    **{name.lower(): i for i, name in enumerate(MONTH_NAMES, start=1)},
    "sep": 9,
    **{
        full: i
        for i, full in enumerate(
            [
                "january",
                "february",
                "march",
                "april",
                "may",
                "june",
                "july",
                "august",
                "september",
                "october",
                "november",
                "december",
            ],
            start=1,
        )
    },
}
_POINT = r"(?:(?P<{p}month>[A-Za-z]+)\.?\s+)?(?P<{p}year>\d{{4}})"
_PERIOD = re.compile(
    r"^\s*"
    + _POINT.format(p="s")
    + r"\s*(?:–|—|-|to)\s*(?:(?P<present>present|now|current)|"
    + _POINT.format(p="e")
    + r")\s*$",
    re.IGNORECASE,
)
_SINGLE = re.compile(r"^\s*" + _POINT.format(p="s") + r"\s*$", re.IGNORECASE)

SEPARATOR = " – "  # en dash, as the site has always shown it
PRESENT = "Present"


@dataclass(frozen=True)
class Period:
    start: date
    start_precision: str
    end: date | None
    end_precision: str


def format_point(value: date, precision: str) -> str:
    return str(value.year) if precision == YEAR else f"{MONTH_NAMES[value.month - 1]} {value.year}"


def format_period(start: date | None, start_precision: str, end: date | None, end_precision: str) -> str:
    if start is None:
        return ""
    end_text = PRESENT if end is None else format_point(end, end_precision)
    return f"{format_point(start, start_precision)}{SEPARATOR}{end_text}"


def _point(month: str | None, year: str) -> tuple[date, str] | None:
    if not month:
        return date(int(year), 1, 1), YEAR
    number = _MONTH_LOOKUP.get(month.lower())
    if number is None:
        return None
    return date(int(year), number, 1), MONTH


def parse_period(text: str) -> Period | None:
    """Read "Sept 2025 – Present", "2023 – Present", "Mar 2025 – May 2025"; None if it can't."""
    match = _PERIOD.match(text or "")
    if match:
        start = _point(match["smonth"], match["syear"])
        if start is None:
            return None
        if match["present"]:
            return Period(start[0], start[1], None, MONTH)
        end = _point(match["emonth"], match["eyear"])
        if end is None:
            return None
        return Period(start[0], start[1], end[0], end[1])
    single = _SINGLE.match(text or "")
    if single:  # one date only, e.g. a role that started and ended in "2024"
        point = _point(single["smonth"], single["syear"])
        if point:
            return Period(point[0], point[1], point[0], point[1])
    return None


def whole_years_between(start: date, end: date) -> int:
    years = end.year - start.year
    if (end.month, end.day) < (start.month, start.day):
        years -= 1
    return max(0, years)
