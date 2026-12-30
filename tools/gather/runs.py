"""Shows that run for several evenings, or twice in one: calendars of theatres, orchestras and clubs name them once, with the first evening or
with a range of days, while the show's own page lists every performance. What such a page lists counts only where it also has the evening we know,
at the very hour we know."""
import re
from collections import Counter
from datetime import date

from . import plainly as p

# what may stand between two performances of one list: days, prices, buttons
_BETWEEN = re.compile(r"""\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|dec(?:ember)?|(?:mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:day)?|a\.?m|p\.?m|noon|midnight|at|and|to|the|th|st|nd|rd
    |buy|get|find|book|join|select|choose|reserved?|purchase|order|register|rsvp|view|more|info(?:rmation)?|details?|ticket\ link|online|here|add|calendar|cal|on|sale|now|from|or|date|time
    |tickets?|tix|sold|out|cancel+ed|postponed|available|availability|limited|low|few|left|selling|fast|wait\ ?list(?:ed)?|seats?|seating|premium|vip|mastercard|general|admission|all|ages|free|fee|plus|each|per|person|adults?|students?|seniors?|members?|price[sd]?
    |doors?|shows?|open(?:ing|s)?|starts?|begins?|early|late|matinees?|performances?|event|evening|night|previews?|closing|talk-?back|e[sd]?t|c[sd]?t|m[sd]?t|p[sd]?t)\b|[\d\W_]+""", re.I | re.X)
_CLOSE = re.compile(r"\b(?:until|till?|by|before|deadline|through|thru|to|ends?|end(?:ing)?(?: (?:time|date))?|closes?|closed|sales? (?:ends?|starts?|begins?)|on sale|presale|pre-sale|registration|register by|posted|published|updated|earlier event|later event|created)\b\W*$|[\d\w.]\s*[-\u2013\u2014]\s*$", re.I)
_OVER = re.compile(r"\b(?:until|till?|closes?|ends?|end(?:ing)?(?: time)?|finish(?:es)?)\W*$", re.I)
_DOORS = re.compile(r"\b(?:doors?|gates?|lots?|lobby|box office|check-?in|boarding|happy hour|dinner|seating|reception|pre-?show|workshop|lesson)\b[^\d]{0,14}$"
                    r"|\b(?:vip|ga|general admission|bar|kitchen)\b[^\d|]{0,24}\b(?:from|at|entry|access|opens?)\W*$|\bopen(?:s|ing)? from\W*$"
                    r"|\b(?:dancing|dance|trivia|bingo|auction|main card|countdown|toast|after-?party|meet (?:and|&) greet)\b(?: (?:begins?|starts?|is|at|approximately|around|about))*\W{0,3}$", re.I)  # a part of the evening
_OPENS = re.compile(r"\b(?:doors?|gates?|bar|kitchen) opens?\W*$", re.I)
_DOORS_BEHIND = re.compile(r"^\W{0,3}(?:doors?|gates?)\b(?!\W*(?:open)?\W*\d)", re.I)
_GONE = re.compile(r"\b(?:sold[ -]?out|cancel+ed|postponed|wait[ -]?list(?:ed)?)\b", re.I)
_WEEKDAY = re.compile(r"\b(mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:days?)?\b\.?(?:\s*(?:-|\u2013|\u2014|to|through|thru)\s*(mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:days?)?\b)?", re.I)
_LIST = re.compile(r"[\s,]*(?:and|&|\+|,)?[\s,]*", re.I)
_DASH = re.compile(r"\s*(?:-|\u2013|\u2014|to|through|thru)\s*", re.I)
_SPAN_ON = re.compile(r"\s*(?:-|\u2013|\u2014|to|until|till?)\s*(\d{1,2})(?::(\d\d))?\s*[ap]\.?m", re.I)
_HOUR_BEHIND = re.compile(r"\s*(?:-|\u2013|\u2014|to|until|till?)\s*\d{1,2}(?::\d\d)?\s*[ap]\.?m", re.I)
# a course is one thing on several evenings, and nobody joins it on the third
COURSE = re.compile(r"\b(?:(?<!theatre )(?<!theater )(?<!concert )(?<!music )(?<!jazz )(?<!comedy )(?<!speaker )(?<!lecture )(?<!performance )series|course|class(?:es)?|workshop|intensive|bootcamp|retreat|lessons?|certification|beginn(?:er|ing)s?|intermediate|level \w+|semester|cohort|\d+[- ](?:night|week|day|part|session)s?|part (?:\d|[ivx]+)\b|weekend pass)", re.I)

