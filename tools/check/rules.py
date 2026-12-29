"""The rules that decide whether an evening on Volüme's list is right. They read what its pages say and write down a verdict; they change no list.

No proof, no evening. Proof is a page of the house, of the organizer, of the ticket seller or of the city that names it for that night. And then:

1. An exception beats the weekly pattern: "No ZinggFlower on Monday, December 28".
2. Outdoors, and rain is on the way: look again the same day.
3. The start counts, not the doors or the hour at which the place opens.
4. One place, one evening, once.
5. Sold out has to show, and so does "members only".
6. Somebody's list alone is no proof.
7. The link opens that very evening.
"""
import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from gather import plainly, sift

from . import absent, page as pages, source
from .page import gap

RIGHT, WRONG, DOUBTFUL, LISTED, SHUT = "right", "wrong", "doubtful", "only on other lists", "page did not open"


@dataclass(frozen=True)
class Evening:
    """One evening as Volüme lists it. start and end: minutes after midnight. time: the hour as it is written there."""
    city: str
    night: date
    time: str
    title: str
    place: str
    price: str
    flag: str
    link: str
    start: int
    end: int | None

    @classmethod
    def row(cls, city, r, first):
        minutes = lambda h: None if h is None else int(round(h * 60))
        return cls(city, first + timedelta(r[0]), r[2], r[3], r[4], r[5] or "", r[6] or "", r[7], minutes(r[8]), minutes(r[9]))


@dataclass
class Proof:
    """What one page, or one calendar, says of an evening. says: "on", "off", "hour" (on, but at another hour), "other" (it names other nights), "past" (it is all
    about this evening, and that was long ago), "gone" (a calendar that has other things for this night, and this evening on other nights), "price" (it costs something, and Volüme says it is free), "deal" (it is a discount and no evening), "menu" (it is food), "place" (it is
    somewhere else), "unclear", "named" (it names it without a day), "silent" (it opened, and does not name it) or "shut" (it gave no answer)."""
    at: str
    whose: str
    says: str
    said: str = ""
    how: str = ""  # data, dated, weekly or run
    firm: bool = False  # whether it says so outright: the hour right with the name, the closing in as many words
    hour: int | None = None  # the hour that it gives instead, or at which it begins after the doors
    notes: list = field(default_factory=list)
    names: tuple = ()  # where it stands: (the line with its name, the block around it)
    title: str = ""  # the page's title
    about: bool = False  # whether the page is about this evening, or about who plays
    outright: bool = False  # whether it takes this very night out: "cancelled December 28", and not "starts January 4"
    later: bool = False  # whether it only says that the next evening is a later one


@dataclass
class Verdict:
    result: str
    why: str = ""
    said: str = ""
    at: str = ""
    notes: list = field(default_factory=list)
    proofs: list = field(default_factory=list)
    again: str = ""  # why it should be looked at once more on its day


_RANK = {"own": 0, "show": 1, "": 2, "doors": 3, "opens": 4}


def alike(a, b):
    """Whether two titles name the same evening: most words of the shorter one stand in the other."""
    a, b = absent.words(a), absent.words(b)
    return bool(a and b) and len(a & b) >= .7 * min(len(a), len(b)) and len(a & b) >= .5 * len(b)


def clock(minutes):
    if minutes is None:
        return "another hour"
    h, m = divmod(minutes % 1440, 60)
    return "midnight" if not (h or m) else "noon" if (h, m) == (12, 0) else f"{h % 12 or 12}:{m:02} {'PM' if h >= 12 else 'AM'}"


def until(e):
    """The minute at which a listed evening ends, by the hour that stands there: "7:00 to 1:00 AM", "Open to 10:00"."""
    if not (m := re.search(r"to (\d+):(\d\d)( AM)?$", e.time)):
        return None
    end = int(m[1]) % 12 * 60 + int(m[2])
    return end if m[3] or m[1] == "12" or end + 720 <= e.start else end + 720


def hour_of(look, e):
    """How the hour on a page fits the listed one: ("same", "doors", "other" or "" where it names none, the hour that it gives instead, whether it says
    so outright)."""
    if e.time.startswith("Open"):
        return ("same" if any(h.end and (end := until(e)) is not None and gap(h.end, end) < 2 for h in look.hours) else ""), None, False
    listed = {e.start, *(h.at for h in pages.hours(e.time) if " and " in e.time)}  # "3:00 and 8:00"
    if any(60 <= h.at % 1440 < 330 and gap(h.at, e.start) > 90 for h in look.hours):  # "Friday / Saturday: 2:00 AM" is when a house closes
        look = replace(look, hours=[h for h in look.hours if not 60 <= h.at % 1440 < 330 or gap(h.at, e.start) <= 90])
    ours = [h for h in look.hours if any(gap(h.at, at) < 2 for at in listed)]
    told = sorted((h for h in look.hours if h.of in ("own", "show") and h not in ours), key=lambda h: _RANK[h.of])
    later = [h for h in told if 0 < (h.at - e.start) % 1440 <= 300]
    of = min((h.of for h in ours), key=_RANK.get, default=None)
    if of in ("own", "show"):
        return "same", None, True
    if look.how == "dated" and told and all(len(h.said) > 120 for h in told) and (end := until(e)) is not None and any(h.end and gap(h.end, end) < 2 and len(h.said) < 40 for h in ours):
        return "same", None, True  # "7:00 PM - 1:00 AM", and in the text below it "Rick Brunetto and his Big Band 9:00PM"
    mine = [h for h in told if h.of == "own" and any(h.said == x.said and absent.words(x.lead) for x in ours)]
    if of == "" and mine and all(h.said == mine[0].said for h in ours):
        return "other", mine[0].at, True  # "Poker 6pm and Karaoke 7pm"
    if of == "doors":
        plain = sorted((h.at - e.start) % 1440 for h in look.hours if h.of == "" and 0 < (h.at - e.start) % 1440 <= 90)  # "Doors 7:30pm. 8pm to 10pm"
        return "doors", later[0].at if later else (e.start + plain[0]) % 1440 if plain else None, True
    if of == "opens":
        return ("other", later[0].at, True) if later else ("same", None, False)
    if of == "" and later and later[0].of == "show" and (later[0].at - e.start) % 1440 <= 90 and len(look.hours) < 6:  # "6:30 PM", and further down "7:00pm showtime". In a long list every house has its own
        return "doors", later[0].at, True
    if of == "" and any(h.of == "doors" for h in ours) and (then := sorted((h.at - e.start) % 1440 for h in look.hours if h.of == "" and 0 < (h.at - e.start) % 1440 <= 90)):
        return "doors", (e.start + then[0]) % 1440, True  # "Saturday 3:30 PM", and above it "at 4:00 p.m. (doors open at 3:30 p.m.)"
    own = [h for h in later if h.of == "own"] if len([h for h in ours if h.of == ""]) < 2 else []  # "6:30 pm until 12:30 am", and below it "6:30 potluck", "8:30 dance"
    if of == "":
        return ("other", own[0].at, True) if own and any(h.end and h.end - h.at > 180 for h in ours) else ("same", None, look.heading and not look.loose)
    rest = told or [h for h in look.hours if h.of == ""]
    alone = look.heading and look.how != "run" and len({h.at for h in look.hours}) == 1 and not any(opening(h, e.start, look.how == "weekly") or len(h.said) > 160 for h in rest)  # the evening's name, and one hour with it
    return ("other", rest[0].at, bool(told) or alone) if rest and not look.loose else ("", None, False)


_ANOTHER = "there is another show at "
_END = re.compile(r"\b(?:ends?|ending|until|till?|close[sd]?|over)\b", re.I)
_SEAT = re.compile(r"\b(?:admission|seating|seats?|tickets?|stool|chair|table|sets?|shows?|performance|vip|stream)\b", re.I)
_EARLY = re.compile(r"\W*(?:early|first|1st|second|2nd|third|3rd|late) (?:show|set|seating|performance|dinner)s?\b", re.I)
_BARE = re.compile(r"(?:\W*\d{1,2}[:.]\d\d\s*(?:[ap]\.?m\.?)?\W*(?:buy tickets|tickets|sold out)?\W*)", re.I)


def doors(page, look, e):
    """The hour at which it begins, when the page says of this very evening that the listed one is that of the doors: "Doors at 8pm, Show at 9pm"."""
    other = -9
    for n, x in enumerate(page.lines):
        if len(x) < 80 and page.day(n, e.night) == "other":
            other = n  # "Wed, Dec 30", and below it the hours of that evening
        if len(x) < 200 and (look.span[0] <= n <= look.span[1] or look.how != "weekly" and n - other > 2) and any(h.of == "doors" and gap(h.at, e.start) < 2 for h in page.clock(n, e.night)):
            near = [h.at for k in range(n, min(n + 2, len(page.lines))) if len(page.lines[k]) < 200 for h in page.clock(k, e.night) if h.of == "show" and 0 < (h.at - e.start) % 1440 <= 150]
            if near:
                return near[0]
    return None


