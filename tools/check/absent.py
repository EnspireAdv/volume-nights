"""What a page takes out of its own week: "No ZinggFlower on Monday, December 28", "closed Dec 24 - Jan 2", "classes resume January 5".

"Every Monday at 7" and the Monday that falls out stand in two sentences, often far from each other. This finds the second kind: which evenings it
means, and whether it speaks of one night, of a kind of night or of the whole house. Where that isn't clear the night stays on, and the sentence goes
on the page for whoever looks after the nights (doubts.txt).
"""
import re
from calendar import monthrange
from dataclasses import dataclass, replace
from datetime import date, timedelta
from functools import lru_cache
from itertools import takewhile

MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
WEEK = "mon tue wed thu fri sat sun".split()
_M = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?"
_W = r"(?:mon|tues?|wed(?:nes|s)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:day)?s?\b\.?"
_TH = r"(?:st|nd|rd|th)?\b"
_HOURLY = r"(?!\s*(?::\d|:\s\d\d\b(?!\s*(?:[ap]\b|[ap]\.?m\b|:|-|\u2013))|[ap]\.?\s?m\b|o'clock|/\d|\.\d|%))(?!(?<!1[3-9])(?<!2\d)(?<!3[01])"
_NO_HOUR = _HOURLY + r"(?:-|\s+to\s+)\d{1,2}(?::\d\d)?\s*[ap]\.?m\b)"  # "Dec 5-7pm", but "Dec 5 - 7:00 PM" and "Dec 27 - 8:00 PM" begin with a day
_NOT_AN_HOUR = _HOURLY + r"\s*(?:-|\u2013|to\b)\s*\d{1,2}(?::\d\d)?\s*[ap]\.?m\b)"  # "January 1, 5 - 8:30pm"
_AND = r"(?:\s*,\s*(?:and|&|or)?|\s*(?:and|&|\+|or|/)|\s)\s*"
_TO = r"\s*,?\s*(?:-|\u2013|\u2014|\bto\b|\bthru\b|\bthrough\b|\buntil\b|\btill?\b)\s*(?:and including\s+)?(?:the\s+)?"
_FEAST = re.compile(r"\b(?:(?P<eve>(?:christmas|x-?mas) eve)|(?P<day>(?:christmas|x-?mas)(?: day)?)|(?P<nye>new year'?s'? eve|nye(?!'?s? day))|(?P<new>new year'?s'?(?: day)?|the new year(?!')|nye'?s? day))(?!\s*(?:eve|party|parties|break|gala|bash|celebration|show|special|music|market|lights|closure|vacation|week|holidays?|recess|tree|menu|dinner|brunch|hours|schedule))\b", re.I)
_GREETED = re.compile(r"\b(?:ring\w*(?: in)?|welcom\w+(?: in)?|toast\w*(?: to)?|celebrat\w+|count\w* ?down to|usher\w*(?: in)?|bring\w*(?: in)?|into|cheers to|start\w*|kick\w*(?: off)?)\s+(?:the\s+)?$", re.I)  # it speaks of the feast, not of a day
_WRITTEN = re.compile(rf"(?:\b(?P<w>{_W})[\s,(]*(?:the\s+)?)?\b(?P<m>{_M})\s*(?P<d>[0-3]?\d){_TH}{_NO_HOUR}(?:\s*,?\s*(?P<y>20\d\d)\b)?(?:\s*\(?\s*(?P<w2>{_W})\)?(?!\s+(?:night|class|dance)))?", re.I)
_TURNED = re.compile(rf"(?:\b(?P<w>{_W})[\s,(]*(?:the\s+)?)?\b(?P<d>[0-3]?\d){_TH}\s+(?:of\s+)?(?P<m>{_M})(?!\s*\d{{1,2}}(?!\d|:\d\d|\s*[ap]\.?m\b))(?:\s*,?\s*(?P<y>20\d\d)\b)?(?P<w2>)", re.I)
_SHORT = re.compile(rf"(?:\b(?P<w>{_W})[\s,(]*)?(?<![\d/$.])(?P<m>1[0-2]|0?[1-9])/(?P<d>[0-3]?\d)(?:/(?P<y>(?:20)?\d\d))?(?![\d/%]|\s*(?:[ap]\.?m|off|price|lb|oz|inch|cup)\b)(?P<w2>)", re.I)
_NEXT = re.compile(rf"(?P<how>{_TO}|{_AND})(?:{_W}[\s,]*)?(?P<d>[0-3]?\d){_TH}{_NOT_AN_HOUR}(?!\s*{_M})(?:\s*,?\s*(?P<y>20\d\d)\b)?", re.I)
_ENDS = re.compile(rf"{_TO}(?:{_W}[\s,]*)?(?:(?P<m>{_M})\s*[0-3]?\d{_TH}|[0-3]?\d{_TH}\s+(?P<m2>{_M}))\s*,?\s*(?P<y>20\d\d)\b", re.I)  # "January 19 thru March 16, 2013"
_LISTED = re.compile(rf"\b{_W}(?:\s*(?:,|&|and|or|/|-|\u2013|\u2014|to|through|thru)\s*{_W})+[\s,(]*(?={_M}\s*\d|\d{{1,2}}/\d)", re.I)  # "Mon & Tue, Dec 28 & 29"
_NTH = re.compile(rf"\b(?P<n>1st|2nd|3rd|4th|first|second|third|fourth|last)\s+(?P<w>{_W})\s+(?:night\s+)?(?:of|in)\s+(?P<m>{_M})(?!\s*\d{{1,2}}(?!\d))", re.I)  # "the 1st Saturday in January"
_MIDDLE = re.compile(rf"\b(?:the middle of|mid)[- ]*(?P<m>{_M})(?!\s*\d{{1,2}}(?!\d))", re.I)
_THE = re.compile(r"\bthe (?P<d>[0-3]?\d)(?:st|nd|rd|th)\b(?!\s*(?:annual|yearly|of|floor|street|st\b|ave|edition|anniversary|season|year|week|time|grade|century|birthday|district|ward|day|show|event|and final))", re.I)  # "closed on the 31st", behind a day with its month
_WHOLE = re.compile(rf"\b(?:(?:for|in|during|all(?: of)?|through(?:out)?|until|till?|the)\s+)*(?:the\s+)?(?:(?:whole|entire|rest)\s+(?:of\s+)?)?(?:(?:the\s+)?month\s+of\s+)?(?P<m>{_M})(?!\s*\d{{1,2}}(?!\d))(?:\s*,?\s*(?:of\s+)?(?P<y>(?:19|20)\d\d)\b)?", re.I)

