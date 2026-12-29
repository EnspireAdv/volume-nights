"""What one page says of an evening: where it stands there, for which nights, and at which hours.

This looks at a page the other way round than the reading does. The reading asks "what is on?" and may take the date out of the very sentence that
says there is nothing. This knows what is claimed, a name, a night and an hour, and looks whether the page bears it out: whether the three stand
together, and what else stands with them.
"""
import re
import zlib
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from gather import plainly, readers

from . import absent

_W = r"(?:mon|tue(?:s)?|wed(?:nes|s)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:day)?s?\b\.?"
_TO = r"(?:-|\u2013|\u2014|\bto\b|\bthru\b|\bthrough\b)"
_WEEK = re.compile(rf"\b(?P<a>{_W})(?:\s*{_TO}\s*(?P<b>{_W}))?", re.I)
_ALWAYS = re.compile(r"\b(?:nightly|every (?:single )?(?:night|evening|day)|(?:7|seven) (?:nights|days|evenings)(?: a| per)? ?week|daily(?-i:(?! (?:World|News|Planet|Grind|Bread|Press|Times|Journal|Post|Mail|Herald|Tribune|Telegraph|Record)\b))|each (?:night|evening|day)|all week(?: long)?|365 (?:days|nights))\b", re.I)
_WEEKNIGHTS = re.compile(r"\b(?:weekdays|weeknights)\b", re.I)
_WEEKENDS = re.compile(r"\bweekends\b", re.I)
_NTH = re.compile(r"\b(?:1st|2nd|3rd|4th|first|second|third|fourth|last)\b", re.I)

HOUR = re.compile(r"(?<![\d$:/.#-])(?P<h>1[0-2]|0?[1-9])(?:[:.]?(?P<n>[0-5]\d))?\s*(?P<half>[ap])(?:\.?\s?m)?\b\.?(?!['\u2019&])|(?<![\d$:/.#-])(?P<h2>1[0-2]|0?[1-9]):(?P<n2>[0-5]\d)(?!\s*[ap]\.?\s?m\b)(?![:\d])|(?<![\d$:/.#-])(?P<h3>1[3-9]|2[0-3]):(?P<n3>[0-5]\d)(?![:\d])|\b(?P<word>noon|midnight)\b", re.I)
_SPAN = re.compile(r"(?<![\d$:/.#])(?P<h>1[0-2]|0?[1-9])(?:[:.]?(?P<n>[0-5]\d))?\s*(?P<a>[ap])?\.?\s?m?\.?\s*(?:-|\u2013|\u2014|\bto\b|\buntil\b|\btill?\b|\bthrough\b|\bthru\b)\s*(?:(?P<h2>1[0-2]|0?[1-9])(?:[:.]?(?P<n2>[0-5]\d))?\s*(?P<b>[ap])(?:\.?\s?m)?\b|(?P<late>midnight|close|closing|late)\b)", re.I)
_BARE = re.compile(r"(?:\bat|@)\s*(?P<h>1[01]|[4-9])\b(?![:.]?\d|\s*(?:[ap]\.?m|%|st|nd|rd|th|/)\b)(?!\s(?-i:(?!Mon|Tue|Wed|Thu|Fri|Sat|Sun|Every|Each|On|In|With|And|Or|Until|Til|To|For|Free|Doors|Show|Come|Join|Live)[A-Z][a-z]{2,}))", re.I)  # but not "at 4 Noses Brewing"

_AT = re.compile(r"(?:\b(?:at|from|12)|[@:|\u2013\u2014-])\s*$", re.I)
_STROKE = re.compile(r"\b(?:toasts?|champagne|count ?down|balloons?|ball drop|confetti|fireworks|stroke of|ring\w* in)\b", re.I)  # what happens at midnight, and isn't when an evening begins
_MIDNIGHT = re.compile(r"midnight\s+(?!(?:to|until|till?|and|or|on|every|each|with|by|e\.?s\.?t|p\.?s\.?t|c\.?s\.?t)\b)[a-z]{2,}", re.I)
_PLAIN_SPAN = re.compile(rf"(?:\b(?:{_W}|nights?|evenings?)\W{{0,3}}|\((?=[^()]{{0,12}}:\d\d\s*\)))(?P<h>1[01]|[4-9])(?::(?P<n>[0-5]\d))?\s*(?:-|\u2013|\u2014|\bto\b|\btill?\b)\s*(?P<h2>1[0-2]|[5-9])(?::(?P<n2>[0-5]\d))?(?![\d:%$]|\s*(?:[ap]\.?m?\b|years?|people|players|teams|st|nd|rd|th)\b)", re.I)  # "every Tuesday evening 6-7:30"
_DAY_LONG = re.compile(r"(?<![\d$:/.#-])(?P<h>1[3-9]|2[0-3])[:.](?P<n>[0-5]\d)\s*(?:h\b|hrs?\b)?\s*(?:-|\u2013|\u2014|\bto\b|\buntil\b|\btill?\b)\s*(?P<h2>[01]?\d|2[0-4])[:.](?P<n2>[0-5]\d)(?![:\d]|\s*[ap]\.?\s?m\b)", re.I)  # "20:00 - 02:00"
_FIRST = re.compile(r"(?<![\d$:/.#-])(?P<h>1[0-2]|[1-9])(?::(?P<n>[0-5]\d))?(?=(?P<more>(?:\s*(?:,\s*(?:and\b|&)|[,&+]|\band\b)\s*(?:1[0-2]|[1-9])(?::[0-5]\d)?)+)\s*(?P<half>[ap])\.?\s?m\b)", re.I)  # the 8 of "8 & 10 PM", and 7, 8 and 9 of "7, 8, 9, and 10pm"
_STAMP = re.compile(r"(?P<on>20\d\d-\d\d-\d\d)[T ](?P<h>[012]\d):(?P<n>[0-5]\d)(?::\d\d)?")

# What an hour is the hour of, by the words before it, or right behind it.
DOORS = re.compile(r"\b(?:doors?(?: open)?|gates?|pre-?show|check[- ]?in|registration|sign[- ]?ups?|arriv\w+|seating|early (?:entry|admission)|vip entry)\b", re.I)
OPENS = re.compile(r"\b(?:open(?:s|ing)?(?! (?:mic|jam|deck|play|house|dance))|hours|kitchen|happy hour|dinner|brunch|lunch|food|bar|drinks?|specials?)\b", re.I)
SHOWS = re.compile(r"\b(?:show ?time|show|music|starts?|begins?|performance|program(?:me)?|curtain|kick ?off|downbeat|games?|class|film|movie|screening|set|first (?:game|round|set|question))\b", re.I)
ENDS = re.compile(r"\b(?:until|till?|through|thru|before|by|ends?(?: at)?|clos(?:es?|ing)(?: at)?|last (?:entry|call|seating|admission)|after|no later than|no sign-?ups after)\W*$", re.I)


def gap(a, b):
    """The minutes between two hours of the clock, over midnight as well: 11:30 PM and 12:30 AM lie an hour apart. A listed night goes on past 1440."""
    return abs((a - b + 720) % 1440 - 720)


@dataclass(frozen=True)
class Hour:
    """An hour on a page. at and end: minutes after midnight, past 1440 for what is after midnight. of: "doors", "opens", "show" or "" for what the page
    calls it, "own" when it stands with the evening's name. lead: the words right before it. said: the line."""
    at: int
    end: int | None
    of: str
    lead: str
    said: str
    spot: tuple = field(default=(0, 0), compare=False)  # where it stands in the line


@dataclass
class Look:
    """What a page says of one evening. how: "dated" when it names that very night, "run" when the night lies between two days that it names, "weekly" when
    it names the weekday or says "nightly", "data" when the page's own data say so, "other" when it only names other nights, "" when it names none."""
    how: str
    name: str = ""  # the line in which the evening stands
    day: str = ""  # the line that names the night
    hours: list = field(default_factory=list)
    around: list = field(default_factory=list)  # the lines of the page's own block for it
    lines: tuple = (0, 0)
    far: int = 99  # how far apart name and night stand
    others: list = field(default_factory=list)  # which other nights it names instead
    span: tuple = (0, 0)  # from which line to which the page's block for it goes
    sure: bool = False  # whether the day comes from a list in which every evening has its own
    loose: bool = False  # whether the hours stand further off, and may be another evening's
    heading: bool = False  # whether the line is this evening's name and little else