# nobody starts these twice in one evening: a later hour on the page is the end
ONCE = re.compile(r"\b(?:karaoke|trivia|quiz|open mic|jam session|(?:farmers?|night|flea|art|makers?|street|holiday) market|\w+ market$|mixer|happy hour|run club|pub run|watch party|meet-?up|book club|game night)\b", re.I)
_AND = re.compile(r"\s*(?:&|\+|and)\s*", re.I)
_BUY = re.compile(r"\b(?:tickets?|buy|find|book|reserve|rsvp|register|on sale|sold out)\b", re.I)

APART = 75  # minutes between the beginnings of two shows
LONGEST = 330  # minutes: what lasts longer are opening hours


def _an_hour(line, at, d, before):
    """Whether the number behind a day opens a span of hours: "February 5, 6-8 PM", but not "January 8, 9 - 7:30 PM"."""
    m = _SPAN_ON.match(line, at) if d <= 12 else None
    return bool(m) and 0 < (int(m[1]) + int(m[2] or 0) / 60 - d) % 12 <= (4 if d == before + 1 else 8)


def _behind(line, m, on):
    """The days that a line adds to one: "January 8, 9 & 10", "Dec 30-31". Gives (days, whether they are only the two ends of a range, where they stop)."""
    days, at, month = [on], m.end(), on.month
    if m.re is p.DAYS[3]:
        return days, False, at
    if m.groupdict().get("w2") and p._AND_ON.match(line, own := max(m.end(g) for g in "dmy" if m.groupdict().get(g))):
        at = own  # "Wed, Jan 13, 2027 - Thu, Jan 14, 2027": the Thursday is the next day's
    while len(days) < 12 and (n := (p._AND_TO if m["m"].isdigit() else p._AND_ON).match(line, at)):
        if said := n["m"] or n.groupdict().get("m2"):
            month = int(said) if said.isdigit() else p.MONTH[said.lower().rstrip(".")]
        try:
            then = date(on.year + (month < on.month), month, int(n["d"]))
        except (ValueError, KeyError):
            break
        if then <= days[-1] or not n["m"] and not n.groupdict().get("m2") and _an_hour(line, n.end(), int(n["d"]), days[-1].day):
            break
        if re.search(r"[-\u2013\u2014]|to|th|til", n["by"], re.I):
            if len(days) > 1 or _HOUR_BEHIND.match(line, at):
                break
            return [on, then], True, n.end()
        days.append(then)
        at = n.end()
    return days, False, at


def _signs(said, first):
    """The days and the hours of a page in their order: (its text, [(where it begins, where it ends, "D" or "H", days or start, whether a range or end)])."""
    out, at = [], 0
    for line in said:
        taken = []
        free = lambda m: not any(a < m.end() and m.start() < b for a, b in taken)
        for pattern in p.DAYS if len(line) < 400 else ():
            for m in pattern.finditer(line):
                on, proof = p.day_of(m, first) if free(m) else (None, 0)
                if on is None or proof < 0:
                    continue
                days, ends, stop = _behind(line, m, on)
                taken.append((m.start(), stop))
                out.append((at + m.start(), at + stop, "D", days, ends))
                if m.groupdict().get("at"):
                    h, n = map(int, m["at"].split(":"))
                    if h + n:
                        out.append((at + m.end() - 1, at + m.end(), "H", h * 60 + n, None))
        for pattern in (p.SPAN, p.HOUR) if len(line) < 400 else ():
            for m in pattern.finditer(line):
                start, end = p.hours_of(m[0]) if free(m) else (None, None)
                if start is not None and (end or start % 1440):
                    taken.append(m.span())
                    out.append((at + m.start(), at + m.end(), "H", start, end))
        at += len(line) + 3
    return " | ".join(said), sorted(out, key=lambda t: t[:2])


