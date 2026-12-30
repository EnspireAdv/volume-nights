"""A second look at evenings that stood in a calendar at the last reading and are missing now: the page behind each of them is asked once more.

Calendars lose evenings that nobody has called off: they show only the next ten, the month to come moves to a page of its own, a ticket service changes its
data, or the part that a script fills in comes empty. Whoever has saved such an evening would see it go and come back. Of 529 evenings that went between the
readings of December 28 and 29, 2026, 100 were still on by their own pages, and those that were off said so there: cancelled, sold out, another day."""
import re
from collections import defaultdict
from datetime import date, datetime, timedelta

from . import plainly, readers
from .web import Broken, Closed

MOST = 12  # pages that are asked for one calendar in a morning
WORDS = re.compile(r"[^\W_]{3,}")
COMMON = {"the", "and", "with", "for", "new", "live", "music", "show", "night", "event", "presents", "featuring", "from", "eve", "year", "years"}
OFF = re.compile(r"\b(cancell?ed|postponed|rescheduled|sold[ -]?out|no longer|not accepting|(has|have|was|were|been) (passed|ended|moved)|called off|closed for)\b", re.I)


SHUT = re.compile(r"\bnot accepting (any )?(online )?(reservations|registrations|bookings|orders)\b|\bthis (event|show|class|performance|date) (is|has|has been|was) (now |already )?(cancell?ed|postponed|sold out|over|passed|ended|expired|unavailable)\b", re.I)
PART = re.compile(r"\W*([A-Za-z]{3,9}|\d{1,2}(st|nd|rd|th)?)\W*")  # "Sun", "Feb" and "07", each in a box of its own
NEAR = 40  # lines below its name in which a page says when an evening is; other events stand further down


def bare(link):
    return re.sub(r"^https?://(www\.)?", "", link).split("#")[0].rstrip("/")


def missing(kept, said, first, address, read):
    """What a calendar showed at the last reading, is still to come and does not stand there now, by the page of its own: {address: [(day, row, ...)]}."""
    here, names = defaultdict(list), defaultdict(set)
    for on, row, *_ in said:
        here[on].append(row)
    for _, row, *_ in kept:
        names[bare(row[7])].add(row[3])
    own, out = {bare(a) for a in [*address.split(), *read]}, defaultdict(list)
    for x in kept:
        on, row, link = x[0], x[1], bare(x[1][7])
        if on < str(first) or link in own or len(names[link]) > 2:
            continue
        if any(bare(y[7]) == link or y[3].casefold() == row[3].casefold() or (y[2], y[4]) == (row[2], row[4]) for y in here[on]):
            continue  # it stands there under another name, or at another hour
        out[row[7]].append(x)
    return out


def look(web, kept, said, first, address, read, zone):
    """What has gone from a calendar since the last reading, in three parts: still on by its own page; nobody can say; off. kept and said: the evenings of then and of now."""
    on, unsure, off, asked = [], [], [], 0
    turns = sorted(missing(kept, said, first, address, read).items(), key=lambda g: min(x[0] for x in g[1]))
    for link, evenings in turns[:MOST]:
        try:
            found = still(web, link, evenings, first, zone)
        except Broken as e:
            if not re.search(r"answered 4(04|10)", str(e)):
                unsure += evenings
                continue
            found = []
        except Closed:
            continue
        on += found
        off += [x for x in evenings if x not in found]
        asked += len(evenings)
    if 4 * len(on) >= 3 * asked > 0:  # the calendar has lost its way, and not its evenings
        unsure += [x for _, evenings in turns[MOST:] for x in evenings]
    return on, unsure, off


def event(x):
    """An evening of the last reading as a calendar would tell it, so that it can go through the sieve of today."""
    day, row = datetime.fromisoformat(x[0]), x[1]
    return readers.Event(row[3], row[4], day + timedelta(hours=row[8]), None, row[7], row[5], again="W" in row[6])


def words(text):
    return {w for w in map(str.casefold, WORDS.findall(text)) if w not in COMMON}


