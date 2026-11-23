"""Date engine: hand-worked cases and property tests."""
import datetime as dt

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from stationreg import dates

D = dt.date
days = st.dates(min_value=D(2000, 1, 1), max_value=D(2060, 12, 31))
HOL = {D(2027, 1, 1), D(2027, 2, 8), D(2027, 3, 10), D(2027, 3, 26), D(2027, 5, 17), D(2027, 5, 20), D(2027, 8, 9)}


def test_add_months_hand_worked():
    assert dates.add_months(D(2027, 1, 31), 1) == D(2027, 2, 28)
    assert dates.add_months(D(2028, 1, 31), 1) == D(2028, 2, 29)
    assert dates.add_months(D(2027, 3, 31), -1) == D(2027, 2, 28)
    assert dates.add_months(D(2026, 11, 30), 3) == D(2027, 2, 28)
    assert dates.add_months(D(2026, 12, 15), 1) == D(2027, 1, 15)
    assert dates.add_months(D(2027, 1, 15), -1) == D(2026, 12, 15)
    assert dates.add_months(D(2027, 6, 30), 12) == D(2028, 6, 30)
    assert dates.add_years(D(2028, 2, 29), 1) == D(2029, 2, 28)
    assert dates.add_years(D(2028, 2, 29), 4) == D(2032, 2, 29)


def test_anniversary_and_validity():
    assert dates.anniversary(D(2028, 2, 29), 2029) == D(2029, 2, 28)
    assert dates.anniversary(D(2026, 7, 4), 2030) == D(2030, 7, 4)
    assert dates.validity_end(D(2026, 4, 1), 12) == D(2027, 3, 31)
    assert dates.validity_end(D(2026, 4, 1), 36) == D(2029, 3, 31)
    assert dates.validity_end(D(2027, 1, 31), 1) == D(2027, 2, 27)
    with pytest.raises(ValueError):
        dates.validity_end(D(2026, 4, 1), 0)


def test_deadlines_hand_worked():
    assert dates.deadline_after(D(2027, 3, 1), 10, "days") == D(2027, 3, 11)
    assert dates.deadline_after(D(2026, 11, 30), 3, "months") == D(2027, 2, 28)
    assert dates.deadline_after(D(2027, 5, 5), 5, "years") == D(2032, 5, 5)
    assert dates.deadline_before(D(2027, 3, 31), 2, "months") == D(2027, 1, 31)
    assert dates.deadline_before(D(2027, 4, 30), 2, "months") == D(2027, 2, 28)
    assert dates.deadline_before(D(2027, 3, 31), 14, "days") == D(2027, 3, 17)
    for bad in (lambda: dates.deadline_after(D(2027, 1, 1), 1, "weeks"),
                lambda: dates.deadline_before(D(2027, 1, 1), 1, "years"),
                lambda: dates.deadline_after(D(2027, 1, 1), -1, "days"),
                lambda: dates.deadline_before(D(2027, 1, 1), -1, "days")):
        with pytest.raises(ValueError):
            bad()
    t = dt.datetime(2027, 3, 31, 22, 30)
    assert dates.deadline_after_hours(t, 6) == dt.datetime(2027, 4, 1, 4, 30)
    assert dates.deadline_after_hours(t, 72) == dt.datetime(2027, 4, 3, 22, 30)
    with pytest.raises(ValueError):
        dates.deadline_after_hours(t, -1)


def test_working_days_hand_worked():
    assert dates.is_working_day(D(2027, 2, 5), HOL)            # Friday
    assert not dates.is_working_day(D(2027, 2, 6), HOL)        # Saturday
    assert not dates.is_working_day(D(2027, 2, 8), HOL)        # Monday in lieu of a Sunday holiday
    assert dates.previous_working_day(D(2027, 2, 8), HOL) == D(2027, 2, 5)
    assert dates.previous_working_day(D(2027, 2, 9), HOL) == D(2027, 2, 9)
    assert dates.previous_working_day(D(2027, 3, 28), HOL) == D(2027, 3, 25)   # Sunday after Good Friday
    assert dates.previous_working_day(D(2027, 1, 1), HOL) == D(2026, 12, 31)
    assert dates.working_days_between(D(2027, 2, 4), D(2027, 2, 9), HOL) == 2   # 5 and 9 February
    assert dates.working_days_between(D(2027, 2, 9), D(2027, 2, 4), HOL) == 0
    assert dates.working_days_between(D(2027, 2, 5), D(2027, 2, 5), HOL) == 0