_SOMEBODY = re.compile(r"\s+(?!(?i:events?|calendars?|schedules?|shows?|class(?:es)?|specials?|concerts?|music|programs?|hours|dates?|menus?|newsletters?|trivia|sessions?|performances?|nights?|lineup|and|to|thru|through|until|at|is|bank|day|fools?|showers|flowers|series|series'?|mon|tue|wed|thu|fri|sat|sun)[a-z]*\b)[A-Z][a-z]{2,}(?=\s+[A-Z]|\W*$)")

DAY, MONTH = "\ue000", "\ue800"  # a day, or several, and a whole month, as one letter in the text
_D, _DM = "[\ue000-\ue7ff]", "[\ue000-\uefff]"

# What says that something is not on, and what says from when on it is.
CLOSED = re.compile(r"\b(?:closed|closure)\b(?!\s*(?:early|at\b|by\b|after\b|caption|circuit|(?:our|its|their)\b|the (?:door|deal|sale|show|set|night|evening|chapter|book|gap)))|\b(?:is|are|we're|be|goes|going) dark\b(?=\W*(?:$|[.!,;:)\ue000-\uefff]|(?:on|from|until|till?|through|thru|for|due|and|this|that|these|the|all|tonight|every|again)\b))|^\W*dark\W*$|\bdark(?=(?: on| from| until| till| through)?\W*[\ue000-\uefff])(?<!after dark)", re.I)
_FEASTS = r"(?:winter|holiday|christmas|x-?mas|semester|seasonal|year[- ]end|end[- ]of[- ]year|new year'?s?)"
BREAK = re.compile(rf"\b(?:{_FEASTS}\s+(?:break|recess|vacation|hiatus|pause)|on (?:a )?(?:short |brief |little )?(?:break|hiatus|vacation|pause|hold)|(?:(?:we|we'll|we're|will|is|are|be) (?:be )?tak(?:e|es|ing)|taking|took) (?:a |the |some |our )?[\w' ]{{0,24}}?\b(?:break|off)|(?:(?:holidays?|dates?|days?|weeks?|nights?) ){{1,2}}off(?=\W*{_DM})|off for the holidays?)\b", re.I)
CANCELLED = re.compile(r"\b(?:cancel+ed|cancel+ing|cancel+ation|postponed|suspended|paused|skip(?:ped|ping)|(?:will|we) skip|(?:will not|won't|not|isn't|aren't|do(?:es)? not|do(?:es)?n't)\s+(?:be\s+)?(?:meet(?:ing)?|held|hold(?:ing)?|tak(?:e|ing) place|happen(?:ing)?|run(?:ning)?|hav(?:e|ing)|gather(?:ing)?|offer(?:ed|ing)?|open|host(?:ing)?|play(?:ing)?|danc(?:e|ing)|on)|(?:is|are|we're|be) off)\b", re.I)
EXCEPT = re.compile(r"\b(?:except(?:ing|ion)?(?: for| on)?|exclud(?:es?|ing)|but not)\b", re.I)
NONE = re.compile(r"\bno\b(?!\s*(?:later|earlier|more than|less than|longer|matter|need|one|doubt|problem|worries|\d|\.))\s+", re.I)
# "No cover", "no tickets at the door": what isn't there, though the evening is.
WITHOUT = re.compile(r"\W*(?:thanks?|items|comments|images?|photos?|posts?|products?|preview|description|title|account|cover|charge|fees?|cost|tickets?|reserv\w+|rsvps?|partners?|experience|refunds?|minimum|outside|smoking|pets?|dogs?|kids?|children|minors?|phones?|parking|late|exchanges?|pass(?:es)?|guests?|entry|admission|limit|dress|pressure|purchase|sign-?ups?|walk-?ins?|happy hour|specials?|food|drinks?|kitchen|strings|excuses?|better|other|place|matter|online|onsite|extra|additional|further|strangers?|judg\w+|rules|cash|credit|cards?)\b", re.I)
# What a calendar's program writes into every empty day.
EMPTY = re.compile(r"\bno (?:upcoming |scheduled |more |further )?(?:events?|shows?|results|classes|sessions|performances)(?: (?:are|were))? (?:on this day|found|scheduled|available|listed|to (?:display|show)|match\w*|at this time|yet)\b", re.I)
OPEN = re.compile(r"\b(?:open|on as (?:usual|always|normal)|as usual|(?:is|are|will be) on)\b(?! (?:mic|jam|deck|house|stage|play|dance|decks|session))", re.I)
BACK = re.compile(r"\b(?:returns?|returning|resum(?:e|es|ing)|re-?opens?|re-?opening|re-?starts?|re-?starting|re-?convenes?|recommenc(?:e|es|ing)|(?:come|comes|coming|be|is|are|we're|will be|welcome|welcomes?) back|(?:start|starts|starting|begin|begins|beginning|pick(?:s|ing)? (?:it )?up|up and running|kick(?:s|ing)? off) (?:back )?(?:up )?again|back (?:on|in|at it)|back(?= *[\ue000-\uefff]))\b", re.I)
START = re.compile(r"\b(?:start(?:s|ing)?(?! to (?:finish|end)\b| (?:off )?(?:the|your|this|a) (?:new )?(?:year|weekend|night|evening|party|day)\b)|begin(?:s|ning)?|kick(?:s|ing)? off|commenc(?:e|es|ing)|first (?:class|session|meeting|dance|night)|next (?:up|one|date|class|session|series|cycle|dance|meeting|milonga|event|(?:mon|tues|wednes|thurs|fri|satur|sun)day(?: night)?|(?:\w+ ){0,3}?(?:is|starts|begins))|next(?= *:))\b", re.I)
# What may be closed or paused while the evening goes on.
SIGNUP = re.compile(r"\b(?:registrations?|rsvps?|sign-?ups?|bookings?|reservations?|comments?|applications?|submissions?|nominations?|waitlist|sales?|orders?|delivery|chat|account|browser|video|page|site|link|item|product)\b", re.I)
ENDLESS = re.compile(r"\b(?:(?:till?|until) further notice|for the time being|indefinitely|permanently|for good)\b", re.I)
# The same without a day: "ON HIATUS! Check back soon", "this venue's quiz night is on pause".
PAUSED = re.compile(r"\bon (?:a )?(?:(?:short|brief|temporary|indefinite|winter|holiday) )?(?:hiatus|pause)\b|\b(?:is|are|currently|temporarily|presently) (?:currently |now |temporarily )?(?:on hold|closed|paused|suspended|unavailable|not (?:available|running|offered|meeting))\b(?! for\b(?<=able for))(?! (?:on|at|every|each|(?:mon|tues|wednes|thurs|fri|satur|sun)days?)\b)|\bnot currently (?:available|running|offered|meeting|scheduled)\b", re.I)
LASTLY = re.compile(r"\blast (?:\w+ ){0,3}?(?:of|for|in) (?:the |this )?(?:year|20\d\d)\b", re.I)
PERHAPS = re.compile(r"\b(?:during (?:the|our|this) (?:\w+ )?(?:closure|shutdown)|re-?opened|if|unless|may be|might|in case|weather permitting|could be|subject to|depending|refund|policy|registration|enrol+ment|deadline|deliver(?:y|ies)|orders?|pick-?up|ship(?:s|ping)?|instead|new (?:time|hours|day|location)|moves?|moving|moved|locations?)\b", re.I)
ASIDE = re.compile(r"\b(?:kitchen|offices?|box office|parking|garage|patio|rooftop|roof|deck|shop|store|lobby|front desk|dining(?: room)?|gym|road|street|entrance|elevator|(?:bath|rest)rooms?|post office|bank|city hall|lunch|brunch|breakfast|happy hour|day ?care|visitors? center|hours|menu|walk-?ins?|tickets?|sales?|pools?|(?:ice )?rinks?|trails?|playgrounds?|courts?|sauna|clinic)\b", re.I)
OTHER = re.compile(r"\b(?:library|schools|matinees?|museum|galler(?:y|ies)|exhibits?|exhibition)\b", re.I)
REASON = re.compile(r"\b(?:due to|because|so that|as we|in order to|in observance|to celebrate|to allow|so our|so we|for (?:a |our )?(?:private|staff|company|team))\b.*", re.I)

