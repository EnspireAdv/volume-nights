"""One reader for each kind of calendar. Each takes (web, address, first, last, zone) and gives back what is on between those two days.

Only what tells a person where to be and when is read: title, place, hours, price, what it is filed under, and its own page.
"""
import csv
import html
import io
import json
import re
import urllib.parse
import zlib
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from places import PLACES

from . import plainly, runs
from .web import Broken, Closed


@dataclass
class Event:
    title: str
    venue: str
    start: datetime  # on the clock of the place itself
    end: datetime | None
    url: str
    cost: str = ""
    kinds: str = ""  # what the calendar files it under
    who: str = ""  # who it is for, where the calendar says so
    town: str = ""
    lat: float | None = None
    lon: float | None = None
    again: bool = False  # repeats by itself, so it may be stale or skip a holiday
    touched: str = ""  # the day its listing last changed
    big: bool = False  # an arena or a stadium
    beside: str = ""  # what else its link names: often the place, on pages that speak of many
    sure: bool = False  # somebody read it on the page of the house: weekly.txt


def plain(text):
    return re.sub(r"\s+", " ", html.unescape(html.unescape(re.sub(r"<[^>]*>", " ", str(text or ""))))).strip()


def number(x):
    try:
        x = float(x)
        return x if x else None
    except (TypeError, ValueError):
        return None


def names(items, key="name"):
    return ", ".join(plain(i.get(key) if isinstance(i, dict) else i) for i in items or [] if i)


def moment(text, zone):
    """A written date and hour, on the clock of the place: (datetime, whether an hour was given, whether it was in UTC)."""
    text = str(text or "").strip()
    m = re.match(r"(\d{4})-?(\d\d)-?(\d\d)(?:[T ]+(\d{1,2}):?(\d\d)(?::?(\d\d))?(?:\.\d+)?\s*(Z|[+-]\d\d:?\d\d)?)?", text)
    if not m:
        return None, False, False
    y, mo, d, h, mi, _, off = m.groups()
    try:
        at = datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0))
    except ValueError:
        return None, False, False
    if h is None:
        return at, False, False
    utc = off == "Z" or bool(off) and off.replace(":", "") in ("+0000", "-0000")
    if utc:
        return at.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(zone)).replace(tzinfo=None), True, True
    return at, True, False


def repeating(events):
    """Marks what comes back week after week, for calendars that do not say so themselves."""
    times = Counter((e.title, e.venue, e.start.weekday()) for e in events)
    for e in events:
        e.again = e.again or times[e.title, e.venue, e.start.weekday()] > 2
    return events


MONTHS = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}


# ---- calendars with a feed made for other programs ----

def tribe(web, base, first, last, zone):
    """The Events Calendar: the most used calendar on WordPress sites, with a public feed of its own."""
    out, page = [], 1
    while page <= 12:
        got = web.json(f"{base}/wp-json/tribe/events/v1/events?per_page=50&page={page}&start_date={first}&end_date={last}", missing={})
        if not isinstance(got, dict):
            raise Broken("no events in the answer")
        for e in got.get("events") or []:
            start, hour, _ = moment(e.get("start_date"), zone)
            if not start or e.get("all_day") or not hour or e.get("is_virtual"):
                continue
            place = e.get("venue") if isinstance(e.get("venue"), dict) else {}
            cost = plain(e.get("cost"))
            out.append(Event(plain(e.get("title")), plain(place.get("venue")), start, moment(e.get("end_date"), zone)[0], e.get("url") or "", cost,
                             names(e.get("categories")) + ", " + names(e.get("tags")), "", plain(place.get("city")), number(place.get("geo_lat")), number(place.get("geo_lng")),
                             bool(re.search(r"/\d{4}-\d\d-\d\d/?$", e.get("url") or "")), str(e.get("modified") or "")[:10]))
        if page >= int(got.get("total_pages") or 1):
            break
        page += 1
    return out


def localist(web, base, first, last, zone):
    """Localist: the calendar of most universities, and of some cities."""
    out, page, days = [], 1, (last - first).days + 1
    while page <= 25:
        got = web.json(f"{base}/api/2/events?start={first}&days={days}&pp=100&page={page}")
        for item in got.get("events") or []:
            e = item.get("event") or {}
            if e.get("private") or e.get("experience") == "virtual" or e.get("status") not in (None, "live"):
                continue
            geo, said = e.get("geo") or {}, e.get("filters") or {}
            kinds = "; ".join(names(v) for k, v in said.items() if "audience" not in k and "department" not in k)
            who = "; ".join(names(v) for k, v in said.items() if "audience" in k)
            cost = "Free" if e.get("free") and not e.get("ticket_cost") else plain(e.get("ticket_cost"))
            for i in e.get("event_instances") or []:
                i = i.get("event_instance") or {}
                start, hour, _ = moment(i.get("start"), zone)
                if start and hour and not i.get("all_day"):
                    out.append(Event(plain(e.get("title")), plain(e.get("location_name") or e.get("location") or e.get("venue_name")), start, moment(i.get("end"), zone)[0] if i.get("end") else None,
                                     e.get("localist_url") or e.get("url") or "", cost, kinds, who, plain(geo.get("city")), number(geo.get("latitude")), number(geo.get("longitude")),
                                     bool(e.get("recurring")), str(e.get("updated_at") or "")[:10]))
        if page >= int((got.get("page") or {}).get("total") or 1):
            break
        page += 1
    return out


def trumba(web, name, first, last, zone):
    """Trumba: the calendar of many cities, museums and universities."""
    got = web.json(f"https://www.trumba.com/calendars/{name}.json?startdate={first:%Y%m%d}&months=2")
    out = []
    for e in got if isinstance(got, list) else []:
        start, hour, _ = moment(e.get("startDateTime"), zone)
        if not start or not hour or e.get("allDay") or e.get("canceled"):
            continue
        more = {plain(f.get("label")).lower(): plain(f.get("value")) for f in e.get("customFields") or []}
        cost = next((v for k, v in more.items() if "cost" in k or "price" in k or "admission" in k), "")
        who = next((v for k, v in more.items() if "audience" in k or "age" in k.split()), "")
        kinds = ", ".join(v for k, v in more.items() if "type" in k or "categor" in k)
        out.append(Event(plain(e.get("title")), plain(e.get("location")), start, moment(e.get("endDateTime"), zone)[0], e.get("permaLinkUrl") or e.get("webLink") or "", cost, kinds, who))
    return out


def communico(web, base, first, last, zone):
    """Communico: the calendar of many libraries."""
    out, day = [], first
    while day <= last:
        ask = json.dumps({"private": False, "date": str(day), "days": 14, "locations": [], "ages": [], "types": []}, separators=(",", ":"))
        got = web.json(f"{base}/eeventcaldata?event_type=0&req={urllib.parse.quote(ask)}")
        for e in got if isinstance(got, list) else []:
            start, hour, _ = moment(e.get("event_start") or e.get("raw_start_time"), zone)
            if not start or not hour or str(e.get("private_event")) == "1" or str(e.get("changed") or "") in ("cancelled", "1", "2", "3") or e.get("event_type") not in (None, "", "INPERSON", "HYBRID") or not first <= start.date() <= last:
                continue
            house, desk = plain(e.get("library")), plain(e.get("venue_name") or e.get("location"))
            cost = number(e.get("registration_cost"))
            out.append(Event(plain(e.get("title")), desk if "library" in desk.lower() or not house else house if "librar" in house.lower() or "branch" in house.lower() else f"{house} Library", start,
                             moment(e.get("event_end") or e.get("raw_end_time"), zone)[0], e.get("url") or f"{base}/event/{e.get('id')}", f"${cost:g}" if cost else "Free", plain(e.get("tags")), plain(e.get("ages"))))
        day += timedelta(14)
    return repeating(list({(e.title, e.venue, e.start): e for e in out}.values()))


def biblio(web, name, first, last, zone):
    """BiblioCommons: the calendar of many other libraries, through the news feed it offers."""
    out = []
    tag = lambda x, t: plain(re.sub(r"<!\[CDATA\[|\]\]>", "", (re.search(rf"<{t}>(.*?)</{t}>", x, re.S) or ["", ""])[1]))
    for page in range(1, 60):
        text, _ = web.text(f"https://gateway.bibliocommons.com/v2/libraries/{name}/rss/events?page={page}", accept="application/rss+xml,text/xml,*/*;q=0.5")
        items = re.findall(r"<item>(.*?)</item>", text, re.S)
        for x in items:
            start, hour, _ = moment(tag(x, "bc:start_date_local"), zone)
            if not start or not hour or tag(x, "bc:is_cancelled") == "true" or tag(x, "bc:is_virtual") == "true" or not first <= start.date() <= last:
                continue
            kinds = [plain(re.sub(r"<!\[CDATA\[|\]\]>", "", k)) for k in re.findall(r"<category>(.*?)</category>", x, re.S)]
            who = [k for k in kinds if re.search(r"adult|child|kid|teen|tween|famil|senior|ages?\b|student|baby|babies|infant|toddler|pre-?school|everyone|grade|\d+ (years?|months?|yrs)\b", k, re.I)]
            where = (re.search(r"<bc:location>(.*?)</bc:location>", x, re.S) or ["", ""])[1]
            house = tag(where, "bc:name")
            out.append(Event(tag(x, "title"), house if re.search("librar|center|park", house, re.I) or not house else f"{house} Library", start, moment(tag(x, "bc:end_date_local"), zone)[0], tag(x, "link"), "Free",
                             ", ".join(k for k in kinds if k not in who), ", ".join(who), tag(where, "bc:city"), number(tag(where, "bc:latitude")), number(tag(where, "bc:longitude"))))
        days = [moment(tag(x, "bc:start_date_local"), zone)[0] for x in items]
        if not items or min(d for d in days if d).date() > last:
            break
    return repeating(out)


def libcal(web, base, first, last, zone):
    """LibCal: the calendar of more libraries, most of them at universities."""
    out = []
    for n in range(0, (last - first).days + 1):
        got = web.json(f"{base}/ajax/calendar/list?c=-1&date={first + timedelta(n)}&perpage=100&page=1&audience=&cats=&camps=&inc=0")
        for e in got.get("results") or []:
            start, hour, _ = moment(e.get("startdt"), zone)
            if not start or not hour or e.get("all_day") or e.get("online_event") or not first <= start.date() <= last:
                continue
            house = plain(e.get("campus") if isinstance(e.get("campus"), str) else "") or plain(e.get("location") if isinstance(e.get("location"), str) else "")
            out.append(Event(plain(e.get("title")), house, start, moment(e.get("enddt"), zone)[0], e.get("url") or base, "Free", names(e.get("categories_arr")), names(e.get("audiences"))))
    return repeating(list({(e.title, e.venue, e.start): e for e in out}.values()))


# ---- calendars as files (iCalendar) ----

DAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


def fields(block):
    """The lines of one entry: {NAME: [(parameters, value)]}."""
    out = {}
    for line in re.sub(r"\r?\n[ \t]", "", block).splitlines():
        head, _, value = line.partition(":")
        name, *more = head.split(";")
        out.setdefault(name.upper(), []).append((dict(m.split("=", 1) for m in more if "=" in m), value))
    return out


def stamp(entry, name, zone):
    """A date in a calendar file, on the clock of the place."""
    if name not in entry:
        return None, False
    value = entry[name][0][1]
    m = re.match(r"(\d{8})(?:T(\d{4})\d\d(Z)?)?", value.strip())
    if not m:
        return None, False
    if not m[2]:
        return datetime.strptime(m[1], "%Y%m%d"), False
    at = datetime.strptime(m[1] + m[2], "%Y%m%d%H%M")
    if m[3]:  # a named zone is often just what the site's software came with, and the hour beside it is the one on the wall
        at = at.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(zone)).replace(tzinfo=None)
    return at, True


def repeats(start, rule, first, last):
    """The days a repeating entry falls on, for the rules that calendars of places really use."""
    r = dict(x.split("=", 1) for x in rule.split(";") if "=" in x)
    every, much, until = int(r.get("INTERVAL", 1)), int(r.get("COUNT", 0)), r.get("UNTIL", "")[:8]
    stop = min(last, datetime.strptime(until, "%Y%m%d").date()) if until else last
    by, freq, day, n = [d for d in r.get("BYDAY", "").split(",") if d], r.get("FREQ"), start.date(), 0
    if (last - day).days > 366 * 12:
        return
    while day <= stop:
        gap = (day - start.date()).days
        hit = False
        if freq == "DAILY":
            hit = gap % every == 0 and (not by or DAYS[day.weekday()] in by)
        elif freq == "WEEKLY":
            weeks = (day - timedelta(day.weekday()) - (start.date() - timedelta(start.weekday()))).days // 7
            hit = weeks % every == 0 and (DAYS[day.weekday()] in by if by else day.weekday() == start.weekday())
        elif freq == "MONTHLY":
            months = (day.year - start.year) * 12 + day.month - start.month
            if months % every == 0:
                if by:
                    nth, back = (day.day - 1) // 7 + 1, -((((day.replace(day=28) + timedelta(4)).replace(day=1) - timedelta(1)).day - day.day) // 7 + 1)
                    places = [int(p) for p in r.get("BYSETPOS", "").split(",") if p]
                    for b in by:
                        m = re.match(r"([+-]?\d+)?(\w\w)$", b)
                        if m and m[2] == DAYS[day.weekday()]:
                            which = [int(m[1])] if m[1] else places
                            hit = hit or not which or nth in which or back in which
                else:
                    hit = day.day in [int(d) for d in r.get("BYMONTHDAY", str(start.day)).split(",")]
        elif freq == "YEARLY":
            hit = (day.month, day.day) == (start.month, start.day)
        if hit:
            n += 1
            if much and n > much:
                return
            if day >= first:
                yield day
        day += timedelta(1)