def _together(text, signs):
    """Days that stand beside each other as one: "Wednesday, January 6 and Thursday, January 7", "Thu, Jan 14 - Sat, Jan 16". Where several stand in a row
    without any hour ("P"), nobody knows which one the next hour belongs to. "7:30 PM - 9:30 PM" becomes one hour with an end."""
    put, out = [], []
    for a, b, kind, days, ends in signs:
        before = put[-1] if put else None
        between = text[before[1]:a] if before else ""
        empty = not re.search(r"[^\W_]", between)
        if kind == "D" and before and before[2] == "D":
            if not before[4] and not ends and days[0] > before[3][-1] and "|" not in between:
                if _DASH.fullmatch(between) and len(before[3]) == len(days) == 1:
                    put[-1] = before[0], b, "D", before[3] + days, True
                    continue
                if _LIST.fullmatch(between):
                    put[-1] = before[0], b, "D", before[3] + days, False
                    continue
            if empty and days != before[3] and not before[4]:
                put[-1] = *before[:2], "P", *before[3:]
                kind = "P"
        elif kind == "D" and before and before[2] == "P" and empty:
            kind = "P"
        put.append((a, b, kind, days, ends))
    for a, b, kind, x, y in put:
        if kind == "H" and len(out) > 2 and [t[2] for t in out[-3:]] == ["D", "H", "D"] and out[-1][3] == out[-3][3] and out[-2][4] is None and 0 < (x - out[-2][3]) % 1440 <= LONGEST:
            between = text[out[-2][1]:out[-1][0]], text[out[-1][1]:a]
            if not re.search(r"[^\W_]", "".join(between)) and ("|" not in "".join(between) + text[out[-1][0]:out[-1][1]] and "&" not in between[0] or re.search(r"[-\u2013\u2014]", between[0]) or re.match(r"\W*(?:America|US)/[A-Z]", text[b:b + 14])):
                del out[-1]  # "01/26/2027 08:00 PM 01/26/2027 11:00 PM"
                out[-1] = out[-1][0], b, "H", out[-1][3], out[-1][3] + (x - out[-1][3]) % 1440
                continue
        if kind == "H" and out and out[-1][2] == "H" and out[-1][4] is None and (p._TILL.fullmatch(text[out[-1][1]:a]) or x == 1439 or text[out[-1][1]:a].strip() in ("", "//") and 0 < (x - out[-1][3]) % 1440 <= LONGEST):
            out[-1] = *out[-1][:1], b, "H", out[-1][3], x + 1440 * (x <= out[-1][3])
        else:
            out.append((a, b, kind, x, y))
    return out


def _paired(text, signs):
    """"Sat Jan 16 | Sun Jan 17 | Time | 7:30 PM | Tickets | Time | 2:00 PM | Tickets": first every day, then as many hours, each after the same words."""
    out, n = [], 0
    while n < len(signs):
        k = n
        while k < len(signs) and signs[k][2] == "P" and len(signs[k][3]) == 1:
            k += 1
        many, hours = k - n, []
        while k < len(signs) and signs[k][2] == "H" and len(hours) <= many:
            hours.append(signs[k])
            k += 1
        lead = {text[max(0, h[0] - 8):h[0]] for h in hours}
        if 1 < many == len(hours) and len(lead) == 1:
            out += [(a, b, days[0], x, y, False) for (a, b, _, days, _), (_, _, _, x, y) in zip(signs[n:n + many], hours)]
        n = max(k, n + 1)
    return out


def _weekdays(words):
    """"Thursday - Saturday at", "on Sundays": the weekdays that some words name, as numbers."""
    out, number = set(), lambda name: "mtwtfss".index(name[0].lower()) if name[0] in "mwfMWF" else {"tu": 1, "th": 3, "sa": 5, "su": 6}[name[:2].lower()]
    for m in _WEEKDAY.finditer(words):
        a, b = number(m[1]), number(m[2] or m[1])
        out |= {(a + n) % 7 for n in range((b - a) % 7 + 1)}
    return out


