"""Puts what every calendar said about one city together: the same event told twice counts once, and a night that holds more
than anyone could look through keeps its best finds, spread over kinds of evening, places and hours."""
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import timedelta

import films
from words import SMALL

from .find import ELSEWHERE

# Which telling wins when two calendars hold the same event: read by hand, the place itself, tickets, everyone else.
TRUST = {"hand": 5, "place": 4, "tickets": 3, "civic": 2, "search": 1, "games": 0}
EMPTY = {"the", "and", "live", "with", "new", "years", "year", "eve", "party", "night", "presents", "feat", "tour", "at", "of", "in", "on", "for", "to", "a", "an", "vs", "music", "show", "la", "el", "le", "les", "los", "las", "de", "del"}
# Words that half of all venues carry, and that say nothing about which one it is.
USUALLY = {"open", "mic", "trivia", "quiz", "quizzo", "quizzes", "team", "dj", "djs", "craft", "crafts", "poker", "potluck", "burlesque", "cabaret", "pub", "karaoke", "bingo", "comedy", "stand", "up", "jazz", "salsa", "bachata", "dance", "dancing", "line", "class", "lesson", "lessons", "yoga", "beginner", "book", "club", "game", "games", "storytime", "social", "craft", "crafts",
           "paint", "sip", "drag", "brunch", "bottomless", "run", "sound", "bath", "wine", "beer", "tasting", "tastings", "dinner", "poetry", "reading", "swing", "tango", "country", "latin", "blues", "rock", "acoustic", "piano", "pianos", "dueling", "vinyl", "movie", "band", "bands", "dj", "djs",
           "speed", "dating", "friending", "singles", "dungeons", "dragons", "magic", "gathering", "board", "chess", "first", "last", "walk", "happy", "hour", "industry", "ladies", "taco", "tacos", "wing", "wings", "down", "funday", "free", "weekly", "tournament", "league", "poker", "darts", "pinball",
           "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "mondays", "tuesdays", "wednesdays", "thursdays", "fridays", "saturdays", "sundays", "2026", "2027", "holiday", "christmas", "nye", "kids", "family", "group", "meeting", "jam", "session", "knit", "knitting", "crochet",
           "geeks", "who", "drink", "jeopardy", "small", "batch", "nyc", "sporcle", "singo", "call", "bar", "day"}
