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
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from . import absent, page as pages, source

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


def hour_of(look, e):
    """How the hour on a page fits the listed one: ("same", "doors", "other" or "" where it names none, the hour that it gives instead, whether it says
    so outright)."""
    if e.time.startswith("Open"):
        return ("same" if any(h.end and abs(h.end - (e.end or 0)) < 2 for h in look.hours) else ""), None, False
    listed = {e.start, *(h.at for h in pages.hours(e.time) if " and " in e.time)}  # "3:00 and 8:00"
    ours = [h for h in look.hours if any(abs(h.at - at) < 2 for at in listed)]
    told = sorted((h for h in look.hours if h.of in ("own", "show") and h not in ours), key=lambda h: _RANK[h.of])
    later = [h for h in told if e.start < h.at <= e.start + 300]
    of = min((h.of for h in ours), key=_RANK.get, default=None)
    if of in ("own", "show"):
        return "same", None, True
    mine = [h for h in told if h.of == "own" and any(h.said == x.said and absent.words(x.lead) for x in ours)]
    if of == "" and mine and all(h.said == mine[0].said for h in ours):
        return "other", mine[0].at, True  # "Poker 6pm and Karaoke 7pm"
    if of == "doors":
        return "doors", later[0].at if later else None, True
    if of == "opens":
        return ("other", later[0].at, True) if later else ("same", None, False)
    if of == "" and later and later[0].of == "show" and later[0].at - e.start <= 90:  # "6:30 PM", and further down "7:00pm showtime"
        return "doors", later[0].at, True
    own = [h for h in later if h.of == "own"] if len([h for h in ours if h.of == ""]) < 2 else []  # "6:30 pm until 12:30 am", and below it "6:30 potluck", "8:30 dance"
    if of == "":
        return ("other", own[0].at, True) if own and any(h.end and h.end - h.at > 180 for h in ours) else ("same", None, look.heading and not look.loose)
    rest = told or [h for h in look.hours if h.of == ""]
    alone = look.heading and look.how != "run" and len({h.at for h in look.hours}) == 1 and not any(opening(h, e.start, look.how == "weekly") or len(h.said) > 160 for h in rest)  # the evening's name, and one hour with it
    return ("other", rest[0].at, bool(told) or alone) if rest and not look.loose else ("", None, False)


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
        if e.night not in x.days or own & x.words:
            continue
        if x.whose == "house":
            yes = alone or inside(x.line)
        elif x.whose == "words":
            yes = absent.speaks_of(x, e.title, " ".join(looks[0].around)) if alone or inside(x.line) else False
            if yes is False and inside(x.line) and not x.words & absent.GENERAL and len(x.words) < 3:
                yes = None
        else:
            yes = inside(x.line)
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
_NO_NAME = re.compile(r"\W*(?:per (?:person|guest|couple)\W*|open post by .*|.*\b(?:submission|message|form) has been (?:received|sent)\b.*|.*went wrong while submitting.*)", re.I)  # what a website's form says, or a part of a price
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
        out.says, out.said, out.how, out.firm = "off", later, "dated", True
    if whose in ("house", "maker") and out.says == "other" and looks[0].sure and looks[0].heading and page.program(e.night):
        out.says, out.firm = "gone", True
    if out.says == "on" and looks:
        _contradicted(page, e, zone, out, next((x for x in looks if x.name in out.said), looks[0]))
    return out


def _contradicted(page, e, zone, out, look):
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
    if out.says == "on" and zone:
        there = {x[5] for x in page.data(zone) if x[5] and x[1] == datetime(e.night.year, e.night.month, e.night.day) + timedelta(minutes=e.start)}
        if len(there) == 1 and not pages.every(where := there.pop()) & pages.every(e.place) and pages.every(where) <= pages.every(page.title) and source.belongs(page.at, "", e.place):
            out.says, out.said = "place", where  # a school's evening in a club, and Volüme names the school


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
    return not look.hours and len(page.lines[k]) < 40 and sum(bool(re.search(r"(?:\$ ?\d{1,3}(?:\.\d\d)?|\b\d{1,3}\.\d\d)\s*$", x)) for x in page.lines[k + 1:k + 14]) > 3