def show_rows(page, look, looks, e):
    """The hours that stand together as one show after the other, by the way the page puts it: {way: [minutes]}, each with the listed one among them."""
    out, own = {}, alike(page.title, e.title)
    first = lambda hours: [h.at for h in hours if h.of not in ("doors", "opens")][:1]
    alone = lambda n: first(page.clock(n, e.night)) if len(page.lines[n]) < 110 and page.day(n, e.night) == "dated" and not _END.search(page.lines[n]) and not (n and re.fullmatch(r"\W*(?:ends?|until|to|till?|closes?)\W*", page.lines[n - 1], re.I)) else []
    for said in dict.fromkeys(h.said for h in look.hours):
        for row in pages.shows(said):
            out.setdefault("line", []).append([h.at for h in row])
    if own:
        dated = {n: at[0] for n in range(len(page.lines)) if (at := alone(n))}
        out["dated"] = [[at for n, at in dated.items() if gap(at, e.start) < 2 or _same_evening(page, n, dated, e)]]
        tickets, labels, other = {}, [], False  # other: whether the last day above a line is another one
        for n, x in enumerate(page.lines):
            if page.day(n, e.night):
                other = page.day(n, e.night) != "dated"
            mine = [h.at for h in pages.hours(x) if h.of not in ("doors", "opens")] if len(x) < 110 and not other else []
            if len(mine) == 1 and _SEAT.search(x) and not _END.search(x):  # "6:30 - General Admission $25.00", "8:30 - General Admission $25.00"
                tickets.setdefault(re.sub(r"\$[\d.,]+|\d+(?:st|nd|rd)?|first|second|late|early|[ap]\.?m\b|sold out|quantity|\W", "", x.lower()), []).append(mine[0])
            if _EARLY.match(x) and len(x) < 110 and not other:  # "Early show", "6:30 PM", and further down "Late show", "9:00 PM"
                labels += [at for y in page.lines[n:n + 3] if len(y) < 60 or y == x for at in first(pages.hours(y))][:1]
        out["tickets"], out["labels"] = [*tickets.values()], [labels]
    else:
        name = lambda x: re.findall(r"[a-z]{3,}", page.lines[x.lines[0]].lower())
        out["heads"] = [[at for x in looks if x.how == look.how == "dated" and x.heading and x.lines[0] == x.lines[1] and name(x) == name(look) for at in alone(x.lines[0])]]
        out["names"] = [[at for x in looks if x.how == look.how and x.day == look.day and x.name == look.name and x.how in ("dated", "data") for at in first(x.hours[:1])]]  # one name twice on one day of a calendar
    timed, chains = [n for n, x in enumerate(page.lines) if _BARE.fullmatch(x) and page.paired().get(n, e.night) == e.night and look.span[0] - 1 <= n <= look.span[1] + 8], []
    for n in timed:
        chains[-1].append(n) if chains and chains[-1][-1] == n - 1 else chains.append([n])
    out["bare"] = [[at for n in chain for at in first(pages.hours(page.lines[n]))] for chain in chains if len(chain) > (2 if own else 1) and (not chain[0] or page.day(chain[0] - 1, e.night) != "other")]  # "3:20PM", "5:55PM", "8:30PM", as a cinema has it. Two on an evening's own page are when it begins and ends
    ends = {h.end % 1440 for x in page.lines if len(x) < 200 for h in pages.hours(x) if h.end is not None and gap(h.at, e.start) < 2}
    if re.search(r"\bmidnight\b", e.title, re.I):
        ends.add(0)
    return {way: ours for way, rows in out.items() if (ours := sorted({at % 1440 for row in rows if any(gap(at, e.start) < 2 for at in row) for at in row if gap(at, e.start) > 40 and at % 1440 not in ends}))}


def _same_evening(page, n, dated, e):
    """Whether a dated line on an evening's own page speaks of that evening, and not of the next one in this house: it has no other name, and between it and the one
    before stand only tickets, prices and the like."""
    own = set(re.findall(r"[a-z]{3,}", f"{e.title} {e.place}".lower()))
    foreign = lambda x: [w for w in re.findall(r"[a-z]{3,}", x.lower()) if not _ASIDE.fullmatch(w) and w not in own]
    if foreign(page.lines[n]):
        return False
    for k in range(n - 1, max(-1, n - 9), -1):
        x = page.lines[k]
        if k in dated:
            return gap(dated[k], e.start) < 2 or _same_evening(page, k, dated, e)
        if alike(x, e.title):
            return True
        if not page.day(k, e.night) and foreign(x):
            return False
    return False


_ASIDE = re.compile(r"tickets?|buy|get|find|sales?|sold|out|end(?:ed|s)?|please|call|for|assistance|ages?|and|over|under|all|calendars?|google|apple|outlook|ical|other|add|pricing|prices?|upstairs|"
                    r"downstairs|screen|main|room|stage|hall|rsvp|register|reserve|reservations?|details?|doors?|open|shows?|times?|seats?|seating|admission|general|early|late|first|second|third|"
                    r"waitlist|quantity|available|only|left|free|share|directions|map|view|more|info|learn|see|select|now|here|online|the|per|person|plus|fees?|tax(?:es)?|vip|standing|set|performance|"
                    r"dinner|when|date|night|noon|midnight|[ecmp][sd]t|(?:mon|tue|tues|wed|wednes|thu|thur|thurs|fri|sat|satur|sun)(?:day)?|(?:jan|febr)(?:uary)?|feb|mar(?:ch)?|apr(?:il)?|may|june?|"
                    r"july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|(?:nov|dec)(?:ember)?")


def other_shows(page, look, looks, e):
    """The hours at which the same evening has another show later on: "Sets at 6:00 PM & 7:30 PM", or "Friday, January 8 7:00 PM" and below it "Friday, January 8 9:30 PM"."""
    if e.time.startswith("Open"):
        return []
    listed = [h.at for h in pages.hours(e.time)] or [e.start]
    ours = {at for row in show_rows(page, look, looks, e).values() for at in row}
    return sorted((at for at in ours if all(gap(at, x) > 40 for x in listed) and (45 <= (at - e.start) % 1440 <= 420 or at >= 1020 and 45 <= e.start - at <= 300)), key=lambda at: (at - 300) % 1440)


def opening(h, start, weekly):
    """Whether an hour is rather that of the house than of an evening that is said to begin at start: "SAT: 11:00 AM \u2013 2:00 AM", and beside a weekday "10 AM \u2013 1 PM"."""
    return h.end is not None and (h.end - h.at > 360 or weekly and h.at < 900 and start >= 1020) and h.of not in ("own", "show")


def called_off(page, e, looks, alone):
    """The sentence with which a page takes this evening out of its week, and whether it says so outright: (absence, bool) or None. alone: whether
    the page speaks of one house only."""
    if not any(x.how in ("data", "dated") and x.heading for x in looks):
        for n in {n for x in looks if x.heading for n in range(max(0, x.lines[0] - 1), min(len(page.lines), x.lines[0] + 3))}:  # "Starts Mon, Jan 11", right at the name
            text, days = absent.marked(page.lines[n], page.first)
            if (m := _BEGINS.fullmatch(text)) and (begin := min(days[m[1]], default=None)) and begin > e.night and begin.weekday() == e.night.weekday():
                return absent.Absence(n, frozenset([e.night]), "near", frozenset(), False, True, "start", page.lines[n]), True
    ours = [x for x in looks if x.how == looks[0].how and x.heading >= looks[0].heading][:3]
    inside = lambda k: any(x.span[0] - 1 <= k <= x.span[1] + 1 and not page.apart(x.lines[0], k) for x in ours)
    unsure, certain = None, looks[0].how in ("data", "dated") and (looks[0].heading or looks[0].far == 0)  # has it with its date: that says more than a sentence that may mean it
    own = absent.words(e.title[m.end():]) if (m := absent.NONE.search(e.title)) else frozenset()  # "No Scrubs: 90s Night" is no absence
    for x in page.absences():
        if e.night not in x.days or own & x.words or m and pages._flat(e.title[m.start():])[:12] in pages._flat(x.said):  # "No Tomorrow NYE" is none, either
            continue
        if certain and x.whose == "house" and 0 < abs(x.line - looks[0].lines[0]) < 4 and "W" not in e.flag and (pages._FEAST.search(e.title) or re.search(r"\bparty\b", e.title, re.I)):
            continue  # "Cafe closed Thu 12/31", and right below it "Thu 31 Sober New Year's Party 7pm"
        if x.whose == "house":
            yes = alone or inside(x.line)
        elif x.whose == "words":
            yes = absent.speaks_of(x, e.title, " ".join(looks[0].around)) if alone or inside(x.line) else False
            if yes is False and inside(x.line) and not x.words & absent.GENERAL and len(x.words) < 3:
                yes = None
        else:
            yes = inside(x.line) and (not pages.hours(x.said) or any(-1 <= x.line - n <= 2 for l in ours for n in {*l.lines, *(m for m in range(l.span[0], l.span[1] + 1) if page.lines[m] == l.day)}))  # "Greenwich Village, 7pm **ON HIATUS**" speaks of the bar right above it
        if yes is False or certain and not (yes and x.sure):
            continue
        back = max(x.days) + timedelta(1)
        old = x.how == "back" and x.whose != "house" and back.weekday() != e.night.weekday() and "W" in e.flag  # "Returning Jan 8th!!!", of a Monday, and that is a Friday
        if yes and x.sure and x.how != "start" and not old:
            return x, True
        if unsure is None and not (x.how == "start" and _RUNNING.search(x.said)):
            unsure = x, False
    return unsure