# Words that say nothing about which night is meant.
FILL = set("""a about again all also always am an and any are around as at back be been being both break but by cancel canceled canceling cancellation cancelled cancelling christmas class' classic closed closing closure come coming commence currently dark date dates day days dear december
do does due during each early either else enjoy eve evening evenings ever every everyone except excluding families family few first following for four friday fridays friends from fully further happen happening happy has have having held hello here hiatus his hold holding holiday holidays
hope host hosting hour hours how however i important in inclusive including is it its january february join just last late later let ll location march mean meet meeting merry monday mondays month more my new next night nights no none nor normal normally not note notice nov november now
of off on once one only open or other our out over part party pause paused per place please plus pm postponed private public re ready recommence recommences reconvene reconvenes regular regularly reminder reopen reopening reopens restart restarts restarting resume resumes resuming return returning returns
running safe saturday saturdays schedule scheduled season see shut since six skip skipped skipping so some soon sorry space special start started starting starts begin begins beginning still stay sunday sundays suspended take taking team thank thanks that the then there these they this those three through
thru thursday thursdays til till time times to today tomorrow tonight too tuesday tuesdays two unfortunately until up updated us usual vacation ve very via was watch we wednesday wednesdays week weekend weekends weekly weeks were what when where which while who will winter wish wishing with without won
xmas year years yet you your""".split())
# Kinds of nights: the words a sentence uses for all of them, and those by which a night shows that it is one.
KINDS = [tuple(set(x.split()) for x in pair) for pair in (
    ("class lesson course workshop series level cycle instruction training", "class lesson course workshop series level beginner intermediate advanced intro introduction fundamentals technique bootcamp instruction training"),
    ("dance social", "dance milonga practica swing salsa bachata tango contra kizomba zouk cumbia merengue lindy ballroom rueda zydeco social"),
    ("trivia quiz quizzo", "trivia quiz quizzo geeks"), ("karaoke", "karaoke"), ("bingo", "bingo"), ("mic", "mic"), ("comedy", "comedy standup improv"),
    ("music entertainment", "music jazz blues band concert piano acoustic entertainment"), ("game", "game"), ("jam", "jam"))]
GENERAL = set().union(*(a for a, _ in KINDS))
ANYTHING = set("event session show performance program programming activity service gathering meetup thing".split())  # "no events", "no shows"
MANY = re.compile(r"\b(?:all|any|both|every|classes|lessons|dances|events|shows|sessions|performances|activities|programs|groups|nights|meetings|weekl(?:y|ies))\b", re.I)
WE = re.compile(r"\b(?:we|we're|we'll|our|us|studio|school|academy|venue|house|building|ballroom|bar|pub|club|brewery|taproom|winery|theat(?:er|re)|tavern|hall|cent(?:er|re))\b", re.I)


@dataclass(frozen=True)
class Absence:
    """One sentence that takes evenings out. line: where on the page it stands. days: the evenings. whose: "house", "words" for the night or the kind of
    night that these name, or "near" for what stands beside it on the page. many: whether it says so of several nights. sure: whether it says so outright.
    how: "off", "back" (returns January 5) or "start" (classes start January 5)."""
    line: int
    days: frozenset
    whose: str
    words: frozenset
    many: bool
    sure: bool
    how: str
    said: str


heard = {}  # {page: its absences}, for the nights that somebody has written down by hand (weekly.py)
taken = {}  # {(page, night, day): (whether it was taken out, the sentence)}: what somebody should look at after a reading


@lru_cache(1 << 16)
def stem(word):
    return re.sub(r"(?<=[a-z]{3})(?<!s)s$", "", {"classes": "class", "dancing": "dance", "dancers": "dance"}.get(word, word))


@lru_cache(1 << 16)
def words(text):
    """What a text tells of a night, one word at a time: "ZinggFlower Mondays" is zinggflower."""
    text = re.sub(r"['\u2019]", "", re.sub(r"n['\u2019]t\b|['\u2019](?:ll|re|ve|s|d|m)\b", "", text.lower()))
    return frozenset(stem(w) for w in re.findall(r"[a-z0-9&]{3,}", text) if w not in FILL and not w[0].isdigit())


def _on(month, day, year, first):
    """A day without its year is the one closest ahead, or a few weeks back."""
    for y in [int(year) if len(year) > 2 else int(year) + 2000] if year else (first.year, first.year + 1, first.year - 1):
        try:
            on = date(y, month, day)
        except ValueError:
            continue
        if year or -60 < (on - first).days < 300:
            return on
    return None