def _clock(line):
    """Where hours stand in a line: [(match, which of the patterns it is)], from left to right."""
    found = []
    for p in (_STAMP, _DAY_LONG, _SPAN, _PLAIN_SPAN, HOUR, _BARE, _FIRST):
        found += [(m, p) for m in p.finditer(line) if not (p is _FIRST and not re.search(r"&|\band\b", m["more"])) and not any(x.start() < m.end() and m.start() < x.end() for x, _ in found)]
    return sorted(found, key=lambda f: f[0].start())


_COVER = re.compile(r"\bcover(?: charge)? (?:starts?|begins?|applies|kicks in|after|from|is \$?\d+)(?: at)?\W*$", re.I)
_BEHIND = re.compile(r"\W{0,3}(?P<doors>doors?|sign-?ups?)(?: open)?\b|\W{0,3}(?:show ?time|show|music|start|curtain)\b", re.I)


def hours(line):
    """Every hour in a line: [Hour]."""
    found, at_ = [], lambda h, n, pm: int(h) % 12 * 60 + int(n or 0) + 720 * pm
    clocks, last = _clock(line), None
    behind = len(clocks) > 1 and all(_BEHIND.match(line, m.end()) for m, _ in clocks) and not re.search(r"\w", line[_BEHIND.match(line, clocks[-1][0].end()).end():])
    for m, p in clocks:
        before, after, end = line[:m.start()], line[m.end():m.end() + 26], None
        if p is _STAMP:
            at = int(m["h"]) * 60 + int(m["n"])
        elif p is _DAY_LONG:
            at, end = int(m["h"]) * 60 + int(m["n"]), int(m["h2"]) * 60 + int(m["n2"])
            end += 0 if end > at else 1440
        elif p is _SPAN and m["late"]:
            at, end = at_(m["h"], m["n"], (m["a"] or "p").lower() == "p"), 1440 if m["late"].lower() == "midnight" else 1560
        elif p is _SPAN:
            end = at_(m["h2"], m["n2"], m["b"].lower() == "p")
            at = at_(m["h"], m["n"], (m["a"] or m["b"]).lower() == "p")
            if not m["a"] and at >= end:
                at += -720 if at >= 720 else 720
            end += 0 if end > at else 1440
        elif p is _PLAIN_SPAN:
            at, end = at_(m["h"], m["n"], True), at_(m["h2"], m["n2"], True)
            end += 0 if end > at else 720
        elif p is _BARE:
            at = at_(m["h"], 0, True)
        elif p is _FIRST:
            at = at_(m["h"], m["n"], m["half"].lower() == "p")
        elif m["word"]:
            if not _AT.search(before) and (worded(before) or worded(line[m.end():])) or _STROKE.search(line) or _MIDNIGHT.match(line[m.start():]) and not re.search(r"\b(?:at|from)\s*$", before, re.I):
                continue  # "A Midnight Riviera", "NYE 2027: Midnight in Manhattan", "a toast at midnight"
            at = 720 if m["word"].lower() == "noon" else 1440
        elif m["h"]:
            at = at_(m["h"], m["n"], m["half"].lower() == "p")
        elif m["h3"]:
            at = int(m["h3"]) * 60 + int(m["n3"])
        else:  # "Doors 7:00" is in the evening
            at = at_(m["h2"], m["n2"], int(m["h2"]) != 11)
            if last is not None and last >= 1140 and at < last and 0 < at + 720 - last <= 240:
                at += 720  # "Shows 8:30, 9:45, 11:00 and 12:15" go on past midnight
        last = at
        if ENDS.search(before) and not end or at == 0 and p is not _STAMP or _COVER.search(before):
            continue  # "$20 cover charge begins at 10pm"; "until 2 AM"; and "12:00 AM" is what an empty form leaves
        lead = re.split(r"[,;|/\u2022\u00b7]|[.!?]\s|\d\s*[ap]\.?m?\b", before, flags=re.I)[-1][-60:]
        of = next((what for what, p in (("doors", DOORS), ("opens", OPENS), ("show", SHOWS)) if p.search(lead)), "")
        if not of and (x := re.match(r"\W{0,3}(doors?|sign-?ups?|show(?:time)?|music|start|happy hour)\b(?!\W*(?:open(?:s|ing)?\b\W*)?(?:at\b\W*)?[:@\d])", after, re.I)):
            of = {"d": "doors", "si": "doors", "h": "opens"}.get(x[1][:2].lower() if x[1][0] in "sS" else x[1][0].lower(), "show")
        if behind:
            of = "doors" if _BEHIND.match(line, m.end())["doors"] else "show"  # "6:00pm Doors - 7:00pm Showtime"
        elif of in ("", "show") and _STROKE.search(lead) and re.search(rf"(?:{_STROKE.pattern})(?:\W+(?:drop|toast|show|to|midnight|at|is|starts?|begins?))*\W*$", lead, re.I):
            of = "opens"  # "balloon drop at 9 PM"
        if re.search(r"\bminimum\b", line[m.end():m.end() + 90], re.I):
            of = "opens"  # "beginning at 8:00 PM, there is a $50 minimum"
        found.append(Hour(at, end, of, lead, line, m.span()))
    return sorted(found, key=lambda x: x.at)


_TAG = re.compile(r"\W*(?:(?P<doors>doors?(?: open(?:s|ing)?)?(?: at| time)?|sign-?ups?)|(?P<show>show(?:time|s)?(?: starts?)?(?: at| time)?|music|starts?(?: time)?|performance|event starts?)|"
                  r"(?P<ends>ends?(?: time)?|event ends?|until|till?))\W*", re.I)
_NEXT_UP = re.compile(r"\b(?:followed by|and then|afterwards?|right after)\b(?P<what>.*)", re.I)
_THEN = re.compile(r"(?P<more>[\s,;|/&+\u00b7\u2022]*(?:\b(?:and|or)\b)?[\s,;|/&+\u00b7\u2022]*)(?:(?:late |second |2nd )?(?:shows?|sets?|seatings?)\W{0,3})?", re.I)
_MORE = re.compile(r"\b(?:second|2nd|late|two|2|both|three|3|four|4) (?:feature |big |great |dinner |more |evening )?(?:shows?|sets?|seatings?|performances?)\b", re.I)


def shows(line):
    """The hours of a line that are one show after the other: "Sets at 6:00 PM & 7:30 PM", "7:00PM|8:45PM", "8 & 10 PM". [[Hour]]"""
    out, mine = [], sorted((h for h in hours(line) if h.of not in ("doors", "opens")), key=lambda h: h.spot)
    for a, b in zip(mine, mine[1:]):
        between = _THEN.fullmatch(line[a.spot[1]:b.spot[0]])
        if not 45 <= (b.at - a.at) % 1440 <= 300 or not (between or a.of == b.of == "show" and _MORE.search(line)):
            continue
        out[-1].append(b) if out and out[-1][-1] is a else out.append([a, b])
    return [x for x in out if len(x) > 2 or not (m := _THEN.fullmatch(line[x[0].spot[1]:x[1].spot[0]])) or m["more"].strip()]  # "7:00 PM 10:00 PM" may be when it begins and ends


_DAYS = re.compile(rf"[\ue000-\uefff]|(?:(?<![A-Za-z])|(?<=(?-i:[a-z]))(?=(?-i:[MTWFS]))|(?<=\d[ap]m)(?=[MTWFS])){_W}(?:\s*{_TO}\s*{_W})?|{_ALWAYS.pattern}|{_WEEKNIGHTS.pattern}|{_WEEKENDS.pattern}", re.I)


def on_the_night(line, night, first):
    """The hours of a line that are this night's: "Mon-Wed 9pm, Thursday-Sat 5:30pm" says two things. [Hour]"""
    if stamps := list(_STAMP.finditer(line)):
        if any(m["on"] == str(night) for m in stamps):
            return hours(next(m[0] for m in stamps if m["on"] == str(night)))
        return []
    text, days = absent.marked(line.replace("\u2019", "'"), first)
    said, clock = [(m.start(), m.end()) for m in _DAYS.finditer(text)], [m.start() for m, _ in _clock(text)]
    if not said or not clock:
        return hours(text)
    ours = lambda a, b: any(night in days[c] for c in text[a:b] if c in days) or night.weekday() in weekdays(re.sub(r"[\ue000-\uefff]", " ", text[a:b]))
    groups = [[said[0]]]  # days that stand together, without an hour between them: "Tue and Thu 7am"
    for a, b in said[1:]:
        groups[-1].append((a, b)) if not any(groups[-1][-1][1] <= c < a for c in clock) else groups.append([(a, b)])
    named = [(g[0][0], g[-1][1], ours(g[0][0], g[-1][1])) for g in groups]
    if len(named) == 1:
        return hours(text) if named[0][2] else []
    cuts = [a for a, _, _ in named] if named[0][0] < clock[0] else [0, *(b for _, b, _ in named[:-1])]
    return [h for (a, z, our) in zip(cuts, [*cuts[1:], len(text)], [x[2] for x in named]) if our for h in hours(text[a:z])]