_BEGINS = re.compile(r"\W*(?:next )?(?:starts?|begins?|starting|beginning)(?: on)?\W*([\ue000-\ue7ff])\W*(?:\(?new\)?)?\W*", re.I)
_RUNNING = re.compile(r"\b(?:in progress|under ?way|drop[- ]?ins?|join any ?time|already (?:started|begun|running)|current (?:session|series|cycle|course))\b", re.I)
_SOLD = re.compile(r"\bsold[ -]?out\b|\bfully booked\b", re.I)
_THIS = re.compile(r"\bth(?:is|e) (?:event|show|performance|class|session|night) (?:is|has) (?:now |completely |officially )?(?:sold[ -]?out|fully booked)\b", re.I)
_SHUT = re.compile(r"\b(?:registration|rsvps?|booking|sign-?ups?)\b[^.]{0,20}\b(?:closed|ended|full)\b", re.I)
_TIER = re.compile(r"\b(?:early ?bird|tiers?|phase|release|general admission|ga|vip|pre-?sale|advance|balcony|tables?|reserved|standing|seated)\b", re.I)  # one kind of ticket is gone, others are not
_BUY = re.compile(r"\b(?:add to cart|check ?out|(?:buy|get|find|purchase|book|select) (?:your )?(?:tickets?|seats?|now|here))\b", re.I)
_ALMOST = re.compile(r"\b(?:almost|nearly|may|might|will|often|usually|typically|always|if|when|before|once|selling|sells?|until|tends?)\b[^.]{0,40}\bsold[ -]?out\b|\bsold[ -]?out (?:shows?|crowds?|houses?|runs?|tours?|in the past)\b", re.I)
_MEMBERS = re.compile(r"\bmembers?[ -]only\b|\bonly (?:for|to) (?:\w+ )?members\b|\bfor (?:\w+ )?members (?:only|and (?:their )?guests? only)\b|\bexclusive(?:ly)? (?:for|to) (?:\w+ )?members\b|\bopen (?:only )?to (?:\w+ )?members and\b", re.I)
_DEAL = re.compile(r"(?:\b\d{1,2} ?% off|\bhalf[- ](?:off|priced?)|\$\d+ off|\bdiscounts?(?: on)?) (?:(?:your|the|all|select(?:ed)?|any|house|entire) )*(?:bill|tab|check|drinks?|food|menu|purchase|bottles?|wines?|beers?|drafts?|pints?|burgers?|wings|pizzas?|tacos|appetizers|apps|cocktails|merch\w*)\b", re.I)
_EVENT = re.compile(r"\b(?:night|party|show|class|concert|game|social|club|fest\w*|dance|dj|jam|live)\b", re.I)
_ASK = re.compile(r"\b(?:check|confirm|inquire|contact|call|e-?mail|text|ask|message|dm|follow)\b[^.]{0,40}\b(?:for|about) (?:the |our |current |next |exact |upcoming )*(?:schedule|dates|days|times)\b(?! updates)", re.I)  # "Please check with John directly for schedule"
_SEASON = re.compile(r"\b(?:winter|spring|summer|fall|autumn|january|february|march)\W{0,3}(?:20)?(\d\d)\b(?!\s*[-/\u2013])[^.]{0,20}\b(?:schedule|session|semester|term|classes|registration|season|calendar)\b", re.I)
_SOMETIMES = re.compile(r"\b(?:sometimes|occasional(?:ly)?|on occasion|from time to time|(?:select|some|certain|most) (?:nights|evenings|dates|weekends|(?P<day>mon|tues|wednes|thurs|fri|satur|sun)days))\b", re.I)
_SOON = re.compile(r"\bcoming soon\b|\bto be announced\b", re.I)
_NO_NAME = re.compile(r"""\W*(?:  # what a website's form, button, heading or menu says, or a part of a price
    per\s(?:person|guest|couple)|open\spost\sby\s.*|.*\b(?:submission|message|form)\shas\sbeen\s(?:received|sent)\b.*|.*went\swrong\swhile\ssubmitting.*
    |(?:our\s|the\s)?(?:full\s|complete\s|live\s|weekly\s|upcoming\s)?(?:events?\s|music\s|show\s|class\s|concert\s|entertainment\s)*(?:schedules?|calendars?|line-?ups?)
    |(?:\d+|one|two|three|four|five|six|several|more)\s(?:shows?|events?|performances?|nights?|(?:free\s)?drinks?(?:\sincluded)?)
    |(?:\d(?:st|nd|rd|th)|first|second|third|early|late)\s(?:shows?|seatings?|sets?)
    |(?:get|sign\sup|join|be)\s(?:on\s)?(?:the|our)\s(?:guest\s?|e-?mail\s?|mailing\s?|wait(?:ing)?\s?)?list
    |mark\s(?:the|your)\s(?:dates?|calendars?)|(?:.*\s)?save\s(?:the|this)\sdate
    |(?:view|see|open)\s(?:on|in|at)\s(?:google\s)?maps?|(?:get\s)?directions
    |(?:tickets?|tables?|reservations?|bookings?|seats?|rsvp)(?:\s(?:and|&|\+)\s(?:tickets?|tables?|reservations?|bottle\sservice|bookings?|seats?))?
    |(?:buy|get|reserve|book)\s(?:(?:your|a|my|the)\s)?(?:tickets?|tables?|spots?|seats?|now|here|online)
    |your\s(?:table|seat|spot)\b.*
    |(?:regular|normal|usual|holiday|special|extended|opening|store|business)\s(?:business\s|opening\s|store\s|bar\s|kitchen\s)?hours\b.*
    |horarios?\b.*
    |(?:latest|recent|more)\s(?:\w+\s){0,2}news|news(?:letter)?|.*\bschedule\schange\b.*
    |happy\sholidays?|holidays?|(?:just\s)?announced|coming\ssoon|sold\sout|learn\smore|read\smore|more\sinfo(?:rmation)?|details?|menu|home|contact(?:\sus)?|about(?:\sus)?
    |.*\brenewing\smembers\b.*|memberships?
    |takeout\b.*|(?:dine[- ]in|delivery|pick-?up)\b.*\bavailable\b.*
    |(?:[a-z]+\s[\u00b7\u2022-]\s)?(?:\u00bd|1/2|half|\d+%)\s?off\b[^!:]*
    )\W*""", re.I | re.X)
_LEFT = re.compile(r"\W*(?:(?:very )?(?:low|limited|few) (?:tickets?|seats?|seating|availability|spots?)\b(?: (?:warning|remaining|available|left))?|(?:only |last |final )?\d+ (?:tickets?|seats?|spots?) (?:left|remaining|available)|"
                   r"(?:selling|going) (?:out )?fast|(?:almost|nearly) (?:sold out|full)|(?:last|final) (?:few )?(?:tickets?|seats?|spots?)(?: (?:left|remaining|available))?)\W*", re.I)
_TONIGHT = re.compile(r"\b(?:starts?|starting|begins?|kicks? off|launch\w*|returns?|back) (?:up )?(?:tonight|today|tomorrow|this (?:week|month|summer|fall))\b", re.I)  # a post without its date: "Rock the Dock starts tonight! Every Wednesday"
_COST = re.compile(r"\b(?:tickets?|admission|entry|cover|adults?|price)\b[^$]{0,40}\$\s?[1-9]|\$\s?[1-9][\d.]*[^$]{0,15}\b(?:tickets?|admission|entry|cover|adults?|per person)\b", re.I)
_FREE = re.compile(r"\bfree\b|\bno cover\b|\bno charge\b|\$0\b|\bcomplimentary\b", re.I)


def notes_of(page, look, night, whole):
    """What somebody who goes there wants to know, and Volüme doesn't say yet. whole: whether the page is about this one evening."""
    out, k = [], look.lines[0]
    end = max(look.span[1], page.ends(k, night)) if page.lines else 0
    said = [(n, page.lines[n]) for n in range(min(k, look.span[0]), min(end + 1, len(page.lines)))]
    gone = lambda x: len(x) < 130 and _SOLD.search(x) and not _ALMOST.search(x) and not _TIER.search(x)
    sold = any(gone(x) and not (n and _TIER.search(page.lines[n - 1])) for n, x in said) or page.lines and any(gone(x) for x in page.shown(k, end))
    if not sold and whole:
        sold = any(_THIS.search(x) for x in page.lines)
        if not sold and not any(_BUY.search(x) and len(x) < 40 for x in page.lines):  # a button that is no line of the text
            sold = re.search(r">\s*(?:tickets )?sold[ -]?out!?\s*<", re.sub(r"<!--.*?-->|<(script|template|style)\b.*?</\1>", "", page.text, flags=re.S | re.I), re.I)
    if sold:
        out.append("sold out")
    elif any(_SHUT.search(x) and len(x) < 90 for _, x in said):
        out.append("registration is closed")
    if any(_MEMBERS.search(x) for x in [look.name, *look.around]):
        out.append("members only")
    return out


def quote(look):
    """The words that say so: the name, the day and the hour, as they stand on the page."""
    hour = look.hours[0].said if look.hours else ""
    parts = [x[:160] for x in dict.fromkeys((look.name, look.day, hour)) if x]
    return " | ".join(parts)


