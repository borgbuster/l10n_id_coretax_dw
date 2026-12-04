"""Pure date allocation for the Pajak Bapenda report (no Odoo imports, so it can be checked on exported data).

A restaurant refund is booked on one day but belongs to the sales before it, so showing it on its own date can
make that day negative. Nothing is posted: only the date an amount is *shown* under changes.
"""

from collections import defaultdict
from datetime import timedelta

SALE = "sale"
REFUND = "refund"  # customer credit note: spread over the 7 days before it
ADJUSTMENT = "adjustment"  # month-end journal entry taking turnover out: spread over its month

REFUND_DAYS = 7
PB1_COLUMN = "pb1"  # a tax, not turnover


def _month_days(day):
    first = day.replace(day=1)
    following = (first + timedelta(days=32)).replace(day=1)
    return [first + timedelta(days=n) for n in range((following - first).days)]


def _refund_days(day):
    """The 7 days before the credit note, never leaving its month so that monthly totals stay as booked."""
    previous = (day - timedelta(days=n) for n in range(1, REFUND_DAYS + 1))
    return [d for d in previous if d.month == day.month]


def _weights(daily, periods, needed):
    """Positive daily sales of the first period able to absorb ``needed``; else of the last period."""
    weights = {}
    for days in periods:
        weights = {d: daily[d] for d in days if daily.get(d, 0.0) > 0}
        if weights and sum(weights.values()) >= needed:
            break
    return weights


def allocate(entries):
    """Return ``{day: {column: amount}}``.

    ``entries`` is an iterable of ``(company, day, column, amount, kind, document)``; turnover is positive,
    refunds are negative. A refund or adjustment is split in proportion to the daily sales of the same company
    and column. If the preferred days cannot absorb it, the whole month is used. A reduction in a column with
    no sales that month follows total daily turnover; with no sales at all it stays on its own date.
    """
    sales = defaultdict(float)
    day_sales = defaultdict(float)  # all columns together
    moved = defaultdict(float)
    result = defaultdict(lambda: defaultdict(float))
    for company, day, column, amount, kind, document in entries:
        if kind == SALE:
            sales[company, day, column] += amount
            if column != PB1_COLUMN:
                day_sales[company, day] += amount
            result[day][column] += amount
        else:
            moved[company, day, column, kind, document] += amount

    for (company, day, column, kind, _document), amount in moved.items():
        month = _month_days(day)
        periods = [_refund_days(day), month] if kind == REFUND else [month]
        column_sales = {d: sales.get((company, d, column), 0.0) for d in month}
        weights = _weights(column_sales, periods, -amount)
        if not weights and amount < 0:
            # Nothing sold in this column all month: follow the day's total turnover instead.
            weights = _weights({d: day_sales.get((company, d), 0.0) for d in month}, periods, -amount)
        if not weights:
            result[day][column] += amount
            continue
        total = sum(weights.values())
        for target, weight in weights.items():
            result[target][column] += amount * weight / total
    return {day: dict(values) for day, values in result.items()}