def _month(said):
    return int(said) if said.isdigit() else MONTHS.index(said[:3].lower()) + 1


def _year(text, at, month):
    """The year of a date that stands only where a span ends: "January 19 thru March 16, 2013", "January 7 - 30, 2016"."""
    while n := _NEXT.match(text, at):
        if n["y"]:
            return n["y"]
        at = n.end()
    return str(int(n["y"]) - (month > _month(n["m"] or n["m2"]))) if (n := _ENDS.match(text, at)) else None


def _spots(text, first):
    """Where a text names days: [(from, to, the days, or None where the weekday is another year's, whether they are a whole month)]."""
    spots = []
    free = lambda m: not any(a < m.end() and m.start() < b for a, b, *_ in spots)
    month = lambda m: _month(m["m"])
    for m in _NTH.finditer(text):
        if begin := _on(month(m), 1, None, first):
            some = [d for n in range(monthrange(begin.year, begin.month)[1]) if (d := begin + timedelta(n)).weekday() == WEEK.index(m["w"][:3].lower())]
            spots.append((m.start(), m.end(), {some[{"1": 0, "f": 0, "2": 1, "s": 1, "3": 2, "t": 2, "4": 3, "l": -1}["4" if m["n"].lower() == "fourth" else m["n"][0].lower()]]}, False))
    for p in (_WRITTEN, _TURNED, _SHORT):
        for m in filter(free, p.finditer(text)):
            if not (on := _on(month(m), int(m["d"]), m["y"] or _year(text, m.end(), month(m)), first)):
                continue
            told = next((WEEK.index(w[:3].lower()) for w in (m["w"], m["w2"]) if w), None)
            week = re.search(r"\bweek of (?:\w+day,? )?$", text[:m.start()], re.I)
            spots.append((m.start(), m.end(), None if told not in (None, on.weekday()) else {on + timedelta(n) for n in range(7 if week else 1)}, False))
            at, day = m.end(), on
            while p is _WRITTEN and (n := _NEXT.match(text, at)):  # "Dec. 23rd and 30th", "December 24 - 26"
                if not day.day < int(n["d"]) <= monthrange(day.year, day.month)[1]:
                    break
                at, day = n.end(), day.replace(day=int(n["d"]))
                spots.append((n.start("d"), n.end(), {day}, False))
    for m in filter(free, _FEAST.finditer(text)):
        if m["new"] and _GREETED.search(text[:m.start()]):
            continue
        spots.append((m.start(), m.end(), {_on(*((12, 24) if m["eve"] else (12, 25) if m["day"] else (12, 31) if m["nye"] else (1, 1)), None, first)}, False))
    for m in filter(free, _MIDDLE.finditer(text)):
        if begin := _on(month(m), 15, None, first):
            spots.append((m.start(), m.end(), {begin}, False))
    for m in filter(free, _WHOLE.finditer(text)):
        if m["m"].lower() in ("jan", "april", "may", "june", "august") and not m["y"] and m.start() == m.start("m") and _SOMEBODY.match(text, m.end()):
            continue  # "Jan Zach Memorial Award", "April Smith"
        if (m["m"].lower() not in ("may", "march", "mar") or m["m"][0].isupper()) and (begin := _on(month(m), 1, m["y"], first)):
            spots.append((m.start("m"), m.end(), {begin + timedelta(n) for n in range(monthrange(begin.year, begin.month)[1])}, True))
    for m in filter(free, _THE.finditer(text)):
        if before := [max(on) for a, b, on, whole in spots if b <= m.start() and on and not whole]:
            last, day = max(before), int(m["d"])
            month = last.replace(day=1) if day > last.day else last.replace(day=1) + timedelta(31)
            if 0 < day <= monthrange(month.year, month.month)[1] and (month.replace(day=day) - last).days < 20:
                spots.append((m.start("d"), m.end(), {month.replace(day=day)}, False))
    return sorted(spots, key=lambda s: s[:2])


def marked(text, first):
    """The text with every day it names, or days that belong together, as one letter; and what these letters mean: {letter: set of days}."""
    text = _LISTED.sub("", text)
    out, days, at, last = "", {}, 0, None
    for a, b, on, whole in _spots(text, first):
        between, both = text[at:a], last and on and not whole
        begin = max(days[last[0]], default=None) if last and on else None
        if whole and begin and (to := re.fullmatch(rf"\s*(until|till?|through|thru)\s*(?:the end of\s*)?", between, re.I)) and 0 < (min(on) - begin).days < 60:
            days[last[0]] |= {begin + timedelta(n) for n in range(1, ((max(on) if to[1].lower().startswith("th") or "end" in between else min(on) - timedelta(1)) - begin).days + 1)}
            out, at, last = out + between, b, None  # "closed December 24 until February"
            continue
        begin = begin if both else None
        if begin and re.fullmatch(_TO, between, re.I) and 0 < (min(on) - begin).days < 100:
            until = re.search(r"until|\btill?\b", between, re.I)
            days[last[0]] |= {begin + timedelta(n) for n in range(1, (max(on) - begin).days + (not until))}
        elif begin and re.search(r"\bbetween\s*$", last[1], re.I) and re.fullmatch(r"\s*(?:and|&)\s*(?:the\s+)?", between, re.I) and 0 < (min(on) - begin).days < 100:
            days[last[0]] |= {begin + timedelta(n) for n in range(1, (max(on) - begin).days + 1)}
        elif begin and between.strip() and re.fullmatch(rf"{_AND}(?:on\s+|then\s+|again\s+)?", between, re.I) and not ("/" in between and _TIMED.match(text, b)):
            days[last[0]] |= on
        else:
            letter = chr(ord(MONTH if whole else DAY) + len(days))
            days[letter] = on or set()
            out, last = out + between + letter, None if whole else (letter, between)
        at = b
    return out + text[at:], days


_TIMED = re.compile(r"\s*\(\s*(?:open\s+)?\d{1,2}(?::\d\d)?\s*[ap]\.?m?\b", re.I)