def weekdays(line):
    """The weekdays a line names, without those that only belong to a date: {0..6}. "Nightly" is all of them."""
    if _ALWAYS.search(line):
        return set(range(7))
    out = set()
    for m in _WEEK.finditer(line):
        if m["a"].islower() and m["a"].rstrip(".") in ("sun", "sat", "mon", "wed", "fri"):
            continue  # "in the sun", "sat down"
        a = absent.WEEK.index(m["a"][:3].lower())
        b = absent.WEEK.index(m["b"][:3].lower()) if m["b"] else a
        out |= {(a + n) % 7 for n in range((b - a) % 7 + 1)}
    if _WEEKNIGHTS.search(line):
        out |= set(range(5))
    if _WEEKENDS.search(line):
        out |= {4, 5, 6}
    return out


def _mended(line):
    """A line without the slips that would hide its day or its hour: "wendsdays 7;30pm", "with Judy.8:00-11pm"."""
    line = re.sub(r"(?<=[A-Za-z]{2})([.!])(?=\d{1,2}(?::\d\d)?\s?(?:[ap]\.?m\b|-|\u2013))", r"\1 ", line, flags=re.I)
    line = re.sub(r"\b([Ww])e(?:nds|ns|nes|ndes|dens|dnes|nds)day", r"\1ednesday", line, flags=re.I)
    return re.sub(r"(?<=\d);(?=[0-5]\d\s?[ap]\.?m\b)", ":", line, flags=re.I)