def proof(page, e, whose, alone, zone=None, strict=False):
    """What a page says of an evening: a Proof. alone: whether the website speaks of one house only. zone: the city's time zone. strict: the page is some
    other website's; it has to name the place, too."""
    looks = pages.looks(page, e.title, e.night, e.start, e.place, not alone, strict)
    out = _proof(page, e, whose, alone, zone, strict, looks)
    out.names = tuple((x.name, x.around) for x in looks[:3])
    out.title, out.about = page.title, alike(page.title, e.title)
    if whose in ("house", "maker") and (out.says != "off" and out.how not in ("dated", "data")) and (later := page.next(e.night, e.start)) and (out.about or looks or alone):
        out.says, out.said, out.how, out.firm, out.later = "off", later, "dated", True, True
    if whose in ("house", "maker") and out.says == "other" and looks[0].sure and looks[0].heading and page.program(e.night) and (_day_by_day(page, e.night) or not any(_SEE_ALL.fullmatch(x) for x in page.lines)) and absent.words(e.title) - _ANY_MUSIC:  # a band is live music, too
        out.says, out.firm = "gone", True
    if out.says == "on" and looks:
        _contradicted(page, e, zone, out, next((x for x in looks if x.name in out.said), looks[0]), looks)
    return out


def _day_by_day(page, night):
    """Whether a page has a line for the day before a night and for the day after it: a calendar, and not a choice of shows."""
    return all(any(page.head(k, d) and page.day(k, d) == "dated" for k in range(len(page.lines))) for d in (night - timedelta(1), night + timedelta(1)))


_SEE_ALL = re.compile(r"\W*(?:see|view|show|browse|load)\s+(?:all|more|full|the full)(?:\s+(?:upcoming\s+)?(?:shows?|events?|calendar|schedule|dates|concerts|performances))?\W*|\W*(?:all|full|more)\s+(?:upcoming\s+)?(?:shows|events|calendar|schedule|concerts)\W*", re.I)
_YOUNG = re.compile(r"""\bage(?:s|d)?(?:\s*group)?\s*:?\s*(?:\d{1,2}|pre-?k|k)\s*(?:-|\u2013|\u2014|to|through|thru)\s*(?:1[0-8]|[2-9])\b(?!\s*(?:\+|[ap]\.?m|and\s+(?:up|older|over)|years?\s+and))
    |\bgrades?\s*(?:pre-?k|k|\d{1,2})(?:st|nd|rd|th)?\s*(?:-|\u2013|\u2014|to|through|thru)\s*(?:1[0-2]|\d)(?:th)?\b
    |\b(?:for|intended\s+for|designed\s+for|open\s+to)\s+(?:children|kids|teens|tweens|youth)\b(?:\s+(?:ages?|aged|in\s+grades?|only|and\s+tweens)|\W*$)
    |\b(?:teens|tweens|youth|kids)\s+only\b(?!\s*:)|\bteens\s+can\b""", re.I | re.X)
_NOT_ONLY = re.compile(r"\$|\badults?\b|\bfamil(?:y|ies)\b|\bparents?\b|\ball ages\b|\beveryone\b|\bages? \d+ ?(?:\+|and)|\b(?:18|21)\s*\+|\bfree\b", re.I)
_ONLINE = re.compile(r"""\W*\(\s*(?:online|virtual|zoom)\s*\)\W*
    |\W*(?:location|venue|where)\W+(?:online|virtual|zoom|(?:via|on|over)\s+zoom)\b.{0,40}
    |.*\bthis\s+(?:event|class|program|meeting|session|workshop)\s+(?:is|will\s+be|takes\s+place|meets|will\s+take\s+place)\s+(?:held\s+)?(?:entirely\s+|fully\s+|only\s+)?(?:online|virtual(?:ly)?|on\s+zoom|via\s+zoom)\b.*
    |.*\bhost(?:s|ing)\s+(?:a\s+)?(?:weekly|monthly)\s+(?:online|virtual)\s+(?:class|event|session|meeting|program|workshop)(?:es|s)?\b.*""", re.I | re.X)
_PRIVATE = re.compile(r"\W*(?:(?:this|it) is an?\s+|closed for an?\s+)?private\s+(?:event|party|function|rental)\W*", re.I)
_IN_PERSON = re.compile(r"\bin[- ]person\b|\bhybrid\b|\bstream|\balso\b|\bor online\b|\band online\b", re.I)
_WHERE = re.compile(r"\W*(?:event\s+)?(?:location|venue|where)(?:\s+name)?\s*(?:[:|\u2013-]\s*(?P<where>.*))?", re.I)
_NOWHERE = re.compile(r"\b(?:tba|tbd|tbc|map|directions?|online|virtual|zoom|see|click|various|multiple|several|details?|https?|your|our|this|here|time|date|when|hours?|parking|contact|phone|tickets?|website|share|add|organi[sz]er)\b|@", re.I)


_ROOM = re.compile(r"\b(?:rooms?|lounge|classroom|workshop|lab|gym\w*|studio (?:[a-z]|\d+)|floor|stage|lobby|court|terrace|patio|rooftop|basement|bottom|main|multi-use|auditorium|bar)\b", re.I)  # a part of the house


def entry_of(page, look, night, further=1):
    """The lines of a page that tell of the evening at a spot: from its name to the next one's, or to another day. Above the name stands what belongs to
    it, a label or its day, until a line that has its own hour, day or name. further: how many lines past the spot's own may still tell of it."""
    k, lines = look.lines[0], page.lines
    if not lines:
        return []
    timed = lambda n: bool(pages.hours(lines[n]))
    lo, hi = k, min(len(lines), max(k, look.span[1]) + further)
    while (lo > max(0, min(k, look.span[0]) - 1) and not (lo < k and page.day(lo, night)) and len(lines[lo - 1]) < 90 and page.day(lo - 1, night) != "other"
           and not (page.whose and page.like(lo - 1, k)) and not (timed(lo - 1) and timed(k))):  # what stands above its day is the day before
        lo -= 1
    end = next((n for n in range(k + 1, hi) if page.day(n, night) == "other"), hi)
    if end < hi and end - 1 > k and any(lines[n] == look.day for n in range(k + 1, end)):
        end -= 1  # the days stand below the names: right above the next day is the next name
    return lines[lo:end]


def told_place(page, look, e):
    """The place that a page writes behind "Location:" or "Venue", where Volüme has another: "Event Location: Concorde Banquets"."""
    lo, hi = min(look.lines[0], look.span[0]), max(look.lines[0], look.span[1])
    block = page.lines[max(0, lo - 2):hi + 12]
    other = ""
    for n, x in enumerate(block):
        if len(x) > 140 or not (m := _WHERE.fullmatch(x)):
            continue
        name = (m["where"] or (block[n + 1] if n + 1 < len(block) else "")).strip()
        if not 3 < len(name) < 90 or _NOWHERE.search(name) or re.match(r"\W*\d", name) or pages.hours(name) or not pages.page_name(name):
            continue
        if same_house(name, e):
            return ""
        if not _ROOM.search(name) and not re.search(rf",\s*{re.escape(e.city.replace('-', ' '))}\W*$", name, re.I):
            other = other or name
    return "" if not other or pages.every(e.place) <= pages.every(" ".join(block)) else other


_ANY_MUSIC = frozenset("live music band jazz entertainment concert show event performance artist acoustic".split())


def _contradicted(page, e, zone, out, look, looks):
    """What else a page says that speaks against an evening that it names for tonight: changes the Proof."""
    if out.how == "weekly":
        week, said = page.table()
        if _always(look.day) and len(week) > 3 and e.night.weekday() not in week and not any(e.night.weekday() in pages.weekdays(x) and not pages._ALWAYS.search(x) and pages.hours(x) for x in page.lines if len(x) < 200):
            # "LIVE MUSIC EVERY NIGHT", and hours from Tuesday to Sunday
            out.says, out.said = "off" if len(week) > 4 else "unclear", f"{look.day} | {' | '.join(said)}"[:300]
        elif ask := next((x for x in look.around if _ASK.search(x) and len(x) < 160), "") if look.heading else "":
            out.says, out.said = "unclear", f"{out.said} | {ask}"
        elif any(sometimes(x, e) for x in (look.name, look.day)):
            out.says, out.said = "unclear", f"{look.name} | {look.day}"[:300]
        elif _SOON.search(look.name):
            out.says, out.said = "unclear", look.name
        elif _TONIGHT.search(look.name) or _TONIGHT.search(look.day):
            out.says, out.said = "unclear", f"{look.name} | {look.day}"[:300]
        elif season := next((x for x in page.lines[max(0, look.lines[0] - 40):look.lines[0]] if len(x) < 60 and (m := _SEASON.search(x)) and 2000 + int(m[1]) > e.night.year), ""):
            out.says, out.said = "unclear", f"{out.said} | {season}"
    if out.says == "on" and not kinds(e.title) and not _EVENT.search(e.title):
        if _DEAL.search(look.name):
            out.says, out.said = "deal", look.name
        elif out.how == "weekly" and menu(page, look):
            out.says, out.said = "menu", " | ".join(page.lines[look.lines[0]:look.lines[0] + 3])[:200]
    if out.says == "on" and e.price == "Free" and out.about and not any(_FREE.search(x) for x in page.lines) and (cost := next((x for x in page.lines if _COST.search(x) and len(x) < 200), "")):
        out.says, out.said = "price", cost
    if out.says == "on" and (out.about or look.heading) and out.how in ("dated", "data", "weekly"):
        if out.about:  # on its own page the first spot with its name counts, not its line among the neighbors' further down
            first = min((x for x in looks if x.how == look.how and x.heading and alike(x.name, e.title)), key=lambda x: x.lines[0], default=look)
        block = entry_of(page, first if out.about else look, e.night, 12 if out.about else 1)
        fields = {a for a, b in zip(page.lines, page.lines[1:]) if re.fullmatch(r"\W*(?:no|false|n/a)\W*", b, re.I)}  # "Youth Only", and below it "No"
        if young := next((x for x in block if len(x) < 200 and x not in fields and _YOUNG.search(x)), "") if not any(_NOT_ONLY.search(x) for x in block if len(x) < 200) else "":
            out.says, out.said = "young", young
        elif shut := next((x for x in block if _PRIVATE.fullmatch(x)), ""):
            out.says, out.said = "private", shut
        elif (online := next((x for x in block if len(x) < 300 and _ONLINE.fullmatch(x)), "")) and not any(_IN_PERSON.search(x) for x in block):
            out.says, out.said = "online", online
        elif there := told_place(page, look, e):
            out.notes.append(f"its page says it is at {there}")
    if out.says == "on" and e.city in _CITIES and (away := elsewhere(page, look, e, zone))[0]:
        out.says, out.said = "place" if away[1] else "unclear", away[0]
    if out.says == "on" and zone:
        there = {x[5] for x in page.data(zone) if x[5] and x[1] == datetime(e.night.year, e.night.month, e.night.day) + timedelta(minutes=e.start)}
        if len(there) == 1 and not same_house(where := there.pop(), e) and not _ROOM.search(where) and not initials(where, e.place) and pages.every(where) <= pages.every(page.title) and source.belongs(page.at, "", e.place):
            out.says, out.said = "place", where  # a school's evening in a club, and Volüme names the school