def _entries(text, days):
    """A line that holds several days with what is on them, cut where the next day begins: "Fri, Dec 25 \u00b7 Closed New Year's Eve \u00b7 Thu, Dec 31 \u00b7 Dinner
    only", "Closed Christmas Day / New Year's Eve (11am-10pm)"."""
    text = re.sub(rf"(?<=\w)\s+(?=({_D})\W{{1,4}}({_D}))", lambda m: " | " if days[m[1]] and days[m[1]] == days[m[2]] else m[0], text)
    return re.sub(rf"\s+/\s+(?={_D})|(?<={_D})\s+/\s+(?=[A-Z])", " | ", text)


def _clauses(text):
    """A line cut where one thing ends and the next begins: "closed until the 4th, coming back on the 5th" says two things."""
    parts = [x for x in re.split(r"(?<=[.!?;])\s+|\s*[|\u2022\u00b7;*\u2600-\u27bf\U0001f300-\U0001faff]+\ufe0f?\s*|\s+(?=but\b)|\s+(?=\()|(?<=\)),\s+", text) if x and x.strip()]
    bare = lambda x: not re.sub(rf"{_DM}|\b(?:on|the|and|at)\b|[\W\d]|\b[ap]\.?m\b", "", x, flags=re.I) and re.search(_DM, x)
    says = lambda x: any(p.search(x) for p in (NONE, CLOSED, BREAK, CANCELLED, BACK, START))
    k = 0
    while k < len(parts) - 1:  # "Join us next Monday night! Monday, January 4", "December 30 | no class"
        a, b = parts[k:k + 2]
        if bare(b) and says(a) and not re.search(_DM, a) or bare(a) and says(b) and not re.search(_DM, b):
            parts[k:k + 2] = [f"{a} {b}"]
        k += 1
    for part in parts:
        cut = {m.start() for m in BACK.finditer(part) if re.search(_DM, part[:m.start()]) and re.search(_DM, part[m.start():])}
        each = [m.start() for m in re.finditer(_DM, part)]
        if len(each) > 1 and all(_STATE.match(part, at) for at in each) and all(_STATED.search(part[:m.start()]) for m in re.finditer(rf"\b(?:closed|open)\s*:?\s*(?:on\s+)?(?={_DM})", part, re.I)):  # "Christmas Eve: closed, New Year's Eve: 11am - 6pm, New Year's Day: closed"
            cut |= set(each)
        elif OPEN.search(part) and CLOSED.search(part) and each:  # "open December 26 to 30, closed on the 31st"
            states = sorted(m.start() for p in (OPEN, CLOSED) for m in p.finditer(part))
            turned = lambda at: next((m.start() for m in [*OPEN.finditer(part), *CLOSED.finditer(part)] if m.start() > states[0] and re.fullmatch(r"\W*(?:on\s+)?", part[m.end():at]) and not re.search(rf"{_DM}\W*(?:is |are |we're )?$", part[:m.start()])), at)
            cut |= set(states[1:]) if not re.search(_DM, part[:states[0]]) else {turned(m.start()) for m in re.finditer(_DM, part) if any(x < m.start() for x in states)}
        for a, b in zip([0, *sorted(cut)], [*sorted(cut), len(part)]):
            if part[a:b].strip():
                yield part[a:b]


def _meant(text):
    """Of which night a sentence speaks: its words, without days and reasons."""
    text = re.sub(r"^\W*(?:due to|because of|in observance of|out of|with|after|as|since)\b[^,]*,", " ", re.sub(r"\([^)]*\)", " ", text), flags=re.I)
    return frozenset(words(re.sub(_DM, " ", REASON.sub(" ", text))))


def _stranger(text, house):
    """Whether "the Prayer Room is closed" names somebody else than the house whose page this is. house: the page's address and title."""
    who = {w for w in words(re.sub(_DM, " ", text)) if not re.fullmatch(_NAMELESS, w)}
    flat, first = re.sub(r"[^a-z0-9]", "", house.lower()), " ".join("".join(w[0] for w in re.findall(r"[a-z0-9]+", house.lower()) if w not in small) for small in ((), ("of", "the", "and", "for", "at", "in", "a")))
    return bool(who) and not any(w in flat or len(w) < 6 and w in first for w in who) and "".join(w[0] for w in re.findall(r"[a-z0-9]+", text.lower()))[:6] not in flat


# Words before "closed" that name nobody.
_NAMELESS = re.compile(rf"{_M}|{_W}|{WE.pattern}|tasting|room|restaurant|cafe|kitchen|shop|store|office|facilit(?:y|ie)|location|temporarily|officially|early|please|note|update|attention|announcement|therefore|however|sadly|regretfully|now|happy|merry|annual|major|week|staff|vacation|public|door|also|both|regular|special|event|dance|art|music|due|weather|jan|dec|feb|thur|tue|wed", re.I)


# The end of a name before "No": "Popcaan No Borders, December 28" is on. But "there is no", "we have no" and "sorry, no".
_NAMED = re.compile(r"(?<![,;:!?.(/|&\u2013\u2014-])\s(?!(?:is|are|be|was|has|have|with|note|sorry|so|and|but|or|please|also|therefore|still|currently|there|then|now|today|tonight|to|has|had|make|made|absolutely|holiday|holidays)\b)[A-Z][\w'&]+\s+$|^(?!(?:Sorry|Note|Reminder|There|We|Please|And|But|Also|Holiday|Holidays|Today|Tonight)\b)[A-Z][\w'&]+\s+$")


def _out(part, marks, days, ahead):
    """The evenings that "closed", "no class" or "cancelled" with these days takes out, and whether it says until when."""
    named = set().union(*(days[m] for m in marks))
    on = {WEEK.index(w[:3].lower()) for w in re.findall(rf"\b{_W}", re.sub(_DM, " ", part), re.I)}
    a = re.search(rf"\b(until|till?|through|thru)\s+(?:on\s+|the\s+)?({_DM})", part, re.I)
    if a and len(marks) == 1:  # "closed until January 5", "no classes through the 3rd", "closed Mondays & Tuesdays through December 15"
        last = max(days[a[2]]) if a[1].lower().startswith("th") else min(days[a[2]]) - timedelta(1)
        return {d for d in ahead if d <= last and (not on or d.weekday() in on)}, True
    if len(named) == 1 and (a := re.search(rf"\b(starting|beginning|from|as of|after|since)\s+(?:on\s+)?{_D}", part, re.I)):
        return {d for d in ahead if d > min(named) or d in named and a[1].lower() != "after"}, False
    return {d for d in named if d.weekday() in on} if on and any(m >= MONTH for m in marks) else named, True  # "closed Mondays in January"