def test_recurrences_hand_worked():
    assert dates.recurrences(D(2026, 8, 31), 6, D(2027, 1, 1), D(2028, 12, 31)) == [
        D(2027, 2, 28), D(2027, 8, 31), D(2028, 2, 29), D(2028, 8, 31)]
    assert dates.recurrences(D(2027, 1, 1), 12, D(2027, 1, 1), D(2027, 12, 31)) == []     # k starts at 1
    assert dates.recurrences(D(2026, 1, 1), 12, D(2027, 1, 1), D(2027, 12, 31)) == [D(2027, 1, 1)]
    assert dates.recurrences(D(2022, 6, 15), 60, D(2027, 1, 1), D(2027, 12, 31)) == [D(2027, 6, 15)]
    assert dates.recurrences(D(2026, 12, 31), 12, D(2027, 1, 1), D(2027, 12, 31)) == [D(2027, 12, 31)]
    with pytest.raises(ValueError):
        dates.recurrences(D(2026, 1, 1), 0, D(2027, 1, 1), D(2027, 12, 31))


def test_fixed_and_monthly_hand_worked():
    assert dates.fixed_annual(3, 31, D(2027, 1, 1), D(2028, 12, 31)) == [D(2027, 3, 31), D(2028, 3, 31)]
    assert dates.fixed_annual(2, 29, D(2027, 1, 1), D(2028, 12, 31)) == [D(2027, 2, 28), D(2028, 2, 29)]
    assert dates.fixed_annual(6, 30, D(2027, 7, 1), D(2028, 6, 30)) == [D(2028, 6, 30)]
    assert dates.fixed_annual(6, 30, D(2027, 6, 30), D(2027, 6, 30)) == [D(2027, 6, 30)]
    m = dates.monthly_on_day(14, D(2027, 1, 15), D(2027, 4, 14))
    assert m == [D(2027, 2, 14), D(2027, 3, 14), D(2027, 4, 14)]
    assert dates.monthly_on_day(31, D(2027, 1, 1), D(2027, 4, 30)) == [
        D(2027, 1, 31), D(2027, 2, 28), D(2027, 3, 31), D(2027, 4, 30)]
    assert len(dates.monthly_on_day(14, D(2026, 12, 1), D(2027, 12, 31))) == 13
    with pytest.raises(ValueError):
        dates.monthly_on_day(0, D(2027, 1, 1), D(2027, 2, 1))
    with pytest.raises(ValueError):
        dates.monthly_on_day(32, D(2027, 1, 1), D(2027, 2, 1))


def test_renewal_chain_hand_worked():
    chain = dates.renewal_chain(D(2026, 4, 1), 12, D(2027, 1, 1), D(2029, 12, 31))
    assert chain == [(D(2026, 4, 1), D(2027, 3, 31)), (D(2027, 4, 1), D(2028, 3, 31)), (D(2028, 4, 1), D(2029, 3, 31))]
    assert dates.renewal_chain(D(2026, 4, 1), 36, D(2027, 1, 1), D(2029, 12, 31)) == [(D(2026, 4, 1), D(2029, 3, 31))]
    assert dates.renewal_chain(D(2026, 4, 1), 36, D(2027, 1, 1), D(2029, 3, 30)) == []
    assert dates.renewal_chain(D(2026, 4, 1), 12, D(2027, 3, 31), D(2027, 3, 31)) == [(D(2026, 4, 1), D(2027, 3, 31))]


@given(days, st.integers(-240, 240))
def test_add_months_properties(d, n):
    r = dates.add_months(d, n)
    assert (r.year * 12 + r.month) - (d.year * 12 + d.month) == n
    assert r.day == min(d.day, dates.month_end(r.year, r.month))
    if d.day <= 28:
        assert dates.add_months(r, -n) == d