class Page:
    """A page that was kept, and what stands where on it."""

    def __init__(self, url, at, text, first, last):
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", " ", text)  # what no page may hold, and some do
        self.url, self.at, self.first, self.last = url, at, first, last
        self._text = zlib.compress(text.encode("utf-8", "replace"), 1)  # seldom needed again, and most of what a page weighs
        tree = plainly.grown(text) if "<" in text[:2000] else None
        self.whose = []
        self.lines = [_mended(x) for x in plainly.lines(tree, self.whose)] if tree is not None else []
        named = re.search(r"<title[^>]*>([^<]{1,200})", text, re.I)
        self.title = plainly.squeeze(readers.html.unescape(named[1])) if named else ""
        self.house = f"{at} {self.title}".lower()
        self._reach, self._days, self._heads, self._clocks, self._order, self._gone, self._data, self._table, self._tags, self._of, self._pairs = None, {}, {}, {}, {}, None, None, None, None, None, None
        self.stamps = self._stamped(tree) if tree is not None else {}

    @property
    def text(self):
        return zlib.decompress(self._text).decode("utf-8")

    def _stamped(self, tree):
        """The lines whose day a person sees from where they stand, or a program from a note beside them: {line: date}. These are the numbers in a month
        that is drawn as a table, and what is written as <time datetime="2026-12-28">."""
        out, days = {}, plainly.grid(tree, self.first)
        for k, x in enumerate(self.whose):
            for y in (x, x.getparent()):
                if y is None:
                    continue
                if y in days and re.fullmatch(r"\W*\d{1,2}(?:st|nd|rd|th)?\W*", self.lines[k]):
                    out[k] = days[y]
                elif (at := y.get("datetime")) and (m := re.match(r"(20\d\d)-(\d\d)-(\d\d)", at)) and not re.search(r"T0\d:.*(?:Z|\+00:?00)$", at):
                    try:  # several blocks may stand around one line
                        out.setdefault(k, date(*map(int, m.groups())))
                    except ValueError:
                        pass
        for k in range(len(self.lines) - 1):  # "Dec" and "28", or "28" and "Dec", in two lines
            for a, b in ((0, 1), (1, 0)):
                if re.fullmatch(rf"\W*{absent._M}\W*", self.lines[k + a], re.I) and (m := re.fullmatch(r"\W*([0-3]?\d)(?:st|nd|rd|th)?\W*", self.lines[k + b])) and k + b not in out:
                    if on := absent._on(absent.MONTHS.index(re.sub(r"\W", "", self.lines[k + a])[:3].lower()) + 1, int(m[1]), None, self.first):
                        out[k], out[k + 1] = on, on
                    break
        return out

    def reach(self):
        """{element: (its first line, its last line)}, for every element around a line."""
        if self._reach is None:
            out = {}
            for k, x in enumerate(self.whose):
                while x is not None:
                    a, b = out.get(x, (k, k))
                    out[x] = min(a, k), max(b, k)
                    x = x.getparent()
            self._reach = out  # only when it is whole, because several verdicts may read a page at once
        return self._reach

    def boxes(self, k):
        """The blocks around a line, from the smallest to the whole page: [(first line, last line)]."""
        reach, x, out = self.reach(), self.whose[k], []
        while x is not None:
            if not out or reach[x] != out[-1]:
                out.append(reach[x])
            x = x.getparent()
        return out

    def day(self, k, night):
        """What a line says of a night: "dated", "run", "weekly" or "other", or nothing when it names no day."""
        key = k, night
        if key not in self._days:
            on, said = self.stamps.get(k), names(self.lines[k], night, self.first)
            if said and self.counts(k):
                said = ""
            elif said in ("dated", "run") and self.bygone(k, night):
                said = "other"
            self._days[key] = said or ("" if not on else "dated" if on == night else "other")
        return self._days[key]

    def counts(self, k):
        """Whether a line counts pictures or pages: "1/1", "2/5"."""
        said = _OF.fullmatch(self.lines[k])
        if not said or int(said[1]) > int(said[2]):
            return False
        if self._of is None:
            self._of = {(m[1], m[2]) for x in self.lines if (m := _OF.fullmatch(x))}
        return all(b == said[2] for _, b in self._of)

    def bygone(self, k, night):
        """Whether a date without its year stands among dates of a year that is over: "Exhibition: January 7, 2016 - January 30, 2016", and below it
        "Reception: Thursday, January 28"."""
        if len(self.lines[k]) > 300 or _YEAR.search(self.lines[k]):
            return False
        near = [d for x in self.lines[max(0, k - 2):k + 3] if len(x) < 200 and _YEAR.search(x) for days in absent.marked(x, self.first)[1].values() for d in days or ()]
        if not near or max(near) > self.first - timedelta(200):
            return False
        then = night.replace(year=max(near).year) if (night.month, night.day) != (2, 29) else night
        week = weekdays(self.lines[k])
        return not week or then.weekday() in week or night.weekday() not in week

    def column(self, k, night):
        """In a table whose columns are the days of a week: the line at the top of this line's column."""
        cell = self.whose[k]
        while cell is not None and cell.tag not in ("td", "table"):
            cell = cell.getparent()
        if cell is None or cell.tag != "td":
            return None
        row, at = cell.getparent(), 0
        for x in cell.itersiblings(preceding=True):
            at += int(x.get("colspan") or 1) if (x.get("colspan") or "1").isdigit() else 1
        for up in [row, *row.itersiblings(preceding=True), *([x for h in row.getparent().itersiblings(preceding=True) for x in reversed(list(h))] if row.getparent().tag == "tbody" else [])]:
            cells = [x for x in up if isinstance(x.tag, str) and x.tag in ("td", "th")]
            if up is not row and len(cells) > 4 and at < len(cells) and (own := self.reach().get(cells[at])) and self.head(own[0], night):
                return own[0]
        return None

    def data(self, zone):
        """The evenings in the page's own data, for search engines or for its own scripts: [(name, start, end, address, words that were with it, place,
        when the doors open, where the place is)]."""
        if self._data is None:
            out, text = [], self.text
            for _, x in readers.described(text):
                start, hour, _ = readers.moment(x["startDate"], zone)
                if start:
                    status = " ".join(re.sub(r"^.*/", "", str(x.get(k) or "")) for k in ("eventStatus",)) + (" SoldOut" if readers.gone(x) else "")
                    end = readers.moment(x.get("endDate"), zone)[0]
                    at = x.get("location")
                    at = at[0] if isinstance(at, list) and at else at
                    out.append((readers.plain(x["name"]), start if hour else start.date(), end, str(x.get("url") or ""), status.strip(), readers.plain(str(at.get("name") or "")) if isinstance(at, dict) else "", readers.moment(x.get("doorTime"), zone)[0] if x.get("doorTime") else None, _spot(at)))
            for e in readers.gleaned(((x, self.at) for x in readers.data_in(text)), self.first, self.last, zone) if len(text) < 3_000_000 else []:
                out.append((e.title, e.start, e.end, e.url, "", "", None, ""))
            self._data = out
        return self._data

    def holds(self, night, start, zone=None):
        """Where the page's source, which no reader sees, gives this very night and hour: the words around it, or "". zone: the city's, for hours that are
        written in Greenwich time."""
        begin = datetime(night.year, night.month, night.day) + timedelta(minutes=start)
        h, m = begin.hour, f"{begin.minute:02}"
        said = [rf"{begin:%Y-%m-%d}[T ]{begin:%H:%M}(?!:?\d*(?:\.\d+)?(?:Z|\+00:?00))"]
        if zone:
            said.append(rf"{begin.replace(tzinfo=ZoneInfo(zone)).astimezone(ZoneInfo('UTC')):%Y-%m-%dT%H:%M}(?::\d\d)?(?:\.\d+)?(?:Z|\+00:?00)")
        said.append(rf"{begin:%Y-%m-%d}(?!\d)(?:(?!20\d\d-\d\d-\d\d)[^<>]){{0,60}}?\b(?:{begin:%H}:{m}|0?{h % 12 or 12}{':' + m if begin.minute else '(?::00)?'}\s*{'p' if h > 11 else 'a'}\.?m)\b")
        text = self.text
        for p in said:
            if x := re.search(p, text, re.I):
                return plainly.squeeze(text[max(0, x.start() - 40):x.end() + 10])
        return ""

    def head(self, k, night):
        """Whether a line is little more than a day."""
        if k not in self._heads:
            self._heads[k] = bool(self.day(k, night)) and (k in self.stamps and len(self.lines[k]) < 40 or _bare(self.lines[k], night, self.first))
        return self._heads[k]

    def clock(self, k, night):
        """The hours in a line that are this night's."""
        if (k, night) not in self._clocks:
            ours = on_the_night(self.lines[k], night, self.first) if len(self.lines[k]) < 1500 and self.paired().get(k, night) == night else []
            if of := self.tags().get(k):
                ours = [] if of == "ends" else [replace(h, of=of) if h.of == "" else h for h in ours]
            self._clocks[k, night] = ours
        return self._clocks[k, night]

    def paired(self):
        """The hours of a cinema's picker, where all days come first and then as many hours, "Tue, Dec 29", "Sat, Jan 2", "7:00 PM", "2:00 PM": {line: date}."""
        if self._pairs is None:
            self._pairs, k = {}, 0

            def day(n):
                if len(self.lines[n]) > 30 or not re.search(r"\d", self.lines[n]):
                    return None
                text, days = absent.marked(self.lines[n], self.first)
                return next(iter(next(iter(days.values())))) if len(days) == 1 and all(len(d) == 1 for d in days.values()) and not re.search(r"\w", _WEEK.sub("", re.sub("[\ue000-\uefff]", "", text))) else None

            alone = lambda n: len(self.lines[n]) < 12 and len(hours(self.lines[n])) == 1 and not worded(self.lines[n])
            while k < len(self.lines) - 3:
                run = []
                while k < len(self.lines) and (on := day(k)):
                    run += [on] if not run or on != run[-1] else []  # the one that is picked stands there twice
                    k += 1
                at = [n for n in range(k, min(k + len(run) + 1, len(self.lines))) if alone(n)] if len(run) > 1 else []
                if len(at) == len(run) and at == list(range(k, k + len(run))):
                    self._pairs |= dict(zip(at, run))
                k += not run
        return self._pairs

    def tags(self):
        """What the line above or below an hour says of it, where both stand alone: {line: "doors", "show" or "ends"}. "Doors:", "7:00 pm", "Show:", "8:00 pm"."""
        if self._tags is None:
            self._tags, chain = {}, []
            for k, x in enumerate([*self.lines, "the end"]):
                if len(x) < 60 and (m := _TAG.fullmatch(x)):
                    chain.append((m.lastgroup, None, ":" in x))
                elif len(x) < 60 and _clock(x) and len(hours(x)) == 1 and not worded(absent.marked(x, self.first)[0]):
                    chain.append(("", k, False))
                elif re.search(r"\w", x):
                    told, timed = [n for n, y in enumerate(chain) if y[0]], [n for n, y in enumerate(chain) if not y[0]]
                    if told and timed:
                        first = told[0] < timed[0] or any(y[2] for y in chain)
                        if told[-1] < timed[0] and len(told) == len(timed):  # "Doors", "Show", "7:00 pm", "8:00 pm"
                            self._tags.update((chain[n][1], chain[t][0]) for t, n in zip(told, timed))
                        else:
                            self._tags.update((chain[n + 1 if first else n - 1][1], chain[n][0]) for n in told if 0 <= (n + 1 if first else n - 1) < len(chain) and not chain[n + 1 if first else n - 1][0])
                    chain = []
        return self._tags

    def hours(self, k, lo, hi, night, asked=()):
        """The hours that stand with line k, between two other lines, its own first: in the line itself, else in the line that belongs to it. asked: the
        words of the evening's name; an hour behind them, "Bingo starts at 7", is the evening's own."""
        def mine(h, near):
            lead = h.lead[:m.end()] if h.of == "opens" and (m := OPENS.search(h.lead)) else h.lead  # "the playroom is open for the duration of WildLanterns from 4:30"
            return replace(h, of="own") if asked and h.of != "doors" and asked & absent.words(lead) else replace(h, of="") if near and h.of == "opens" and asked & every(h.said) else h

        def next_up(h):
            return bool(asked and (m := _NEXT_UP.search(h.lead)) and not asked & absent.words(m["what"]))

        own = [mine(h, True) for h in self.clock(k, night) if not next_up(h)]
        if any(h.of == "own" for h in own):  # "Happy Hour starts at 5PM. Bingo starts at 7PM."
            own = [mine(h, False) for h in self.clock(k, night) if not next_up(h)]
        elif asked and len(self.lines[k]) < 140 and len(plain := [h for h in own if h.of == ""]) == 1 and asked & every(self.lines[k]):  # "7 PM | Dueling Pianos \u2014 Mike Hosch"
            own = [replace(h, of="own") if h is plain[0] else h for h in own]
        rest = [(n, mine(h, False)) for n in range(lo, hi + 1) if n != k for h in self.clock(n, night) if not next_up(h)]
        if not own and rest:
            timed = sorted({n for n, _ in rest})
            above = self.hour_first(night)  # "8:30pm", and then who plays
            if above is None:
                above = timed[0] == lo or not any(page_name(self.lines[n]) for n in range(lo, timed[0]))
            order = [n for n in timed if (n < k) == above]
            first = (max(order) if above else min(order)) if order else min(timed, key=lambda n: abs(n - k))
            own, rest = [h for n, h in rest if n == first], [(n, h) for n, h in rest if n != first]
            if abs(first - k) == 1:  # "Comedy", "07:30 PM", "Karaoke", "09:30 PM": every name has its own
                name = lambda n: n + 1 if above else n - 1
                rest = [(n, h) for n, h in rest if worded(self.lines[n]) or name(n) in (k, first) or not (lo <= name(n) <= hi and worded(self.lines[name(n)]) and len(self.lines[name(n)]) < 70)]
        return own + [h for _, h in rest]

    def hour_first(self, night):
        """Whether the evenings on a page begin with their hour, or with their name, or None where it doesn't show. What comes right after a day begins an
        evening, and what stands right before the next day ends one."""
        if night not in self._order:
            size, n = len(self.lines), 0
            for j in range(size):
                if self.head(j, night) and not hours(self.lines[j]):
                    for m, sign in ((j + 1, 1), (j - 1, -1)):
                        if 0 <= m < size and not self.day(m, night) and len(self.lines[m]) < 90:
                            bare = bool(_clock(self.lines[m])) and not worded(self.lines[m])
                            n += sign if bare else -sign if worded(self.lines[m]) and not _clock(self.lines[m]) else 0
            self._order[night] = None if abs(n) < 2 else n > 0
        return self._order[night]

    def made(self, k):
        """How a line is made: its element and the one around it, with their classes."""
        x = self.whose[k]
        return [(y.tag, y.get("class")) for y in (x, x.getparent()) if y is not None]

    def apart(self, k, n):
        """Whether two lines belong to two entries of a list: another name begins between line k, where an evening stands, and line n. A name is a heading,
        or a line that is made like k. And what stands above k, but below the name before it, is that one's."""
        if not self.whose or k == n:
            return False
        if n > k:
            return any(self.like(j, k) for j in range(k + 1, n))
        return any(self.like(j, k) for j in range(max(0, n - 14), k) if j != n)

    def like(self, j, k):
        """Whether line j is a name, as line k is one."""
        kind = lambda n: str(self.whose[n].tag)
        return worded(self.lines[j]) and len(self.lines[j]) < 120 and bool(re.fullmatch(r"h[1-6]", kind(j)) or kind(k) not in ("p", "div", "span", "td", "br") and self.made(j) == self.made(k))

    def ends(self, k, night):
        """The last line of what a list tells of the evening in line k: before the next name, or the next day."""
        said = self.lines[k]
        for n in range(k + 1, min(k + 60, len(self.lines))):
            if self.lines[n] != said and self.like(n, k) or self.head(n, night) and self.day(n, night) == "other":
                return n - 1
        return min(k + 20, len(self.lines) - 1)

    def shown(self, k, n):
        """The words of the pictures between two lines, which plain text leaves out: "SOLD OUT"."""
        for up in self.whose[k].iterancestors() if self.whose else ():
            a, b = self.reach().get(up, (k, k))
            if a < k - 12 or b > n + 3:
                return []
            if said := [y.get("alt").strip() for y in up.iter("img") if y.get("alt")]:
                return said
        return []

    def table(self):
        """The weekdays for which the page gives hours, each in a line that is little more than days, or right below one: ({0..6}, those lines)."""
        if self._table is None:
            week, said = set(), []
            for k, x in enumerate(self.lines):
                if len(x) < 60 and not _ALWAYS.search(x) and not re.search(r"[\ue000-\uefff]", absent.marked(x, self.first)[0]) and (days := weekdays(x)) and not worded(re.sub(r"\b(?:and|to|thru|through|until|till?|from|every|each|hours|open)\b", "", x, flags=re.I)):
                    below = self.lines[k + 1] if k + 1 < len(self.lines) and len(self.lines[k + 1]) < 60 and not weekdays(self.lines[k + 1]) else ""
                    if any(h.end for h in hours(x) or hours(below)):
                        week |= days
                        said.append(x)
            self._table = week, said
        return self._table

    def next(self, night, start):
        """The lines in which a page says that the next evening of this weekday and hour is a later one: "NEXT EVENT", and below it "Mon, Jan 4, 7:30 PM"."""
        for k, x in enumerate(self.lines):
            if len(x) < 60 and _NEXT_IS.search(x):
                for n in range(k, min(k + 4, len(self.lines))):
                    on = [d for days in absent.marked(self.lines[n], self.first)[1].values() for d in days]
                    if len(on) == 1 and on[0] > night and on[0].weekday() == night.weekday() and any(gap(h.at, start) < 2 for h in hours(self.lines[n]) or [h for y in self.lines[n + 1:n + 2] for h in hours(y)]):
                        return " | ".join(self.lines[k:n + 1])
                    if on:
                        break
        return ""

    def program(self, night):
        """What a calendar has for a night: [line], or None where it may hold more than it shows ("+2 more"), or where it has nothing for that night."""
        out = []
        for k in range(len(self.lines)):
            if self.head(k, night) and self.day(k, night) == "dated":
                end = next((n for n in range(k + 1, min(k + 80, len(self.lines))) if self.head(n, night) and self.day(n, night) != "dated"), min(k + 80, len(self.lines)))
                said = [x for x in self.lines[k + 1:end] if page_name(x)]
                if any(re.search(r"^\W*\d+ more\b|\b(?:see|show|view|load) (?:all|more)\b", x, re.I) for x in self.lines[k + 1:end] if len(x) < 40):
                    return None
                out += said
        return out or None

    def called(self, night, start):
        """The "Cancelled" that stands with this night in a page's list of its dates: "Dec", "31", "Thu", "6:30 PM", "50 minutes", "Cancelled"."""
        for k in range(len(self.lines)):
            if self.head(k, night) and self.day(k, night) == "dated":
                n, said = k, [h.at for h in hours(self.lines[k])]
                while n + 1 < min(k + 9, len(self.lines)) and (self.day(n + 1, night) in ("dated", "weekly") or not worded(re.sub(r"\d+ ?(?:min(?:ute)?s?|h(?:ou)?rs?)\b", "", self.lines[n + 1], flags=re.I))):
                    n += 1
                    said += [h.at for h in hours(self.lines[n])]
                if n + 1 < len(self.lines) and absent.LABEL.fullmatch(self.lines[n + 1]) and (not said or any(gap(at, start) < 2 for at in said)) and self.joined(k, n + 1) <= self.joined(n + 1, min(n + 2, len(self.lines) - 1)):
                    return self.lines[n + 1]
        return ""

    def joined(self, a, b):
        """How many lines the smallest block has that holds two lines."""
        return next((y - x + 1 for x, y in self.boxes(a) if x <= b <= y), len(self.lines)) if self.whose else 1

    def label(self, k, night):
        """The "Cancelled" that belongs to the name in line k: above it or below, and in a list with this name rather than with the one on its other side."""
        for n in (k - 1, k - 2, *range(k + 1, k + 8)):
            if 0 <= n < len(self.lines) and absent.LABEL.fullmatch(self.lines[n]) and self.day(n, night) != "other":  # "Canceled Tues, Dec 29"
                other = n - 1 if n < k else n + 1
                if not 0 <= other < len(self.lines) or self.joined(n, k) < self.joined(n, other):
                    return self.lines[n]
        return ""

    def absences(self):
        """What the page takes out of its own week (absent.py)."""
        if self._gone is None:
            self._gone = absent.told(self.lines, self.first, self.last, self.house)
        return self._gone


