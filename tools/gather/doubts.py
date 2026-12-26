"""What somebody should look at after a reading: evenings that contradict themselves or each other. Nothing here changes the list.

Every reading writes doubts.txt. Most of its lines are harmless: a band called "Tuesday String Band" may play on a Saturday. But a
calendar that stands there with most of its evenings is read wrongly. Its page tells how it is meant, and called.txt, weekly.txt or the
reader itself put it right."""
import re
from collections import Counter, defaultdict
from datetime import date, timedelta

from . import weekly
from .pick import day_of

WEEK = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MONTH = {m: n for n, m in enumerate(("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"), 1)}
NTH = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4}
WEEKDAY = re.compile(rf"\b({'|'.join(WEEK)})'?s?\b")
WHICH = re.compile(rf"\b({'|'.join(NTH)}) ({'|'.join(WEEK)})s?\b")
ON = re.compile(rf"\b({'|'.join(m[:3] for m in MONTH)})[a-z]*\.? (\d{{1,2}})(?:st|nd|rd|th)?\b(?!:)")
FEASTS = ((re.compile(r"(?<!pre[- ])\b(new year'?s?'? eve|nye)\b(?! ?(eve|after|do|weekend))"), (12, 31)), (re.compile(r"\bnew year'?s day\b"), (1, 1)),
          (re.compile(r"\bchristmas eve\b"), (12, 24)), (re.compile(r"(?<!after )\bchristmas day\b"), (12, 25)))
USUAL = set("the a an and at in on with for to from by live music show concert tour night presents feat featuring new year years eve party dj band trio quartet comedy trivia "
            "karaoke bingo open mic jam session class club day first friday saturday sunday opening reception".split())
MOST = 60


def rows(state):
    """(calendar, day, row) of everything that the calendars said."""
    for calendar, kept in state.items():
        if calendar != "notes":
            for day, row, *_ in kept[1]:
                yield calendar, date.fromisoformat(day), row


def shown(day, row):
    return f"{day:%a %m-%d} {row[2]} {row[3][:60]} @ {row[4][:32]} {row[7][:110]}"


def telling(text):
    return frozenset(re.sub(r"[^a-z0-9 ]", " ", text.lower().replace("'", "")).split()) - USUAL


def moved(state):
    """Calendars whose links name other days than the list does, by one to three days."""
    off, one = defaultdict(Counter), {}
    for calendar, day, row in rows(state):
        if named := day_of(row[7]):
            late = (day - date.fromisoformat(named)).days
            off[calendar][late] += 1
            if 0 < abs(late) < 4:
                one[calendar] = f"{late:+d} {shown(day, row)}"
    return [f"{sum(n for late, n in off[c].items() if 0 < abs(late) < 4)} of {sum(off[c].values())}: {c[:90]} | {example}" for c, example in one.items()]


def contradicts(day, title):
    """Whether a title names another day than its own."""
    said = title.lower().replace("\u2019", "'")
    if (feast := next((when for what, when in FEASTS if what.search(said)), None)) and "&" not in said and " and " not in said:
        return feast != (day.month, day.day)
    if which := WHICH.search(said):
        return (NTH[which[1]], which[2]) != ((day.day + 6) // 7, WEEK[day.weekday()])
    if on := ON.search(said):
        return (MONTH[next(m for m in MONTH if m.startswith(on[1]))], int(on[2])) != (day.month, day.day)
    names = {n for n in WEEKDAY.findall(said)}
    return bool(names) and WEEK[day.weekday()] not in names


def apart(state):
    """The same evening on two websites: on neighboring days, or on one day with two hours or more between them."""
    told = defaultdict(lambda: defaultdict(list))
    for calendar, day, row in rows(state):
        if title := telling(row[3]):
            told[calendar.split(" ")[0], title][row[7].split("/")[2].removeprefix("www.")].append((day, row))
    out = []
    for by in told.values():
        single = [min(found, key=lambda f: f[0]) for found in by.values() if len({day for day, _ in found}) == 1]
        for n, (day, row) in enumerate(single):
            for other, twin in single[n + 1:]:
                if telling(row[4]) & telling(twin[4]) and (0 < abs((day - other).days) < 3 or day == other and abs(row[8] - twin[8]) >= 2):
                    out.append(f"{shown(day, row)} | {shown(other, twin)}")
    return out


def beside(state):
    """Calendars that give an evening the title of the next one too, because the page puts every title between two days."""
    by = defaultdict(lambda: defaultdict(set))
    for calendar, day, row in rows(state):
        by[calendar][day].add(row[3])
    out = []
    for calendar, evenings in by.items():
        days = sorted(evenings)
        chain = [b for a, b, c in zip(days, days[1:], days[2:]) if evenings[a] & evenings[b] - evenings[c] and evenings[b] & evenings[c] - evenings[a]]
        if len(chain) > 2 and len(chain) > (len(days) - 2) / 2:
            out.append(f"{calendar[:100]} | {chain[0]:%m-%d} {sorted(evenings[chain[0]])[:3]}")
    return out


def aged(state, pages):
    """Nights of every week on pages that name no month of the last year. What weekly.txt says of a house somebody has read already."""
    by = defaultdict(set)
    for calendar, day, row in rows(state):
        city = calendar.split(" ")[0]
        if "W" in row[6] and row[7] in pages and row[7].split("/")[2].removeprefix("www.") not in weekly.told()[1].get(city, {}):
            by[city, row[7]].add(f"{day:%a} {row[2]} {row[3][:40]}")
    return [f"{city} {pages[link]} {link[:110]} | {', '.join(sorted(said)[:6])}" for (city, link), said in sorted(by.items())]


def told(state, pages=()):
    """The text of doubts.txt. `pages` are those that nobody seems to have looked after for a year (plainly.aged)."""
    parts = {"links that name another day": sorted(moved(state), key=lambda x: -int(x.split(" ")[0])),
             "titles that name another day": sorted({f"{c.split(' ')[0]} {shown(day, row)}" for c, day, row in rows(state) if contradicts(day, row[3])}),
             "one evening, two days or hours": apart(state), "titles beside two evenings": beside(state),
             "nights of every week on a page nobody has touched for a year": aged(state, pages)}
    return "\n".join(line for name, found in parts.items() for line in ("", f"== {name}: {len(found)}", *found[:MOST])).strip() + "\n"