def _always(line):
    """Whether a line says "every night" and names no weekday."""
    return bool(pages._ALWAYS.search(line)) and not pages.weekdays(pages._ALWAYS.sub(" ", line))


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
    if how == "other" and firm and instead < 900 and e.start >= 1020 and any(hour_of(x, e)[0] == "same" for x in good):
        firm = False  # "12pm-6pm Trivia Tuesday, December 29", and further up "Trivia Tuesday 7-9 PM"
    said, notes = quote(best), notes_of(page, best, e.night, alike(page.title, e.title))
    if off and off[1]:
        return Proof(page.url, whose, "off", off[0].said, best.how, True, notes=notes, outright=off[0].how == "off")
    if any(absent._LABEL.fullmatch(x) for x in best.around) and best.how == "dated" and len(best.around) < 14:
        return Proof(page.url, whose, "off", next(x for x in best.around if absent._LABEL.fullmatch(x)), best.how, True, notes=notes, outright=True)
    if off:
        return Proof(page.url, whose, "unclear", off[0].said, best.how, notes=notes)
    if how == "other" and zone and abs(instead - e.start - abroad(e.night, zone)) < 2 and (known or page.holds(e.night, e.start, zone)):
        how = "same"  # "10:00 PM" for a game at 5: the page writes its hours in Greenwich time
    if how == "other" and alike(page.title, e.title) and any(h.of in ("own", "show") and abs(h.at - e.start) < 2 for x in page.lines if len(x) < 80 for h in pages.hours(x)):
        how = "same"  # "5:30 PM \u2013 11:30 PM", when the house is open, and further down "Show: 7:30pm"
    if (not good or how == "other" and not firm) and (known or about and (held := page.holds(e.night, e.start, zone))):
        return Proof(page.url, whose, "on", entry(known) if known else held, "data", True, notes=notes)
    if not good:
        if best.how == "other" and alike(page.title, e.title) and long_ago(page, e.night):
            return Proof(page.url, whose, "past", said, best.how, True)
        return Proof(page.url, whose, "other" if best.how == "other" else "named", said, best.how, best.sure, notes=notes)
    if best.how == "weekly" and (gap := skipped(page, e)):
        return Proof(page.url, whose, "unclear", gap, best.how, notes=notes)
    if how == "other":
        return Proof(page.url, whose, "hour", said, best.how, firm, instead, notes)
    if how == "doors":
        notes.append(f"{clock(e.start)} is when the doors open" + (f", it begins at {clock(instead)}" if instead else ""))
    if not how:
        notes.append("no hour on the page")
    return Proof(page.url, whose, "on", said, best.how, firm, notes=notes)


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
    if _NO_NAME.fullmatch(e.title):
        return Verdict(WRONG, "not the name of an evening", e.title, e.link, [], proofs)
    of = lambda *says: [p for p in own if p.says in says]
    seen = lambda p, result, why="": Verdict(result, why, p.said, p.at, list(dict.fromkeys(p.notes)), proofs)
    on = sorted(of("on"), key=lambda p: (p.at != e.link and p.how != "dated", _ORDER.get(p.how, 9)))
    tonight = [p for p in on if p.how in ("data", "dated")]  # names this very night
    off, gone = of("off"), of("gone")
    if off and (any(p.outright for p in off) or not any(p.firm and p.at not in {q.at for q in off} for p in tonight)):
        return seen(off[0], WRONG, "called off")
    if gone and not tonight:
        return seen(gone[0], WRONG, "its calendar has something else that night")
    if off:  # the bar's calendar has it, and the organizer's own page says "next: January 4"
        return seen(off[0], DOUBTFUL, "its own pages contradict each other")
    if (past := of("past")) and not any(p.how == "dated" and p.firm for p in on):
        return seen(past[0], WRONG, "its page is from another year")
    for says, why in ("deal", "a discount, not an evening"), ("menu", "a part of the menu, not an evening"), ("price", "it is not free"), ("place", "it is somewhere else"):
        if found := [p for p in proofs if p.says == says and (p in own or says == "price")]:  # what it costs a list knows, too
            return seen(found[0], WRONG, why)
    if hour := sorted((p for p in of("hour") if p.firm), key=lambda p: _ORDER.get(p.how, 9)):
        instead, rank = hour[0], _ORDER.get(hour[0].how, 9)
        borne = [p for p in on if p.firm and p.how in ("dated", "weekly") and _ORDER[p.how] <= rank]  # another page as good as that one has the listed hour
        if len(borne) < len([p for p in hour if p.how == instead.how]) and not any(p.how == "dated" for p in borne):
            if not tonight or not 0 < instead.hour - e.start <= 90:
                return seen(instead, WRONG, f"begins at {clock(instead.hour)}")
            tonight[0].notes.append(f"{clock(e.start)} is when it opens, it begins at {clock(instead.hour)}")
    if (unclear := of("unclear")) and not any(p.at == e.link and p.how == "dated" and p.firm for p in on):
        return seen(unclear[0], DOUBTFUL, "the page does not settle it")
    if _SOON.search(e.title):  # "Showcase Details Coming Soon"
        return Verdict(DOUBTFUL, "its name says that it is not settled yet", e.title, e.link, [], proofs)
    if on:
        out = seen(on[0], RIGHT)
        late = [p for p in of("hour") if p.hour and 0 < p.hour - e.start <= 90]  # the same evening, by the hour at which it begins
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
_PLAIN = {"live", "music", "jazz", "show", "act", "opening"}  # what a name says that says nothing