_NAMED = {re.sub(r"(?<=[a-z])(?=[A-Z])", " ", x): y for x, y in sift.STATES.items() if x == max((k for k, v in sift.STATES.items() if v == y), key=len)}  # "New Hampshire": "NH"
_TOWN = re.compile(rf"(?P<town>[A-Z][\w.'\u2019-]*(?:[ ][A-Z][\w.'\u2019-]*){{0,3}})(?:,[ ]|[ ](?={plainly._STATE}[ ]+\d{{5}}))(?P<state>{plainly._STATE}|(?:{'|'.join(k for k in _NAMED if len(k) > 2)})\b)(?![ ]+[a-z])")
_ABROAD = re.compile(r",\s*(?:South Africa|India|Canada|Mexico|United Kingdom|UK|England|Scotland|Ireland|Australia|New Zealand|Germany|France|Spain|Italy|Portugal|Netherlands|Japan|Singapore|Colombia|Argentina|Brazil|Costa Rica|(?:ON|BC|QC|AB) [A-Z]\d[A-Z] ?\d[A-Z]\d)\W*$", re.I)
_HOME = re.compile(r"\b(?:born|raised|grew up|lives?|living|resid(?:es?|ing)|based|hail(?:s|ing)|native|trained|studied|graduated|home ?town|originally|works in|working in)\b|\b(?:band|duo|trio|quartet|quintet|group|outfit|artist|singer|songwriter|musician|rapper|producer|dj|comedian|comic)\b[^.]{0,40}\b(?:out of|from|of)\W*$", re.I)  # a life, not an address
_FAR_CLOCK = re.compile(r"\d\s*(?:[ap]\.?m\.?)?\s*(?:SAST|AE[SD]T|NZ[SD]T|CES?T|JST|HKT|SGT)\b", re.I)
_GAME = re.compile(r"\b(?:at|vs?)\b\.?", re.I)
_CITIES = {p[0]: p for p in sift.PLACES}


@lru_cache(1 << 14)
def reach(line, city):
    """Whether the address in a line is too far from a city for an evening: True, False, or None where it names none that is known."""
    if (m := _ABROAD.search(line)) and re.search(r"\d", re.sub(r"\b(?:18|19|20)\d\d\b", "", line)) and not _HOME.search(line[:m.start()]):  # not "La Marca, Veneto, Italy" on a wine list
        return True
    out = None
    for m in _TOWN.finditer(line):
        state, words = _NAMED.get(m["state"], m["state"]), m["town"].split()
        if line.rfind("(", 0, m.start()) > line.rfind(")", 0, m.start()) and not re.search(r"\d", line[line.rfind("(", 0, m.start()):m.start()]):
            continue  # "JUST A FIRE (Chicago, IL)" says where the band is at home
        if _HOME.search(line[:m.start()]):
            continue  # "raised in Las Cruces, New Mexico", "a six-piece band out of Wilmington, DE"
        for n in range(len(words)):  # "635 Sackett St. Brooklyn, NY 11217"
            if any(s == state for s, *_ in sift.towns().get(sift.bare(" ".join(words[n:])), ())):
                far = sift.out_of_reach(" ".join(words[n:]), _CITIES[city], state)
                out = far if out is None else out and far
                break
    return out


def elsewhere(page, look, e, zone):
    """The address that a page has with an evening, when it lies in another part of the country, "Weirsdale, FL", and whether that settles it: (its line, True or False)."""
    k, own = look.lines[0], source.belongs(page.at, page.title, e.place)
    block = entry_of(page, look, e.night)[:40]
    if clock := next((x for x in block if _FAR_CLOCK.search(x) and len(x) < 160), ""):
        return clock, True
    if not (own and any(reach(x, e.city) is False for x in page.lines if len(x) < 200)):  # the maker of a bar's pages may have left another town in their data
        block += [x[7] for x in page.data(zone) if x[7] and str(x[1])[:10] == str(e.night) and alike(x[0], e.title) and not (own and not re.search(r"\d", x[7]))]  # nor its head office, "Brea, CA"
    said = [(x, far) for x in block if len(x) < 300 and (far := reach(x, e.city)) is not None]
    if not said and own:  # nor any other on the house's own page: "Faces Sacramento, CA 95811"
        said = [(x, far) for x in [page.title, *page.lines] if len(x) < 200 and (x == page.title or re.search(r"\b\d{5}\b", x) or _ABROAD.search(x)) and (far := reach(x, e.city)) is not None]
    if not said or not all(far for _, far in said):
        return "", False
    line, name = said[0][0], absent.words(e.place)
    if own and _GAME.search(e.title) and not name & absent.words(line):
        return "", False  # the game is in Dayton, and the bar shows it
    after = re.split(rf"(?i){re.escape(e.place)}\W*", line, maxsplit=1)
    return line, not (own and len(after) == 2 and re.match(r"\d", after[1]))  # its own name and a street in Texas: a slip in the maker of its pages, as likely as not


def initials(where, place):
    """Whether one name is the short form of the other: "AACC-SV" is the Arab American Cultural Center in Silicon Valley."""
    short = lambda x: "".join(w[0] for w in re.findall(r"[A-Za-z]+", x) if w.lower() not in ("of", "the", "and", "for", "at", "in")).lower()
    return any(len(m[0]) > 2 and (short(b).startswith(m[0].lower()) or m[0].lower().startswith(short(b)) and len(short(b)) > 2) for a, b in ((where, place), (place, where)) for m in re.finditer(r"\b[A-Z]{3,}\b", a))


_BRANDS = (("bottle bottega", "painting with a twist"),)  # houses that go by two names


def same_house(where, e):
    """Whether a page's "StandUpLive Phoenix", "Chicago" or "Bottle & Bottega" speaks against the place that Volüme names: a name written as one word, a mere
    town, the brand, or what the evening itself is called after."""
    where_, place = pages.every(where), pages.every(e.place)
    flat = pages._flat(where), pages._flat(e.place)
    return bool(where_ & place or flat[0] in flat[1] or flat[1] in flat[0] or where_ <= pages.every(e.city.replace("-", " ")) or where_ <= pages.every(e.title)
                or any({a, b} == {n for n in (a, b) if pages.every(n) <= where_ or pages.every(n) <= place} for a, b in _BRANDS))


def sometimes(line, e):
    """Whether a line says it only of some of these weekdays: "live music most Saturdays", or below the name "most Wednesdays @ 6:30 PM"."""
    for said in re.split(r"(?<=[.!?)])\s+|\s(?=\()", line):
        about = absent.words(e.title) & (words := absent.words(said)) or not words - {"some", "most", "select", "certain"}
        if about and (m := _SOMETIMES.search(said)) and (absent.WEEK.index(m["day"][:3].lower()) == e.night.weekday() if m["day"] else e.night.weekday() in pages.weekdays(said)):
            return True
    return False


def menu(page, look):
    """Whether a line is the heading of a menu: "Sandwiches", and below it four lines with their prices."""
    k = look.lines[0]
    if any(_ADULT.search(x) for x in page.lines[k + 1:k + 14]):
        return False  # "General Adult $39.95", "Member Child $16.95"
    return not look.hours and len(page.lines[k]) < 40 and sum(bool(re.search(r"(?:\$ ?\d{1,3}(?:\.\d\d)?|(?<![\d.])[1-9]\d{0,2}\.\d\d)\s*$", x)) and not pages.weekdays(x) for x in page.lines[k + 1:k + 14]) > 3


_ADULT = re.compile(r"\b(?:adults?|child(?:ren)?|seniors?|students?|military|members?|general|admission|tickets?|vip|youth|infants?)\b[^$]{0,30}\$", re.I)