def still(web, link, evenings, first, zone):
    """Which of these evenings the page behind them still has on. It must name the day, the hour and the evening itself, and must not call it off."""
    text, _ = web.text(link)
    tree, data = plainly.grown(text), defaultdict(list)
    said = plainly.lines(tree) if tree is not None else []
    for _, x in readers.described(text):
        off = bool(re.search("Cancel|Postpone", str(x.get("eventStatus") or "")) or readers.gone(x))
        for written in {str(x["startDate"]), re.sub(r"(Z|[+-]\d\d:?\d\d)$", "", str(x["startDate"]))}:  # many write the hour of the place and call it London's
            start, hour, _ = readers.moment(written, zone)
            end = readers.moment(re.sub(r"(Z|[+-]\d\d:?\d\d)$", "", str(x.get("endDate") or "")), zone)[0]
            if start and hour:
                data[str(start.date())].append((start.hour + start.minute / 60, end and end.hour + end.minute / 60, off))
    if any(SHUT.search(s) for s in said):
        return []
    held, days, out = [words(s) for s in said], dated(said, first), []
    for x in evenings:
        on, row = date.fromisoformat(x[0]), x[1]
        name, long = words(row[3]), row[2].startswith("Open to")  # those must still be open that late, whenever they open
        hour = (row[9] + 0.75 if long else row[8]) % 24
        if name and len(name & set().union(*held)) * 2 < len(name):
            continue  # another evening's page by now
        fits = lambda start, end: end is not None and abs(end % 24 - hour) < 0.1 if long else abs(start - hour) < 0.1 or start < 12 and abs(start + 12 - hour) < 0.1
        if told := [off for start, end, off in data.get(x[0], []) if fits(start, end)]:
            if not all(told):
                out.append(x)
            continue
        reach = NEAR + next((n for n, w in enumerate(held) if len(name & w) * 2 >= len(name)), 0)
        for n in sorted(n for entries in days.values() for n, _ in entries):
            reach = max(reach, n + 16) if n <= reach else reach  # a long list of dates goes on
        told = [on_sale(lines, fits) for n, lines in days.get(on, []) if n <= reach]
        if True in told or told and False not in told and any(fits(*h) for s in said if plainly.LABEL.match(s) and len(s) < 90 for h in hours(s)):
            out.append(x)
    return out


def on_sale(lines, fits):
    """Whether what stands with a day gives this hour: True, False when it is called off or sold out, None when the hour is another or none."""
    at = [(n, h) for n, line in enumerate(lines) for h in hours(line)]
    first = min((n for n, _ in at), default=len(lines))
    if any(OFF.search(line) for line in lines[:first]):
        return False
    said = [bool(OFF.search(" | ".join(lines[n:next((m for m, _ in at if m > n), n + 5)]))) for n, h in at if fits(*h)]
    return None if not said else not all(said)


def dated(said, first):
    """The days that these lines name, each with the lines from there to the next one, 16 at most: {day: [(where, lines)]}. What stands right above the first day belongs to it."""
    marks = []
    for n, line in enumerate(said):
        for text in ([line] if len(line) < 600 else []) + ([" ".join(said[n:n + 3])] if all(map(PART.fullmatch, said[n:n + 3])) else []):
            marks += [(n, day) for p in plainly.DAYS for day, proof in (plainly.day_of(m, first) for m in p.finditer(text)) if day and proof >= 0 and (n, day) not in marks]
    out, at = defaultdict(list), sorted({n for n, _ in marks})
    for n, day in marks:
        out[day].append((n, said[max(0, n - 2) if n == at[0] else n:min(next((m for m in at if m > n), len(said)), n + 16)]))
    return out


def hours(line):
    """Every hour in a line and, where it says so, the one until when: (start, end), on a clock of 24."""
    for p in (plainly.SPAN, plainly.HOUR):
        for m in p.finditer(line):
            start, end = plainly.hours_of(m[0])
            if start is not None:
                yield start / 60 % 24, end and end / 60 % 24