def read(said, k, first, last, house=""):
    """The absences that one line tells of. house: the page's address, which shows whose page it is."""
    if len(said) > 700 or EMPTY.search(said) or re.fullmatch(r"\s*[^\s_-]+[_-]\S+[_-]\S+\s*", said):  # "closed-for-maintenance-01-dec" is the name of a picture
        return
    text, days = marked(said.replace("\u2019", "'"), first)
    text = _entries(text, days)
    ahead = {first + timedelta(n) for n in range((last - first).days + 1)}
    if not days and (m := _WEEKLY.fullmatch(text)):
        on = {WEEK.index(w[:3].lower()) for w in re.findall(rf"\b{_W}", m[1], re.I)}
        yield Absence(k, frozenset(d for d in ahead if d.weekday() in on), "near", frozenset(), False, True, "off", said)  # "Tuesday, December 29", and below it "Closed Tuesdays"
        return
    if not days and not ENDLESS.search(text) and not PAUSED.search(text):
        return
    before, subject, since, last = None, "", None, None  # before: whose the last sentence was; subject: what it was about; since: the first day of that absence, last: the last one, where it says from when to when
    parts = list(_clauses(text))
    for n, part in enumerate(parts):
        marks, earlier, subject = re.findall(_DM, part), subject, part
        if marks and not any(days[m] for m in marks):
            continue  # its weekday is another year's
        if not marks and (m := PAUSED.search(part)) and not ENDLESS.search(part):
            if not days and not ASIDE.search(part) and not SIGNUP.search(part):
                about = frozenset(w for w in _meant(part[:m.start()]) if not WE.fullmatch(w))
                yield Absence(k, frozenset(ahead), "words" if about else "house" if WE.search(part[:m.start()]) else "near", about, False, not PERHAPS.search(part) and "closed" not in m[0].lower(), "off", said)
            continue
        none, closed, off, cancelled = NONE.search(part), CLOSED.search(part), BREAK.search(part), CANCELLED.search(part) or EXCEPT.search(part)
        back, start = BACK.search(part), START.search(part)
        other = OTHER.search(part)  # "the library is closed": another house, unless this page is its own
        sure = not (PERHAPS.search(part) or other and other[0].lower()[:6] not in house or re.search(rf"{_DM}\s*[\[(]?(?:\u2026|\.\.\.)", part))
        many, about = bool(MANY.search(part)), _meant(part)
        later = back and marks and not re.search(_DM, part[:back.start()])  # "taking a break and will be back January 6"
        how = "off" if (none or closed or off or cancelled) and not later else "back" if back else "start"
        if (none or closed or off or cancelled) and not later:
            if not marks and not ENDLESS.search(part) or not none and ASIDE.search(part):
                continue
            if off and not (none or closed or cancelled) and _STAYS.search(part):
                continue  # "For Winter Break, the Museum is open Monday & Tuesday, December 28 & 29"
            if cancelled and not (none or closed or off or CANCELLED.search(part)) and _GRATIS.search(f"{earlier} {part}"):
                continue  # "Admission is free on Mondays (excluding December 28)"
            at = min(p.start() for p in (none, closed, off, cancelled) if p)
            if rest := [m for m in marks if part.index(m) > at or len(days[m]) < 11]:
                marks = rest  # "November 27 \u2013 December 31, closed Mondays through December 15": the first two are the season
            out, ends = (ahead, True) if not marks else _out(part, marks, days, ahead)
            if none:
                x = re.match(rf"(?:(?!{_DM})[^,;:(!?])*", part[none.end():])[0]
                about = _meant(x)
                if re.match(r"\s*(?:more|further|other|additional)\b", x) and re.search(r"\bthis (?:week|month|year)\b|\bto(?:day|night)\b", x, re.I):
                    continue  # "No more events this month", below the last one
                if WITHOUT.match(x) or ASIDE.search(x) or not about & (GENERAL | ANYTHING) and _NAMED.search(re.sub(_DM, ",", part[:none.start()])):
                    continue
            if off and not (none or closed or cancelled) and not off[0].lower().endswith("off") and re.match(_FEASTS, off[0], re.I) and not re.search(r"\b(?:on|for|a|our|the)\s+$", part[:off.start()], re.I):
                if about or OPEN.search(part):
                    continue  # "Winter Break Camp, December 28 to 30"
                about, many = frozenset({"class"}), True
            above = re.split(r"[.!?]\s", " ".join(parts[:n]))[-1]
            if part.lstrip().startswith("(") and closed and not none and not CLOSED.search(above) and (named := _meant(above)):
                whose, about = "words", named  # "Heroes Night (dark December 19 to January 4)"
            else:
                whose = "house" if closed and not cancelled and not none else "words" if about else "house" if WE.search(part) or off and re.match(_FEASTS, off[0], re.I) else "near"
                sure = sure and not (whose == "house" and closed and _stranger(part[:closed.start()], house))
            if closed and not none and (m := _ONLY.match(part, closed.end())):  # "closed for classes", and the party is on
                whose, about = "words", words(m[1])
            sure = sure and not (closed and _PARTLY.match(part, closed.end()))
            before = whose, about = whose, about if whose == "words" else frozenset()
            since = min(out) if marks and out else None
            last = max(out) if since and (re.search(rf"{_DM}{_TO}{_DM}", part) or any(len(days[m]) > 2 for m in marks)) else None
            sure = sure and (ends or bool(ENDLESS.search(part))) and not (closed and (_HOURS.search(part[closed.end():]) or OPEN.search(part)))
        elif marks and LASTLY.search(part):
            day = min(set().union(*(days[m] for m in marks)))
            out, whose = {d for d in ahead if day < d <= date(day.year, 12, 31)}, "words" if about else "near"
        elif marks and (back or start):
            m = back or start
            if back and m[0].lower().endswith("back") and not re.search(_DM, part[m.end():]) and not re.match(rf"\W*(?:on|from|starting|beginning|as of)?\s*{_DM}(?!')", part, re.I):
                continue  # "the New Year's Early Bird Social Hour is back!"
            after = re.search(_DM, part[m.end():]) or re.search(_DM, part)
            between = re.sub(r"\b(?:starting |beginning )?at \d{1,2}(?::\d\d)?\s*[ap]\.?m\b\.?", "", part[m.end():m.end() + after.start()], flags=re.I)
            at_once = after.start() > 0 and re.fullmatch(r"(?:(?!\bat\b)[^\d$]){0,40}", between)  # "resumes at 9 on December 30" is about an hour
            if not days[after[0]] or ASIDE.search(f"{earlier} {part}" if not about else part) or not back and (not at_once or re.search(r"\b(?:shows?|events?|performances?)\W+(?:start|begin)", part, re.I)):
                continue
            day = min(days[after[0]])
            out, sure = {d for d in ahead if d < day and (not back or since is None or d >= since)}, sure and bool(at_once or not re.search(_DM, part[m.end():]))
            if back and not about and not before and not part[:back.start()].strip() and earlier[-1:] == " " and not any(p.search(earlier) for p in (WE, CLOSED, BREAK, CANCELLED, _EVERY)):
                about = _meant(earlier)  # "Coming in January: Figure Study ", and cut off from it "returns January 6"
            about = frozenset() if about <= ANYTHING else about  # "back open for regular service"
            if not about and before:  # "No trivia on the 31st, but we'll be back January 7"
                whose, about = before
            elif back:
                opens = "open" in back[0].lower() and _OURS.fullmatch(part[:back.start()])  # "We will reopen on January 2"
                whose = "house" if closed and not none and not cancelled or opens else "words" if about else "house" if off or WE.search(part) else "near"
                sure = sure and not (closed and _stranger(part[:closed.start()], house))
            else:
                if about & GENERAL and not about & KINDS[0][0]:
                    continue  # "the comedy show starts January 9" is one show
                whose, sure = "words" if about else "near", sure and not re.search(r"\bnew\b", part, re.I) and (bool(about) or len(part.split()) < 9 and not OPEN.search(part))
            if not back and after[0] < MONTH and not re.search(r"\bweek of\b", part, re.I):  # "starts January 11" says it of Mondays, "starts January 4, 5 and 6" of three days
                out = {d for d in out if any(d.weekday() == x.weekday() and d < x for x in days[after[0]])}
                if whose == "near" and len({x.weekday() for x in days[after[0]]}) > 2:
                    whose, about, many = "words", frozenset({"class"}), True
            if (day - first).days > (75 if back else 45):
                continue
            if back and last and last < day - timedelta(4):  # "CLOSED from 12/25-1/1 and will REOPEN on 1/12": what of the days between?
                if between_ := frozenset(d for d in out & ahead if d > last):
                    yield Absence(k, between_, whose, about, many, False, how, said)
                out = {d for d in out if d <= last}
            if not back and (whole := [m for m in re.findall(_DM, part[:m.start()]) if m >= MONTH]):
                out &= set().union(*(days[m] for m in whole))
        else:
            continue
        if out & ahead:
            yield Absence(k, frozenset(out & ahead), whose, about, many, sure, how, said)