def _spot(at):
    """The address that a page's data give for a place, in one line."""
    where = at.get("address") if isinstance(at, dict) else at
    if isinstance(where, dict):
        part = lambda k: str(x.get("name") or "") if isinstance(x := where.get(k) or "", dict) else str(x)
        return re.sub(r"\s+", " ", f"{part('streetAddress')}, {part('addressLocality')}, {part('addressRegion')} {part('postalCode')}, {part('addressCountry')}")
    return where if isinstance(where, str) and len(where) < 200 else ""


_NEXT_IS = re.compile(r"^\W*(?:our |the )?next (?:event|meeting|meetup|game|dance|session|class|show|tournament|run|jam|night|league night|party|social)\b", re.I)
_FEAST = re.compile(r"\b(?:(?P<eve>new year'?s'? ?eve|nye|ring(?:ing)? in (?:the new year|20\d\d)|(?:hello|welcome) 20\d\d)|(?P<day>new year'?s'? day))\b", re.I)


_NUMBERED = re.compile(rf"\b(?P<w>{_W})[\s,]*(?P<d>[0-3]?\d)(?P<th>st|nd|rd|th)?\b(?!\s*(?:[:/.]\s?\d|-|\u2013|\u2014|to\b|till?\b|until\b|[ap]\.?m?\b|%|\+|o'clock|people|players|teams|years?|weeks?|min))", re.I)  # a weekday and the number of its day


def _feast(m, first):
    """The night of a feast that a line names, the one closest to these weeks."""
    year = first.year if first.month > 6 else first.year - 1
    return date(year, 12, 31) if m["eve"] else date(year + 1, 1, 1)