def ical(web, address, first, last, zone):
    """A calendar file. The part after a # is the page a person should be sent to."""
    address, _, home = address.partition("#")
    text, _ = web.text(address, accept="text/calendar,*/*;q=0.5")
    if "BEGIN:VCALENDAR" not in text[:3000]:
        raise Broken("not a calendar file")
    out, moved, series = [], {}, []
    un = lambda s: re.sub(r"\\([,;\\])", r"\1", re.sub(r"\\[nN]", " ", s))
    get = lambda e, k: un(e[k][0][1]) if k in e else ""

    def maker(e, long):
        shared = (plain(get(e, "SUMMARY")), plain(get(e, "LOCATION")))
        link, kinds = get(e, "URL") or home or address, plain(get(e, "CATEGORIES"))
        touched = re.sub(r"^(\d{4})(\d\d)(\d\d).*", r"\1-\2-\3", get(e, "LAST-MODIFIED"))
        return lambda at, again: Event(*shared, at, at + long if long else None, link, "", kinds, again=again, touched=touched)

    for block in re.findall(r"BEGIN:VEVENT\r?\n(.*?)\r?\nEND:VEVENT", text, re.S):
        e = fields(block)
        start, hour = stamp(e, "DTSTART", zone)
        if not start or not hour:
            continue
        end, _ = stamp(e, "DTEND", zone)
        make = maker(e, end - start if end and end > start else None)
        if "RECURRENCE-ID" in e:
            moved.setdefault(get(e, "UID"), set()).add((stamp(e, "RECURRENCE-ID", zone)[0] or start).date())
        if "CANCEL" in get(e, "STATUS").upper() or not get(e, "SUMMARY"):
            continue
        if "RRULE" in e:
            skip = {stamp({"X": [(m, x)]}, "X", zone)[0] for m, v in e.get("EXDATE", []) for x in v.split(",")} - {None}
            series.append((get(e, "UID"), start, e["RRULE"][0][1], {s.date() for s in skip}, make))
        elif first <= start.date() <= last:
            out.append(make(start, False))
    for uid, start, rule, skip, make in series:
        try:
            days = list(repeats(start, rule, first, last))
        except (ValueError, OverflowError):
            continue
        for day in days:
            if day not in skip and day not in moved.get(uid, ()):
                out.append(make(datetime.combine(day, start.time()), True))
    return out


# ---- pages that describe their events for search engines ----

EVENT = re.compile(r"Event$|^Festival$|^Hackathon$")


def described(text):
    """Every event described in a page's own structured data (schema.org), however deep it sits."""
    found = []

    def walk(x, deep=0):
        if deep > 8:
            return
        if isinstance(x, list):
            for y in x:
                walk(y, deep + 1)
        elif isinstance(x, dict):
            kind = x.get("@type") or ""
            kinds = kind if isinstance(kind, list) else [kind]
            if any(EVENT.search(str(k)) for k in kinds) and x.get("startDate") and x.get("name"):
                found.append((" ".join(map(str, kinds)), x))
            for k, y in x.items():
                if isinstance(y, (list, dict)) and k not in ("offers", "location", "performer", "organizer", "image"):
                    walk(y, deep + 1)

    for block in re.findall(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", text, re.S | re.I):
        block = re.sub(r"^\s*(<!--|//<!\[CDATA\[|/\*.*?\*/)|(-->|//\]\]>)\s*$", "", block.strip()).strip().rstrip(";")
        for tried in (block, re.sub(r",\s*([}\]])", r"\1", block), html.unescape(block)):
            try:
                walk(json.loads(tried, strict=False))
                break
            except ValueError:
                continue
    if ITEMS.search(text):
        walk(itemized(plainly.grown(text)))
    return found


ITEMS = re.compile(r"itemtype=[\"']?https?://schema\.org/\w*(Event|Festival)\b")


def itemized(tree):
    """The same descriptions, on sites that write them as attributes of what stands on the page. Takes a page or some of its elements."""
    def told(x):
        out = {"@type": x.get("itemtype", "").rstrip("/").rsplit("/")[-1]}
        todo = list(x)
        while todo:
            y = todo.pop(0)
            if not isinstance(y.tag, str):
                continue
            key, inner = y.get("itemprop"), y.get("itemscope") is not None
            if key:
                said = told(y) if inner else y.get("content") or y.get("datetime") or (urllib.parse.urljoin("", y.get("href") or "") if y.tag in ("a", "link") and key in ("url", "sameAs") else None) or plainly.squeeze(y.text_content())
                for k in key.split():
                    out.setdefault(k, said)
            if not inner:
                todo = list(y) + todo
        return out

    if tree is None:
        return []
    events = tree if isinstance(tree, list) else [x for x in tree.xpath("//*[@itemscope and @itemtype]") if EVENT.search(x.get("itemtype").rstrip("/"))]
    return [told(x) for x in events]


def spot(place):
    """Name, town and position out of a schema.org location."""
    if isinstance(place, list):
        place = next((p for p in place if isinstance(p, dict) and "Virtual" not in str(p.get("@type"))), place[0] if place else {})
    if isinstance(place, str):
        return plain(place), "", None, None
    if not isinstance(place, dict):
        return "", "", None, None
    where, geo = place.get("address") or {}, place.get("geo") or {}
    town = plain(where.get("addressLocality")) if isinstance(where, dict) else ""
    geo = geo if isinstance(geo, dict) else {}
    return plain(place.get("name")), town, number(geo.get("latitude")), number(geo.get("longitude"))


def gone(x):
    """Whether every ticket is sold, out of schema.org offers."""
    offers = x.get("offers") or []
    said = [str(o.get("availability") or "") for o in (offers if isinstance(offers, list) else [offers]) if isinstance(o, dict)]
    return bool(said) and all("SoldOut" in s for s in said)


FREELY = re.compile(r"\b(cost|price|admission|entry|entrance|cover|tickets?|(event|show|class|concert|night|program|screening|this|it|always)('s| is| are)?)\W{0,4}(is |are |always |completely |totally |100% )?free\b(?! (for|with|if|before|when|until|till)\b)"
                    r"|\bfree (admission|entry|entrance|events?|shows?|concerts?|tickets?|rsvp|registration|class(es)?|(comedy |live )?(music|comedy|trivia|karaoke|bingo)|to (attend|enter|play|the public|all)|and open|with rsvp|open mic)\b(?! (for|with (purchase|membership|a paid)|if)\b)"
                    r"|\bno cover\b(?! (for|before|with|if|until|till)\b)|\bopen to the public and free\b", re.I)
FREE = re.compile(r"(?<![\w-])(?<!feel )(?<!toll )(?<!tax )(?<!hands )(?<!smoke )(?<!worry )(?<!stress )(?<!hassle )(?<!drug )(?<!gluten )(?<!dairy )(?<!buy one get one )free\b(?!-|\s*(\W\s*)?(parking|wi-?fi|shipping|delivery|gifts?|returns?|consultation|quote|drinks?|refills?|cancell|downloads?|trial|(\w+ ){0,2}(guide|guidebook|magazine|brochure|map|newsletter)s?\b|appetizer|"
                  r"app\b|for (members|kids|children|students|military|veterans|seniors|ladies)|to (contact|reach|bring|call|email|join|ask|come|use|earn)))", re.I)


@lru_cache(maxsize=8)
def says_free(text):
    """Whether a page says in words that it costs nothing. In a page's data a price of 0 often only means that nobody has filled it in, or it is a donation, or the price of an empty cart."""
    seen = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style|noscript|template)\b.*?</\1>", " ", text, flags=re.S | re.I))))
    return bool(FREELY.search(seen) or FREE.search(seen) and not re.search(r"\$\s?[1-9]", seen) or re.search(r'"(admission|entry|cost|price)"\s*:\s*"free\b', text, re.I))