_ONLY = re.compile(r"\s+(?:to|for) (?:all |our |regular |group |weekly |dance |any )*(class(?:es)?|lessons?|trivia|bingo|karaoke|comedy|open mic|live music)\b", re.I)
_PARTLY = re.compile(r"\s+(?:to|for) (?:the |our |all )*(?:dine|dining|walk-?ins?|lunch|brunch|breakfast|(?:regular|normal|usual|general|ordinary) (?!class|lesson)\w+)", re.I)  # and may be open for a party
_HOURS = re.compile(rf"{_DM}\W{{0,3}}(?:(?:from|open)\s+)?(?:noon|\d{{1,2}}(?::\d\d)?\s*(?:[ap]\.?m\b)?)\s*(?:-|\u2013|\u2014|\bto\b)\s*(?:midnight|close|late|\d{{1,2}}(?::\d\d)?\s*[ap]\.?m\b)", re.I)  # a day with hours of its own
_STATE = re.compile(rf"{_DM}\W{{0,4}}(?:(?:we are|we're|we will be|is|are|will be)\s+)?(?:closed|open|normal|regular|noon|\d{{1,2}}(?::\d\d)?\s*(?:[ap]\.?m\b\.?)?\s*(?:-|\u2013|\u2014|\bto\b))", re.I)  # a day, and right behind it what it is like
_STATED = re.compile(rf"{_DM}\W{{0,4}}(?:(?:we are|we're|we will be|is|are|will be)\s+)?$", re.I)
_STAYS = re.compile(r"\b(?:is|are|be|stays?|staying|remains?|remaining|we're) open\b", re.I)
_GRATIS = re.compile(r"\b(?:admission|entry|parking|tickets?) (?:is|are) (?:free|half|discounted)|\bfree (?:admission|entry|parking)\b|\bdiscount", re.I)
_WEEKLY = re.compile(rf"\W*(?:we(?:'re| are) )?closed (?:on |every )?({_W}(?:\s*(?:,|&|and)\s*{_W})*)\W*", re.I)
_OURS = re.compile(rf"\W*(?:(?:and|then|but|the|our)\s+)*(?:{WE.pattern})\W*(?:(?:will|shall|are|is|be|plan to|'ll)\W*)*", re.I)
_HINT = re.compile(r"\b(?:no|not|won't|isn't|aren't|don't|doesn't|closed|closure|dark|break|recess|hiatus|vacation|pause[d]?|hold|off|cancel\w*|postponed|suspended|skip\w*|except\w*|exclud\w*|return\w*|resum\w*|re-?(?:open|start|conven|commenc)\w*|back|again|start\w*|begin\w*|kick\w*|commenc\w*|first|next|last|further notice|time being|indefinitely)\b", re.I)


def _bare(text, first):
    """Whether a line holds nothing but days."""
    text, days = marked(text, first) if len(text) < 60 and re.search(r"\d", text) else (text, {})
    return bool(days) and not re.sub(rf"{_DM}|\b(?:on|for|and|the|of|{_W})\b|\W", "", text, flags=re.I)


