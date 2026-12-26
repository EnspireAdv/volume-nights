"""The nights of houses whose page the program has read wrongly, as the page tells them: written down by hand in weekly.txt.
They stand in place of what the program finds there, until the day that the list names."""
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from functools import cache
from pathlib import Path

from words import title

from .readers import Event

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


@cache
def told():
    """The last day of the list, and {city: {house: (what is wrong there, [(days, start, end, what, where, price, page)])}}."""
    until, cities = None, defaultdict(dict)
    for line in (Path(__file__).parent / "weekly.txt").read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        city, page, *rest = (x.strip() for x in line.split(" | "))
        if city == "until":
            until = date.fromisoformat(page)
            continue
        wrong, nights = cities[city].setdefault(page.split("/")[2].removeprefix("www."), ([], []))
        if rest[0] == "out":
            wrong.append(re.compile(rest[1]))
        else:
            days, hours, what, where, price, *_ = *rest, "", ""
            start, _, end = hours.partition("-")
            nights.append((days, start, end, what, where.replace("=", ""), price, page))
    return until, cities


def falls_on(days, on):
    """Whether "Mon Wed", "daily", "1st 3rd Wed", "last Fri" or "2027-01-13" means this day."""
    words = days.split()
    if re.match(r"\d{4}-", days):
        return str(on) in words
    if words != ["daily"] and DAYS[on.weekday()] not in words:
        return False
    nth = [w for w in words if w == "last" or w[0].isdigit()]
    return not nth or any((on + timedelta(7)).month != on.month if w == "last" else (on.day - 1) // 7 + 1 == int(w[0]) for w in nth)


def put_right(events, city, address, first, last):
    """What a calendar says, with the hand's word for the houses that weekly.txt names."""
    until, cities = told()
    mine = [w for house, w in cities.get(city, {}).items() if f"/{house}" in address.replace("//www.", "//")]
    if not mine or first > until:
        return events
    at = lambda on, hour: datetime.combine(on, datetime.strptime(hour, "%H:%M").time())
    read = lambda e: (e.title, title(e.title, e.venue, city.replace("-", " ")))  # the list has the titles as the page writes them or as people read them
    out = [e for e in events if not any(p.fullmatch(t) for wrong, _ in mine for p in wrong for t in read(e))]
    for n in range((min(last, until) - first).days + 1):
        on = first + timedelta(n)
        for _, nights in mine:
            for days, start, end, what, where, price, page in nights:
                if falls_on(days, on):
                    a, b = at(on, start), at(on, end) if end else None
                    out.append(Event(what, where, a, b + timedelta(1) if b and b <= a else b, page, price, again=not days.startswith("20"), sure=True))
    return out
