"""The one page for whoever looks after the nights once a week: what came up since the last look and is probably wrong.

Every reading writes look.txt. It holds only what is new since the day in looked.txt, and at most MOST lines of a kind, so that a short page
is a good one. Nothing here changes the nights. What is wrong gets its line in called.txt, weekly.txt or cities.json; then the day in
looked.txt moves on, and the page starts afresh from the nights of that day.

That is the whole weekly round: mornings.txt (did it run, what did it cost), look.txt, and the dozen evenings picked by chance.
"""
import json
import random
import re
import zlib
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from . import doubts, pick

HERE = Path(__file__).parent
LOOKED = HERE / "looked.txt"
MOST = 15
# What a title says when it is no evening out, or one that does not take place.
ODD = re.compile(r"\b(cancel+ed|postponed|rescheduled|sold out|clos(?:ed|ure|es early)|private (?:event|party|rental|function)|reservations?|gift (?:card|certificate)s?|newsletter|sign up|subscribe|tba|tbd|coming soon"
                 r"|save the date|toddlers?|story ?time|bab(?:y|ies)|preschool\w*|board meeting|deadline|webinar|virtual|zoom|menu|now open|open for dinner|best .* in|when & where)\b", re.I)
MONTH = re.compile(r"\b(january|february|march|april|may|june|july|august|september|october|november|december) (20\d\d)\b", re.I)
# Those who play or act, which their calendars give as the place. The hall they are in that night would be the place.
TROUPE = re.compile(r"\b(symphony|philharmonic|orchestra|ballet|opera|chorale|chorus|ensemble|productions|players|society|association|guild|council|foundation|collective|presents|festival)$", re.I)
HALL = re.compile(r"\b(hall|center|centre|house|theat(?:er|re)|auditorium|studio|space|stage|room|museum|church)\b", re.I)
GENERAL = re.compile(r"(?:(?:live|acoustic|local) )*(?:music|jazz|bands?|entertainment|blues|djs?|comedy|karaoke|trivia|open mic|bingo|dancing)(?: (?:nights?|shows?))?", re.I)
# Towns that are none of our places and yet turn up in the links of chains and of bands on tour.
ALSO = ("brooklyn hollywood covina sacramento fresno las-cruces santa-barbara santa-fe albuquerque salt-lake-city boise spokane minneapolis kansas-city st-louis new-orleans baton-rouge birmingham orlando tampa st-petersburg "
        "fort-lauderdale west-palm-beach savannah charleston raleigh durham greensboro richmond norfolk pittsburgh cleveland cincinnati toledo buffalo rochester albany hartford providence des-moines omaha wichita tulsa chattanooga "
        "knoxville lexington madison green-bay grand-rapids honolulu london toronto vancouver").split()


def looked():
    """The day of the last look."""
    return LOOKED.read_text(encoding="utf-8").strip() if LOOKED.exists() else ""


def evening(first, row):
    return f"{first + timedelta(row[0]):%a %m-%d} {row[2]} {row[3][:56]} @ {row[4][:32]}"


def link(row):
    return re.sub(r"^https?://(www\.)?", "", row[7])[:80]


def sign(*parts):
    """A finding in a few digits, by which the next reading knows it again."""
    return zlib.crc32("|".join(map(str, parts)).lower().encode())


def twice(city, name, rows, first):
    """Pairs of one night that are probably one thing: the same house at nearly the same hour, and titles that share a word or say nothing."""
    out, nights, where = {}, defaultdict(list), {row[4]: pick.whereabouts(row[4], name) for row in rows}
    houses = Counter(w for told in where.values() for w in told)
    for row in rows:
        nights[row[0]].append((row, pick.words(row[3]), {w for w in where[row[4]] if houses[w] < 5} or where[row[4]]))  # five places are a "beer garden"
    for _, night in sorted(nights.items()):
        by = defaultdict(list)
        for n, (_, _, told) in enumerate(night):
            for w in told:
                by[w].append(n)
        for a, b in sorted({(a, b) for ns in by.values() for i, a in enumerate(ns) for b in ns[i + 1:]}):
            (x, t1, v1), (y, t2, v2) = night[a], night[b]
            if abs(x[8] - y[8]) > 1.1 or len(v1 & v2) < 0.6 * max(1, min(len(v1), len(v2))) or pick.house(x[7]) == pick.house(y[7]) or pick.APART.search(x[7]) and pick.APART.search(y[7]):
                continue  # one calendar knows its own rooms
            if (t1 & t2) - pick.WEAK or abs(x[8] - y[8]) < 0.3 and (GENERAL.fullmatch(x[3]) or GENERAL.fullmatch(y[3])):
                out.setdefault(sign(city, *sorted((x[3] + x[4], y[3] + y[4]))), f"{city} {evening(first, x)} [{link(x)[:40]}] | {y[2]} {y[3][:56]} @ {y[4][:32]} [{link(y)[:40]}]")
    return out