# Of these, the ones that say nothing about what goes on there: "Chess Club" and "Book Club" are two things.
WEAK = {"club", "group", "meeting", "class", "lesson", "lessons", "first", "last", "stand", "up", "down", "team", "line", "free", "weekly", "happy", "hour", "ladies", "social", "session", "beginner", "holiday", "christmas", "nye", "kids", "family",
        "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "mondays", "tuesdays", "wednesdays", "thursdays", "fridays", "saturdays", "sundays", "2026", "2027", "bar", "day", "who", "call", "small", "batch", "nyc", "league"}
COMMON = EMPTY | {"bar", "club", "theatre", "theater", "center", "centre", "hall", "house", "room", "lounge", "ballroom", "auditorium", "stage", "main", "downtown", "cafe", "coffee", "brewery", "brewing", "company", "co", "library", "branch", "public", "park", "arena",
                  "pub", "tavern", "restaurant", "grill", "kitchen", "hotel", "church", "gallery", "museum", "community", "city", "university", "building", "studio", "studios", "arts", "art", "square", "street", "st", "avenue", "ave", "road", "rd", "blvd", "north", "south", "east", "west", "garden", "gardens", "inn", "taproom", "comedy"}


# Lists that give every bar a page of its own: two pages are two bars, however much their names are alike.
APART = re.compile(r"//(?:www\.)?(challengeentertainment|geekswhodrink|nyctrivialeague)\.com/")
# What a house says about its evenings as a whole.
GENERAL = re.compile(r"(?:(?:live|acoustic) )?(?:music|jazz|bands?|entertainment|blues|djs?)(?: nights?)?", re.I)
# What bars call a quiz.
QUIZ = re.compile(r"\b(trivia|quiz\w*|jeopardy|geeks who drink|bar league|pub poll)\b", re.I)
# Houses where one evening is like the next, whatever is painted: two a night are enough.
ALIKE = {"paintingwithatwist.com", "punchpass.com"}


def fold(text):
    """A text in small letters without accents: "Est\u00e9ban" is "esteban"."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()


def words(text, empty=EMPTY):
    text = re.sub(r"\b(band|dj|mic|class|lesson|dance|game|concert)(e?s)\b", r"\1", fold(text))  # "Live Bands" are the "Live Band"
    return {w for w in re.sub(r"[^a-z0-9 ]", "", text.replace("-", " ").replace("/", " ")).split() if len(w) > 1 and w not in empty}


def whereabouts(venue, city=""):
    """What tells one venue from another; a venue named only in common words is its whole name."""
    return words(venue, COMMON | words(city)) or {re.sub(r"[^a-z0-9]", "", fold(venue).removeprefix("the "))}


def house(link):
    """Whose site a link leads to, or "" for those that sell for everybody."""
    host = link.split("/")[2].split(":")[0].lower()
    return "" if ELSEWHERE.search(host) else ".".join(host.split(".")[-2:])


def head(venue, told):
    """The first word that tells a venue from others: "origins", of "Origins Sports Bar" and of "Origins Bar (Wash Park)"."""
    return next((w for w in re.sub(r"[^a-z0-9 -]", "", fold(venue)).replace("-", " ").split() if w in told), "")


def rival(title):
    """Who comes to play, as words: "BYU", of "Sun Devil Men's Basketball v BYU"."""
    return words(re.split(r"\bvs?\b\.?", title, maxsplit=1, flags=re.I)[-1]) if re.search(r"\bvs?\b", title, re.I) else set()


def same(a, b):
    """Whether two rows of one night tell of the same thing. Each: (row, title words, venue words)."""
    (x, t1, v1), (y, t2, v2) = a, b
    if x[7] != y[7] and (one := APART.search(x[7])) and (other := APART.search(y[7])) and one[1] == other[1]:
        return False
    if v1 & v2 and abs(x[8] - y[8]) < 1.1 and rival(x[3]) & rival(y[3]) - USUALLY:
        return True  # one game, by the house's name for its team and by the league's
    both = t1 & t2
    if QUIZ.search(x[3]) and QUIZ.search(y[3]) and (v1 <= v2 or v2 <= v1) and head(x[4], v1) == head(y[4], v2) and abs(x[8] - y[8]) < 0.3 and house(x[7]) != house(y[7]) and max(len(t1 - USUALLY), len(t2 - USUALLY)) < 2:
        return True  # the bar calls it "Trivia Night", and those who bring it "Jeopardy! Bar League"
    if not both - USUALLY and (head(x[4], v1) != head(y[4], v2) or both and both <= WEAK and x[3].lower() != y[3].lower()):
        return False  # quizzes at two sports bars: what they have in common, every bar has
    t, v, near = len(both), len(v1 & v2), abs(x[8] - y[8])
    if not v and "$" in x[5] + y[5] and x[5].startswith("Free") != y[5].startswith("Free"):
        return False  # two silent discos on New Year's Eve, one free, one for $25
    if near < 0.1 and x[3].lower() == y[3].lower() and t1 - USUALLY and house(x[7]) and house(x[7]) == house(y[7]):
        return True  # three museums of one university tell of the same evening
    if near < 0.1 and x[3].lower() == y[3].lower() and t1 and not t1 & USUALLY:
        return True  # "Slander", at the hall and again at the stadium that the hall belongs to
    if v and v >= min(len(v1), len(v2)) * 0.5:
        return near < 1.6 and x[3].lower() == y[3].lower() or near < 1.1 and (t >= 2 or t == 1 and min(len(t1), len(t2)) <= 2)
    if near < 0.1 and len((t1 & t2) - USUALLY) >= 2 and (t1 <= t2 or t2 <= t1):
        return True  # "Elf the Musical", at the theater and again at the company that brings it
    return near < 0.6 and t >= 3 and t >= 0.75 * min(len(t1), len(t2))


def spoken(name):
    """Whether a title reads like a sentence, "Keep the holiday weekend going", and not like the name of something."""
    said = re.findall(r"[^\W\d_][\w'\u2019]*", re.split(r": | [-\u2013\u2014] ", name)[0])
    if len(said) < 4 or not words(name) - USUALLY:
        return False
    later = [w for w in said[1:] if w.lower() not in SMALL]
    return sum(w[0].islower() for w in later) > 0.6 * len(later)


def named(finds):
    """What one calendar holds, without the sentences that it says about a thing beside the thing itself: same evening, same hour, same place."""
    has = {(f[0][0], f[0][8], f[0][4]) for f in finds if not spoken(f[0][3])}
    return [f for f in finds if not spoken(f[0][3]) or (f[0][0], f[0][8], f[0][4]) not in has]


def turned(finds, own=""):
    """What one page holds, with the evening and the house in their places where it once names them the other way round: "ETC Prime" at Doom Scroller. Not where the title is the name of those whose page it is: "Reading Rhythms" in Harlem."""
    rooms, pairs = Counter(f[0][4] for f in finds), Counter((f[0][3], f[0][4]) for f in finds)
    for row, *_ in finds:
        what, where = row[3], row[4]
        if what != own and rooms[what] > 1 and rooms[where] == pairs[what, where]:
            row[3], row[4] = where, what
    return finds


def once(finds):
    """What one page holds, without the second hour of an evening: it is when the evening ends, or when the band begins after the doors.
    "Trivia" in one bar and an hour later in the next are two."""
    starts = defaultdict(set)
    for (day, _, _, title, place, *_, link, start, _), *_ in finds:
        starts[day, title, place, link].add(start)
    first = lambda e: min(starts[e[0], e[3], e[4], e[7]])
    return [f for f in finds if (e := f[0])[8] - first(e) > 4 or e[8] == first(e)]


MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
IN_LINK = re.compile(r"(?<![a-z])(?P<month>jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)[a-z]*-(?P<day>\d{1,2})(st|nd|rd|th)?-(?P<year>202\d)(?!\d)|(?<!\d)(?P<y>202\d)[-/](?P<m>\d\d)[-/](?P<d>\d\d)(?!\d)", re.I)


def day_of(link):
    """The day that the address of a page names, "...-party-december-31-2026", as a text like 2026-12-31, or ""."""
    m = IN_LINK.search(link.split("?")[0])
    if not m:
        return ""
    return f"{m['year']}-{MONTHS.index(m['month'][:3].lower()) + 1:02d}-{int(m['day']):02d}" if m["month"] else f"{m['y']}-{m['m']}-{m['d']}"


def on_its_day(finds, first):
    """What one page holds, each evening on the day that its link names: without the evening after, where the page ran the two together,
    and all of them a day earlier, where the page counts its days in London time and so shows every evening a day late."""
    days, told = defaultdict(set), {}
    for (day, *_, link, _, _), *_ in finds:
        days[link].add(str(first + timedelta(day)))
        told[link] = told.get(link) or day_of(link)
    finds = [f for f in finds if told[f[0][7]] not in days[f[0][7]] or str(first + timedelta(f[0][0])) == told[f[0][7]]]
    late = [f for f in finds if f[0][8] >= 16 and told[f[0][7]] == str(first + timedelta(f[0][0] - 1))]
    if len(late) > 2 and len(late) > 2 * sum(f[0][8] >= 19 and told[f[0][7]] == str(first + timedelta(f[0][0])) for f in finds):
        for f in late:
            f[0][0] -= 1
    return [f for f in finds if f[0][0] >= 0]


WEEK = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
NTH = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4}
WHICH = re.compile(rf"\b({'|'.join(NTH)}) ({'|'.join(WEEK)})s?\b", re.I)


def once_a_month(finds, first):
    """What one calendar holds, without the "First Friday" of the second, third and fourth Friday, where it gives the thing every week."""
    days = defaultdict(set)
    for row, *_ in finds:
        if WHICH.search(row[3]):
            days[row[3], row[4]].add(row[0])
    weekly = {k for k, on in days.items() if len(on) > 2 and min(b - a for a, b in zip(sorted(on), sorted(on)[1:])) == 7}
    right = lambda day, title: any((NTH[n.lower()], w.lower()) == ((day.day + 6) // 7, WEEK[day.weekday()]) for n, w in WHICH.findall(title))
    return [f for f in finds if (f[0][3], f[0][4]) not in weekly or right(first + timedelta(f[0][0]), f[0][3])]


def told_twice(x, y):
    """Whether two rows are what one website says of several of its rooms: "Craft Night", in each of the four bars around a square."""
    return abs(x[8] - y[8]) < 0.1 and x[3].lower() == y[3].lower() and house(x[7]) != "" and house(x[7]) == house(y[7])


def showings(x, y, kind, own=False):
    """Whether two rows of one house's own calendar are two showings of a film, a comedian's early and late show, or a band's two sets, and not one evening told twice.
    own: each of them has a page of its own, with its own tickets."""
    apart = abs(x[8] - y[8])
    if kind == "cinema":
        return apart > 0.2
    if x[3].lower() != y[3].lower():
        return False
    if kind == "comedy" and apart > 1.3:
        return True
    if not own or x[7] == y[7]:
        return False
    here, there = (re.sub(r"[\W_]+", "", fold(r[4])).lower() for r in (x, y))
    if here != there:  # a club and its second house, or two branches of a library. "Gray Area" and "Gray Area Grand Theater" are one
        return apart > 0.1 and (kind == "comedy" or here not in there and there not in here)
    a = min(x, y, key=lambda r: r[8])
    return x[9] != y[9] and (kind == "comedy" and apart > 0.9 or apart > a[9] - a[8] + 0.74)  # the first is over when the second begins. What ends at one hour is one evening, with a ticket for every hour somebody may come


def one_page(x, y):
    """Whether two calendars send people to the same page for a thing of the same name: then it is one evening, whatever hour each of them has."""
    return x[7] == y[7] and x[3].lower() == y[3].lower()


# The kinds of nights that a house has every week.
HABITS = [re.compile(x, re.I) for x in (r"\b(trivia|quiz\w*)\b", r"karaoke", r"\bopen[- ]?(mic|stage)", r"bingo", r"\bjam\b", r"\bdjs?\b", r"\blive\b|\bmusic(ians)?\b", r"poker", r"line danc", r"salsa|bachata", r"\bswing\b")]


def by_its_calendar(finds):
    """What the calendars of one city hold, without the weekly nights that were read out of a house's text, where the house's own dated calendar
    has that kind of night on other weekdays or at another hour: "Karaoke" on Wednesdays at 8 and Fridays at 10, not on five evenings at 8."""
    dated = defaultdict(lambda: defaultdict(set))
    of = lambda row: [(h, n) for n, x in enumerate(HABITS) if (h := house(row[7])) and x.search(row[3])]
    for row, *_, which in finds:
        for habit in () if which[2] else of(row):
            dated[habit][row[0]].add(row[8])
    known = {habit: {(day % 7, at) for day, hours in days.items() for at in hours} for habit, days in dated.items() if len(days) > 2}
    return [f for f in finds if not f[-1][2] or not (told := [known[x] for x in of(f[0]) if x in known])
            or any(day == f[0][0] % 7 and abs(at - f[0][8]) < 0.6 for k in told for day, at in k)]


def join(finds, city="", key=""):
    """finds: [(row, good, kind, source kind, (read from a page, which calendar))] of one city, the last part only where there is one.
    Gives back (row, good, kind, source kind) without doubles, an early and a late show as one, and without films: the app shows none. They only leave here,
    because the cinema's own calendar may know what the concert agency's only calls "Chicago @ The Castro"."""
    nights, leads = defaultdict(list), defaultdict(set)
    for f in finds:
        nights[f[0][0]].append(f)
        if f[4:]:
            leads[f[4][1], f[0][7]].add(f[0][0])  # the evenings for which a calendar sends people to one page
    own = lambda which, *rows: all(len(leads[which[0][1], r[7]]) == 1 for r in rows)
    out = []
    for night in nights.values():
        night.sort(key=lambda f: (-TRUST.get(f[3], 2), bool(f[4:]) and f[4][0], f[0][8]))
        by, kept, shows = defaultdict(list), [], defaultdict(list)
        for f in night:
            if f[4:]:
                shows[f[4][1], f[0][3].lower(), f[0][4].lower()].append(f[0])
        for f in night:
            row, good, kind, where, *which = f
            t, v = words(row[3]), whereabouts(row[4], city)
            twin = None
            for n in {n for w in t | v for n in by[w]}:
                if which and which == kept[n][6] and showings(row, kept[n][0], which[0][3], own(which, row, kept[n][0])):
                    continue
                if which and which != kept[n][6] and any(abs(r[8] - kept[n][0][8]) < abs(row[8] - kept[n][0][8]) - 0.2 and showings(row, r, which[0][3], own(which, row, r))
                                                         for r in shows[which[0][1], row[3].lower(), row[4].lower()]):
                    continue  # what another calendar has at 9:00 is this one's show at 9:00, not the one at 7:30
                if where == kept[n][3] == "place" and told_twice(row, kept[n][0]) or (where, which) != (kept[n][3], kept[n][6]) and one_page(row, kept[n][0]) or (where, kept[n][3]) != ("hand", "hand") and same((row, t, v), (kept[n][0], kept[n][4], kept[n][5])):  # what was read by hand is sorted out already
                    twin = kept[n]
                    break
            if twin:
                if row[3].lower().startswith(f"{twin[0][3].lower()} with "):
                    twin[0][3] = row[3]  # "After Christmas", which another calendar calls "After Christmas with Tom Arnold"
                if not twin[0][5] and row[5]:
                    twin[0][5] = row[5]
                twin[1] = max(twin[1], good) + (2 if where != twin[3] else 0)  # two calendars agree: it is on
                twin[7].append(2 if kind == "screen" else films.verdict(key, row))
                continue
            n = len(kept)
            kept.append([list(row), good, kind, where, t, v, which, [2 if kind == "screen" else films.verdict(key, row)]])
            for w in t | v:
                by[w].append(n)
        kept = [k for k in kept if not films.together(k[7])]
        # "Live music, Fridays at 7": who plays there on this one says more
        tonight = [(k[0][4].lower(), k[0][8]) for k in kept if "W" not in k[0][6]]
        kept = [k for k in kept if not ("W" in k[0][6] and GENERAL.fullmatch(k[0][3]) and any(f", {p}".endswith(f", {k[0][4].lower()}") and abs(h - k[0][8]) <= 1 for p, h in tonight))]  # also in one of its rooms: "MQ Stage, The Triple Door"
        # an early and a late show of the same thing are one event with two times
        first = {}
        for k in sorted(kept, key=lambda k: k[0][8]):
            row = k[0]
            place = re.sub(rf"\W+{re.escape(city.lower())}$", "", row[4].lower())  # "Mic Drop Comedy San Diego" is "Mic Drop Comedy"
            name = tuple(re.sub(r"[\W_]+", "", fold(x)) or x for x in (row[3], place))  # "Ren\u00e9 Vaca" at 9:15 is the late show of "Rene Vaca"
            o = first.get(name)
            if o is None:
                first[name] = k
            else:
                hours = re.findall(r"[\d:]+", o[0][2]) if re.fullmatch(r"[\d:]+((, [\d:]+)* and [\d:]+( AM)?)?", o[0][2]) and re.fullmatch(r"[\d:]+", row[2]) else [row[2]]
                if row[2] not in hours and len(hours) < 5:  # a cinema's five showings: "6:00, 8:10 and 10:15"
                    o[0][2] = f"{', '.join(hours)} and {row[2]}" + " AM" * (row[8] >= 24.25 and o[0][8] < 24)
                o[0][9] = max(o[0][9], row[9])
        # five painters who open together in one gallery are one evening: two of them stand for it
        crowd = Counter()
        for k in sorted(first.values(), key=lambda k: ("W" in k[0][6], -k[1])):  # who plays on this very evening goes before the trivia of every week
            spot = k[0][4].lower(), k[0][8] if house(k[0][7]) not in ALIKE else ""
            crowd[spot] += 1
            if crowd[spot] < 3 or k[3] == "hand":
                out.append(tuple(k[:4]))
    return out


def room_on(day):
    """How many things a night holds at most: a little more on Fridays and Saturdays, and on New Year's Eve."""
    return 80 if (day.month, day.day) == (12, 31) else {4: 72, 5: 80}.get(day.weekday(), 60)


def best(finds, room, before=()):
    """At most a screenful a night. Every further event of one kind, or at one place, has to be a little better than the last.
    What was read by hand always stays. If it was on in the three days before as well, the app folds it away, so it takes no other event's place.
    Returns what stays, how much doesn't, and {night: everything on it, best first}."""
    nights, stood, out, dropped, whole = defaultdict(list), defaultdict(set), [], 0, {}
    for f in finds:
        nights[f[0][0]].append(f)
        if f[3] == "hand":
            stood[f[0][3], f[0][4]].add(f[0][0])
    for day, night in nights.items():
        most = room(day) + sum(f[3] == "hand" and bool(stood[f[0][3], f[0][4]] & {day - 1, day - 2, day - 3}) for f in night)
        whole[day] = ranked = in_order(night, before)
        if len(night) > most:
            dropped += len(night) - most
            night = ranked[:most]
        out += [f[0] for f in night]
    return sorted(out, key=lambda e: (e[0], e[1], e[3])), dropped, whole


def in_order(night, before):
    """A night from its best to its least."""
    night = [(f, f[1] + 4 * ((f[0][3], f[0][4]) in before) + 100 * (f[3] == "hand")) for f in night]
    night.sort(key=lambda x: -x[1])
    kinds, rooms, hours, ranked = Counter(), Counter(), Counter(), []
    for f, good in night:
        k, r, h = f[2], f[0][4].lower(), int(f[0][8] * 2)
        ranked.append((good - (2.2 if k in ("karaoke", "trivia") else 1.1) * kinds[k] - 9 * rooms[r] - 0.35 * hours[h], f))
        kinds[k] += 1
        rooms[r] += 1
        hours[h] += 1
    ranked.sort(key=lambda x: -x[0])
    return [f for _, f in ranked]