def _always(line):
    """Whether a line says "every night" and names no weekday."""
    return bool(pages._ALWAYS.search(line)) and not pages.weekdays(pages._ALWAYS.sub(" ", line))


def _unhoured(name):
    """The words of a name without its hours and its weekday."""
    return " ".join(re.findall(r"[a-z']+", pages._WEEK.sub(" ", pages.HOUR.sub(" ", name.lower()))))


def _proof(page, e, whose, alone, zone, strict, looks):
    if strict and not looks:
        return Proof(page.url, whose, "silent", page.title)
    known = next((x for x in page.data(zone) if x[1] == datetime(e.night.year, e.night.month, e.night.day) + timedelta(minutes=e.start) and alike(x[0], e.title)), None) if zone else None
    about = alike(page.title, e.title) or looks and looks[0].name and page.lines and looks[0].lines[0] < 12
    if not looks:
        if known:
            return Proof(page.url, whose, "on", entry(known), "data", True)
        if alike(page.title, e.title) and any(e.night in days for days in absent.marked(page.title, page.first)[1].values()):  # "Toronto Maple Leafs - Anaheim Ducks - Dec 29, 2026 | NHL.com"
            return Proof(page.url, whose, "on", page.title, "dated", True, notes=["no hour on the page"])
        return Proof(page.url, whose, "silent", page.title)
    off = called_off(page, e, looks, alone)
    good = [x for x in looks if x.how in ("data", "dated", "weekly", "run")]
    best, how, instead, firm = looks[0], "", None, False
    for x in good:  # the first that names the listed hour; else what the best one says
        fits = hour_of(x, e)
        if x is good[0]:
            outright = fits[2]
        whole = x.far == 0 and fits[0] == "same" and fits[2]  # "karaoke every Wednesday from 7pm to 10pm": all in one line
        if x is good[0] or fits[0] in ("same", "doors") and how not in ("same", "doors") and (x.how == good[0].how and (x.heading >= good[0].heading or whole or not outright) or not good[0].hours):
            best, (how, instead, firm) = x, fits
    if how == "other" and len(pages.hours(best.name)) == 1 and (x := next((x for x in good if x.name != best.name and any(gap(h.at, e.start) < 2 for h in pages.hours(x.name)) and _unhoured(x.name) == _unhoured(best.name)), None)):
        best, how, instead, firm = x, "same", None, True  # "Saturday 8pm Stand Up Comedy Show", and "Saturday 10:30pm Stand Up Comedy Show" is another one
    if how == "other" and firm and instead < 900 and e.start >= 1020 and any(hour_of(x, e)[0] == "same" for x in good):
        firm = False  # "12pm-6pm Trivia Tuesday, December 29", and further up "Trivia Tuesday 7-9 PM"
    said, notes = quote(best), notes_of(page, best, e.night, alike(page.title, e.title))
    if best.how in ("dated", "data") and alike(page.title, e.title) and (this := next((x for x in page.lines[:best.lines[0] + 12] if absent.THIS_OFF.match(x)), "")):
        return Proof(page.url, whose, "off", this, best.how, True, notes=notes, outright=True)
    if this := labelled(page, e, looks):
        return Proof(page.url, whose, "off", this, "dated", True, notes=notes, outright=True)
    if off and off[1]:
        return Proof(page.url, whose, "off", off[0].said, best.how, True, notes=notes, outright=off[0].how == "off")
    if any(absent._LABEL.fullmatch(x) for x in best.around) and best.how == "dated" and len(best.around) < 14:
        return Proof(page.url, whose, "off", next(x for x in best.around if absent._LABEL.fullmatch(x)), best.how, True, notes=notes, outright=True)
    if off:
        return Proof(page.url, whose, "unclear", off[0].said, best.how, notes=notes)
    if how == "other" and zone and gap(instead, e.start + abroad(e.night, zone)) < 2 and (known or page.holds(e.night, e.start, zone)) and not (e.start < 960 and 1080 <= instead and not re.search(r"\bvs?\b|\b(?:games?|\w+ball|hockey|soccer)\b", e.title, re.I)):  # karaoke isn't at 2:00, and the page says "9:00 pm"
        how = "same"  # "10:00 PM" for a game at 5: the page writes its hours in Greenwich time
    if how == "other" and zone and any(gap(instead, e.start + abroad(e.night, zone) - abroad(e.night, there)) < 2 for there in _CLOCKS.get(source.host(page.url), (_READER,) if known or page.holds(e.night, e.start, zone) else ())):
        how = "same"  # a sports page writes its hours in New York's time, and some pages in that of whoever reads them
    if how == "other" and known and known[6] and gap(instead, known[6].hour * 60 + known[6].minute) < 2:
        how = "same"  # "7:00 PM", and in the page's own data that is when the doors open
    if how == "other" and firm and (end := until(e)) is not None and all(len(h.said) > 120 for h in best.hours if h.of in ("own", "show")) and any(
            gap(h.at, e.start) < 2 and h.end and gap(h.end, end) < 2 for x in page.lines[max(0, best.lines[0] - 4):best.lines[0] + 5] if len(x) < 40 for h in pages.hours(x)):
        how = "same"  # "4:30 PM \u2013 7 PM", and in the text below it "live music from 5:30 PM"
    if how == "other" and firm and alike(page.title, e.title) and any(len(x) < 80 and page.day(n, e.night) == "dated" and any(gap(h.at, e.start) < 2 and h.of != "opens" for h in page.clock(n, e.night)) for n, x in enumerate(page.lines)):
        later = 0 < (instead - e.start) % 1440 <= 300 and not any(page.day(n, e.night) == "dated" and any(gap(h.at, instead) < 2 and not h.of for h in page.clock(n, e.night)) for n in range(best.span[0], best.span[1] + 1))
        how, instead = ("doors", instead) if later else ("same", None)  # "Dec 31, 2026, 8:00 PM", and in the text "9:00 Salsa Class - 10:00 PM Maryorys Rios". Another date with its own hour is the house's next show
    if how == "other" and alike(page.title, e.title) and any(h.of in ("own", "show") and gap(h.at, e.start) < 2 for x in page.lines if len(x) < 80 for h in pages.hours(x)):
        how = "same"  # "5:30 PM \u2013 11:30 PM", when the house is open, and further down "Show: 7:30pm"
    if (not good or how == "other" and not firm) and (known or about and (held := page.holds(e.night, e.start, zone))):
        return Proof(page.url, whose, "on", entry(known) if known else held, "data", True, notes=notes)
    if how == "other" and not firm and best.heading and best.how == "dated" and not best.loose and all(59 < (h.at - e.start) % 1440 < 600 for h in best.hours):
        firm, instead = True, min(best.hours, key=lambda h: (h.at - e.start) % 1440).at  # "7pm-2am", "7 PM seating", "9 PM seating", and Volüme says 4:00
    if not good:
        if best.how == "other" and alike(page.title, e.title) and long_ago(page, e.night):
            series = any(x.startswith("Add to Timely Calendar") for x in page.lines)  # whose pages show the day on which a series began, years ago
            return Proof(page.url, whose, "unclear" if series else "past", said, best.how, True)
        return Proof(page.url, whose, "other" if best.how == "other" else "named", said, best.how, best.sure, notes=notes)
    if best.how == "weekly" and (left_out := skipped(page, e)):
        return Proof(page.url, whose, "unclear", left_out, best.how, notes=notes)
    if how == "other":
        return Proof(page.url, whose, "hour", said, best.how, firm, instead, notes)
    if how == "doors":
        notes.append(f"{clock(e.start)} is when the doors open" + (f", it begins at {clock(instead)}" if instead else ""))
    if not how:
        notes.append("no hour on the page")
    if how == "same" and alike(page.title, e.title) and (later := doors(page, best, e)) is not None:
        notes.append(f"{clock(e.start)} is when the doors open, it begins at {clock(later)}")
    elif how in ("same", "") and (more := other_shows(page, best, good, e)):
        notes.append(_ANOTHER + " and ".join(map(clock, more)))
    return Proof(page.url, whose, "on", said, best.how, firm, notes=notes)


_CLOCKS = {"espn.com": ("America/New_York",)}  # whose hours are never the city's
_READER = "America/Los_Angeles"  # where the computer stands that opens the pages


def labelled(page, e, looks):
    """The "Cancelled" that a page has written beside this evening: at its name, in the entry for this night, or behind this night in the list of its dates."""
    whole, asked = alike(page.title, e.title), absent.words(e.title)
    at = [x.lines[0] for x in looks if x.how in ("dated", "data") and (x.heading or asked and asked <= absent.words(x.name) and len(x.name) < 120)]
    if whole:  # an entry of its own further down, "Cancelled", its name and "Wed, Dec 30", and the heading of the page
        at += [k for k, share, _ in pages._named(page, e.title) if share > .95 and any(page.day(n, e.night) == "dated" for n in range(k + 1, min(k + 3, len(page.lines))))]
        at += sorted(x.lines[0] for x in looks if x.heading and page.whose and re.fullmatch(r"h[12]", str(page.whose[x.lines[0]].tag)))[:1]
    return next((said for k in at if (said := page.label(k, e.night))), "") or whole and page.called(e.night, e.start) or ""