def elsewhere(state, names, first):
    """Calendars with evenings whose link or place names another town: a chain's page for all its houses, or a band's own list of its tour."""
    towns = {re.sub(r"[^a-z]", "", t): t for t in (*names, *ALSO)}
    near = {city: set(json.loads(f.read_text(encoding="utf-8"))) if (f := HERE / "places" / f"{city}-towns.json").exists() else set() for city in names}
    told = defaultdict(list)
    for calendar, kept in state.items():
        city = calendar.split(" ")[0]
        for day, row, *_ in kept[1]:
            path = re.split(r"[/?&=#]", row[7].split("/", 3)[-1].lower()) if row[7].count("/") > 2 else []
            said = {re.sub(r"[^a-z]", "", re.sub(r"[-_ ][a-z]{2}$", "", part)) for part in (*path, re.split(r", |[(\u2013\u2014]| - ", row[4].lower())[-1].strip(" )"))}
            for town in said & towns.keys() - near.get(city, set()) - {re.sub(r"[^a-z]", "", city)}:
                if towns[town].replace("-", " ") not in row[3].lower():
                    told[calendar, towns[town]].append((day, row))
    return {sign(calendar, town): f"{len(found)} of {len(state[calendar][1])}: {calendar[:80]} | {town} | {found[0][0][5:]} {found[0][1][3][:50]} @ {found[0][1][4][:32]} [{link(found[0][1])}]" for (calendar, town), found in told.items()}


def crowds(city, rows, first):
    """Houses with more than six things on one night, and things that stand at three houses or more at the same hour with one link."""
    out, by, same = {}, defaultdict(list), defaultdict(dict)
    for row in rows:
        by[row[0], row[4].lower()].append(row)
        same[row[0], row[3].lower(), row[7]][row[4].lower()] = row
    for (_, where), some in sorted(by.items()):
        if len(some) > 6:
            out.setdefault(sign(city, where, "crowd"), f"{city} {first + timedelta(some[0][0]):%a %m-%d} {len(some)} things @ {some[0][4][:40]}: {'; '.join(r[2] + ' ' + r[3][:28] for r in some[:4])} [{link(some[0])[:40]}]")
    for (_, title, _), places in sorted(same.items()):
        if len(places) > 2:
            some = list(places.values())
            out.setdefault(sign(city, title, "places"), f"{city} {evening(first, some[0])} and at {len(some) - 1} more: {', '.join(r[4][:28] for r in some[1:4])} [{link(some[0])}]")
    return out


def odd(city, rows, first):
    """Titles that are none, hours at which hardly anything begins, and players that stand as their own place."""
    out = {}
    for row in rows:
        title, day = row[3], first + timedelta(row[0])
        other = MONTH.search(title)
        if (ODD.search(title) or len(title) > 95 or not re.search(r"[^\W\d_]{2}", title) or re.match(r"\d\d? ?(jan|feb|mar)", title, re.I) or row[8] < 9 or row[8] >= 25.5
                or other and (other[1].lower(), other[2]) not in {(f"{d:%B}".lower(), str(d.year)) for d in (day, day + timedelta(31))}):
            out.setdefault(sign(city, title, row[4], "odd"), f"{city} {evening(first, row)} [{link(row)}]")
        elif TROUPE.search(row[4]) and not HALL.search(row[4]):
            out.setdefault(sign(city, row[4], "troupe"), f"{city} {evening(first, row)}: who plays, not where [{link(row)}]")
    return out


def always(city, rows, first):
    """Things that are on nearly every night, which is right for a show in Las Vegas and wrong for a restaurant's menu. Bars do have karaoke every night."""
    days, one = defaultdict(set), {}
    for row in rows:
        if not any(x.search(row[3]) for x in pick.HABITS):
            days[row[3], row[4]].add(row[0])
            one.setdefault((row[3], row[4]), row)
    return {sign(city, *k, "always"): f"{city} {len(on)} of {max(on) - min(on) + 1} nights from {evening(first, one[k])} [{link(one[k])}]" for k, on in days.items() if len(on) > 9 and len(on) > 0.6 * (max(on) - min(on) + 1)}