_OF, _YEAR = re.compile(r"\W*(\d{1,2})\s*/\s*(\d{1,2})\W*"), re.compile(r"\b(?:19|20)\d\d\b")
_DATE = "[\ue000-\ue7ff]"
_NOT_THE_DAY = re.compile(rf"""\b(?:respond|repl(?:y|ies)|rsvps?|regist\w+|sign(?:ing|ed)?[- ]?ups?|enrol\w*|appl(?:y|ications?)|submi\w+|(?:pre-?)?orders?|book(?:ed|ings?)?|reserv\w+|buy|purchased?
    |pay(?:ments?)?|cancel(?:lations?)?|refunds?|deadlines?|nominat\w+|early[- ]bird\w*|discounts?|offers?|donat\w+)\b[^.!?;|\ue000-\uefff]{{0,50}}?
    \b(?:by|before|no\s+later\s+than|due|deadline)\s*:?\s*(?:(?:midnight|noon|end\s+of\s+day|\d{{1,2}}(?::\d\d)?\s*[ap]\.?m\.?)\s*(?:on|,)?\s*)?(?:on\s+)?(?:the\s+)?{_DATE}
    |\b(?:registrations?|sign-?ups?|enrol+ment|applications?|submissions?|early[- ]bird[\w ]*?|discount|offer|(?:pre-?)?sales?|voting)\s+(?:is\s+|are\s+)?(?:open\s+)?(?:clos(?:es?|ing)|ends?|expires?|until|till?|through|thru|due|deadline)\s*(?:on\s+)?:?\s*{_DATE}
    |\b(?:deadline|valid\s+(?:until|through|thru)|due\s+(?:by|on)?)\s*:?\s*(?:is\s+)?(?:on\s+)?{_DATE}
    |\b(?:on\s+sale(?!\s+now)|available\s+(?:to|for)\s+(?:purchase|buy)|(?:pre-?)?sales?\s+(?:start|begin|open)s?|tickets?\s+(?:(?:are|will\s+be|become|go)\s+)?(?:available(?!\s+for\b)|released?|drop\w*)|(?:registrations?|sign-?ups?|enrol+ment|applications?|bookings?|reservations?)\s+(?:will\s+)?(?:opens?|begins?|starts?))\b[^.!?;|\ue000-\uefff]{{0,40}}?{_DATE}
    |\b(?:posted|published|updated|last\s+(?:modified|updated)|uploaded|written)(?:\s+(?:on|by\s+[\w. ]{{2,30}}?|in\s+[\w ]{{2,20}}?))*\s*[:|\u2013-]?\s*{_DATE}""", re.I | re.X)  # "Kindly respond by January 31", "tickets go on sale January 7"


def names(line, night, first):
    """Whether a line names a night: "dated", "run", "weekly" or "other", or "" when it names no day at all."""
    if len(line) > 900 or not re.search(r"\d|day|night|mon|tue|wed|thu|fri|sat|sun|daily|week", line, re.I):
        return ""
    text, days = absent.marked(line.replace("\u2019", "'"), first)
    if days and (text := _NOT_THE_DAY.sub(lambda m: m[0][:-1], text)):
        days = {c: d for c, d in days.items() if c in text}
    if len(line) > 160 and days and not re.search(r"(?i)(?:christmas|x-?mas) (?:day|eve)|new year|\d", line):
        days = {}  # "today's Christmas songs and customs"
    said = [d for d in days.values() if d]
    if re.fullmatch(r"\W*[\ue800-\uefff]\W*", text):
        return ""  # "December 2026" is the heading of a calendar
    if m := _FEAST.search(text):  # "New Year's Eve Party", "Ring in 2027"
        said.append({_feast(m, first)})
    if any(night in d for d in said):
        near = min((d for d in said if night in d), key=len)
        return "dated" if len(near) < 3 or night in (min(near), max(near)) and len(near) < 8 else "run"
    plain = re.sub(r"[\ue000-\uefff]", " ", text)
    if numbers := [int(m["d"]) for m in _NUMBERED.finditer(plain) if absent.WEEK.index(m["w"][:3].lower()) == night.weekday() and (m["th"] or int(m["d"]) > 12 or int(m["d"]) == night.day)]:
        return "dated" if night.day in numbers else "other"  # "Thu 31 Sober New Year's Party"
    week = weekdays(plain)
    if night.weekday() in week and not (said and not _again(text)):
        if plainly.ORDINAL.search(plain) and not _ALWAYS.search(plain) and not any(on.date() == night for on in plainly.turns(night.weekday(), plain, night, night)):
            return "other"  # "first Monday of every month"
        return "weekly"
    if m := re.search(r"\b(20\d\d)-(\d\d)-(\d\d)\b", line):
        return "dated" if m[0] == str(night) else "other"
    return "other" if said or days or week else ""


@lru_cache(1 << 16)
def worded(line):
    """Whether a line holds more than days and hours."""
    return bool(re.search(r"[A-Za-z]{3}", re.sub(rf"{_W}|{absent._M}|{HOUR.pattern}", "", line, flags=re.I)))


@lru_cache(1 << 16)
def page_name(line):
    """Whether a line may be somebody's or something's name, and not a date, an hour or a button."""
    return worded(line) and not plainly.GENERIC.fullmatch(line)


def _again(text):
    """Whether a line that also names dates speaks of a weekday in general: "Mondays from January 4", "every Monday until December 28"."""
    return bool(re.search(r"\b(?:every|each|weekly|nightly)\b|\b(?:mon|tues|wednes|thurs|fri|satur|sun)days\b", text, re.I))


def _besides(line, asked):
    """Whether a line says "every day" of something else than the evening: "Absolut Jell-O Shots All Day Every Day"."""
    return bool(_ALWAYS.search(line)) and not weekdays(_ALWAYS.sub(" ", line)) and len(said := absent.words(_ALWAYS.sub(" ", line))) > 2 and not said & asked


RANK = {"data": 0, "dated": 1, "weekly": 2, "run": 3, "other": 4, "": 5}


_KIND = re.compile(r"(?:live )?(?:music|jazz|bands?|entertainment|dj|concert|show|class|dance class|comedy|trivia|karaoke|open mic|film|movie)(?: night)?\s*[:\u2013\u2014]\s*", re.I)


_HOUSES = absent.words("""bar bars pub pubs sport sports grill grille grub cafe caffe coffee coffeehouse restaurant kitchen eatery diner pizza pizzeria brewery breweries brewing brewhouse brewpub beer beers biergarten garden
    gardens taproom tap taphouse tavern saloon house club lounge hall room rooms theater theatre center centre library branch museum gallery studio studios school academy company co cocktail cocktails cantina steakhouse bistro
    street avenue park square downtown north south east west upper lower side""")  # what a place's name says that many a neighbor's says, too


def looks(page, title, night, start=None, place="", many=False, strict=False):
    """Every spot on a page where an evening with this name stands, the best first: [Look]. start: the hour that is claimed, in minutes. place: where the
    evening is said to be. many: the page speaks of many places; then a spot that names this one is worth more. strict: then only such spots count."""
    if (m := _KIND.match(title)) and absent.words(title[m.end():]) - absent.GENERAL:
        title = title[m.end():]  # "Live music: Mojo Mix"
    asked, where = absent.words(title), absent.words(place)
    if asked and asked <= where and (feast := _FEAST.search(title)):  # "Coasterra New Year's Eve" at Coasterra
        title, asked = feast[0], frozenset()
    core = asked - where - absent.GENERAL - absent.ANYTHING  # the words that are this evening's own
    about = bool(core or asked) and len((core or asked) & absent.words(page.title)) / len(core or asked) >= .6  # the page is all about it, or about its kind
    found, there = [], (where or every(place)) if many or strict else set()  # "Dk Public"
    told = there - _HOUSES - asked  # the words that make the place what it is: not the "NYC" of "Bierhaus NYC" when the evening is "NYC Trivia League"
    spots = _named(page, title)
    if there and (about or strict):  # on "Trivia in San Francisco" every evening goes by the name of its bar
        spots += [f for f in _placed(page, place) if f[0] not in {k for k, *_ in spots}]
    if not spots and asked and len(page.lines) < 3000 and not strict:
        spots = _scattered(page, title, night, asked)
    picked = [n for n, on in page.paired().items() if on == night]
    for k, share, dense in spots:
        look = _around(page, k, night, asked, title)
        if look.how == "dated" and picked:
            look.hours = [h for n in picked for h in page.clock(n, night)]
        look.lines, look.name, look.heading = (k, k), page.lines[k], share > .9 and dense > .6
        said = there & every(" ".join(look.around + [page.lines[k]]))
        away = 0 if not there else 1 if told and not said & told else 1 - len(said) / len(there)
        found.append((round(away), share < .95, RANK[look.how] > 3, dense < .4, RANK[look.how], 0 if start is None or any(not gap(h.at, start) for h in look.hours) else 1, look.far, k, look))
    found.sort(key=lambda f: f[:8])
    out = [f[-1] for f in found if not f[0]] or [f[-1] for f in found if not strict]
    if out and any(x.how == "other" and x.heading and 0 < x.far < 7 and _dated(x.day, page.first) for x in out):  # "Derby!U", "WHEN: Dec 8"
        out = [x for x in out if x.how == "other" or x.heading or not _in_passing(x.name, core or asked)] or out
    if about and core and there and not strict and all(f[0] for f in found):  # a page of its own in a list of many places
        there = set()
    if about and not there and not (out and out[0].how in ("data", "dated") and out[0].hours):
        out = sorted(out + _whole(page, night, asked), key=lambda x: (_worth(x), start is not None and not any(not gap(h.at, start) for h in x.hours), x.far))
    return out