@given(days, st.integers(0, 120), st.integers(0, 120))
def test_add_months_is_monotone_and_composes_for_safe_days(d, a, b):
    assert dates.add_months(d, a) <= dates.add_months(d, a + b)
    if d.day <= 28:
        assert dates.add_months(dates.add_months(d, a), b) == dates.add_months(d, a + b)


@given(days, st.integers(1, 120))
def test_validity_end_properties(d, months):
    end = dates.validity_end(d, months)
    assert end >= d
    assert end + dt.timedelta(days=1) == dates.add_months(d, months)


@given(days, st.frozensets(days, max_size=20))
def test_previous_working_day_properties(d, hol):
    p = dates.previous_working_day(d, hol)
    assert p <= d and p.weekday() < 5 and p not in hol
    assert all(not dates.is_working_day(d - dt.timedelta(days=k), hol) for k in range((d - p).days))
    assert dates.previous_working_day(p, hol) == p


@given(days, days, days, st.frozensets(days, max_size=10))
def test_working_days_between_is_additive(a, b, c, hol):
    a, b, c = sorted((a, b, c))
    if (c - a).days <= 800:
        total = dates.working_days_between(a, c, hol)
        assert total == dates.working_days_between(a, b, hol) + dates.working_days_between(b, c, hol)


@given(days, st.integers(1, 72), days, st.integers(0, 2000))
@settings(max_examples=150)
def test_recurrences_properties(anchor, interval, start, span):
    end = start + dt.timedelta(days=span)
    got = dates.recurrences(anchor, interval, start, end)
    assert got == sorted(set(got)) and all(start <= d <= end for d in got)
    for d in got:
        k = ((d.year * 12 + d.month) - (anchor.year * 12 + anchor.month)) / interval
        assert k == int(k) and k >= 1 and d == dates.add_months(anchor, int(k) * interval)
    k = 1                                   # nothing in the window is left out
    while dates.add_months(anchor, k * interval) <= end:
        d = dates.add_months(anchor, k * interval)
        assert (d in got) == (d >= start)
        k += 1


@given(days, st.integers(1, 60), days, st.integers(0, 3000))
@settings(max_examples=150)
def test_renewal_chain_is_gapless(first, validity, start, span):
    end = start + dt.timedelta(days=span)
    chain = dates.renewal_chain(first, validity, start, end)
    for (s, e) in chain:
        assert s <= e and start <= e <= end
        assert e + dt.timedelta(days=1) == dates.add_months(first, round(((s.year - first.year) * 12 + s.month - first.month) / validity + 1) * validity)
    for (s1, e1), (s2, e2) in zip(chain, chain[1:]):
        assert s2 == e1 + dt.timedelta(days=1)


@given(st.integers(1, 12), st.integers(1, 31), days, st.integers(0, 3000))
def test_fixed_annual_properties(month, day, start, span):
    end = start + dt.timedelta(days=span)
    got = dates.fixed_annual(month, day, start, end)
    assert all(d.month == month and start <= d <= end for d in got)
    assert len({d.year for d in got}) == len(got)
    assert len(got) <= end.year - start.year + 1


@given(st.integers(1, 31), days, st.integers(0, 1500))
def test_monthly_on_day_properties(day, start, span):
    end = start + dt.timedelta(days=span)
    got = dates.monthly_on_day(day, start, end)
    assert all(start <= d <= end and d.day == min(day, dates.month_end(d.year, d.month)) for d in got)
    assert len({(d.year, d.month) for d in got}) == len(got)
    months = (end.year * 12 + end.month) - (start.year * 12 + start.month) + 1
    assert months - 2 <= len(got) <= months


def test_anniversary_keeps_the_day_in_long_months():
    assert dates.anniversary(D(2026, 1, 31), 2027) == D(2027, 1, 31)        # added after mutation run 1 (mutant 22)
    assert dates.anniversary(D(2026, 8, 30), 2031) == D(2031, 8, 30)