def entry(known):
    """What a page's own data has, to read: "Vybe Shifters | Tuesday, December 29, 6:00 PM"."""
    name, at = known[:2]
    return f"{name} | {at:%A, %B} {at.day}, {clock(at.hour * 60 + at.minute)}"


def abroad(night, zone):
    """How many minutes the clock of Greenwich is ahead of the city's."""
    return -datetime(night.year, night.month, night.day, 18, tzinfo=ZoneInfo(zone)).utcoffset().total_seconds() / 60


def long_ago(page, night):
    """Whether every date on a page lies more than a month back: "Monday, September 8, 2025"."""
    said = [d for x in page.lines if len(x) < 300 and re.search(r"\d", x) for days in absent.marked(x, page.first)[1].values() for d in days]
    return bool(said) and max(said) < night - timedelta(31)


def skipped(page, e):
    """The line with which a page names the same night a week later, but not this one."""
    own, near = absent.words(e.title), {}
    for k, x in enumerate(page.lines):
        for d in set().union(*absent.marked(x, page.first)[1].values()) if re.search(r"\d", x) and len(x) < 400 else ():
            if d.weekday() == e.night.weekday() and abs((d - e.night).days) <= 14 and (own & absent.words(" ".join(page.lines[max(0, k - 2):k + 3]))):
                near.setdefault(d, x)
    if e.night not in near and e.night + timedelta(7) in near:
        return " | ".join(near[d] for d in sorted(near))[:300]
    return ""


_ORDER = {"dated": 0, "data": 1, "weekly": 2, "run": 3}


def judge(e, proofs):
    """The verdict on one evening from everything that speaks of it: Verdict."""
    own = [p for p in proofs if p.whose in source.OWN]
    heads = [p.names[0][0] for p in own if p.says in ("on", "hour") and p.names]
    if _NO_NAME.fullmatch(e.title) or _LEFT.fullmatch(e.title) or heads and all(_LEFT.fullmatch(x) for x in heads):  # "Warning", and on the page "Low Ticket Warning"
        return Verdict(WRONG, "not the name of an evening", e.title, e.link, [], proofs)
    of = lambda *says: [p for p in own if p.says in says]
    seen = lambda p, result, why="": Verdict(result, why, p.said, p.at, list(dict.fromkeys(p.notes)), proofs)
    on = sorted(of("on"), key=lambda p: (p.at != e.link and p.how != "dated", _ORDER.get(p.how, 9)))
    tonight = [p for p in on if p.how in ("data", "dated")]  # names this very night
    off, gone = of("off"), of("gone")
    if off and all(p.later for p in off) and any(p.whose in source.OTHERS and p.says == "on" and p.how in ("data", "dated") and p.firm for p in proofs):
        return seen(off[0], DOUBTFUL, "its own page names a later night as the next")  # and a list has it for this very night
    if off and (any(p.outright for p in off) or not any(p.firm and p.at not in {q.at for q in off} for p in tonight)):
        return seen(off[0], WRONG, "called off")
    if gone and not tonight:
        return seen(gone[0], WRONG, "its calendar has something else that night")
    if off:  # the bar's calendar has it, and the organizer's own page says "next: January 4"
        return seen(off[0], DOUBTFUL, "its own pages contradict each other")
    if (past := of("past")) and not any(p.how == "dated" and p.firm for p in on):
        return seen(past[0], WRONG, "its page is from another year")
    for says, why in ("young", "only for the young"), ("online", "it is online"), ("private", "a private event"), ("deal", "a discount, not an evening"), ("menu", "a part of the menu, not an evening"), ("price", "it is not free"), ("place", "it is somewhere else"):
        if found := [p for p in proofs if p.says == says and (p in own or says == "price" or says == "place" and not on)  # what it costs a list knows, too, and where it is when nobody else tells
                     and not (says == "place" and p.whose == "maker" and p.at != e.link and on)]:  # a quiz company has another "Biergarten" in Texas
            return seen(found[0], WRONG, why)
    if hour := sorted((p for p in of("hour") if p.firm), key=lambda p: _ORDER.get(p.how, 9)):
        instead, rank = hour[0], _ORDER.get(hour[0].how, 9)
        borne = [p for p in on if p.firm and p.how in ("dated", "weekly") and _ORDER[p.how] <= rank]  # another page as good as that one has the listed hour
        if len(borne) < len([p for p in hour if p.how == instead.how]) and not any(p.how == "dated" for p in borne):
            if not tonight or not 0 < (instead.hour - e.start) % 1440 <= 90:
                return seen(instead, WRONG, f"begins at {clock(instead.hour)}")
            tonight[0].notes.append(f"{clock(e.start)} is when it opens, it begins at {clock(instead.hour)}")
    if (unclear := of("unclear")) and not any(p.at == e.link and p.how == "dated" and p.firm for p in on):
        return seen(unclear[0], DOUBTFUL, "the page does not settle it")
    if _SOON.search(e.title):  # "Showcase Details Coming Soon"
        return Verdict(DOUBTFUL, "its name says that it is not settled yet", e.title, e.link, [], proofs)
    if on and all("no hour on the page" in p.notes for p in on) and (hour := [p for p in of("hour") if p.how == "dated" and 0 < (p.hour - e.start) % 1440 < 600]):
        return seen(hour[0], DOUBTFUL, f"the page says {clock(hour[0].hour)}")
    if on:
        out = seen(on[0], RIGHT)
        late = [p for p in of("hour") if p.hour and 0 < (p.hour - e.start) % 1440 <= 90]  # the same evening, by the hour at which it begins
        out.notes = list(dict.fromkeys(n for p in [*on, *late] for n in p.notes if n != "no hour on the page" or all(n in q.notes for q in on)))
        if link := [p for p in of("other") if p.at == e.link]:
            out.notes.append(f"the link opens another evening: {link[0].said[:120]}")
        return out
    if hour := of("hour"):
        return seen(hour[0], DOUBTFUL, f"the page says {clock(hour[0].hour)}")
    if other := of("other"):
        return seen(other[0], DOUBTFUL, "the page names other nights")
    if gone := [p for p in proofs if p.whose in source.OTHERS and p.says == "off"]:
        return seen(gone[0], DOUBTFUL, "a list says it is off")
    if listed := [p for p in proofs if p.whose in source.OTHERS and p.says == "on"]:
        if len({source.publisher(p.at) for p in listed if p.how in ("data", "dated") and p.firm}) > 1:  # two that don't copy each other
            return seen(listed[0], RIGHT)
        return seen(listed[0], LISTED)
    if named := of("named"):
        return seen(named[0], DOUBTFUL, "the page names no day")
    if proofs and all(p.says == "shut" for p in proofs):
        return seen(proofs[0], SHUT)
    return Verdict(DOUBTFUL, "its page does not name it", proofs[0].said if proofs else "", proofs[0].at if proofs else e.link, [], proofs)


_PLACE = set("bar grill restaurant cafe club lounge pub tavern brewery brewing taproom hall center centre theater theatre house room the and of at kitchen saloon studio studios co".split())


@lru_cache(1 << 12)
def whereabouts(place):
    return pages.every(place) - _PLACE or pages.every(place)


def same_place(a, b):
    """Whether two evenings are at one place: "Zingari Ristorante" and "Zingari Ristorante + Jazz Bar", but not "Island House" and "La Mesa, Marco Island".
    A quiz company that has a page for each of them knows two branches of one bar apart."""
    if a.link != b.link and source.whose(a.link) == "maker" and source.host(a.link) == source.host(b.link):
        return False
    small, large = sorted((a.place, b.place), key=lambda x: len(whereabouts(x)))
    return bool(whereabouts(small)) and whereabouts(small) <= whereabouts(large) and (len(whereabouts(small)) > 1 or whereabouts(small) <= pages.every(re.sub(r"^the ", "", large, flags=re.I).split()[0]))


@lru_cache(1 << 12)
def kinds(title):
    return {n for n, (_, by) in enumerate(absent.KINDS) if absent.words(title) & by}


_MUSIC = next(n for n, (a, _) in enumerate(absent.KINDS) if "music" in a)
_CLASS = next(n for n, (a, _) in enumerate(absent.KINDS) if "class" in a)
_PLAIN = set("live music jazz show act opening band piano acoustic dj entertainment tune improv standup stand line".split())  # what a name says that says nothing
_PARTY = set("celebration gala bash countdown dinner toast soiree nye prix fixe feast ball fiesta menu seating".split())  # and what it says of a New Year's Eve
_DOING = set("tasting dinner brunch lunch supper yoga run ride market tour film movie jog 5k 10k walk hike poker paint painting craft chess magic book reading lecture talk exhibit bingo trivia quiz karaoke mic comedy lesson class workshop".split())  # what is no band
_SHELF = re.compile(r"\b(?:shows|events|calendar|schedule|tickets|specials|performances|concerts|menus?|line-?up)\W*$|^\W*dinner (?:&|and) (?:a )?show\W*$", re.I)  # what a house calls all of its evenings


def without_listed(evenings, verdicts):
    """Takes "there is another show at 9:30 PM" away where that show has its own line in the lists. evenings: those of one city and one night."""
    for i, (e, v) in enumerate(zip(evenings, verdicts)):
        for n, note in enumerate(v.notes):
            if note.startswith(_ANOTHER):
                more = [h.at for h in pages.hours(note)]
                left = [at for at in more if not any(k != i and gap(x.start, at) < 11 and same_place(e, x) and (alike(e.title, x.title) or alike(x.title, e.title) or kinds(e.title) & kinds(x.title)) for k, x in enumerate(evenings))]
                v.notes[n] = _ANOTHER + " and ".join(map(clock, left)) if left else ""
        v.notes[:] = [x for x in v.notes if x]