def against(state):
    """What contradicts itself or something else (doubts.py), without what only the day makes new."""
    kinds = doubts.moved(state) + [f"{c.split(' ')[0]} {doubts.shown(day, row)}" for c, day, row in doubts.rows(state) if doubts.contradicts(day, row[3])] + doubts.apart(state) + doubts.beside(state)
    return {sign(re.sub(r"\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun)\b|\d+", "", line)): line for line in reversed(kinds)}


def findings(rows, state, first, names):
    """{kind: {sign: line}} of one reading. rows: {city: its rows}, names: {city: its name}."""
    out = {"probably one thing listed twice": {}, "days or hours that contradict each other": against(state), "links or places in another town": elsewhere(state, names, first), "too much at one house, or one thing at many": {},
           "titles, hours or places that look wrong": {}, "on nearly every night": {}}
    for city, some in rows.items():
        out["probably one thing listed twice"].update(twice(city, names[city], some, first))
        out["too much at one house, or one thing at many"].update(crowds(city, some, first))
        out["titles, hours or places that look wrong"].update(odd(city, some, first))
        out["on nearly every night"].update(always(city, some, first))
    return out


def ahead(kept, first):
    """How many evenings a calendar holds from this day on."""
    return sum(d >= str(first) for d, *_ in kept)


def nights_of(rows, first):
    return {city: Counter(str(first + timedelta(row[0])) for row in some) for city, some in rows.items()}


def afresh(since, before, old, names):
    """What was there on the day of the look, so that only what came later is told: {"since", "nights", "known", "news", "fell"}."""
    memory = {"since": since, "nights": {}, "known": [], "news": {}, "fell": {}}
    if before and (before / "index.json").exists():
        index = json.loads((before / "index.json").read_text(encoding="utf-8"))
        first, rows = date.fromisoformat(index["first"]), {city: json.loads((before / f"{city}.json").read_text(encoding="utf-8")) for city in index["cities"] if city in names}
        memory["nights"] = nights_of(rows, first)
        memory["known"] = sorted(s for found in findings(rows, {c: k for c, k in old.items() if c.split(" ")[0] in rows}, first, names).values() for s in found)
    return memory


def chance(rows, first, many=12):
    """A few things of the coming week, picked by chance, to look up on their own pages: how many are right says how good all of them are."""
    pick_ = random.Random(str(first))
    soon = {city: some for city, all_ in rows.items() if (some := [row for row in all_ if row[0] < 7])}
    return [f"{city} {evening(first, row)} {row[7]}" for city in sorted(pick_.sample(sorted(soon), min(many, len(soon)))) for row in [pick_.choice(soon[city])]]


def told(head, first, rows, state, before, old, memory, silent, names):
    """The text of look.txt, and what the next reading has to know for the same. rows: {city: its rows}; state and old: {calendar: [day, evenings, ...]} of this
    reading and the last; silent: {calendar: why it gave no answer}; names: {city: its name}."""
    since, today, parts = looked(), str(first), {}
    if memory.get("since") != since:
        memory = afresh(since, before, old, names)
    now = nights_of(rows, first)
    parts["nights that lost more than a fifth"] = [f"{city} {date.fromisoformat(day):%a %m-%d}: {n}, now {now[city][day]}" for city, days in memory["nights"].items() if city in now
                                                   for day, n in sorted(days.items()) if day >= today and now[city][day] < 0.8 * n - 1]
    fell = {calendar: said for calendar, said in memory["fell"].items() if (calendar in state or calendar in silent) and 2 * ahead(state.get(calendar, ["", []])[1], first) < said[1]}
    for calendar, last in old.items():
        n, m = ahead(last[1], first), ahead(state.get(calendar, ["", []])[1], first)
        if n > 7 and 4 * m < n and calendar not in fell and (calendar in state or calendar in silent):
            fell[calendar] = [today, n, m]
    parts["calendars that hold much less than before"] = [f"{day[5:]} {n}, then {m}: {calendar[:110]} {silent.get(calendar, '')}" for calendar, (day, n, m) in sorted(fell.items(), key=lambda x: -x[1][1])]
    known, news = set(memory["known"]), {}
    for kind, found in findings(rows, state, first, names).items():
        new = {s: memory["news"].get(str(s), today) for s in found if s not in known}
        news.update(new)
        parts[kind] = [f"{day[5:]} {found[s]}" for s, day in sorted(new.items(), key=lambda x: x[1])]
    parts["picked by chance, to look up"] = chance(rows, first)
    text = [head, f"New since the look of {since or 'nobody yet'}:"]
    for kind, lines in parts.items():
        text += ["", f"== {kind}: {len(lines)}", *lines[:MOST]] + ([f"and {len(lines) - MOST} more"] if len(lines) > MOST else [])
    return "\n".join(text) + "\n", {**memory, "news": news, "fell": fell}