def shown(said, first):
    """Every performance that the lines of a page name: (their text, [(where it begins, where it ends, day, start, end, whether it is sold out or off)])."""
    text, signs = _signs(said, first)
    signs, out, now = _together(text, signs), [], None
    for (a, b, kind, x, y), (next_, *_) in zip(signs, signs[1:] + [(len(text),)]):
        before = text[max(0, a - 40):a]
        if kind != "H":
            now = None if kind == "P" else {"days": x, "range": y, "over": bool(_CLOSE.search(before) or _OPENS.search(before)), "at": a, "last": b, "said": b}
            continue
        if now is None:
            continue
        words = _BETWEEN.sub("", text[now["last"]:a])
        if len(words) > 24 or len(words) > 9 and "|" in text[now["last"]:a]:
            continue
        behind = re.match(r"[^|\d]*", text[b:min(b + 60, next_)])[0]
        week = _weekdays(text[now["said"]:a])  # "Thursday - Saturday at 7:30PM"
        now["said"] = b
        if not week and (week := _weekdays(behind)):
            now["said"] += len(behind)  # "2:30 PM on Sundays"
        now["last"] = b
        if x < 360:
            now["over"] = True  # "Friday, January 1, 2027 | 2:00 AM": there it ends
        if now["over"] or _DOORS.search(before) or _DOORS_BEHIND.search(text[b:b + 30]) or _OVER.search(before):
            continue
        days = now["days"]
        if now["range"] and not (y and y <= 1440 and (days[-1] - days[0]).days < 4):
            days = days[:1]  # "Jan 1 - Jan 2, 9 PM - 2 AM" is one night
        out += [(now["at"], b, on, x, y, False) for on in days if not week or on.weekday() in week]
    out = sorted(out + _paired(text, signs), key=lambda s: s[:2])
    for n, s in enumerate(out):
        after = next((o for o in out[n + 1:] if o[1] > s[1]), None)
        stop = min(s[1] + 60, max(after[0], s[1]) if after and after[0] != s[0] else after[1] if after else s[1] + 60)
        if _GONE.search(text[s[1]:stop]):
            out[n] = *s[:5], True
    return text, out


def others(said, known, first):
    """The performances that a page lists beside those we know. known: {day: (start in minutes, end or None)}. Gives {day: [(start, end)]}."""
    text, out = shown(said, first)
    gaps = [_BETWEEN.sub("", text[a[1]:b[0]]).lower() if b[0] > a[1] else "" for a, b in zip(out, out[1:])]
    often = {g for g, n in Counter(gaps).items() if n > 1 and len(g) < 60}
    spans = {on: {(start, end) for _, _, day, start, end, _ in out if end and day == on} for on in {s[2] for s in out}}
    hours = [*p.HOUR.finditer(text)]  # "8:00 pm - 9:15 pm", wherever it stands: "9:15" is no other show
    told = {p.hours_of(text[a.start():b.end()]) for a, b in zip(hours, hours[1:]) if p._TILL.fullmatch(text[a.end():b.start()])}
    # "Sets at 9:00 PM & 10:30 PM", or a day with an hour and a button of its own, are shows, also where the page's data call the last one the end
    joined = {b.end() for a, b in zip(hours, hours[1:]) if _AND.fullmatch(text[a.end():b.start()])}
    sure = {(s[2], s[3]) for s in out if s[1] in joined} | {(s[2], s[3]) for o, s in zip(out, out[1:]) if o[2] == s[2] and o[0] != s[0] and _BUY.search(text[o[1]:s[0]]) and not s[4]}
    lists, also = [[]], {}
    for n, s in enumerate(out):
        if n and not (len(gaps[n - 1]) < 10 or gaps[n - 1] in often):
            lists.append([])  # other words in between: another list
        lists[-1].append(s)
    for one in lists:
        if len({(on, start) for _, _, on, start, *_ in one}) < 2 or not any(on in known and abs(start - known[on][0]) < 6 for _, _, on, start, *_ in one):
            continue
        # "Wed. Jan 6th, 6:00 pm | 8:00 pm", and the evening of January 6 ends at 8:00: there every second hour is an end
        long = {known[on][1] - known[on][0] for _, _, on, start, end, _ in one if on in known and known[on][1] and not end and abs(start - known[on][1]) < 6}
        for _, _, on, start, end, gone in one:
            there = also.setdefault(on, [])
            before = [*([known[on]] if on in known else []), *there]
            if gone or on < first or end and end - start > LONGEST:
                continue
            if (on, start) in sure:
                if any(abs(start - s) < 45 for s, _ in before):
                    continue
            elif any(abs(start - s - n) < 6 for s, _ in there for n in long) or any((s, start) in told for s, _ in before) or not apart(start, end, before, spans[on]):
                continue
            there.append((start, end))
    return {on: sorted(shows) for on, shows in also.items() if shows}


def apart(start, end, there, spans=()):
    """Whether an hour is a show of its own beside those of that day, and not a part of one of them, its end or its doors."""
    for s, e in there:
        if abs(start - s) < APART or 0 < s - start < 120:
            return False
        if any(a < start < b or start == b and not end for a, b in {(s, e or s), *(x for x in spans if abs(x[0] - s) < 6)}):
            return False
    return True
