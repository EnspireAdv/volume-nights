"""People who look for things to do in their city and write them down, on a site that lets programs read it.

What they name is a hint and no proof. An evening of theirs comes in only when the page of the house or the organizer they link to names the same thing on the same day with an
hour. That page is the event's link, and who found it stands under the open event in small print (tools/found.py). Whatever no page confirms stands in creators.txt, for a look by hand.
"""
import re
import urllib.parse
from datetime import date, datetime, timedelta

from . import pick, plainly
from .readers import READERS, Event, described, moment, offered, plain, spot
from .web import TERMS, Broken, Closed

WHO = {"averagesocialite.com": "Average Socialite", "thebolditalic.com": "The Bold Italic"}
FRESH = 5  # days after which a page is read again, two for an evening of the next three days
# Where a creator's page leads besides the house itself.
ASIDE = re.compile(r"(^|\.)(google|goo|facebook|instagram|tiktok|twitter|x|threads|pinterest|linkedin|youtube|youtu|spotify|opentable|resy|sevenrooms|apple|squarespace|linktr|bit|mailchi|calendly|ltk|pxf|sjv|partiful)\.\w+$", re.I)
EXTRA = re.compile(r"[?&](utm_|unii-|aff|ref=|fbclid|gclid|discount|promo)[^&#]*", re.I)  # what a link carries only to tell who sent the visitor
# Where tickets are sold and seats are held. No program opens that, and the ticket offices of the theaters are asked once a morning by the calendars that need them (tnew).
SOLD = re.compile(r"^https?://((tickets?|ticketing|cart|my|secure|shop|store|buy|book(ings?)?|purchase|checkout|orders?|reserv\w+)\d*\.|[^/]*\b(axs|ticketspice|tixr|etix|peek|fareharbor|showclix|seetickets|vivenu|veevartapp|ovationtix|spektrix)\.)|/(buy(-\w+)?|cart|checkout|orders?|purchase|reserv\w+|bookings?|seats?|pmt)(/|$|[?])|[?&]cart\b", re.I)
OFF = re.compile(r"cancel|postpone", re.I)
ONE = re.compile(r'data-upcoming-event-end="(\d{12,13})".{0,1500}?<a\b[^>]*\bhref="([^"#?]+/20\d\d/\d+/\d+/[^"#?]+)"', re.S)
STORY = re.compile(r'<article[^>]*class="[^"]*eventitem.*?</article>', re.S)


def who(link):
    """The name of the creator whose page this is."""
    return next((name for site, name in WHO.items() if f".{urllib.parse.urlsplit(link).hostname or ''}".endswith(f".{site}")), "")


def alike(a, b):
    """Whether two names are of one thing: most words of the shorter one stand in the other."""
    a, b = (pick.words(re.sub(r",\s*(NYC|LA|DC)\b.*$", "", x)) for x in (a, b))
    return bool(a and b) and len(a & b) >= max(1, 0.6 * min(len(a), len(b)))


def named(web, address, first):
    """The creator's pages about whatever their list names and isn't over yet."""
    text, at = web.text(address)
    if "data-upcoming-event-end" not in text:
        raise Broken("no list of events on the page")
    return list(dict.fromkeys(urllib.parse.urljoin(at, link) for end, link in ONE.findall(text) if date.fromtimestamp(int(end[:10])) >= first))


def hint(web, link, zone):
    """What a creator's own page says about one thing: its title, its days, its place, and the page of whoever holds it."""
    text, _ = web.text(link)
    story = STORY.search(text)
    x = next((x for kind, x in described(text) if x.get("startDate")), None)
    if not x or not story:
        raise Broken("no event on the page")
    start, _, _ = moment(x["startDate"], zone)
    end, _, _ = moment(x.get("endDate"), zone)
    to = ""
    for href in re.findall(r'<a\b[^>]*\bhref="[^"]*?(https?://[^\s"]+)"', story[0]):
        href = re.sub(r"[#?&]+$", "", re.sub(r"^([^?]*)&", r"\1?", EXTRA.sub("", plain(href).split("#")[0])))
        if not ASIDE.search(urllib.parse.urlsplit(href).hostname or "") and not who(href):
            to = href
            break
    title = re.sub(r"(,\s*(NYC|LA|DC))?\s*\u2014 Average Socialite$", "", plain(x["name"]))
    last = (end - timedelta(hours=6)).date() if end and end > start else start.date()  # what ends at two in the morning is one night
    return {"title": title, "from": str(start.date()), "to": str(max(last, start.date())), "place": list(spot(x.get("location"))), "page": to}


def confirmed(web, link, title, days, first, zone):
    """What the house's own page says about this very thing on these days: {day: (start, end)}, the place and the price. A page about many things counts only with the one that has this name."""
    text, at = web.text(link)
    hours, place, price = {}, ["", "", None, None], ""
    for _, x in described(text):
        start, hour, utc = moment(x["startDate"], zone)
        if start and hour and start.hour + start.minute and not utc and start.date() in days and start.date() not in hours and alike(title, plain(x["name"])):
            if OFF.search(str(x.get("eventStatus") or "")):
                return {}, place, ""
            hours[start.date()], place, price = (start, moment(x.get("endDate"), zone)[0]), list(spot(x.get("location"))), offered(x, text) or price
    heads = [plain(h) for h in re.findall(r"<title[^>]*>(.*?)</title>|<h1[^>]*>(.*?)</h1>", text, re.S) for h in h if h]
    if not hours and len(days) == 1 and any(alike(title, h) for h in heads) and not OFF.search(" ".join(heads)):  # one evening, on a page of its own, in plain words
        read, venue, cost = plainly.behind(text, at, set(days), first)
        for on, (start, end) in read.items():
            midnight = datetime(on.year, on.month, on.day)
            hours[on] = midnight + timedelta(minutes=start), midnight + timedelta(minutes=end) if end else None
        place[0], price = venue, cost
    return hours, place, price