def told(said, first, last, house=""):
    """Everything on a page that takes evenings out of it, line by line."""
    out = []
    for k, x in enumerate(said):
        x = x.replace("\u2019", "'")
        if not _HINT.search(x) or _STATUS.fullmatch(x) and len(_states(said[max(k - 1, 0):k + 2])) > 1:
            continue
        if re.match(r"[a-z]", x) and BACK.search(x):  # "Regular", "hours", "will resume on Monday, January 4", in three lines
            for y in reversed(said[max(0, k - 3):k]):
                if len(y) > 40 or re.search(r"[.!?:]\W*$", y):
                    break
                x = f"{y} {x}"
        if len(x) < 60 and not marked(x, first)[1]:  # "December 24", and below it "Closed"
            off = any(p.search(x) for p in (NONE, CLOSED, BREAK, CANCELLED))
            if off and x.rstrip().endswith(":"):
                x = " and ".join([x, *takewhile(lambda y: _bare(y, first), said[k + 1:k + 9])]).replace(": and ", ": ")
            elif off and k and _bare(said[k - 1], first):
                x = f"{said[k - 1]} {x}"
            elif (off or len(x) < 30 and (BACK.search(x) or START.search(x))) and k + 1 < len(said) and _bare(said[k + 1], first):
                x = f"{x} {said[k + 1]}"
        if re.search(rf"\b{_M}$", x, re.I) and x.endswith(".") and k + 1 < len(said) and re.match(r"\d", said[k + 1]):
            x = f"{x} {said[k + 1]}"  # "on Thursday, Jan." and "7", taken for two sentences
        for a in read(x, k, first, last, house):
            out.append(replace(a, days=_that_night(a.days, said[max(k - 6, 0):k], first)) if a.how == "back" and a.whose != "words" else a)
    return [a for a in out if a.days]


def _that_night(days, above, first):
    """The evenings until a house is back, where the lines above say when it closes. After "closed December 24 and 25 and December 31 to January 4", "back
    January 5" is said of the last of them; and "closed Thursday, December 24", "back again on Thursday, December 31" of the Thursdays."""
    above = [x for x in above if not BACK.search(x)]
    n = next((n for n, x in enumerate(above) if CLOSED.search(x) or NONE.search(x)), None)
    shut = sorted(d for x in above[n:] for d in set().union(*marked(x, first)[1].values())) if n is not None else []
    if not shut:
        return days
    begin, back = shut[-1], max(days) + timedelta(1)
    while begin - timedelta(1) in shut:
        begin -= timedelta(1)
    week = {d.weekday() for d in shut} == {back.weekday()} and (back - shut[-1]).days > 6
    return frozenset(d for d in days if d >= begin and (not week or d.weekday() == back.weekday()))


def _states(said):
    """The different labels among some lines. Where "Sold out", "Canceled" and "Postponed" stand together, the page shows none of them to anybody."""
    return {m[1].lower() for x in said if (m := _STATUS.fullmatch(x))}


def denies(said, name, day, first, last, house=""):
    """Whether the lines around an evening say that it is off: "No ZinggFlower on Monday, December 28" holds a day, an hour above it and a name, and is none."""
    if any(p.search(name) for p in (NONE, CLOSED, BREAK, CANCELLED)):
        return False  # "No Scrubs: 90s Night"
    if len(_states(said)) > 1:
        said = [x for x in said if not _STATUS.fullmatch(x)]
    weekly = any(_EVERY.search(x) for x in said)  # "Every Thursday. Returns in January!"; else an evening with a date knows better than "next session: February 6"
    means = lambda x: x.sure and (x.how == "off" and not _TICKETED.search(x.said) or x.how == "back" and weekly) and (x.whose != "words" or speaks_of(x, name) is not False)
    return any(day in x.days and means(x) for x in told(said, first, last, house)) or len(said) < 12 and any(_LABEL.fullmatch(x) for x in said)


def takes(away, name, day, looked_up=False):
    """Whether the house's own pages take this evening out of a week that somebody wrote down by hand. away: [(page, absence)]. looked_up: whether that
    somebody named the very day; then only a line about this night counts for more."""
    said = [(at, x, True if x.whose == "house" else x.whose == "words" and speaks_of(x, name)) for at, x in away if day in x.days]
    said = [(at, x, yes and (x.sure or None)) for at, x, yes in said if yes is not False and not (looked_up and not names(x, name))]
    for at, x, yes in said:
        taken[at, name, day] = bool(yes), x.said
    return any(yes for *_, yes in said)


_STATUS = re.compile(r"\W*(?:event |show )?(sold|cancel|postpone|reschedule|members)(?:[ -]?out|[l ]?ed|d| only)?\W*", re.I)
_EVERY = re.compile(rf"\b(?:every|each)\s+(?:week|{_W})|\bweekly\b|\b(?:mon|tues|wednes|thurs|fri|satur|sun)days\b", re.I)
_TICKETED = re.compile(r"\b(?:closed (?:to|for) (?:the |our )?(?:public|regular|normal|usual)\b.*\b(?:ticket\w*|guests?)|open (?:only|exclusively) (?:to|for))\b", re.I)  # "closed for regular service and open for ticketed guests"
THIS_OFF = re.compile(r"\W*(?:this|tonight['\u2019]s) (?:date|night|event|show|evening|game|edition|class|concert|session|performance|meetup|occurrence) (?:has been|is|was) (?:cancel+ed|postponed|called off)\b", re.I)
_SOLE = r"\W*(?:(?:this |tonight's )?(?:event|show|class|concert|session|performance)?\s*(?:has been |have been |is |was )?)(?:cancel+ed|postponed)\b[^.]{0,50}\W*"
LABEL = re.compile(_SOLE, re.I)  # "Cancelled" in a line of its own
_LABEL = re.compile(rf"{_SOLE}|[^.]{{0,60}}[:(\u2013\u2014-]\s*(?:cancel+ed|postponed)\W*", re.I)


def names(absence, name):
    """Whether a sentence calls a night by a word of its own: "No ZinggFlower". "Bumper Cars on Ice will return to the park" doesn't mean the park's rink."""
    said = absence.words - GENERAL - ANYTHING
    return 2 * len(said & words(name)) >= len(said) > 0


def speaks_of(absence, name, near=""):
    """Whether a sentence that names something means this night or its kind: True, False, or None where it only could."""
    own, about = words(name), absence.words
    if names(absence, name):
        return True
    if absence.how != "off" and "lesson" in own and not (own | words(near)) & (KINDS[0][1] - {"lesson"}) and "lesson" not in about and about & KINDS[0][0]:
        return None  # "classes start the week of January 4", and a lesson before Saturday's dance
    rest, kinds = about - GENERAL - ANYTHING, [b for a, b in KINDS if about & a]
    told = any(own & b for _, b in KINDS)  # whether the name says itself what it is; then what stands around it can't make it something else
    fits = [bool(own & b) or (None if told else bool(words(near) & b)) for b in kinds]
    if rest:  # another night with a name of its own, or a word that says nothing
        return None if any(fits) and len(rest) < 3 else False
    return all(fits) or (None if any(f is not False for f in fits) and words(near) & set().union(*kinds) else False)
