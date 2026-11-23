"""Date arithmetic for statutory deadlines.

Conventions (each is an ASSUMPTION of this study unless a register row quotes a rule that says otherwise):
  * "N months after D" keeps the day of the month and clamps to the last day of a shorter month
    (31 January + 1 month = 28 or 29 February).
  * A period of validity that starts on D and lasts N months ends on the day before the corresponding
    date N months later (1 April 2026 + 12 months of validity ends on 31 March 2027).
  * A recurring duty is always counted from its anchor date, never from the previous (possibly clamped)
    occurrence, so a 31st-of-the-month anchor does not drift to the 28th.
  * The internal target for a deadline that falls on a weekend or a public holiday is the last working
    day on or before it. This is a planning rule, deliberately stricter than any statutory rule on
    extension of time, and it never moves a target later than the statutory date.
"""
from __future__ import annotations

import calendar
import datetime as dt
from typing import Iterable

Date = dt.date


def month_end(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def add_months(d: Date, n: int) -> Date:
    """The date n months after d (n may be negative), clamped to the end of the target month."""
    index = d.year * 12 + (d.month - 1) + n
    year, month = divmod(index, 12)
    month += 1
    return Date(year, month, min(d.day, month_end(year, month)))


def add_years(d: Date, n: int) -> Date:
    return add_months(d, 12 * n)


def anniversary(d: Date, year: int) -> Date:
    """The anniversary of d that falls in `year` (29 February becomes 28 February in a common year)."""
    return Date(year, d.month, min(d.day, month_end(year, d.month)))


def validity_end(start: Date, months: int) -> Date:
    """Last day of a validity period of `months` months that starts on `start`."""
    if months <= 0:
        raise ValueError("validity must be a positive number of months")
    return add_months(start, months) - dt.timedelta(days=1)


def deadline_after(event: Date, n: int, unit: str) -> Date:
    """Last day allowed by a rule of the form "within n days/months/years of (or after) the event"."""
    if n < 0:
        raise ValueError("n must not be negative")
    if unit == "days":
        return event + dt.timedelta(days=n)
    if unit == "months":
        return add_months(event, n)
    if unit == "years":
        return add_years(event, n)
    raise ValueError(f"unknown unit {unit!r}")


def deadline_before(expiry: Date, n: int, unit: str) -> Date:
    """Last day allowed by a rule of the form "at least n days/months before" a date."""
    if n < 0:
        raise ValueError("n must not be negative")
    if unit == "days":
        return expiry - dt.timedelta(days=n)
    if unit == "months":
        return add_months(expiry, -n)
    raise ValueError(f"unknown unit {unit!r}")


def deadline_after_hours(event: dt.datetime, hours: float) -> dt.datetime:
    """Latest time allowed by a rule of the form "within h hours after" an event."""
    if hours < 0:
        raise ValueError("hours must not be negative")
    return event + dt.timedelta(hours=hours)


def is_working_day(d: Date, holidays: Iterable[Date]) -> bool:
    return d.weekday() < 5 and d not in set(holidays)


def previous_working_day(d: Date, holidays: Iterable[Date]) -> Date:
    """d itself if it is a working day, otherwise the last working day before it."""
    hol = set(holidays)
    while not (d.weekday() < 5 and d not in hol):
        d -= dt.timedelta(days=1)
    return d


def working_days_between(a: Date, b: Date, holidays: Iterable[Date]) -> int:
    """Number of working days d with a < d <= b (0 when b <= a)."""
    hol = set(holidays)
    n, d = 0, a
    while d < b:
        d += dt.timedelta(days=1)
        if d.weekday() < 5 and d not in hol:
            n += 1
    return n


def recurrences(anchor: Date, interval_months: int, start: Date, end: Date) -> list[Date]:
    """Dates anchor + k*interval (k = 1, 2, ...) that fall in [start, end], each counted from the anchor."""
    if interval_months <= 0:
        raise ValueError("interval must be a positive number of months")
    out, k = [], 1
    while True:
        d = add_months(anchor, k * interval_months)
        if d > end:
            return out
        if d >= start:
            out.append(d)
        k += 1


def fixed_annual(month: int, day: int, start: Date, end: Date) -> list[Date]:
    """Every occurrence of a fixed calendar date (for example 31 March) in [start, end]."""
    out = []
    for year in range(start.year, end.year + 1):
        d = Date(year, month, min(day, month_end(year, month)))
        if start <= d <= end:
            out.append(d)
    return out


def monthly_on_day(day: int, start: Date, end: Date) -> list[Date]:
    """The given day of every month in [start, end] (clamped to the end of shorter months)."""
    if not 1 <= day <= 31:
        raise ValueError("day must be between 1 and 31")
    out = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        d = Date(year, month, min(day, month_end(year, month)))
        if start <= d <= end:
            out.append(d)
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return out


def renewal_chain(first_start: Date, validity_months: int, start: Date, end: Date) -> list[tuple[Date, Date]]:
    """(period start, period expiry) of every validity period whose expiry falls in [start, end].

    Periods follow one another without a gap: period k starts k*validity months after the first start.
    """
    out, k = [], 0
    while True:
        s = add_months(first_start, k * validity_months)
        e = add_months(first_start, (k + 1) * validity_months) - dt.timedelta(days=1)
        if e > end:
            return out
        if e >= start:
            out.append((s, e))
        k += 1