def twice(evenings, verdicts):
    """Evenings that are up a second time under another name: {index: (index of the one that stays, why)}. evenings: those of one city and one night."""
    out, size = {}, range(len(evenings))
    own = [absent.words(e.title) - absent.words(e.place) - absent.GENERAL - absent.ANYTHING - _PLAIN for e in evenings]
    said_ = [pages.every(e.title) - pages.every(e.place) - _FILLING - absent.FILL for e in evenings]  # all that a name says
    feast = [bool(pages._FEAST.search(e.title)) for e in evenings]
    bare = [not own[n] - _PARTY for n in size]  # "Live Music", "Trivia Night", "New Year's Eve Party"
    spots = [[(n, " ".join(block)) for p in v.proofs if p.says in ("on", "unclear") for n, block in p.names] for v in verdicts]
    blocks = [[(p.at, n, block) for p in v.proofs if p.says == "on" and p.how in ("data", "dated", "weekly") for n, block in p.names] for v in verdicts]
    parts = [[(line, block) for p in v.proofs if p.says == "on" and p.about and p.how in ("data", "dated") for _, block in p.names for line in block] for v in verdicts]
    told = [any(p.says == "on" and p.whose in source.OWN and p.how in ("data", "dated") for p in v.proofs) for v in verdicts]  # by a page of its own
    heads = [[absent.words(p.title) for p in v.proofs if p.at == e.link and not _SHELF.search(p.title.split("|")[0]) and re.search(r"//[^/]+/.", p.at)] for e, v in zip(evenings, verdicts)]
    hours = [{h.at for h in pages.hours(e.time)} | {e.start} if " and " in e.time else {e.start} for e in evenings]
    worth = [(told[n], source.whose(e.link) in source.OWN, not bare[n], len(own[n] - _PARTY), len(e.title), -n) for n, e in enumerate(evenings)]  # which of two stays

    def alone(block, at, lines=9):  # whether a block of a page has one evening, by its hours. lines: in how many lines these may stand
        said = [{h.at for h in there} for x in block if len(x) < 200 and (there := [h for h in pages.hours(x) if h.of != "doors"])]
        return 0 < len(said) <= lines and all(gap(x, at) <= 30 for at_ in said for x in at_)

    def why(i, j):
        """Why evening i is the same as evening j, which stays: a sentence, or ""."""
        if verdicts[j].why.startswith("not the name"):
            return ""
        a, b, off = evenings[i], evenings[j], abs(evenings[i].start - evenings[j].start)
        if same_place(a, b):
            if len(hours[j]) > 1 and hours[i] < hours[j] and (own[i] & own[j] or alike(a.title, b.title)):
                return f"its hour stands in the line of {b.title}, {b.time}, already"
            if off > 30:
                return ""
            first = worth[j] > worth[i]
            if bare[i] and first:
                kin = (kinds(a.title) & kinds(b.title)) - {_CLASS}
                if off <= 5 and (kin or said_[i] and said_[i] <= pages.every(b.title) or feast[i] and (feast[j] or not kinds(b.title) and not absent.words(b.title) & _DOING) and a.night.timetuple().tm_yday in (365, 366, 1)):
                    return f"the same evening as {b.title}"
                if kinds(a.title) == {_MUSIC} and not bare[j] and kinds(b.title) <= {_MUSIC} and not absent.words(b.title) & _DOING:
                    return f"the same evening as {b.title}"  # "Live Music at Snook Inn", and "James William Duo"
            asked, other = said_[i], said_[j]
            if off <= 5 and asked and other and not asked & other and not (own[i] and own[j]) and (line := next((n for n, _ in spots[i] + spots[j] if len(n) < 200 and asked | other <= pages.every(n) and not _between(n, asked, other)), "")):
                first = lambda words: min(line.lower().find(w[:5]) % 999 for w in words)
                if bare[i] > bare[j] or bare[i] == bare[j] and first(other) < first(asked):
                    return f"the same evening as {b.title}: {line[:120]}"  # "Karaoke/DJ Night", "Trivia & Game Night"
            if own[i] and own[i] <= own[j] and (i > j or own[i] != own[j]) and kinds(a.title) == kinds(b.title):
                return f"the same evening as {b.title}"
            if own[i] and own[j] and not own[i] & own[j]:
                if line := next((n for n, _ in spots[i] + spots[j] if len(n) < 200 and own[i] | own[j] <= absent.words(n) and not _between(n, own[i], own[j])), ""):
                    # "The Ding Dong Show with Don Barris": the one that its own page names stays, and of two such the one that is named first
                    where = lambda k: min(line.lower().find(w) % 999 for w in re.findall(r"[a-z]{4,}", evenings[k].title.lower())[:3] or ["-"])
                    if (told[j], -where(j)) > (told[i], -where(i)):
                        return f"the same evening as {b.title}: {line[:120]}"
                if not _SHELF.search(b.title) and not (len(name := pages._flat(a.title)[:12]) > 5 and name in pages._flat(a.link.partition("#")[2])) and any(own[j] <= t and not own[i] & t for t in heads[i]) and not any(
                        p.at == a.link and name in block and any(pages.hours(x) for x in block[block.index(name):]) and not any(len(x) < 90 and own[j] & absent.words(x) for x in block) for p in verdicts[i].proofs if p.says == "on" and p.how == "dated" for name, block in p.names[:1]):
                    return f"its own page is headed {b.title}"  # one who plays there
                if a.link != b.link and own[j] - _PLACE and not any(own[i] <= t and not own[j] & t for t in heads[j]) and (line := next((x for x, block in parts[i] if len(x) < 90 and own[j] <= absent.words(x) and not own[i] & absent.words(x) and alone(block, a.start)), "")):
                    return f"on its own page this evening goes by {line}"  # "Don Barris", and there "Dec 28, 9:30 PM, The Ding Dong Show"
            if off <= 5 and not (own[i] & own[j]):  # one entry of a page, and two lines of it are up
                for at, name, block in blocks[i]:
                    if len(block) < 15 and name in block and any(at == at_ and name_ in block and block.index(name_) < block.index(name) and name in block_ for at_, name_, block_ in blocks[j]) and alone(block, a.start, 1) and not re.search(r"\bpresents?\W*$", b.title, re.I):
                        return f"a line of what its page says of {b.title}"
            return ""
        if off <= 30 and pages.every(a.title) <= pages.every(b.place) and whereabouts(a.place) & whereabouts(b.place):  # "Jazz at Lincoln Center", and who plays there
            return f"only the name of the house of {b.title}"
        return ""

    def at_its_name(spot, start, other):
        """Whether the first hour from a name on is this one, before the other one is named: "Adult Jazz", "Age 18+", "Tue \u00b7 7:00pm to 8:30pm"."""
        name, block = spot
        at = block.index(name) if name in block else 0
        for x in block[at:at + 9]:
            hours = pages.hours(x)
            if other <= absent.words(x) and (hours or len(x) < 90):  # a long text may well speak of others, too
                return False
            if hours:
                return gap(hours[0].at, start) < 2
        return False

    def part(i, j):
        """Why evening i is what another evening, which begins up to an hour before it, is made of: a sentence, or ""."""
        a, b = evenings[i], evenings[j]
        if not (0 <= a.start - b.start <= 60 and own[j] and kinds(a.title) and not own[j] & absent.words(a.title)):
            return ""
        if any(p.says == "on" and p.names and (p.how in ("data", "dated") or p.how == "weekly" and at_its_name(p.names[0], a.start, own[j])) and alike(p.names[0][0], a.title) and not own[j] & absent.words(p.names[0][0]) for p in verdicts[i].proofs):
            return ""  # has an entry of its own
        for line, block in spots[i]:
            if own[j] <= absent.words(line) and whereabouts(b.place) <= pages.every(f"{line} {block}") and (same_place(a, b) or re.match(r"\d+ ", a.place) or not whereabouts(a.place) <= pages.every(block)):
                return f"its page says it is part of {b.title} at {b.place}"  # "SalsaCrazy Mondays \u2014 doors 6:30 PM, salsa class 7:00 PM"
        return ""

    for i in size:
        for j in size:
            if i == j or i in out or j in out or WRONG in (verdicts[i].result, verdicts[j].result):
                continue
            if said := why(i, j) or part(i, j):
                out[i] = j, said
    return out


_FILLING = frozenset(absent.stem(w) for w in "the and of at in on with for our your night evening show every weekly party live free".split())


def _between(line, a, b):
    """Whether a line lists two evenings, one after the other: "Ladies' Night with DJ Dom, Thirsty Thursdays, Bikini Bull Riding and more"."""
    low = line.lower()
    at = [(min(x), max(x)) for words in (a, b) if (x := [n for w in words if (n := low.find(w[:5])) >= 0])]
    if len(at) < 2:
        return False
    first, last = sorted(at)
    return bool(re.search(r"[,;|\u2022\u00b7]|\d\s*[ap]\.?m\b|\d:\d\d", low[first[1]:last[0]]))  # and "Poker 6pm and Trivia 6pm"