def _dated(line, first):
    return any(days and len(days) < 8 for days in absent.marked(line.replace("\u2019", "'"), first)[1].values())


def _in_passing(line, asked):
    """Whether a sentence only mentions a name: "New skaters that attend Derby!U will be invited to our Bootcamp"."""
    said = [m for m in re.finditer(r"[A-Za-z0-9&]{3,}", line) if absent.words(m[0]) & asked]
    return len(line) > 60 and bool(said) and len(re.findall(r"\b[a-z]{3,}\b", line[:said[0].start()])) > 2


def _whole(page, night, asked):
    """On a page that is all about one evening, its name is the page's title, every line that names the night speaks of it: [Look]."""
    out, k = [], next((k for k, x in enumerate(page.lines) if asked & absent.words(x)), 0)
    heads = [n for n in range(len(page.lines)) if page.head(n, night)]
    below = lambda j: range(j + 1, min(next((n for n in heads if n > j + 1), len(page.lines)), j + 60))
    ours = lambda n: len(page.lines[n]) < 90 and len(asked & absent.words(page.lines[n])) >= .6 * len(asked)
    others = lambda j: {page.lines[n] for n in below(j) if page_name(page.lines[n]) and not page.day(n, night) and len(page.lines[n]) < 90 and "$" not in page.lines[n]}
    bare = lambda j: not any(asked & absent.words(page.lines[n]) for n in range(max(0, j - 3), below(j)[-1] + 1 if below(j) else j))
    program = len(heads) > 3 and any(page.day(n, night) == "other" and len(others(n)) > 1 and any(map(ours, below(n))) for n in heads[:-1])  # a cinema's week, with this film under its days
    beside = range(max(0, k - 2), min(len(page.lines), k + 8))
    given = [d for n in beside if page.day(n, night) and _YEAR.search(page.lines[n]) and len(page.lines[n]) < 60 for days in absent.marked(page.lines[n], page.first)[1].values() for d in days or ()]
    settled = bool(given) and (max(given) < night or min(given) > night)  # not a run from "December 26, 2026" to "January 3, 2027"

    def another(j):
        """Whether a day belongs to somebody else: "Sat, Dec 19, 2026" stands at the name, and far below "Dec 31" and "Emo Nite NYE" under it."""
        if program and j in heads and bare(j) and len(others(j)) > 1:
            return True
        after = next((page.lines[n] for n in range(j + 1, min(j + 3, len(page.lines))) if page_name(page.lines[n])), "")
        return settled and j in heads and bare(j) and bool(after) and after not in page.lines[beside[0]:beside[-1] + 1]

    for j in range(len(page.lines)):
        if page.day(j, night) == "dated" and not another(j):
            hi = next((n - 1 for n in range(j + 1, min(j + 5, len(page.lines))) if page.day(n, night) == "other"), min(j + 4, len(page.lines) - 1))
            out.append(Look("dated", name=page.lines[k], day=page.lines[j], hours=page.hours(j, j, hi, night, asked), around=page.lines[j:hi + 1], lines=(k, j), far=60 + abs(j - k), span=(j, hi), loose=not page.clock(j, night)))
    return out


@lru_cache(1 << 14)
def every(text):
    """All words of a text, also those that say nothing about which night is meant."""
    return frozenset(absent.stem(w) for w in re.findall(r"[a-z0-9&]{2,}", re.sub(r"['\u2019]s?\b", "", text.lower())))


