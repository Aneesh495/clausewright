"""Half-open civil dates and exact statement allocation."""
from collections import defaultdict
from datetime import date, timedelta
from fractions import Fraction

from .model import DraftError, Occupancy


def money(cents: int) -> str:
    dollars, decimal = divmod(cents, 100)
    return f"${dollars:,}.{decimal:02d}"


def civil_label(state: str | None) -> str:
    return {"CA": "California", "NY": "New York", "TX": "Texas"}.get(state, state or "Unspecified")


def allocate(periods: tuple[Occupancy, ...], start: date, end: date, cents: int,
             *, weighted: bool) -> dict[str, int]:
    """Rate each occupied day equally, then split that day among present parties."""
    days = (end - start).days
    if not 1 <= days <= 366:
        raise DraftError("billing-range", "Use a utility billing period of 1 to 366 days")
    exact = defaultdict(Fraction)
    for offset in range(days):
        day = start + timedelta(days=offset)
        active = {p.party: p.weight if weighted else 1 for p in periods if p.start <= day < p.end}
        if not active:
            raise DraftError("unoccupied-day", f"No occupant covers the utility date {day}")
        denominator = days * sum(active.values())
        for party, weight in active.items():
            exact[party] += Fraction(cents * weight, denominator)
    rounded = {party: int(value) for party, value in exact.items()}
    remainder = cents - sum(rounded.values())
    order = sorted(exact, key=lambda party: (rounded[party] - exact[party], party))
    for party in order[:remainder]:
        rounded[party] += 1
    return dict(sorted(rounded.items()))