DATED = re.compile(r"^(.+?)(?:--(.+))?-(20\d\d-\d\d-\d\d)$")


def sitemap(web, address, first, last):
    """A creator whose list tells programs no more than names and days, in the addresses of its pages: "alan-cumming-uncut--curran-2027-01-22". Nothing of it comes into the
    lists by itself. What they don't have yet stands in creators.txt."""
    links = [plain(x) for x in re.findall(r"<loc>([^<]+)</loc>", web.text(address)[0])]
    if not links:
        raise Broken("no list of pages")
    for link in links:
        m = DATED.match(urllib.parse.urlsplit(link).path.strip("/"))
        if m and "/" not in m[1] and str(first) <= m[3] <= str(last):
            web.notes[link] = {"read": str(date.today()), "hours": {m[3]: None}, "title": m[1].replace("-", " "), "place": [(m[2] or "").replace("-", " ")], "from": m[3], "to": m[3], "page": link, "why": "only its name and day are known"}
    return []


def creators(web, address, first, last, zone):
    """A creator's list of things to do, each of them looked up on the page of whoever holds it. What their pages and those pages said is kept for some days (web.notes)."""
    if "sitemap" in address:
        return sitemap(web, address, first, last)
    out, left, today = [], web.deep, date.today()

    def kept(link, days, ask):
        """What a page said the last time, or what it says now."""
        nonlocal left
        said = web.notes.get(link)
        age = (today - date.fromisoformat(said["read"])).days if said else 99
        if left and (age > FRESH or age > 1 and any(0 <= (d - first).days < 3 for d in days)):
            left -= 1
            try:
                web.notes[link] = said = {"read": str(today), **ask()}
            except (Broken, Closed) as e:
                said = said or {"read": str(today), "hours": {str(max(days)): None}, "why": f"{type(e).__name__}: {str(e)[:60]}"}
                web.notes[link] = said
        return said

    for link in named(web, address, first):
        told = kept(link, [last], lambda: (lambda h: {**h, "hours": {h["to"]: None}})(hint(web, link, zone)))
        if not told or not told.get("page"):
            continue
        begins, ends = date.fromisoformat(told["from"]), date.fromisoformat(told["to"])
        days = [begins + timedelta(n) for n in range((ends - begins).days + 1) if first <= begins + timedelta(n) <= last]
        if not days:
            continue
        if TERMS.search(urllib.parse.urlsplit(told["page"]).hostname or "") or SOLD.search(told["page"]):
            told["why"] = "tickets are sold where programs may not look"
            continue

        def ask():
            hours, place, price = confirmed(web, told["page"], told["title"], days, first, zone)
            return {"hours": {str(d): [h and h.isoformat("T", "minutes") for h in hours[d]] if d in hours else None for d in days}, "place": place if place[0] else told["place"], "price": price}

        said = kept(f"{told['page']}#{link}", days, ask)
        here = [(d, said["hours"].get(str(d))) for d in days] if said else []
        told["why"] = "" if any(h for _, h in here) else (said or {}).get("why") or "its own page names no hour for that day"
        for on, hours in here:
            if hours:
                start, end = (datetime.fromisoformat(h) if h else None for h in hours)
                venue, *where = said["place"]
                out.append(Event(proper(told["title"]), venue or told["place"][0], start, end, told["page"], said["price"], "", "", *where))
                said["by"] = link
    return out


NAMES = {x.lower(): x for x in "NYC NYE LA DC DJ DJs MoMA MOCA LACMA NYBG VIP USA UK TV AI R&B BTS K-pop EDM LGBTQ+ II III IV".split()}
SMALL = {"a", "an", "and", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "with", "x"}


def proper(title):
    """A title that somebody wrote in capitals throughout, as it would stand in a book."""
    if title != title.upper():
        return title
    words = title.lower().split()
    return " ".join(NAMES.get(w.strip(",.:!()"), w) if w.strip(",.:!()") in NAMES else w if n and w in SMALL and not words[n - 1].endswith(":") else re.sub(r"^(\W*)([a-z])|(-)([a-z])(?=[a-z]{3})", lambda m: (m[1] or m[3] or "") + (m[2] or m[4]).upper(), w) for n, w in enumerate(words))


COMMON = set("night live free show presents party new years year eve opens closes with music san francisco los angeles york city first last every part one two the at in of on and for".split())


def there(note, rows):
    """Whether the lists have what a creator names, under whatever name: rows are the evenings of that day, as (title, place)."""
    name, place = (set(re.findall(r"[a-z0-9]{2,}", pick.fold(x).lower())) - COMMON for x in (note["title"], (note.get("place") or [""])[0]))
    for title, venue in rows:
        said, where = (set(re.findall(r"[a-z0-9]{2,}", pick.fold(x).lower())) for x in (title, venue))
        if name and len(name & (said | where)) / len(name) + 0.25 * bool(place & where) >= 0.5:
            return True
    return False


def waiting(notes, first, rows):
    """What creators name, nobody confirms and no list has, for a look by hand: "day | title | place | why | the house's page | the creator's page". rows: {day: [(title, place)]}, all cities."""
    out = []
    for link, n in notes.items():
        if n.get("why") and n.get("page") and "from" in n and n["to"] >= str(first):
            day = max(n["from"], str(first))
            if not there(n, rows.get(day, ())):
                out.append(" | ".join((day, n["title"], (n.get("place") or [""])[0], n["why"], n["page"], link)))
    return sorted(out)


READERS["creators"] = creators