def _flat(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _named(page, title, most=60):
    """The lines in which most of a name stands: [(line, how much of the name, how much of the line is the name)]."""
    asked, words = absent.words(title), absent.words
    if not asked:  # "New Year's Eve"
        asked, words = {w for w in every(title) if not w.isdigit()}, every
    if not asked:
        return []
    out, low, flat = [], [x.lower() for x in page.lines], _flat(title)
    for k, x in enumerate(low):
        if not any(w[:5] in x for w in asked):
            continue
        said = words(x)
        share = len(asked & said) / len(asked)
        if share < 1 and len(flat) > 9 and len(x) < 90 and flat in _flat(x):  # "@20questionstrivia"
            said, share = asked | said, 1
        if share < 1 and len(x) < 90 and k + 1 < len(low) and len(low[k + 1]) < 90:  # a name over two lines
            both = words(f"{x} {low[k + 1]}")
            if (more := len(asked & both) / len(asked)) > share:
                share, said = more - .05, both
        if share >= .6:
            out.append((k, share, len(asked & said) / max(1, len(said - _DAY_WORDS))))
    return sorted(out, key=lambda f: (-round(f[1], 1), -round(f[2], 1), f[0]))[:most]


_DAY_WORDS = frozenset("mon tue wed thu thur fri sat sun jan feb mar apr jun jul aug sep sept oct nov dec".split())


def _placed(page, place, most=20):
    """The lines that name a place, as _named: "The District", but not "Financial District"."""
    asked, out = every(place), []
    for k, x in enumerate(page.lines):
        if len(x) < 200 and asked <= (said := every(x)) and asked:
            out.append((k, 1, len(asked) / len(said)))
    return sorted(out, key=lambda f: (-round(f[2], 1), f[0]))[:most]


def _scattered(page, title, night, asked):
    """The headings under which an evening stands that Volüme calls by other words: "Talent Night" and below it "Live DJ: 7 PM" for "Talent Night with a live
    DJ", "Live music: Sun-Thu: 6:00pm" for "Live Jazz". Only a line with this night's day or hour close by counts."""
    kinds = [b for a, b in absent.KINDS if asked & a]
    out = []
    for k, x in enumerate(page.lines):
        said = absent.words(x)
        if len(x) > 90 or not said or not (asked & said or any(said & b for b in kinds)):
            continue
        near = range(max(0, k - 2), min(len(page.lines), k + 5))
        words = set().union(*(absent.words(page.lines[n]) for n in near))
        fits = len(asked & words) / len(asked) >= .9 and asked & said or not asked - absent.GENERAL - absent.ANYTHING - {"live", "jazz"} and any(said & b for b in kinds)
        if fits and any(page.day(n, night) in ("dated", "weekly", "run") for n in near) and any(page.clock(n, night) for n in near):
            out.append((k, .8, len(said) and len(asked & said) / len(said)))
    return out[:20]


def _bare(line, night, first):
    """Whether a line is little more than a day: the heading of an evening, or the box with its date."""
    if len(line) > 70:
        return False
    text, days = absent.marked(line.replace("\u2019", "'"), first)
    if not days and not weekdays(text) and not re.fullmatch(r"\W*\d{1,2}\W*", text):
        return False
    rest = re.sub(rf"[\ue000-\uefff]|{_W}|{HOUR.pattern}|\b(?:every|each|on|at|from|to|and|the|next|nights?|evenings?|weekly|date|when|time|20\d\d|noon|midnight|[ap]\.?m)\b", " ", text, flags=re.I)
    return len(re.sub(r"[\W\d]", "", rest)) < 5 and not re.search(r"[A-Z][a-z]{3}", rest)  # "Sundays Well" is a bar


def _above(page, groups, lo, hi, k):
    """Whether a list writes the day above its evenings, or below. Beside a day stands the name that belongs to it, on the other side what is told of the
    evening before; and where that is the same, a list that begins with a name has its days below."""
    def like_a_name(k):
        if not lo <= k <= hi or page.day(k, page.first) or not page_name(said := page.lines[k]) or len(said) > 90 or re.search(r"[.?]$", said) or said.endswith("!") and len(said) > 45 and not said.isupper():
            return 0
        return 2 if any(x is not None and isinstance(x.tag, str) and re.fullmatch(r"h[1-6]|strong|b", x.tag) for x in (page.whose[k], page.whose[k].getparent())) else 1

    def opening(k):  # "Food 11am-9pm / Bar 10pm"
        return bool(said := hours(page.lines[k])) and all(h.of == "opens" for h in said)

    def beside(ks):  # hours and empty words do not count
        return next((like_a_name(k) for k in ks if lo <= k <= hi and (page_name(page.lines[k]) and not opening(k) or page.day(k, page.first))), 0)

    titled = lambda k: any(x is not None and re.fullmatch(r"h[1-6]", str(x.tag)) for x in (page.whose[k], page.whose[k].getparent()))
    kept = sum(any(h.end and h.end - h.at > 240 for h in hours(page.lines[g[-1]])) for g in groups)
    if kept > 2 and kept > len(groups) / 2:  # "Wednesday: 4pm-10pm", and below it what is on that day
        return True
    week = [next(iter(said)) if len(said := weekdays(page.lines[g[0]])) == 1 and not re.search(r"\d{1,2}(?!\d*\s*(?:[:.]\d|[ap]\.?m|-|\u2013))", page.lines[g[0]]) else None for g in groups]
    if any(all(d is not None and d == (week[n] + i) % 7 for i, d in enumerate(week[n:n + 5])) for n in range(len(week) - 4) if week[n] is not None) and not any(page.made(j) == page.made(k) for j in range(max(lo, groups[0][0] - 3), groups[0][0])):
        return True  # "Monday", "Tuesday" and so on, without dates: the plan of a week
    if len(groups) > 3 and sum(titled(g[0]) for g in groups) > .8 * len(groups):  # the days are headings, and what stands around them isn't
        beneath = [k for g in groups for k in range(g[-1] + 1, min(g[-1] + 6, hi + 1)) if not page.day(k, page.first) and page_name(page.lines[k])]
        if sum(titled(k) for k in beneath) < .2 * len(beneath):
            return True
    only_hours = lambda k: lo <= k <= hi and len(page.lines[k]) < 25 and bool(hours(page.lines[k])) and not page_name(page.lines[k])
    if sum(only_hours(g[0] - 1) for g in groups) > len(groups) / 2 and sum(only_hours(g[-1] + 1) for g in groups) < len(groups) / 5:
        return True  # "TUE 12/29", "PETE THE DRIFTER", "7pm": the hour ends it, and then comes the next day
    after = sum(beside(range(g[-1] + 1, g[-1] + 4)) for g in groups)
    before = sum(beside(range(g[0] - 1, g[0] - 4, -1)) for g in groups)
    return after > before if after != before else groups[0][0] - lo <= hi - groups[-1][-1]


def _around(page, k, night, asked=(), title=""):
    """What stands with one line: the day it belongs to, and the hours. A page is a tree of blocks, and this goes from the smallest around the line to the
    larger ones: until day and hour stand together, or until a block is a list of several evenings, of which only the evening's own share counts."""
    best, inner = None, (k, k)
    if page.day(k, night) == "other" and weekdays(said := page.lines[k]) - weekdays(title) and not re.search(r"[\ue000-\uefff]", absent.marked(said, page.first)[0]):
        return Look("other", day=said, around=[said], far=0, others=[said], span=(k, k), sure=True)  # "Live piano Tuesday \u2013 Thursday 6:00-9:00 PM"
    for a, b in page.boxes(k):
        a, b = max(a, k - 600), min(b, k + 600)
        days = [j for j in range(a, b + 1) if page.day(j, night)]
        if not days:
            inner = a, b
            continue
        look, many = _share(page, k, night, a, b, days, asked)
        if best is None or _worth(look) < _worth(best) and not (best.how == "other" and best.sure):
            best = look
        if many or best.hours and best.how in ("dated", "run") or b - a > 80 and best.hours:
            break
    if best:
        return best
    lo, hi = max(inner[0], k - 3), min(inner[1], k + 8)
    return Look("", hours=page.hours(k, lo, hi, night, asked), around=page.lines[lo:hi + 1], span=(lo, hi))


def _worth(look):
    """The better of two looks from the same line is the one that names the night and an hour with it."""
    return RANK[look.how] + (0 if look.hours else 1.5)


def _share(page, k, night, a, b, days, asked):
    """What a block of the page, from line a to line b, says of the evening in line k: (Look, whether the block is a list of several evenings)."""
    lo, hi, sure, loose = a, b, False, False
    heads = [j for j in days if page.head(j, night)]
    groups = []
    for j in heads:
        groups[-1].append(j) if groups and j - groups[-1][-1] < 2 else groups.append([j])
    if k in days and (page.day(k, night) != "other" or not heads):
        j = k
        if len(groups) < 2 and page.day(k, night) != "dated" and (better := [n for n in days if n != k and page.day(n, night) == "dated" and abs(n - k) < 12 and not any(page.day(x, night) == "other" for x in range(min(n, k), max(n, k)))]):
            j = min(better, key=lambda n: abs(n - k))  # "Monday Run", and beside it "December 28 @ 6:30 pm"
        elif b - a > 30 or len(groups) > 1:  # a list whose evenings carry their days in their names
            lo, hi = max([lo, *(n + 1 for n in days if n < k and page.day(n, night) == "other")]), min([hi, *(n - 1 for n in days if n > k and page.day(n, night) == "other")])
    elif (column := page.column(k, night)) is not None:
        j = column
    elif len(groups) < 2:
        ours = [j for j in days if page.day(j, night) != "other" and not _besides(page.lines[j], asked)]
        j = min(heads or ours or days, key=lambda j: (abs(j - k), j > k))
        if page.day(j, night) == "other" and ours and len(days) < 6:
            j = min(ours, key=lambda j: (abs(j - k), j > k))
        if page.day(j, night) == "other" and (same := [n for g in groups if j in g for n in g if page.day(n, night) == "dated"]):
            j = same[0]  # "Dates and times", and below it one day under the other
    else:
        above = _above(page, groups, lo, hi, k)
        over, under = [g for g in groups if g[0] <= k], [g for g in groups if g[-1] >= k]
        own = (over or under)[-1 if over else 0] if above else (under or over)[0 if under else -1]
        j = next((j for j in own if page.day(j, night) != "other"), own[0])
        n, sure = groups.index(own), True
        kind = lambda g: next((page.day(x, night) for x in g if page.day(x, night) != "other"), "other")
        after = n + 1
        while after < len(groups) and kind(groups[after]) not in ("other", kind(own)) and kind(own) != "other":
            after += 1  # "December 28", and further down "Mondays"
        if above:
            lo, hi = max(lo, own[0]), min(hi, groups[after][0] - 1 if after < len(groups) else hi)
        else:  # the name begins it, and what is told of the evening goes on until the next name
            lo, hi = max(lo, min(k, own[0])), min(hi, max(own[-1], groups[after][0] - 2) if after < len(groups) else hi)
        while kind(own) != "other" and after < len(groups) and kind(groups[after]) == kind(own) and not any(page.clock(x, night) for x in range(max(lo, k - 12), min(hi, k + 14) + 1)):
            after, loose = after + 1, True  # "Mon, Dec 28", and further down "Dec 28, 2026, 7:00 PM"
            hi = min(b, groups[after][0] - 1 if after < len(groups) else b)
    how = page.day(j, night)
    if how == "other":  # "Karaoke", "Thursday December 24th", and then "Every Thursday"
        past = lambda n: any(page.day(x, night) == "other" for x in range(min(n, k) + 1, max(n, k)))
        near = [n for n in range(max(lo, k - 2), min(hi, k + 6) + 1) if page.day(n, night) in ("dated", "weekly", "run") and not _besides(page.lines[n], asked) and (_again(page.lines[n]) or _ALWAYS.search(page.lines[n]) or not past(n))]
        if near and (len(heads) < 2 or any(_again(page.lines[n]) or _ALWAYS.search(page.lines[n]) for n in near)):
            j, how = near[0], page.day(near[0], night)
    lo, hi = max(lo, k - 12, min(j, k) - 1 if k - j < 12 else 0), min(hi, k + 14)
    others = [page.lines[n] for n in days if page.day(n, night) == "other"]
    return Look(how, day=page.lines[j], hours=page.hours(k, lo, hi, night, asked), around=page.lines[lo:hi + 1], far=abs(j - k), others=others[:4], span=(lo, hi), sure=sure, loose=loose), len(groups) > 1