def twice(evenings, verdicts):
    """Evenings that are up a second time under another name: {index: (index of the one that stays, why)}. evenings: those of one city and one night."""
    out = {}
    own = [absent.words(e.title) - absent.words(e.place) - absent.GENERAL - absent.ANYTHING - _PLAIN for e in evenings]
    spots = [[(n, " ".join(block)) for p in v.proofs if p.says in ("on", "unclear") for n, block in p.names] for v in verdicts]
    parts = [[line for p in v.proofs if p.says == "on" and p.about and p.how in ("data", "dated") for _, block in p.names for line in block] for v in verdicts]
    told = [any(p.says == "on" and p.whose in source.OWN and p.how in ("data", "dated") for p in v.proofs) for v in verdicts]  # by a page of its own
    heads = [[absent.words(p.title) for p in v.proofs if p.at == e.link] for e, v in zip(evenings, verdicts)]
    for i, a in enumerate(evenings):
        for j, b in enumerate(evenings):
            if i == j or i in out or j in out or WRONG in (verdicts[i].result, verdicts[j].result):
                continue
            if abs(a.start - b.start) <= 30 and same_place(a, b):
                music = kinds(a.title) | kinds(b.title) <= {_MUSIC}
                if music and not own[i] and own[j] and "live" in a.title.lower():  # "Live Music at Snook Inn", and "James William Duo"
                    out[i] = j, f"the same evening as {b.title}"
                elif own[i] and own[i] <= own[j] and (i > j or own[i] != own[j]) and kinds(a.title) == kinds(b.title):
                    out[i] = j, f"the same evening as {b.title}"
                elif own[i] and own[j] and not own[i] & own[j] and (line := next((n for n, _ in spots[i] + spots[j] if own[i] | own[j] <= absent.words(n)), "")):
                    # "The Ding Dong Show with Don Barris": the one that its own page names stays, and of two such the one that is named first
                    where = lambda k: min(line.lower().find(w) % 999 for w in re.findall(r"[a-z]{4,}", evenings[k].title.lower())[:3] or ["-"])
                    if (told[j], -where(j)) > (told[i], -where(i)):
                        out[i] = j, f"the same evening as {b.title}: {line[:120]}"
                elif own[i] and own[j] and any(own[j] <= t and not own[i] & t for t in heads[i]):
                    out[i] = j, f"its own page is headed {b.title}"  # one who plays there
                elif own[i] and own[j] and not own[i] & own[j] and not any(own[i] <= t and not own[j] & t for t in heads[j]) and (line := next((x for x in parts[i] if own[j] <= absent.words(x) and len(x) < 90), "")):
                    out[i] = j, f"on its own page this evening goes by {line}"  # "Don Barris", and there "Dec 28, 9:30 PM, The Ding Dong Show"
            elif abs(a.start - b.start) <= 30 and pages.every(a.title) <= pages.every(b.place) and whereabouts(a.place) & whereabouts(b.place):  # "Jazz at Lincoln Center", and who plays there
                out[i] = j, f"only the name of the house of {b.title}"
            elif 0 <= a.start - b.start <= 60 and own[j] and kinds(a.title) and not own[j] & absent.words(a.title):
                if any(own[j] <= absent.words(line) and whereabouts(b.place) <= pages.every(f"{line} {block}") for line, block in spots[i]):
                    out[i] = j, f"its page says it is part of {b.title} at {b.place}"  # "SalsaCrazy Mondays — doors 6:30 PM, salsa class 7:00 PM"
    return out