def offered(x, text):
    """What it costs, out of schema.org offers on this page."""
    offers = x.get("offers") or []
    offers = [o for o in (offers if isinstance(offers, list) else [offers]) if isinstance(o, dict)]
    n, free = [], str(x.get("isAccessibleForFree")).lower() == "true"
    for o in offers:
        said = {k: html.unescape(str(o.get(k) if o.get(k) is not None else "")) for k in ("lowPrice", "price", "highPrice")}
        said = {k: [float(v.replace(",", "")) for v in re.findall(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?", v)] for k, v in said.items()}  # "15 \u2013 22" are two prices
        if 0 in said["lowPrice"] + said["price"] and not free and not says_free(text):
            said = {"price": [v for v in said["price"] if v]}  # nor does the dearest table say what it costs to come in
        n += [v for k in said for v in said[k]]
    if n:
        return "Free" if max(n) == 0 else f"${min(n):g} - ${max(n):g}"
    return "Free" if free else ""


GOES_ON = re.compile(r"events?|calendars?|shows?|concerts?|schedule|what-?s-?on|performances?|programs?|agenda|happenings?|upcoming|tickets|gigs|music|films?|class(es)?|workshops|exhibitions?|comedy", re.I)
NAMED = {m[:n]: i + 1 for i, m in enumerate("january february march april may june july august september october november december".split()) for n in (3, 9)}


def numbered(link):
    """What list a link belongs to, what else it asks for, and which page of it: ((house, path), {asked for}, number or None)."""
    p, number, asked = urllib.parse.urlsplit(link), None, {}
    path = re.sub(r"/features/load/calendar_feature_\d+\.turbo_stream$", "", p.path.rstrip("/"))
    if m := re.search(r"/page/(\d{1,3})$", path):
        path, number = path[:m.start()], int(m[1])
    path = path.removesuffix("/list")
    for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True):
        if number is None and re.fullmatch(r"(?:[\w-]*_)?page(?:d|_?num|_?number)?|current_?page|pno|pg|p|e-page-\w+", k, re.I) and re.fullmatch(r"\d{1,3}", v):
            number = int(v)
        else:
            asked[k] = v
    return (p.netloc.lower().removeprefix("www."), path), asked, number


def month_of(link):
    """The month that a page of a calendar stands for, when its address says so: ((year, month) or None, the path without it)."""
    p = urllib.parse.urlsplit(link)
    path, asked = urllib.parse.unquote(p.path).rstrip("/").lower(), {k.lower(): v.strip().lower() for k, v in urllib.parse.parse_qsl(p.query)}
    number = lambda m: int(m) if m.isdigit() else NAMED.get(m)
    if m := re.search(r"/(20\d\d)[-/]?(0?[1-9]|1[0-2]|[a-z]{3,9})(?:\.html?)?$", path) or re.search(r"/(?P<m>[a-z]{3,9})[-/]?(?P<y>20\d\d)$", path):
        year, month = (m["y"], m["m"]) if m.groupdict() else m.groups()
        return ((int(year), number(month)) if number(month) else None), path[:m.start()]
    for k, v in asked.items():
        if m := re.fullmatch(r"(20\d\d)[-/](0?[1-9]|1[0-2])(?:[-/]0?1)?", v):
            return (int(m[1]), int(m[2])), path
        if (m := re.fullmatch(r"([a-z]{3,9}|0?[1-9]|1[0-2])[-/ ]?(20\d\d)", v)) and number(m[1]):
            return (int(m[2]), number(m[1])), path
    year, month = (next((v for k, v in asked.items() if re.fullmatch(w, k)), "") for w in (r"(cal_?)?(year|yr|y)", r"(cal_?)?(month|mon|mo|m)"))
    if re.fullmatch(r"20\d\d", year) and month and number(month) and asked.get("day", "1") in ("1", "01"):
        return (int(year), number(month)), path
    return None, path


def goes_on(text, at, first, last):
    """Where a calendar goes on from this page: its other months until the last day, and the next page of its list."""
    (house, path), asked, now = numbered(at)
    this, base = month_of(at)
    until, months, pages = (last.year, last.month), {}, {}
    for href in dict.fromkeys(re.findall(r"""\bhref=["']([^"'#\s]+)""", text)):
        try:
            link = urllib.parse.urljoin(at, html.unescape(href)).split("#")[0]
            (theirs, way), more, number = numbered(link)
        except ValueError:
            continue
        if not link.startswith("http") or theirs != house and not theirs.endswith("." + house):
            continue
        month, stem = month_of(link)
        if month and (first.year, first.month) <= month <= until and month != (this or (stem == base and (first.year, first.month))):
            if re.search(rf"(^|[/_-])({GOES_ON.pattern}|month)$", stem, re.I) or stem == base and (GOES_ON.search(stem) or stem == way.lower()):  # a blog has its months too
                months[month] = min(months.get(month, link), link, key=len)
        elif number is not None and (theirs, way) == (house, path) and asked.items() <= more.items():
            pages.setdefault(number, link)
    after = pages.get((now if now is not None else 0 if 1 in pages else 1) + 1)
    listed = GOES_ON.search(path) and not re.search(r"past|archive|previous", path, re.I)
    return [months[m] for m in sorted(months)], after if listed else None


def visible(text):
    """What a page shows to people, in one piece."""
    return html.unescape(re.sub(r"<(script|style)\b.*?</\1>|<[^>]*>", " ", text, flags=re.S | re.I))


def names_a_day(text, first, last):
    """Whether a page speaks of a day between these two, to people or to other programs."""
    shown = visible(text)
    return any(on and first <= on <= last for p in plainly.DAYS for m in p.finditer(text if p is plainly.DAYS[3] else shown) for on in [plainly.day_of(m, first)[0]])


def pressed(web, text, at, first, last, whole):
    """What comes when the button under a list is pressed, as on the pages of many big halls, which show a dozen events at first: ([texts], whether
    it was the list of everything). Its lists of one kind or one hall are left alone once everything was asked for."""
    button = re.search(r"""<\w+\s[^>]*\bid=["']loadMoreEvents["'][^>]*>""", text)
    said = dict(re.findall(r"""\bdata-(\w+)=["']\s*([\w-]*)\s*["']""", button[0])) if button else {}
    kind = {k: said.get(k) or "0" for k in ("category", "venue", "team")}
    every, out = set(kind.values()) == {"0"}, []
    start, step = said.get("offset") or "", said.get("increment") or said.get("offset") or ""
    if said.get("options") != "events" or whole or not start.isdigit() or not step.isdigit() or not int(step):
        return out, whole
    for n in range(min(16, 96 // int(step) + 1)):
        ask = urllib.parse.urlencode({**kind, "exclude": "", "per_page": step, "came_from_page": said.get("camefrom") or "event-list-page"})
        try:
            more, _ = web.text(urllib.parse.urljoin(at, f"/events/events_ajax/{int(start) + n * int(step)}?{ask}"))
            more = json.loads(more) if more.startswith('"') else more
        except (Broken, Closed, ValueError):  # the first dozen is worth having without the others
            break
        if not isinstance(more, str) or more in out or not names_a_day(more, first, last):
            break
        out.append(more)
    return out, every


def leaves(web, address, first=None, last=None):
    """The pages of a calendar, as [(text, address it ended at)], with the ones it goes on to until the last day. One that cannot be read does not cost the others, but is remembered (web.half)."""
    lost, read = web.half()
    out, why, todo, more = [], None, list(dict.fromkeys(address.split())), 12
    known = {x.rstrip("/") for x in todo}
    links = lambda text: set(re.findall(r"""\bhref=["']([^"'#\s]+)""", text))
    seen, whole = set(), False
    while todo:
        one = todo.pop(0)
        turned = isinstance(one, tuple)
        try:
            text, at = web.text(one[0] if turned else one)
            if turned and links(text) <= seen:
                continue  # the same page once more, whatever its address says
            out.append((text, at))
            seen |= links(text)
            for _ in range(2):  # a month of Drupal's calendar names the next one only to its own script
                text, at = out[-1]
                after = re.search(r'aria-label="Current .{0,400}?data-calendar-view-submit="[^"]*?&quot;next&quot;(?:&#x3A;|:)(\d{9,11})', text, re.S)
                if not after:
                    break
                out.append(web.text(f"{at.split('?')[0]}?calendar_timestamp={after[1]}"))
            if first:
                shown, whole = pressed(web, text, at, first, last, whole)
                out += [(x, at) for x in shown]
                months, after = goes_on(text, at, first, last)
                for link in ([after] if after and (not turned or names_a_day(text, first, last)) else []) + months:
                    if more and link.rstrip("/") not in known:
                        known.add(link.rstrip("/"))
                        todo.append((link,))
                        more -= 1
        except (Broken, Closed) as e:
            why = e
            lost.add("+" if turned else one)
    if why and not out:
        raise why
    read |= {at for _, at in out}
    return out


def page(web, address, first, last, zone):
    """Any page that lists its events as structured data. More addresses may follow, separated by spaces."""
    out, both, shown = [], [], Counter()
    for text, at in leaves(web, address, first, last):
        shown += hours_on(text)
        for kind, x in described(text):
            start, hour, utc = moment(x["startDate"], zone)
            status = str(x.get("eventStatus") or "")
            if not start or not hour or re.search("Cancel|Postpone", status) or gone(x) or "Online" in str(x.get("eventAttendanceMode") or "") and "Mixed" not in str(x.get("eventAttendanceMode")):
                continue
            if "Children" in kind:
                continue
            name, town, lat, lon = spot(x.get("location"))
            link = x.get("url") if isinstance(x.get("url"), str) else ""
            link = urllib.parse.urljoin(at, html.unescape(link)) if link else at
            e = Event(plain(x["name"]), name, start, moment(x.get("endDate"), zone)[0], link, offered(x, text), re.sub(r"Event\b", "", kind), "", town, lat, lon)
            if utc:
                both.append((e, moment(re.sub(r"(Z|[+-]00:?00)$", "", str(x["startDate"]).strip()), zone)[0]))
            out.append(e)
    clocks(both, shown)
    return [e for e in out if first <= e.start.date() <= last and e.start.hour + e.start.minute]


def written(web, address, first, last, zone):
    """Any page that simply writes its events down for people to read (plainly.py). More addresses may follow, separated by spaces."""
    out = {}
    for text, at in leaves(web, address, first, last):
        said = plainly.written(text, at, first, last, zone)
        if STACK.search(text):  # what stands in a list with marks of its own is read by them, and only what comes back every week by the words
            exact = stacked(text, at, first, last)
            out |= {(e.title.lower(), e.start): e for e in exact}
            runs = {e.title.lower() for e in exact if e.end and e.end - e.start > timedelta(hours=20)}  # "January 30 to February 7": the evenings in between stand in its words
            said = [e for e in said if e[5] or e[0].lower() in runs] + [e for e in plainly.written(STACK.sub("", text), at, first, last, zone) if not e[5]]
        for name, start, end, link, price, again, _, venue, beside in said:
            out.setdefault((name.lower(), start), Event(name, venue, start, end, link, price, again=again, beside=beside))
    places = Counter(e.beside for e in out.values() if e.beside)
    if len(places) > 3 and places.total() > max(len(out) * 0.6, 2 * len(places)):  # the same few names stand beside many events: those are the places
        for e in out.values():
            e.venue = e.venue or e.beside
    return list(out.values())


def weekly(web, address, first, last, zone):
    """Only the nights that come back every week, from pages whose dated events have a calendar of their own."""
    return [e for e in written(web, address, first, last, zone) if e.again]


def dayful(text, at):
    """What the data of a page's own calendar tells of events that have a day and a page of their own there, but no hour: (name, day, address)."""
    todo, house = list(data_in(text)), urllib.parse.urlsplit(at).netloc.removeprefix("www.")
    while todo:
        x = todo.pop()
        if isinstance(x, list):
            todo += [v for v in x if isinstance(v, (dict, list))]
        elif isinstance(x, dict):
            todo += [v for v in x.values() if isinstance(v, (dict, list))]
            x = {re.sub(r"[^a-z\d]", "", k.lower()): v for k, v in x.items() if isinstance(k, str)}
            name = next((v.get("rendered") if isinstance(v, dict) else v for k in NAMES if (v := x.get(k))), "")
            day = next((v[:10] for k in STARTS if isinstance(v := x.get(k), str) and re.match(r"20\d\d-[01]\d-[0-3]\d($|[T ]00:00)", v)), "")
            link = next((v for k in ("url", "permalink", "eventurl", "link", "href") if isinstance(v := x.get(k), str) and re.match(r"(https?:)?/", v)), "")
            try:
                link = urllib.parse.urljoin(at, html.unescape(link))
                if day and link and isinstance(name, str) and (name := plainly.fit(plain(name))) and urllib.parse.urlsplit(link).netloc.removeprefix("www.") == house:
                    yield name, date.fromisoformat(day), link
            except ValueError:
                pass


def listing(web, address, first, last, zone):
    """Pages that give a name and a day, while the hour stands on each event's own page. What those pages said is noted for some days (web.notes)."""
    todo, out, left, today, more = {}, [], web.deep, date.today(), []
    for text, at in leaves(web, address, first, last):
        for name, on, link, venue, price in plainly.promised(text, at, first, last, zone):
            todo.setdefault(link, {}).setdefault(on, (name, venue, price))
        for _, x in described(text):
            start, hour, _ = moment(x["startDate"], zone)
            if start and not (hour and start.hour + start.minute) and first <= start.date() <= last and isinstance(x.get("url"), str) and not re.search("Cancel|Postpone", str(x.get("eventStatus") or "")):
                todo.setdefault(urllib.parse.urljoin(at, html.unescape(x["url"])), {}).setdefault(start.date(), (plain(x["name"]), spot(x.get("location"))[0], offered(x, text)))
        for name, on, link in dayful(text, at) if CARRIES.search(text) else ():
            if first <= on <= last:
                todo.setdefault(link, {}).setdefault(on, (name, "", ""))
    for link, days in sorted(todo.items(), key=lambda t: min(t[1])):
        said = web.notes.get(link)
        age = (today - date.fromisoformat(said["read"])).days if said else 99
        if age > 5 or age > 1 and (min(days) - first).days < 3 or not {str(d) for d in days} <= said["hours"].keys():
            if left:
                left -= 1
                try:
                    said = web.notes[link] = {"read": str(today), **opened(web, link, set(days), first, zone)}
                except (Broken, Closed):  # one evening whose tickets are sold where programs may not look must not cost the others
                    pass
        if said and len(days) == 2 and (max(days) - min(days)).days == 1:
            this, that = (said["hours"].get(str(on)) for on in sorted(days))
            if this and that and this[0][11:] == that[0][11:] and (this[1] or that[1] or "T99")[11:] < "06:00":
                days = {min(days): days[min(days)]}  # "Dec 31 to Jan 1, 8 PM to 2 AM" is one night
        for on, (name, venue, price) in days.items() if said else ():
            hours = said["hours"].get(str(on))
            if hours:
                start, end = (datetime.fromisoformat(h) if h else None for h in hours)
                out.append(Event(name, said["place"][0] or venue, start, end, link, said["price"] or price, "", said.get("who", ""), *said["place"][1:]))
                for later in recurring(said.get("recurs"), on, min(last, date.fromisoformat(said.get("until") or str(last)))) if len(days) == 1 else ():
                    ahead = later - on
                    out.append(Event(name, said["place"][0] or venue, start + ahead, end + ahead if end else None, link, said["price"] or price, "", said.get("who", ""), *said["place"][1:], again=True))
        if said and said.get("run") and len({name for name, *_ in days.values()}) == 1:
            more.append((name, venue, link, said, price))
    return out + further(out, more, set(address.split()), last)


def further(out, more, pages, last):
    """The other performances of what a calendar names with one evening only: [(name, place, link, what its page said, price)]. What the calendar itself has in that
    house at that hour stays as it is, and a course is nothing to join in the middle."""
    new, own = [], {}
    for e in out:
        own.setdefault((e.title, e.url), []).append(e)
    for name, venue, link, said, price in more:
        place, same = said["place"][0] or venue, own.get((name, link), [])
        price = said["price"] or price or next((e.cost for e in same if e.cost), "")
        if link.split("#")[0] in pages or runs.COURSE.search(name):
            continue
        for shows in said["run"]:
            start, end = (datetime.fromisoformat(h) if h else None for h in shows)
            if runs.ONCE.search(name) and str(start.date()) in said["hours"]:
                continue
            there = [(e, abs(e.start - start)) for e in out + new if abs(e.start - start) < timedelta(minutes=45)]
            if start.date() <= last and not any(e.title == name or e.url != link and (not place or e.venue in ("", place)) and apart < timedelta(minutes=20) for e, apart in there):
                new.append(Event(name, place, start, end, link, price, "", said.get("who", ""), *said["place"][1:], again=bool(same) and all(e.again for e in same)))
    return new


def _stem(link):
    """A link without what tells one evening of a series from the next: "/event/admiral-pub-trivia/?instance_id=751794", "/event/chess-club-2027-01-07"."""
    return re.sub(r"[-/_]*(\d[\d/_-]*)?/?$", "", re.sub(r"[?#].*$", "", link))


def placed(web, address, first, last, zone):
    """Pages of a city that give a name, a day and an hour, while the place stands on each event's own page. Only what has a place is given back."""
    out, left, today, pages, where = [], web.deep, date.today(), set(address.split()), {}
    for e in sorted(written(web, address, first, last, zone), key=lambda e: e.start):
        if not (e.venue or e.beside) and e.url.split("#")[0] not in pages:
            said = web.notes.get(e.url)
            if not said or (today - date.fromisoformat(said["read"])).days > 5:
                if (e.title, _stem(e.url)) in where:
                    said = where[e.title, _stem(e.url)]  # every Tuesday in the same place. "Trivia" at another bar has another page
                elif left:
                    left -= 1
                    try:
                        said = web.notes[e.url] = {"read": str(today), **opened(web, e.url, {e.start.date()}, first, zone)}
                    except (Broken, Closed):
                        pass
            if said and said["place"][0]:
                where[e.title, _stem(e.url)] = said
                e.venue, e.town, e.lat, e.lon = said["place"]
                e.cost = e.cost or said["price"]
                e.who = e.who or said.get("who", "")
        if e.venue or e.beside:
            out.append(e)
    names = {}
    for e in out:
        names.setdefault(e.url, {}).setdefault(e.title, e)
    more = [(e.title, e.venue, link, said, e.cost) for link, by in names.items() if len(by) == 1 and (said := web.notes.get(link)) and said.get("run") for e in by.values()]
    return out + further(out, more, pages, last)


RECURS = re.compile(r"Recurring (weekly|monthly) on (?:the )?(?:(first|second|third|fourth|last|[1-4](?:st|nd|rd|th)) )?((?:(?:Sun|Mon|Tues|Wednes|Thurs|Fri|Satur)day(?:,? and |, ?| ?& ?| )?)+)", re.I)


def recurring(words, on, last):
    """The days after this one of what comes back by itself, in the words of tourist offices: "Recurring weekly on Wednesday", "Recurring monthly on the 1st Friday"."""
    m = RECURS.search(words or "")
    if not m or (m[1].lower() == "monthly") != bool(m[2]):
        return []
    days = {d[:3].title() for d in re.findall(r"\b(?:Sun|Mon|Tues|Wednes|Thurs|Fri|Satur)", m[3], re.I)}
    nth = {"f": 1, "1": 1, "s": 2, "2": 2, "t": 3, "3": 3, "4": 4, "l": 0}[m[2][0].lower()] if m[2] else None
    nth = 4 if m[2] and m[2].lower() == "fourth" else nth
    after = [on + timedelta(n) for n in range(1, (last - on).days + 1)]
    return [d for d in after if d.strftime("%a") in days and (nth is None or ((d + timedelta(7)).month != d.month if nth == 0 else (d.day + 6) // 7 == nth))]


_ON_MAP = re.compile(r"""class=["']lat["'][^>]*>\s*(-?\d+\.\d+)\s*<.{0,60}?class=["']lng["'][^>]*>\s*(-?\d+\.\d+)""", re.S)  # where the map on an event's page puts its pin


def opened(web, link, days, first, zone):
    """What an event's own page says about some days: their hours, the place, the price. "run": the show's other performances, where the page lists them."""
    text, at = web.text(link)
    hours, place, price, sure, plays = {}, ["", "", None, None], "", True, []
    if re.search(r"\b(?:zoom|virtual|webinar)\b|(?:place|held|hosted|offered|monthly) online", text, re.I) and (tree := plainly.grown(text)) is not None and plainly.afar(plainly.lines(tree), days, first):
        return {"recurs": "", "until": "", "hours": dict.fromkeys(map(str, days)), "place": place, "price": price}  # on a screen only
    for _, x in described(text):
        start, hour, utc = moment(x["startDate"], zone)
        if start and hour and start.hour + start.minute and not utc and not gone(x) and not re.search("Cancel|Postpone", str(x.get("eventStatus") or "")):
            plays.append((plain(x["name"]).lower(), start, moment(x.get("endDate"), zone)[0]))
        if start and hour and start.hour + start.minute and start.date() in days and start.date() not in hours:
            hours[start.date()], place, price, sure = (start, moment(x.get("endDate"), zone)[0]), list(spot(x.get("location"))), offered(x, text), sure and not utc
    tree = plainly.alone(text, days, first)
    if not sure or days - hours.keys() or not place[0]:
        read, venue, cost = plainly.behind(text, at, days if not sure else days - hours.keys() or days, first, tree)
        for on, (start, end) in read.items():
            if sure and on in hours:
                continue
            midnight = datetime(on.year, on.month, on.day)
            hours[on] = midnight + timedelta(minutes=start), midnight + timedelta(minutes=end) if end else None
        place[0], price = place[0] or venue, price or cost
    if place[2] is None and len(spots := set(_ON_MAP.findall(text))) == 1:
        place[2:] = map(float, *spots)
    said, until = plain(text) if "Recurring " in text else "", ""
    if m := RECURS.search(said):
        run = re.search(r"\b([A-Z][a-z]{2})[a-z]*\.? \d{1,2}(?:st|nd|rd|th)?,? 20\d\d,? (?:to|through|until|-|\u2013|\u2014) ([A-Z][a-z]{2})[a-z]*\.? (\d{1,2})(?:st|nd|rd|th)?,? (20\d\d)", said[max(0, m.start() - 300):m.end() + 300])
        until = f"{run[4]}-{MONTHS[run[2]]:02}-{int(run[3]):02}" if run and run[2] in MONTHS else ""
    noted = {"recurs": m[0].strip() if m else "", "until": until, "hours": {str(d): [h and h.isoformat("T", "minutes") for h in hours[d]] if d in hours else None for d in days}, "place": place, "price": price}
    if not m and (run := also_on(plainly.buttons(tree) if tree is not None else [], hours, plays, first)):
        noted["run"] = run
    if who := plainly.meant(tree, days, first):
        noted["who"] = who
    return noted


def labelled(web, events, pages, first, zone):
    """Asks the page of each of these events for whom it is, where the calendar itself didn't say so. Libraries plan much for children, and only there every evening has such a label."""
    left, today = web.deep, date.today()
    for e in sorted(events, key=lambda e: e.start):
        if e.who or not e.url.startswith("http") or e.url.split("#")[0] in pages:
            continue
        said = web.notes.get(e.url)
        if left and (not said or str(e.start.date()) not in said["hours"] or (today - date.fromisoformat(said["read"])).days > 21):
            left -= 1
            try:
                said = web.notes[e.url] = {"read": str(today), **opened(web, e.url, {e.start.date()}, first, zone)}
            except (Broken, Closed):
                pass
        e.who = said.get("who", "") if said else ""


def also_on(said, hours, plays, first):
    """A show's other performances, by the lines of its page and by the page's data (plays): [[start, end]], as texts. hours: {day: (start, end)}, as far as they are known."""
    minutes = lambda on, at: round((at - datetime(on.year, on.month, on.day)).total_seconds() / 60)
    known = {on: (minutes(on, start), minutes(on, end) if end and start < end < start + timedelta(hours=12) else None) for on, (start, end) in hours.items()}
    found = {on: [*shows] for on, shows in runs.others(said, known, first).items()} if known else {}
    names = {name for name, start, _ in plays if start.date() in known and abs(known[start.date()][0] - minutes(start.date(), start)) < 6}
    for name, start, end in sorted(plays, key=lambda x: x[1]):
        on, at = start.date(), minutes(start.date(), start)
        there, stop = found.setdefault(on, []), minutes(on, end) if end and start < end < start + timedelta(minutes=runs.LONGEST) else None
        if name in names and on >= first and runs.apart(at, stop, [*([known[on]] if on in known else []), *there]):
            there.append((at, stop))
    return [[(datetime(on.year, on.month, on.day) + timedelta(minutes=m)).isoformat("T", "minutes") if m else None for m in show] for on in sorted(found) if on <= first + timedelta(60) for show in sorted(found[on])]


# ---- pages that carry their events as data for their own scripts, whatever each of them calls it ----

NAMES = ("title", "name", "eventname", "eventtitle", "posttitle", "summary", "headline")
STARTS = ("startutc", "startsatutc", "dateutc", "dateiso", "datets", "startdatetime", "datestart", "startdate", "eventstartdate", "eventstart", "start", "startsat", "startat", "begin", "begins", "begindate", "tsstart", "starttimestamp", "startson", "eventdate", "showdate", "datetime", "startdatelocal", "starttime", "dtstart", "date", "when", "day")
HOURS = ("starttime", "eventstarttime", "eventtime", "showtime", "timestart", "begintime", "time", "hour")
ENDS = ("date2utc", "date2iso", "date2ts", "enddatetime", "dateend", "enddate", "eventenddate", "eventend", "end", "endsat", "endat", "tsend")
CARRIES = re.compile(r"""(?:"|\\"|&quot;)(?:ts_?start|(?:event_?)?(?:date_?)?start\w*|begin\w*|event_?date|show_?date|datetime|date)(?:"|\\"|&quot;)\s*:\s*(?:"|\\"|&quot;)?(?:20(?:26|27|28)[-/]?[01]\d|1[789]\d{8})""", re.I)


def data_in(text):
    """Every piece of data (JSON) in a page: in its scripts, in the attributes of its elements, and inside other data."""
    reader = json.JSONDecoder(strict=False)

    def pieces(code, deep=0):
        at, opening = 0, re.compile(r"[\[{]\s*(?:[\[{]\s*)?\"")
        while m := opening.search(code, at):
            try:
                x, at = reader.raw_decode(code, m.start())
            except (ValueError, RecursionError):
                at = m.start() + 1
                continue
            yield x
            if deep < 2:
                yield from nested(x, deep + 1)

    def nested(x, deep):
        todo = [x]
        while todo:
            y = todo.pop()
            if isinstance(y, dict):
                todo += y.values()
            elif isinstance(y, list):
                todo += y
            elif isinstance(y, str) and len(y) > 100 and '"' in y and CARRIES.search(y):
                yield from pieces(y, deep)

    if text.lstrip()[:1] in ("{", "["):  # the address gives nothing else
        yield from pieces(text)
    for kind, code in re.findall(r"<script([^>]*)>(.*?)</script>", text, re.S | re.I):
        if "ld+json" not in kind and CARRIES.search(code):
            yield from pieces(code)
    for _, code in re.findall(r"=([\"'])\s*([\[{](?:(?!\1).){100,})\1", text, re.S):
        if CARRIES.search(code):
            yield from pieces(html.unescape(code))


def carried(web, address, first, last, zone):
    """Pages that hold their events as data for their own scripts. More addresses may follow, separated by spaces. The part after a # is the page a person should be sent to."""
    address, _, home = address.partition("#")
    pages = leaves(web, address, first, last)
    out = gleaned(((x, at) for text, at in pages for x in data_in(text)), first, last, zone, sum((hours_on(text) for text, _ in pages), Counter()))
    for e in out if home else ():
        e.url = home
    return out


def gleaned(pieces, first, last, zone, shown=Counter()):
    """The events in pieces of data, whatever each site calls their parts. Takes (data, address of the page) one by one, and the hours those pages show."""
    out, both = {}, []
    for piece, at in pieces:
        todo = [(piece, None)]
        while todo:
            x, around = todo.pop()
            if isinstance(x, dict):
                e, raw = told_by({re.sub(r"[^a-z\d]", "", k.lower()): v for k, v in x.items() if isinstance(k, str)}, at, zone)
                if e:
                    if around and around[0] == e.title and around[1] != e.start:
                        out.pop(around, None)  # a run that holds its single evenings, which know their hours better
                    around = e.title, e.start
                    if around not in out:
                        out[around] = e
                        if raw:
                            both.append((e, raw))
            if isinstance(x, (list, dict)):
                todo += [(y, around) for y in (x.values() if isinstance(x, dict) else x) if isinstance(y, (list, dict))]
    both = [(e, raw) for e, raw in both if out.get((e.title, e.start)) is e]
    clocks(both, shown)
    return repeating([e for e in out.values() if first <= e.start.date() <= last and e.start.hour + e.start.minute])


def told_by(x, at, zone):
    """One event out of one piece of data, or nothing: (event, its start as it is written when that says it is UTC)."""
    title = next((v.get("rendered") if isinstance(v, dict) else v for k in NAMES if (v := x.get(k))), "")
    title = plain(title) if isinstance(title, str) else ""
    if not 3 <= len(title) <= 160 or x.get("allday") in (True, 1, "1", "true") or x.get("alldayevent") in (True, 1, "1", "true") or x.get("hastime") is False or x.get("isvirtual") is True or x.get("isonline") is True:
        return None, None
    if any(x.get(k) in (True, 1, "1", "true") for k in ("cancelled", "canceled", "iscancelled", "iscanceled", "past", "ispast", "isallday")) or re.search("cancel|postpon|draft", str(x.get("status") or x.get("eventstatus") or ""), re.I):
        return None, None
    place = next((v for k in ("venue", "venuename", "location", "locationname", "eventlocation", "place", "room") if (v := x.get(k)) and isinstance(v, (str, dict))), "")
    inner = {re.sub(r"[^a-z]", "", str(k).lower()): v for k, v in place.items()} if isinstance(place, dict) else {}
    venue = next((v for k in ("name", "title", "venue", "venuename", "locationname") if isinstance(v := inner.get(k), str)), "") if inner else place if isinstance(place, str) else ""
    start = raw = None
    for k in STARTS:
        v = x.get(k)
        if v is None or isinstance(v, (dict, list, bool)) or k in ("date", "when", "day") and not (place or any(x.get(h) for h in HOURS)):
            continue
        start, raw = instant(v, x, zone, k.endswith("utc"))
        if start:
            break
    if not start or not start.hour + start.minute:  # midnight is what calendars write when nobody gave an hour
        return None, None
    end = next((instant(x[k], {}, zone, k.endswith("utc"))[0] for k in ENDS if isinstance(x.get(k), (str, int, float)) and not isinstance(x.get(k), bool)), None)
    links = [x.get(k) for k in ("url", "permalink", "eventurl", "detailurl", "detailsurl", "link", "href", "pageurl", "fullurl", "canonicalurl")]
    links = [v.get("href") or v.get("url") if isinstance(v, dict) else v for v in links]
    link = next((v for v in links if isinstance(v, str) and re.match(r"(https?:)?/|[\w-]+(/|\.html?)", v.strip())), "")
    try:
        link = urllib.parse.urljoin(at, html.unescape(link).strip()) if link else at
    except ValueError:
        link = at
    cost = next((plain(v) for k in ("cost", "price", "ticketprice", "admission", "priceformatted") if isinstance(v := x.get(k), str) and re.search(r"\$|free", v, re.I)), "")
    spots = {**inner, **{k: v for k, v in x.items() if k in ("latitude", "longitude", "lat", "lng", "lon")}}
    lat, lon = number(spots.get("latitude") or spots.get("lat")), number(spots.get("longitude") or spots.get("lng") or spots.get("lon"))
    kinds = x.get("categories") or x.get("category") or x.get("tags") or ""
    kinds = names(kinds) if isinstance(kinds, list) else plain(kinds) if isinstance(kinds, str) else ""
    return Event(title, plain(venue)[:120], start, end if end and end > start else None, link, cost[:60], kinds[:200], "", plain(inner.get("city") or x.get("citystate") or "").split(",")[0][:40] if isinstance(inner.get("city") or x.get("citystate") or "", str) else "", lat, lon), raw


def instant(v, x, zone, theirs=False):
    """A start however it is written, with the hour from its own field when it stands apart: (on the clock of the place, as written when that says UTC)."""
    if isinstance(v, (int, float)) or isinstance(v, str) and re.fullmatch(r"1[789]\d{8}(\d{3})?", v.strip()):
        n = float(v)
        n = n / 1000 if n > 1e11 else n
        return (datetime.fromtimestamp(n, ZoneInfo(zone)).replace(tzinfo=None, second=0, microsecond=0), None) if 1.7e9 < n < 2e9 else (None, None)
    if not isinstance(v, str) or not 6 <= len(v) <= 60:
        return None, None
    at, hour, utc = moment(v + "Z" if theirs and re.search(r"[T ]\d\d:\d\d(:\d\d)?(\.\d+)?$", v) else v, zone)
    if at and hour and (at.hour or at.minute or not any(x.get(h) for h in HOURS)):
        return at, moment(re.sub(r"(Z|[+-]00:?00)$", "", v.strip()), zone)[0] if utc and not theirs else None
    if not at:
        m = re.match(r"(?:(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+)?(?:(\d{1,2})/(\d{1,2})/(20\d\d)|([a-z]{3})[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d\d))\b(.*)$", v.strip(), re.I)
        month = m and (int(m[1]) if m[1] else MONTHS.get(m[4].title()))
        if not month:
            return None, None
        try:
            at = datetime(int(m[3] or m[6]), month, int(m[2] or m[5]))
        except ValueError:
            return None, None
        x = {"time": m[7]} if re.search(r"\d", m[7]) else x
    for h in HOURS:
        said = x.get(h)
        if isinstance(said, str) and said.strip():
            m = re.search(r"(?:^|T|\s)(\d\d):(\d\d)(?::\d\d)?(?:\.\d+)?(?:$|[Z+-])", said) if not re.search(r"\d\s*[ap]\.?m", said, re.I) else None
            start = int(m[1]) * 60 + int(m[2]) if m else plainly.hours_of(said)[0]
            if start:
                return at.replace(hour=0, minute=0) + timedelta(minutes=start), None
    return None, None


def hours_on(text):
    """The hours a page shows to people, and how often each: minutes after midnight."""
    return Counter(int(h) % 12 * 60 + int(m or 0) + 720 * (half in "pP") for h, m, half in re.findall(r"\b(1[0-2]|0?[1-9])(?::([0-5]\d))?\s?([ap])\.?m\b", visible(text), re.I))


def clocks(both, shown=Counter()):
    """Some sites write their own hours but call them UTC. The true reading is the one that the page shows to people, or else the one that puts more of them in the evening."""
    good = lambda at: 16 <= at.hour + at.minute / 60 <= 22.1
    stands = lambda starts: sum(min(n, shown[at]) for at, n in Counter(s.hour * 60 + s.minute for s in starts).items())
    if not any(raw.hour or raw.minute for _, raw in both):  # these are days, and nobody gave an hour
        for e, raw in both:
            e.start = raw
    written, turned = stands(raw for _, raw in both), stands(e.start for e, _ in both)
    if written == turned or 2 * max(written, turned) < len(both):  # an hour or two of these may just as well be when the house opens and closes
        written, turned = sum(good(raw) for _, raw in both), sum(good(e.start) for e, _ in both)
    if written > turned:
        for e, raw in both:
            e.end = e.end + (raw - e.start) if e.end else None
            e.start = raw


# ---- site builders that small places use ----

STACK = re.compile(r"<article[^>]*class=\"[^\"]*eventlist-event.*?</article>", re.S)


def stacked(text, at, first, last):
    """The list of events that Squarespace draws, exactly as its marks say."""
    out = []
    for block in STACK.findall(text):
        name = re.search(r"class=\"[^\"]*eventlist-title-link[^\"]*\"[^>]*>(.*?)</a>|<h1[^>]*eventlist-title[^>]*>(.*?)</h1>", block, re.S)
        link = re.search(r"href=\"([^\"]+)\"[^>]*class=\"[^\"]*eventlist-title-link|class=\"[^\"]*eventlist-title-link[^\"]*\"[^>]*href=\"([^\"]+)\"|<a[^>]*href=\"([^\"]+)\"", block)
        days = re.findall(r"datetime=\"(\d{4}-\d\d-\d\d)\"", block)
        hours = re.findall(r"<time[^>]*class=\"[^\"]*event-time-(?:12hr|localized)[^>]*>\s*(\d{1,2}):(\d\d)(?:\s*([AP])\.?M)?", block, re.I)
        on = re.findall(r"<time[^>]*class=\"[^\"]*event-time-(?:12hr|localized)[^>]*datetime=\"(\d{4}-\d\d-\d\d)\"", block)
        if not name or not days or not hours:
            continue
        day = date.fromisoformat((on or days)[0])
        clock = [datetime.combine(day, datetime.min.time()) + timedelta(hours=int(h) % 12 + 12 * (ap.upper() == "P") if ap else int(h), minutes=int(m)) for h, m, ap in hours[:2]]
        end = clock[1] if len(clock) > 1 else None
        if end and len(on) > 1 and on[1] != on[0]:
            end += date.fromisoformat(on[1]) - day
        elif end and end <= clock[0]:
            end += timedelta(1)
        show = re.search(r"\bshow(?: ?times?|s)?(?: (?:starts?|begins?))?(?: at)?:? ?(\d{1,2})(?::(\d\d))? ?([ap])\.?m", plain(block), re.I)
        if show and end:  # some give the hours of the house, and say below when the show is
            begins = datetime.combine(day, datetime.min.time()) + timedelta(hours=int(show[1]) % 12 + 12 * (show[3].lower() == "p"), minutes=int(show[2] or 0))
            clock[0] = begins if clock[0] < begins < min(end, clock[0] + timedelta(hours=4)) else clock[0]
        called = plain(next(g for g in name.groups() if g is not None))
        if not plainly.undated(called):  # "Saturday, December 26": who is on stands below it
            below = re.search(r"class=\"eventlist-(?:excerpt|description)\"[^>]*>(.*?)</div>", block, re.S)
            called = ", ".join([s for p in re.split(r"</?(?:p|br|h\d|li)\b[^>]*>", below[1]) if (s := plainly.fit(plain(p))) and not re.search(r"\btba\b|presents\W*$", s, re.I)][:3]) if below else ""
        place = re.search(r"eventlist-meta-address[^>]*>(.*?)(<a |<span class=\"eventlist-meta-address-maplink|</li>)", block, re.S)
        url = urllib.parse.urljoin(at, html.unescape(next((g for g in link.groups() if g), ""))) if link else at
        if first <= day <= last and called:
            out.append(Event(called, plain(place[1]) if place else "", clock[0], end, url))
    return out


def squarespace(web, address, first, last, zone):
    """The events page of a Squarespace site, as a visitor sees it."""
    out = []
    for text, at in leaves(web, address, first, last):
        if "eventlist" not in text:
            raise Broken("no list of events on the page")
        out += stacked(text, at, first, last)
    return out


def wix_way(text, slugs):
    """What stands between a Wix site and the page of one event. The site says it itself, in the links on the page or in its own list of pages,
    where "Event Details & Registration" lies at "event-details", "events", "event-details-1" and so on. A wrong one ends at "Page Not Found"."""
    for slug in slugs[:12]:
        if m := re.search(r"/([\w-]+)/" + re.escape(slug) + r"(?![\w-])", text):
            return m[1]
    for title, way in re.findall(r'"title":"([^"]{0,80})","pageUriSEO":"([\w-]+)"', text):
        if re.search(r"event.{0,12}(detail|info|regist)|detail.{0,8}event", f"{title} {way}", re.I):
            return way
    m = re.search(r"/(event-details(?:-registration)?|event-info|events)/", text)
    return m[1] if m else "event-details"


def wix(web, address, first, last, zone):
    """The events of a Wix site, from the data the page carries for its own calendar."""
    text, at = web.text(address)
    found, out = {}, []

    def walk(x, deep=0):
        if deep > 14:
            return
        if isinstance(x, list):
            for y in x:
                walk(y, deep + 1)
        elif isinstance(x, dict):
            if isinstance(x.get("scheduling"), dict) and x.get("title"):
                found[x.get("id") or x["title"]] = x
            else:
                for y in x.values():
                    if isinstance(y, (list, dict)):
                        walk(y, deep + 1)

    for block in re.findall(r"<script[^>]*type=\"application/json\"[^>]*>(.*?)</script>", text, re.S):
        if '"scheduling"' in block:
            try:
                walk(json.loads(block))
            except ValueError:
                pass
    root = "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(at))
    way = wix_way(text, [x["slug"] for x in found.values() if x.get("slug")])
    for x in found.values():
        when = x["scheduling"].get("config") or {}
        if when.get("scheduleTbd") or not when.get("startDate"):
            continue
        start, _, _ = moment(when["startDate"], when.get("timeZoneId") or zone)
        end, _, _ = moment(when.get("endDate"), when.get("timeZoneId") or zone)
        place = x.get("location") or {}
        spot_ = place.get("coordinates") or {}
        low = (((x.get("registration") or {}).get("ticketing") or {}).get("lowestTicketPrice") or {}).get("amount")
        if place.get("type") == "ONLINE" or not start or not first <= start.date() <= last:
            continue
        out.append(Event(plain(x["title"]), plain(place.get("name")), start, end, f"{root}/{way}/{x['slug']}" if x.get("slug") else at,
                         f"From ${float(low):g}" if low and re.fullmatch(r"[\d.]+", str(low)) else "", "", "", "", number(spot_.get("lat")), number(spot_.get("lng"))))
    return out


def comes_back(words, on, last):
    """The days after this one of what comes back by itself, in the words of SpotHopper: "Every Tuesday", "Every Weekday (Mon - Fri)",
    "Fridays and Saturdays every week", "Thursdays every 2 weeks", "Monthly on every third Friday"."""
    m = re.match(r"(?:Monthly on )?every (first|second|third|fourth|last|weekday)?|.*\bevery (?:(\d+) )?weeks?$", words, re.I)
    days = {d[:3] for d in re.findall(r"\b(?:Sun|Mon|Tues|Wednes|Thurs|Fri|Satur)(?=day)", words)}
    nth, weeks = (m[1] or "").lower() if m else "", int(m[2] or 1) if m else 1
    if nth == "weekday":
        nth, days = "", {"Mon", "Tue", "Wed", "Thu", "Fri"}
    if not m or on.strftime("%a") not in days:
        return []
    after, week = [on + timedelta(n) for n in range(1, (last - on).days + 1)], on - timedelta(on.weekday())
    if nth:
        return [d for d in after if d.strftime("%a") in days and ((d + timedelta(7)).month != d.month if nth == "last" else (d.day + 6) // 7 == ("first", "second", "third", "fourth").index(nth) + 1)]
    return [d for d in after if d.strftime("%a") in days and (d - week).days // 7 % weeks == 0]


def spothopper(web, address, first, last, zone):
    """SpotHopper: the site builder of thousands of bars and restaurants. Its page of events is a list, a list of cards, or a month with a box for every day."""
    out = {}
    text, at = web.text(address)
    tree, at = plainly.grown(text), at if "/-events" in at else at.split("?")[0]
    if tree is None:
        return []
    words = lambda x, way: plainly.squeeze(" ".join(x.xpath(f"(.//*[{way}])[1]//text()")))
    is_ = lambda name: f"contains(concat(' ',normalize-space(@class),' '),' {name} ')"
    ready_made, said, boxes = set(), {}, tree.xpath(f"//*[{is_('day-card')} and @data-date]")
    for x in tree.xpath(f"//*[{is_('event-text-holder')}]"):
        about = (x.xpath(".//*[@data-event-id]") or [None])[0]
        key = about.get("data-event-id") if about is not None else ""
        if about is not None and about.get("data-spot-promotion-id"):
            ready_made.add(key)  # "National Pizza Day" and the like, put there for every customer
            continue
        title, text = words(x, "self::h2"), " | ".join(plainly.lines(x))
        name = plainly.fit(title)
        day = next((m for h in x.xpath(f".//h3|.//*[{is_('event-day')}]") if (m := plainly.DAYS[0].search(plainly.squeeze(h.text_content())))), None)
        on, proof = plainly.day_of(day, first) if day else (None, 0)
        start, end = plainly.hours_of(words(x, is_("event-time")))
        start, end = (plainly.hours_of(title)[0], None) if plainly.hours_of(title)[0] else (start, end)  # "Trivia at 7pm" knows better than the form it was typed into
        said[key] = plainly.cost_in(text)
        if name and on and proof > 0 and start and not re.search("daily|weekly|starting on", words(x, is_("event-day")), re.I):
            here = key or next(iter(x.xpath("(ancestor::section/@id)[last()]")), "")
            again = about is not None and about.get("data-is-recurring") == "true"
            rule = plainly.squeeze(about.getnext().text_content()) if again and about.getnext() is not None else ""
            for later in (on, *(() if boxes else comes_back(rule, on, last))):  # a month with boxes shows every one of them
                out[name.lower(), later, start] = (name, later, start, end, f"{at}#{here}" if here else at, said[key], again)
    for box in boxes:
        on = date.fromisoformat(box.get("data-date"))
        for x in box.xpath(f".//*[{is_('calendar-day-event')}]"):
            key, title = x.get("data-event-id"), words(x, is_("ev-title"))
            name, (start, end) = plainly.fit(title), plainly.hours_of(words(x, is_("ev-time")))
            start, end = (plainly.hours_of(title)[0], None) if plainly.hours_of(title)[0] else (start, end)
            if name and start and key not in ready_made:
                out.setdefault((name.lower(), on, start), (name, on, start, end, at, said.get(key, ""), False))
    midnight = lambda on: datetime(on.year, on.month, on.day)
    return repeating([Event(plain(name), "", midnight(on) + timedelta(minutes=start), midnight(on) + timedelta(minutes=end) if end else None, link, price, again=again)
                      for name, on, start, end, link, price, again in out.values() if first <= on <= last])


def livewhale(web, base, first, last, zone):
    """LiveWhale: the calendar of some universities, a hundred events at a time."""
    out, ask = [], f"{base}/live/json/events/max/1000/start_date/{first}/end_date/{last}/response_fields/location,event_types"
    for _ in range(12):
        got = web.json(ask)
        for e in got.get("data") or [] if isinstance(got, dict) else []:
            start, hour, _ = moment(e.get("date_iso"), zone)
            if not start or not hour or e.get("is_all_day") or e.get("is_canceled") or str(e.get("online_type") or "").lower() == "online" or not first <= start.date() <= last:
                continue
            where = e.get("location")
            place, kinds = plain(where.get("title") if isinstance(where, dict) else where), e.get("event_types") or []
            out.append(Event(plain(e.get("title")), place, start, moment(e.get("date2_iso"), zone)[0], e.get("url") or base + "/", plain(e.get("cost")), names(kinds) if isinstance(kinds, list) else plain(kinds), again=bool(e.get("repeats"))))
        ask = (got.get("links") or {}).get("next") if isinstance(got, dict) else None
        if not ask:
            break
    return repeating(out)


def simpleview(web, base, first, last, zone):
    """Simpleview: the calendar of most tourist offices, asked the way their own pages ask."""
    word = web.text(f"{base}/plugins/core/get_simple_token/")[0].strip().strip('"')
    if not re.fullmatch(r"[\w-]{8,100}", word):
        raise Broken("no word to ask with")
    edge = lambda day: {"$date": datetime(day.year, day.month, day.day, tzinfo=ZoneInfo(zone)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")}
    out, skip = [], 0
    while skip < 6000:
        ask = {"filter": {"active": True, "date_range": {"start": edge(first), "end": edge(last)}},
               "options": {"limit": 200, "skip": skip, "count": True, "castDocs": False, "sort": {"date": 1, "rank": 1, "title_sort": 1}, "hooks": [],
                           "fields": {k: 1 for k in ("_id", "recid", "title", "url", "location", "date", "startDate", "endDate", "startTime", "endTime", "times", "recurrence", "admission", "latitude", "longitude", "city", "address1", "categories", "listing.title", "listing.city")}}}
        got = web.json(f"{base}/includes/rest_v2/plugins_events_events_by_date/find/?json={urllib.parse.quote(json.dumps(ask, separators=(',', ':')))}&token={urllib.parse.quote(word)}")
        docs = (got.get("docs") or {}).get("docs") or [] if isinstance(got, dict) else []
        for e in docs:
            day, start = moment(e.get("date") or e.get("startDate"), zone)[0], re.match(r"(\d{1,2}):(\d\d)", str(e.get("startTime") or ""))
            house = e.get("listing") if isinstance(e.get("listing"), dict) else {}
            if not day or not start or not e.get("title") or not first <= day.date() <= last:
                continue
            at = datetime(day.year, day.month, day.day, int(start[1]) % 24, int(start[2]))
            end = re.match(r"(\d{1,2}):(\d\d)", str(e.get("endTime") or ""))
            stop = at.replace(hour=int(end[1]) % 24, minute=int(end[2])) if end else None
            until = moment(e.get("endDate"), zone)[0]
            for on in [at.date(), *recurring(str(e.get("recurrence") or ""), at.date(), min(last, until.date()) if until else last)]:
                ahead = on - at.date()
                out.append(Event(plain(e["title"]), plain(e.get("location") or house.get("title")), at + ahead, stop + timedelta(stop < at) + ahead if stop else None, urllib.parse.urljoin(base, str(e.get("url") or "")), plain(e.get("admission")), names(e.get("categories"), "catName"), "",
                                 plain(e.get("city") or house.get("city")), number(e.get("latitude")), number(e.get("longitude")), again=on != at.date()))
        skip += len(docs)
        if len(docs) < 200:
            break
    return repeating(list({(e.title, e.venue, e.start): e for e in out}.values()))


def civicplus(web, root, first, last, zone):
    """CivicPlus: the calendar of many cities and counties, a page for every month."""
    out, month = {}, first.replace(day=1)
    while month <= last:
        text, at = web.text(f"{root}/calendar.aspx?view=list&year={month.year}&month={month.month}&CID=0")
        tree = plainly.grown(text)
        for x in tree.xpath("//*[@itemscope and contains(@itemtype,'schema.org/Event')]") if tree is not None else ():
            e = next(iter(itemized([x])), {})
            start, hour, _ = moment(e.get("startDate"), zone)
            if not e.get("name") or not start or not hour or not first <= start.date() <= last or not start.hour + start.minute:
                continue
            link = "".join(x.xpath("(preceding::a[starts-with(@id,'eventTitle_')])[last()]/@href"))
            _, until = plainly.hours_of("".join(x.xpath("string((preceding::div[@class='date'])[last()])")))
            end = datetime(start.year, start.month, start.day) + timedelta(minutes=until) if until else None
            name, town, _, _ = spot(e.get("location"))
            out.setdefault((e["name"], start), Event(plain(e["name"]), "" if name == "Event Location" else name, start, end if end and end > start else None, urllib.parse.urljoin(at, link) if link else at, "", "", "", town))
        month = (month + timedelta(32)).replace(day=1)
    return repeating(list(out.values()))


OFFICE = re.compile(r"\b(meetings?|hearing|committee|commission|city council|board of|clos(ed|ures?))\b", re.I)


def opencities(web, address, first, last, zone):
    """OpenCities: the websites of many cities. Its list gives names and first days; the hours, the place and all the other days stand on each event's own page. What those pages said is noted for some days (web.notes)."""
    out, seen, left, today, turn, turns, name = [], set(), web.deep, date.today(), 1, 1, ""
    while turn <= min(turns, 8):
        try:
            text, at = web.text(address if turn == 1 else f"{address}{'&' if '?' in address else '?'}dlv_{name}=(pageindex={turn})")
        except Broken:
            if turn == 1:
                raise
            break
        tree = plainly.grown(text)
        for x in tree.xpath("//*[contains(concat(' ',@class,' '),' list-item-container ')]") if tree is not None else ():
            what, street, kinds, d, m, y = (plainly.squeeze(" ".join(e.text_content() for e in x.xpath(f".//*[contains(@class,'{c}')]")[:1])) for c in ("list-item-title", "list-item-address", "tagged-as-list", "part-date", "part-month", "part-year"))
            link = urllib.parse.urljoin(at, next(iter(x.xpath(".//a/@href")), ""))
            if not what or link in seen or not (d.isdigit() and y.isdigit() and m[:3] in MONTHS) or date(int(y), MONTHS[m[:3]], int(d)) > last or OFFICE.search(f"{what} {kinds}"):
                continue
            seen.add(link)
            said = web.notes.get(link)
            if (not said or (today - date.fromisoformat(said["read"])).days > 5) and left:
                left -= 1
                try:
                    said = web.notes[link] = {"read": str(today), **event_of_city(web, link, street, first, last)}
                except (Broken, Closed):
                    pass
            if said:
                name = name or said["list"]
                for start, end in filter(None, said["hours"].values()):
                    out.append(Event(what, said["place"][0], datetime.fromisoformat(start), datetime.fromisoformat(end) if end else None, link, said["price"], re.sub(r"^Tagged as:[\s,]*", "", kinds), "", *said["place"][1:]))
        more = re.search(r"seamless-pagination-info[^>]*>\s*Page\s+\d+\s+of\s+(\d+)", text)
        turn, turns = turn + 1, int(more[1]) if more and name else 1
    return repeating([e for e in out if first <= e.start.date() <= last])


def event_of_city(web, link, street, first, last):
    """The page of one event at OpenCities: its hours for every day, its place, its price, and what the list is called that it came from."""
    text, _ = web.text(link)
    tree, hours = plainly.grown(text), {}
    for x in tree.xpath("//*[contains(@class,'multi-date-item')]") if tree is not None else ():
        a, b = (["".join(x.get(f"data-{way}-{part}") or "") for part in ("year", "month", "day", "hour", "mins")] for way in ("start", "end"))
        if not all(p.isdigit() for p in a):
            continue
        start = datetime(*map(int, a))
        end = datetime(*map(int, b)) if all(p.isdigit() for p in b) else None
        if first <= start.date() <= last and start.hour + start.minute:
            hours.setdefault(str(start.date()), [start.isoformat("T", "minutes"), end.isoformat("T", "minutes") if end and timedelta(0) < end - start < timedelta(hours=18) else None])
    one = lambda c: plainly.squeeze(" ".join(e.text_content() for e in tree.xpath(f"//*[contains(@class,'{c}')]")[:1])) if tree is not None else ""
    parts = [p.strip() for p in street.split(",") if p.strip()]
    n = next((i for i, p in enumerate(parts) if p[0].isdigit()), 0)  # "Bayfront Park, 301 Biscayne Blvd": what stands before the street
    venue = parts[n - 1] if n and not re.match(r"(suite|unit|room|floor|building|bldg)\b", parts[n - 1], re.I) else parts[n] if parts else ""
    lat, lon = ([number(p) for p in one("gmap-latlong").split(",")] + [None, None])[:2]
    price = re.search(r"side-box-cost[^>]*>(?!\s*Cost\s*<)([^<]{2,80})<", text)
    called = re.search(r"[?&;]dlv_([^=\"']+)=\(", text)
    return {"hours": hours or {str(last): None}, "place": [venue, "", lat, lon], "price": plain(price[1]) if price else "", "list": called[1].replace(" ", "%20") if called else ""}


# ---- the ticket windows of theaters ----

def crowdwork(web, house, first, last, zone):
    """Crowdwork: the ticket window of many improv and comedy theaters. A show comes with all its dates."""
    out = []
    for x in web.json(f"https://crowdwork.com/api/v2/{house}/shows").get("data") or []:
        price = str((x.get("cost") or {}).get("formatted") or "").split(" (")[0]
        for day in x.get("dates") or []:
            start, hour, _ = moment(day, zone)
            if hour and x.get("status") == "active" and first <= start.date() <= last:
                own = (x.get("date_overrides") or {}).get(day) or {}
                out.append(Event(plain(own.get("name")) or plain(x["name"]), plain(x.get("venue")), start, None, x["url"], price, names((x.get("tags") or {}).get("public"))))
    return repeating(out)


# What a garden or a museum sells at its gate all day, beside the evenings it holds.
GATE = re.compile(r"\b(admissions?|(timed|advance) (entry|tickets?)|entry|member(s|ship)?( tickets?)?|donat\w+|parking|gift (cards?|certificates?)|passes|day pass|subscriptions?|packages?|field trips?|school (groups?|shows?|tours?|matinees?)|student matinees?|group (sales|visits?)|camps?)\b", re.I)


def tnew(web, root, first, last, zone):
    """Tessitura: the ticket window of many symphonies, operas and theaters. Its list of events asks for the nights with a word it was given."""
    word = re.search(r'name="__RequestVerificationToken"[^>]*value="([^"]+)"', web.text(f"{root}/events")[0])
    said = web.json(f"{root}/api/products/productionseasons", send={"keywordIds": None, "startDate": f"{first}T00:00", "endDate": f"{last}T23:59"}, RequestVerificationToken=word[1] if word else "")
    out = []
    for x in (said if isinstance(said, list) else said.get("productions") or []):
        days, what = {}, plain(x.get("productionTitle"))
        for e in x.get("performances") or []:
            start, hour, _ = moment(e.get("iso8601DateString"), zone)
            if hour and first <= start.date() <= last and e.get("isPerformanceVisible") is not False and e.get("displayDate") not in (None, "null"):
                days.setdefault(start.date(), []).append((start, e))
        for times in days.values():
            times.sort(key=lambda t: t[0])
            some = times[:1] if len(times) > 3 else times  # let in every quarter of an hour: one evening, not twenty
            for start, e in some:
                title = what or plain(e.get("performanceTitle"))
                link = urllib.parse.urljoin(root, e.get("actionUrl") or x.get("productionSeasonActionUrl") or "/events")
                if not GATE.search(title):
                    out.append(Event(title, "", start, times[-1][0] + timedelta(hours=1) if len(times) > 3 else None, link, "", plain(e.get("productTypeName"))))
    return repeating(out)


# ---- lists kept by one site ----

def granicus(web, address, first, last, zone):
    """Granicus: the websites of many cities, a page for every month. The pages of its events are shut to programs, so the place is known only where the name says it: "Reel Wednesday (Carlsbad City Library on Dove Lane)"."""
    out, month = {}, first.replace(day=1)
    while address and month <= last:
        text, at = web.text(address)
        tree = plainly.grown(text)
        for cell in tree.xpath("//td[starts-with(@aria-label,'Scheduled events')]") if tree is not None else ():
            day = datetime.strptime(cell.get("aria-label").split(", ", 2)[2], "%B %d, %Y")
            for x in cell.xpath(".//*[contains(@class,'calendar_item') and not(contains(@class,'calendar_items'))]") if first <= day.date() <= last else ():
                hour, _ = plainly.hours_of(x.xpath("string(.//*[@class='calendar_eventtime'])"))
                what, link = (plainly.squeeze("".join(x.xpath(f"(.//a)[1]/@{k}"))) for k in ("title", "href"))
                if hour is None or not link or OFFICE.search(what) or re.search("cancel", what, re.I):
                    continue
                told = re.match(r"(.+?)\s*\((?:.* at )?([^()]+)\)\W*$", what)
                name, inside = told.groups() if told else (what, "")
                if not re.search(r"\b(library|cent(er|re)|park|hall|plaza|theat(er|re)|museum|beach|school|church|garden|house|stadium|field|pool|gym|pier|studio|gallery)\b", inside, re.I):
                    name, inside = what, ""
                out.setdefault((name, day, hour), Event(name, inside, day + timedelta(minutes=hour), None, urllib.parse.urljoin(at, link)))
        address = urllib.parse.urljoin(at, next(iter(tree.xpath("//a[@class='next']/@href")), "")) if tree is not None else ""
        month = (month + timedelta(32)).replace(day=1)
    return repeating(list(out.values()))


def improv(web, club, first, last, zone):
    """The Improv comedy clubs of California and Pittsburgh, a page a month."""
    out, month = [], first.replace(day=1)
    while month <= last:
        text, at = web.text(f"https://improv.com/calendar/{club}/{month:%b-%Y}/".lower())
        for link, x in re.findall(r"<a class=\"item[^\"]*\"\s+href=\"([^\"]+)\"[^>]*>(.*?)</a>", text, re.S):
            name, day, hours = re.search(r"<h3>(.*?)</h3>", x, re.S), re.search(r"<dt>(\w{3})\w*</dt>\s*<dd>(\d+)", x), re.findall(r"<span>(\d{1,2}):(\d\d)\s*([ap])m</span>", x, re.I)
            room = re.search(r"class=\"city\">(.*?)</div>", x, re.S)
            if not name or not day or day[1] not in MONTHS or MONTHS[day[1]] != month.month:
                continue
            for h, m, half in hours:
                start = datetime(month.year, month.month, int(day[2]), int(h) % 12 + 12 * (half.lower() == "p"), int(m))
                if first <= start.date() <= last:
                    out.append(Event(plain(name[1]), plain(room[1]) if room else "Improv", start, None, urllib.parse.urljoin(at, html.unescape(link)), "", "comedy"))
        month = (month + timedelta(32)).replace(day=1)
    return out


def nineteen(web, region, first, last, zone):
    """19hz.info, a list of nights with electronic music that people keep by hand, one page a region."""
    text, _ = web.text(f"https://19hz.info/eventlisting_{region}.php")
    out = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", text, re.S | re.I):
        cells = [c.replace("</td>", "") for c in re.split(r"<td[^>]*>", row, flags=re.I)[1:]]
        if len(cells) < 4:
            continue
        when = re.search(r"\((\d{1,2})(?::(\d\d))?\s*([ap])m(?:\s*[-\u2013]\s*(\d{1,2})(?::(\d\d))?\s*([ap])m)?", cells[0], re.I)
        day = re.search(r"(20\d\d)/(\d\d)/(\d\d)", row)
        what = re.search(r"<a[^>]*href=['\"]([^'\"]+)['\"][^>]*>(.*?)</a>\s*(?:@\s*(.*))?$", cells[1].strip(), re.S | re.I)
        if not when or not day or not what:
            continue
        d = date(*map(int, day.groups()))
        h = int(when[1]) % 12 + 12 * (when[3].lower() == "p")
        venue, town = plain(what[3]), ""
        m = re.match(r"(.*?)\s*\(([^()]*)\)\s*$", venue)
        if m:
            venue, town = m[1], m[2]
        start, end = datetime(d.year, d.month, d.day, h, int(when[2] or 0)), None  # one in the morning is one in the morning of that day
        if when[4] and h < 17:  # what begins by day may still be on in the evening
            end = start.replace(hour=int(when[4]) % 12 + 12 * (when[6].lower() == "p"), minute=int(when[5] or 0))
            end += timedelta(end <= start)
        if first <= d <= last + timedelta(1):
            out.append(Event(plain(what[2]), venue, start, end, html.unescape(what[1]), plain(cells[3]).split("|")[0].strip(), "electronic, dj, " + plain(cells[2]), "", town))
    return out


def openmikes(web, towns, first, last, zone):
    """openmikes.org: open mics that musicians, poets and comedians keep up to date by hand, a page a town. Only what somebody has looked at within a year."""
    out, towns = {}, towns.split()
    for house, kind, town in [("poetry", "poetry", towns[0]), ("comedy", "comedy", towns[0]), *(("www", "music", town) for town in towns)]:
        try:
            tree, at = None, f"https://{house}.openmikes.org/open-mics-in-{town}"
            tree = plainly.grown(web.text(at)[0])
        except Broken:
            continue
        for x in tree.xpath("//*[contains(@class,'listEntry')]") if tree is not None else ():
            one = lambda c: next(iter(x.xpath(f".//*[contains(@class,'{c}')]")), None)
            what, when, club, street = map(one, ("listing__name", "listing__when", "listing__club", "street-address"))
            said = plainly.squeeze(when.text_content()) if when is not None else ""
            days, (start, end) = plainly.weekdays(said)[0], plainly.hours_of(said)
            if what is None or club is None or not days or start is None or plainly.SOMETIMES.search(said) or re.search(r"last updated over \d+ years? ago|last updated \d+ years? ago", x.text_content()):
                continue
            spot_ = re.search(r"sll=(-?[\d.]+)(?:%2C|,)(-?[\d.]+)", street.get("href") or "") if street is not None else None
            name = re.sub(r"\bMike\b", "Mic", plainly.squeeze(what.text_content()))
            for day in days:
                for on in plainly.turns(day, said, first, last):
                    e = Event(name, plainly.squeeze(club.text_content()), on + timedelta(minutes=start), on + timedelta(minutes=end) if end else None, urllib.parse.urljoin(at, when.get("href") or ""), "", f"open mic, {kind}", "", "",
                              number(spot_[1]) if spot_ else None, number(spot_[2]) if spot_ else None, True)
                    out.setdefault((e.venue.lower(), e.start), e)
    return list(out.values())


GAMES = {"gwd": "Geeks Who Drink Trivia", "sbt": "Small Batch Trivia", "jbl": "Jeopardy! Bar League", "bng": "Music Bingo"}


def geeks(web, _, first, last, zone):
    """Geeks Who Drink: the pub quizzes on its map, for the whole country at once. Wherever a quiz is, its hour is kept on Denver's clock."""
    home = "https://www.geekswhodrink.com"
    word = re.search(r'"gwdNonce":"(\w+)"', web.text(f"{home}/venues/")[0])
    if not word:
        raise Broken("no word to ask with")
    asks = {"action": "mb_display_mapped_events", "bounds[northLat]": 49.5, "bounds[southLat]": 24.4, "bounds[westLong]": -125, "bounds[eastLong]": -66.9, "days": "", "brands": "*", "nonce": word[1], "search": "", "startLat": 39.74, "startLong": -104.99,
            "searchInit": "false", "tlCoord": "", "brCoord": "", "tlMapCoord": "[-125, 49.5]", "brMapCoord": "[-66.9, 24.4]", "hasAll": "true"}
    text, _ = web.text(f"{home}/wp-admin/admin-ajax.php?{urllib.parse.urlencode(asks, safe='*')}")
    tree, out = plainly.grown(text), []
    for x in tree.xpath("//a[contains(@class,'quizBlock-venue')]") if tree is not None else ():
        said, clock = plainly.squeeze(" ".join(e.text_content() for e in x.xpath(".//time"))), "".join(x.xpath(".//time//@data-time"))
        start, days = plainly.hours_of(said)[0], plainly.weekdays(f"{said} {x.get('data-day') or ''}")[0]
        if clock:
            at = datetime.fromisoformat(clock[:19]).replace(tzinfo=timezone.utc).astimezone(ZoneInfo("America/Denver"))
            start = at.hour * 60 + at.minute
        if start is None or not days or not x.get("data-title"):
            continue
        what = GAMES.get(x.get("data-brand"), GAMES["gwd"])
        for day in days:
            for on in plainly.turns(day, said, first, last):
                out.append(Event(what, plain(x.get("data-title")), on + timedelta(minutes=start), None, urllib.parse.urljoin(home, x.get("href")), "", "trivia, bar", "", "", number(x.get("data-lat")), number(x.get("data-lon")), True))
    return out


# States that a city spreads into.
BORDERS = {"washington": "MD VA", "new-york": "NJ CT", "philadelphia": "NJ DE", "chicago": "IN", "boston": "NH RI", "louisville": "IN", "memphis": "MS AR", "portland": "WA", "charlotte": "SC"}


def around_us(town, state):
    """Where a town is, if it is one of our cities or lies around one of them."""
    town = re.sub(r"[^a-z]", "", town.lower())
    for key, name, _, home, lat, lon, *_ in PLACES:
        if state in (home, *BORDERS.get(key, "").split()):
            if town == re.sub(r"[^a-z]", "", name.lower()):
                return lat, lon
            around = Path(__file__).parent / "places" / f"{key}-towns.json"
            if around.exists() and town in (towns := json.loads(around.read_text())):
                return tuple(towns[town])
    return None


def mahj(web, _, first, last, zone):
    """MAHJ MAHJ: an open list (mahjmahj.co/data, CC BY 4.0) of evenings around a mahjong table, for the whole country at once. A city there is a wide region, so the town is taken from the address where it says one."""
    out = []
    for x in web.json("https://mahjmahj.co/api/events.json").get("events") or []:
        minutes, _ = plainly.hours_of(x.get("time") or "")
        if minutes is None or not re.fullmatch(r"20\d\d-\d\d-\d\d", x.get("date") or "") or (x.get("status") or "Upcoming") != "Upcoming" or not first <= date.fromisoformat(x["date"]) <= last:
            continue
        told = re.search(r",\s*([A-Z][\w .'-]+?),?\s+([A-Z]{2})\b(?:\s+\d{5})?", x.get("street_address") or "")
        where = around_us(*told.groups()) if told else around_us("San Francisco" if x.get("city") == "Bay Area" else x.get("city") or "", x.get("state") or "")
        if where:
            start = datetime.combine(date.fromisoformat(x["date"]), datetime.min.time()) + timedelta(minutes=minutes)
            out.append(Event(plain(x.get("title")), plain(x.get("venue")), start, None, x.get("source_url") or "https://mahjmahj.co", plain(x.get("cost")), "mahjong", lat=where[0], lon=where[1], beside=plain(x.get("street_address"))))
    return out


def challenge(web, _, first, last, zone):
    """Challenge Entertainment: the quizzes, music bingos and polls it holds in bars, for the whole country at once, date by date."""
    told, out = web.json("https://challengeentertainment.com/wp-content/uploads/ce-shows/shows.json"), []
    for x in told.get("shows") or []:
        bar, minutes = x.get("venue") or {}, plainly.hours_of(x.get("time") or "")[0]
        lat, lon = number(bar.get("lat")), number(bar.get("lng"))
        if lat is None or lon is None:
            lat, lon = around_us(bar.get("city") or "", bar.get("state") or "") or (None, None)
        if minutes is None or lat is None:
            continue
        name = plain(((told.get("games") or {}).get(x.get("prod")) or {}).get("label") or re.sub(r"\(.*?\)", "", x.get("pname") or ""))
        for day in x.get("dates") or []:
            if not day.get("c") and first <= (on := date.fromisoformat(day["d"])) <= last:  # c: this one is cancelled
                out.append(Event(name, plain(bar.get("name")), datetime.combine(on, datetime.min.time()) + timedelta(minutes=minutes), None, x.get("url") or "", "", "trivia, bar", "", plain(bar.get("city")), lat, lon, x.get("freq") == "Weekly"))
    return out


def nightsky(web, _, first, last, zone):
    """NASA's Night Sky Network: the evenings that astronomy clubs all over the country open to everyone, asked for the way its own calendar asks."""
    out, seen = [], 0
    while seen < 2000:
        got = web.json(f"https://nightsky.jpl.nasa.gov/json/events/?view=list&sort=start_date&event_date_begin={first}&event_date_end={last}&location_type=none&offset={seen}&limit=100")
        rows = got.get("events") or []
        for e in rows:
            on, (start, end) = re.search(r"(\d+)/(\d+)/(\d{4})", e.get("date_display") or ""), plainly.hours_of(f"{e.get('start_time_display') or ''} - {e.get('end_time_display') or ''}".strip(" -"))
            if not on or start is None or e.get("event_status_display") or e.get("end_date_display") or e.get("event_type") not in ("community", "club", "observing"):
                continue
            lat, lon = number(e.get("lat")), number(e.get("lon"))
            if lat is None or lon is None:
                lat, lon = around_us(e.get("city") or "", e.get("state") or "") or (None, None)
            if lat is None:
                continue
            day = datetime(int(on[3]), int(on[1]), int(on[2]))
            out.append(Event(plain(e.get("title")), plain(e.get("facility_name")) or plain(e.get("address1")) or plain(e.get("club")), day + timedelta(minutes=start), day + timedelta(minutes=end + 1440 * (end < start)) if end is not None else None,
                             f"https://nightsky.jpl.nasa.gov/events/{e.get('event_id')}/", "", "astronomy", "", plain(e.get("city")), lat, lon, beside=plain(e.get("club"))))
        seen += len(rows)
        if not rows or not got.get("has_more"):
            break
    return out


_ON = re.compile(rf"(?:{plainly._M}(?:\s*(?P<d>[0-3]?\d)(?:st|nd|rd|th)?\b)?|\b(?P<m2>1?\d)/(?P<d2>[0-3]?\d)\b)(?:,?\s*(?P<y>20\d\d))?", re.I)


def rests(note, told, first):
    """What stands beside a night that comes back: "ON HIATUS during December. Back on Tuesday, January 5th, 2027!" gives (the first day it is on again, the days
    that fall out), and None for the day when it rests without an end. told: when the note was written."""
    days = []
    for m in _ON.finditer(note):
        month, day = plainly.MONTH[m["m"].lower().rstrip(".")] if m["m"] else int(m["m2"]), int(m["d"] or m["d2"] or 1)
        year = int(m["y"] or told.year + (month < told.month - 6))
        try:
            days.append((date(year, month, day), bool(re.search(r"\b(back|coming|until|begins?|starts?)\b[^.!;]*$", note[:m.start()], re.I))))
        except ValueError:
            pass
    back = [d for d, starts in days if starts]
    if not back and re.search(r"\b(hiatus|closed|paused?)\b", note, re.I):
        return None, set()
    return max([first, *back]), {d for d, starts in days if not starts}


def nyctrivia(web, _, first, last, zone):
    """NYC Trivia League: the pub quizzes and bingo nights it hosts, each with a note when one rests, begins or falls out."""
    aside = lambda text: " ".join(re.findall(r"\*\*(.+?)(?:\*\*|$)", plain(text)))
    seldom = lambda note: re.search(r"\bmonthly\b", note, re.I) or plainly.SOMETIMES.search(_ON.sub(" ", note))  # "Back on January 5th" is not every fifth week
    out, front, days = [], {}, set()
    try:  # some of the notes stand only here, beside the bar's name under its day
        for m in re.finditer(r"<h3\b.*?</h3>|<p>\s*<a\s[^>]*href=\"(?P<link>[^\"]+/listings/[^\"]+)\".*?</p>", web.text("https://nyctrivialeague.com/")[0], re.S):
            if m["link"]:
                front.update({(m["link"].rstrip("/"), day): aside(m[0]) for day in days})
            else:
                days = plainly.weekdays(plain(m[0]))[0]
    except Broken:
        pass
    for page in range(1, 9):
        try:
            got = web.json(f"https://nyctrivialeague.com/wp-json/wp/v2/job-listings?per_page=100&page={page}&_fields=title,link,modified,content,meta")
        except Broken:
            if page > 1:  # past the last page it answers with an error
                break
            raise
        for e in got:
            more, told = e.get("meta") or {}, date.fromisoformat(e["modified"][:10])
            note = aside((e.get("content") or {}).get("rendered"))
            if more.get("_filled") or told < first - timedelta(730) or seldom(note):
                continue
            opens, off = rests(note, told, first)
            if not opens:
                continue
            where = plain(more.get("_job_location")).removesuffix(", USA").split(", ")
            for piece in plain(more.get("_company_tagline")).split(" + "):
                on, (start, end) = plainly.weekdays(piece)[0], plainly.hours_of(piece)
                if not on or start is None or re.search(r"\bmonthly\b", piece, re.I) or plainly.SOMETIMES.search(piece):
                    continue
                for day in on:
                    beside = front.get((e["link"].rstrip("/"), day), "")
                    again, gone = rests(beside, first, first)
                    if again and not seldom(beside):
                        out += [Event("Mixtape Bingo" if "bingo" in piece.lower() else "NYC Trivia League", plain(e["title"]["rendered"]), at + timedelta(minutes=start), None, e["link"], "", "trivia, bar", "", where[-2] if len(where) > 2 else "", again=True)
                                for at in plainly.turns(day, piece, max(opens, again), last) if at.date() not in off | gone]
        if len(got) < 100:
            break
    return out


TAPROOMS = {"Gowanus": (40.6798, -73.9822), "Greenpoint": (40.7304, -73.9578), "Governors Island": (40.6895, -74.0168), "Moynihan": (40.7518, -73.995), "Huntington": (40.872, -73.429)}


def threes(web, address, first, last, zone):
    """One list for all taprooms of Threes Brewing. The house stands behind the hours: "Doors 7:30pm. 8pm to 10pm \u00b7 Gowanus"."""
    out, on, days = [], None, {f"{d:%B} {d.day}": d for d in (first + timedelta(n) for n in range((last - first).days + 1))}
    text, at = web.text(address)
    for m in re.finditer(r"<h3[^>]*>([^<]+)</h3>|<a\b[^>]*\bhref=\"([^\"]+)\"[^>]*>\s*<span class=\"evname\">(.*?)</span>\s*<span class=\"evtime\">(.*?)</span>", text, re.S):
        if m[1]:
            on = days.get(plain(m[1]).split(", ")[-1])
            continue
        hours, _, house = plain(m[4]).rpartition(" \u00b7 ")
        start, end = plainly.hours_of(hours)
        if on and start is not None:
            begins, (lat, lon) = datetime.combine(on, datetime.min.time()), TAPROOMS.get(house, (None, None))
            out.append(Event(plain(m[3]), f"Threes Brewing, {house}" if house != "Greenpoint" else "Threes Brewing Greenpoint", begins + timedelta(minutes=start), begins + timedelta(minutes=end) if end else None,
                             urllib.parse.urljoin(at, html.unescape(m[2])), "" if "$" in m[3] + m[4] else "Free", lat=lat, lon=lon))  # "Free unless it says otherwise"
    if not out and "evname" not in text:
        raise Broken("no list of events on the page")
    return out


def nycparks(web, _, first, last, zone):
    """New York's parks: the next two weeks, as the city's open data."""
    out = []
    for e in web.json("https://data.cityofnewyork.us/resource/w3wp-dpdi.json?$limit=5000&$order=starttime"):
        (start, hour, _), (end, _, _) = moment(e.get("starttime"), zone), moment(e.get("endtime"), zone)
        if start and hour and first <= start.date() <= last:
            lat, lon = ([number(x) for x in str(e.get("coordinates") or "").split(",")] + [None, None])[:2]
            told = plain(e.get("description"))
            paid = re.search(r"((?:start(?:s|ing)?(?: at)?|from) )?(\$\s?\d[\d.,]*(?:\s?(?:-|\u2013|to)\s?\$?\d[\d.,]*)?)", told, re.I)  # "Ticket prices start at $18"
            cost = f"{'From ' if paid[1] else ''}{paid[2]}" if paid else "Free" if FREE.search(told) or FREELY.search(told) else ""
            out.append(Event(plain(e.get("title")), plain(e.get("parknames")) or plain(e.get("location")), start, end, str((e.get("link") or {}).get("url") or "").replace("http:", "https:"), cost, plain(e.get("categories")).replace(" | ", ", "), "", "", lat, lon))
    return repeating(out)


def ticketmaster(web, key, first, last, zone=None):
    """Ticketmaster's own file of every event on sale in the US. Gives (event, state, segment, genre) one by one, because it is large."""
    index = web.json(f"https://app.ticketmaster.com/discovery-feed/v2/events?apikey={urllib.parse.quote(key)}")
    us = (index.get("countries") or index).get("US") or {}
    link = (us.get("CSV") or us.get("csv") or {}).get("uri")
    if not link:
        raise Broken("no file for the US")
    with web.opener.open(link, timeout=120) as a:
        yield from ticketed(io.TextIOWrapper(io.BufferedReader(Unpacked(a)), "utf-8", "replace", newline=""), first, last)


class Unpacked(io.RawIOBase):
    """A gzipped answer, unpacked while it arrives."""

    def __init__(self, source):
        self.source, self.z, self.left = source, zlib.decompressobj(47), b""

    def readable(self):
        return True

    def readinto(self, room):
        while not self.left:
            piece = self.source.read(262_144)
            if not piece:
                self.left = self.z.flush()
                if not self.left:
                    return 0
                break
            self.left = self.z.decompress(piece)
        n = min(len(room), len(self.left))
        room[:n], self.left = self.left[:n], self.left[n:]
        return n


def ticketed(lines, first, last):
    csv.field_size_limit(10_000_000)
    rows = csv.reader(lines)
    head = [re.sub(r"[^a-z0-9]", "", h.lower()) for h in next(rows)]
    at = {h: i for i, h in enumerate(head)}

    def pick(row, *keys):
        for k in keys:
            if k in at and at[k] < len(row) and row[at[k]] not in ("", "null", "None"):
                return row[at[k]]
        return ""

    a, b = str(first), str(last)
    for row in rows:
        day = pick(row, "eventstartlocaldate")
        m = re.match(r"(\d\d)/(\d\d)/(\d\d(?:\d\d)?)$", day)
        if m:
            day = f"{int(m[3]) % 100 + 2000}-{m[1]}-{m[2]}"
        if not a <= day <= b or re.search("cancel|postpone|resched", pick(row, "eventstatus"), re.I):
            continue
        start, hour, _ = moment(f"{day} {pick(row, 'eventstartlocaltime')}".strip(), "UTC")
        if not start or not hour:
            continue
        low, high = pick(row, "minprice"), pick(row, "maxprice")
        cost = f"${float(low):g} - ${float(high or low):g}" if re.fullmatch(r"[\d.]+", low) and float(low) else ""
        segment, genre = pick(row, "classificationsegment"), " ".join(filter(None, (pick(row, "classificationgenre"), pick(row, "classificationsubgenre"), pick(row, "classificationtype"))))
        yield (Event(plain(pick(row, "eventname")), plain(pick(row, "venuename")), start, None, pick(row, "primaryeventurl"), cost, f"{segment}, {genre}", "", plain(pick(row, "venuecity")),
                     number(pick(row, "venuelatitude")), number(pick(row, "venuelongitude")), big=pick(row, "hotevent").lower() == "true"), pick(row, "venuestatecode"), segment, genre)


READERS = {f.__name__: f for f in (tribe, localist, trumba, communico, biblio, libcal, ical, page, carried, written, weekly, placed, listing, squarespace, wix, spothopper, livewhale, simpleview, civicplus, opencities, granicus, improv, nineteen, mahj, challenge, nightsky, openmikes, geeks, nyctrivia, threes, nycparks, crowdwork, tnew)}
