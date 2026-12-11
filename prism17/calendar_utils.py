"""Working-day helpers for the monthly schedule.

GitHub Actions cron cannot say "3rd working day", so the workflow fires daily on
days 1-7 and this check lets only the right day through:

    python -m prism17.calendar_utils --nth-working-day 3        # exit 0 if today is it
    python -m prism17.calendar_utils --previous-month           # prints YYYY-MM to close

Weekends only; add your own holiday calendar in HOLIDAYS for production.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta

HOLIDAYS: set[date] = set()


def is_working_day(d: date) -> bool:
    return d.weekday() < 5 and d not in HOLIDAYS


def nth_working_day(year: int, month: int, n: int) -> date:
    if n < 1:
        raise ValueError("n must be 1 or more")
    d, count = date(year, month, 1), 0
    while True:
        if is_working_day(d):
            count += 1
            if count == n:
                return d
        d += timedelta(days=1)


def previous_month(today: date) -> str:
    last = today.replace(day=1) - timedelta(days=1)
    return last.strftime("%Y-%m")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--nth-working-day", type=int)
    ap.add_argument("--previous-month", action="store_true")
    ap.add_argument("--today", type=date.fromisoformat, default=date.today())
    a = ap.parse_args(argv)
    if a.previous_month:
        print(previous_month(a.today))
        return 0
    if a.nth_working_day is not None:
        if a.nth_working_day < 1:
            ap.error("--nth-working-day must be 1 or more")
        target = nth_working_day(a.today.year, a.today.month, a.nth_working_day)
        print(f"working day {a.nth_working_day} of {a.today:%Y-%m} is {target}; today is {a.today}")
        return 0 if a.today == target else 1
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
