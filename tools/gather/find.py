"""Goes through the places to go out in a city and notes which of their own sites publish a calendar a program can read.

A place counts when its site, or the events page its site links to, holds dated events: a feed, a calendar file, the structured
data that sites write for search engines, or plain words. The map (overture.py) only tells that a place exists and where its site is.
"""
import math
import os
import re
import threading
import time
import urllib.parse
import zlib
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from html import unescape
from pathlib import Path

from . import plainly
from .readers import CARRIES, READERS, described, plain
from .tape import Shelf
from .web import TERMS, Broken, Closed, Visit, Web

# How far around the middle of a city to look, in kilometers.
REACH = {"monterey": 42, "los-angeles": 24, "houston": 22, "dallas": 20, "phoenix": 24, "san-antonio": 20, "jacksonville": 24, "san-francisco": 10, "san-jose": 14, "new-york": 13, "fort-worth": 18, "miami": 18, "san-diego": 60, "milwaukee": 27, "naples": 50, "santa-cruz": 26}
# How the postal codes there begin, so that a namesake in another town is not taken for the place next door.
ZIPS = {"atlanta": "303 300 302 301", "austin": "787 786", "baltimore": "212 210 211 207", "boston": "021 024 018 019 022 020 023", "charlotte": "282 281 280 297", "chicago": "606 601 604 607 602 603 600 608 605",
        "columbus": "432 430 431", "dallas": "752 750 751 760 753 761", "denver": "802 800 801 804 806", "detroit": "482 480 481", "el-paso": "799 798 880", "fort-worth": "761 760 762", "houston": "770 775 774 773",
        "indianapolis": "462 461 460", "jacksonville": "322 320", "las-vegas": "891 890", "little-rock": "722 721 720", "los-angeles": "900 902 917 906 907 914 911 908 905 912 910 916 904 913 915 903 918",
        "louisville": "402 471 400 401", "memphis": "381 723 386 380", "miami": "331 330", "milwaukee": "532 530 531", "monterey": "950 939", "naples": "341 339", "nashville": "372 370 371", "new-york": "100 112 113 070 104 111 114 073 101 071 076 103 102",
        "oklahoma-city": "731 730", "philadelphia": "191 190 080 081 194", "phoenix": "852 850 853", "portland": "972 970 986 971", "san-antonio": "782 781 780", "san-diego": "921 920 919",
        "san-francisco": "941 940 946 949 945", "san-jose": "951 950 940 945", "santa-cruz": "950", "seattle": "981 980", "tucson": "857", "washington": "200 207 208 223 221 222 220 209 205 202"}
ADDRESS = re.compile(r"\b(?:A[LKZR]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY]|California|Texas|Florida|New York|Arizona|Illinois|Georgia|Oregon|Washington|Tennessee|Colorado|Michigan|Ohio|Pennsylvania|Massachusetts|Maryland|Virginia|Nevada|Arkansas|Oklahoma|Kentucky|Indiana|North Carolina)\b[.,]?\s+(\d{5})(?:-\d{4})?\b|\"postalCode\"\s*:\s*\"(\d{5})")
# Sites that are about many places, belong to a chain, or do not want to be read by programs.
ELSEWHERE = re.compile(r"(^|\.)(facebook|instagram|twitter|x|yelp|tripadvisor|linktr|google|goo|opentable|toasttab|foursquare|untappd|tiktok|youtube|wikipedia|doordash|grubhub|ubereats|resy|exploretock|square|order|clover|menufy|eventbrite|meetup|fandango|amctheatres|regmovies|cinemark"
                       r"|starbucks|dunkindonuts|chipotle|mcdonalds|marriott|hilton|hyatt|chuckecheese|barnesandnoble|ticketmaster|ticketweb|livenation|allevents|do\d{3}|donyc|dothebay|dopdx|dosd|dolosangeles|funcheap|dice|ra|seatgeek|axs|etix|tixr|seetickets|stubhub|vividseats|tickpick|bandsintown"
                       r"|songkick|salsavida|venunite|sporcle|themoth|feverup|viator|groupon|timeout|luma|lu|edmtrain|jambase|san-francisco-theater|cityboxoffice|showclix|universe|prekindle|nationalgeographic|yum|bbc|ufc|patch|nbclosangeles|nbcsandiego|archive)\.[a-z]{2,4}$")
NOT = {line.split("|")[0].strip() for line in (Path(__file__).parent / "not.txt").read_text().splitlines() if "|" in line and not line.startswith("#")}
MORE = re.compile(r"\b(events?|calendar|shows?|concerts?|live[ -]?music|music|schedule|what'?s[ -]?(on|happening)|happenings?|upcoming|entertainment|trivia|programs?|performances?|classes|workshops?|line-?up|gigs?|tickets|visit)\b", re.I)
FIRST = re.compile(r"\b(events?|calendar|shows|concerts?|live[ -]?music|what'?s[ -]?(on|happening)|happenings|upcoming)\b", re.I)
SIGNS = {"BentoBox": "getbento|bentobox", "Popmenu": "popmenu", "SpotHopper": "spothopper", "Wix": "wixstatic", "Squarespace": "squarespace", "GoDaddy": "wsimg.com", "Weebly": "weebly", "Webflow": "webflow", "Shopify": "cdn.shopify", "Duda": "dudaone|multiscreensite",
         "WordPress": "wp-content", "Drupal": "/sites/default/files", "Eventbrite": "eventbrite", "TicketWeb": "ticketweb", "Etix": "etix", "SeeTickets": "seetickets", "Tixr": "tixr", "Dice": "dice.fm", "Prekindle": "prekindle", "OpenDate": "opendate", "VenuePilot": "venuepilot",
         "Bandsintown": "bandsintown", "Timely": "timely|time.ly", "Tockify": "tockify", "Elfsight": "elfsight", "EventON": "eventon|ajde_evcal", "MEC": "mec-", "Events Manager": "events-manager", "Rockhouse": "rhp-|rhp_", "Carbonhouse": "carbonhouse", "Simpleview": "simpleview",
         "SeatEngine": "seatengine", "LibCal": "libcal", "Communico": "communico|libnet.info", "LibraryMarket": "librarymarket|librarycalendar", "BiblioCommons": "bibliocommons", "Tickettailor": "tickettailor", "Humanitix": "humanitix", "Toast": "toasttab"}


# What stands on a site whose address was sold to someone else.
SOLD = ("slot gacor", "slot online", "slot dana", "slot 88", "situs slot", "situs judi", "situs toto", "judi bola", "judi online", "togel", "sbobet", "online casino", "casino online", "casino bonus", "casino en ligne", "no deposit bonus", "free spins", "betting site", "nhà cái", "trực tiếp bóng đá", "xem bóng đá", "soi kèo", "kubet", "xoilac", "tructiepbong",
        "essay writing service", "viagra", "cialis", "replica watches")
ABROAD = re.compile(r"\.(ca|uk|au|nz|ie)$")  # the namesakes of our bars and theaters
DISTRICT = re.compile(r"\b(community benefit|improvement district|business (district|association)|merchants'? association|downtown (association|partnership|alliance)|chamber of commerce|main street (program|association))\b", re.I)  # they tell of other people's houses
PARKED = ("domain is for sale", "domain may be for sale", "buy this domain", "domain name is for sale")
PLAIN = set("""the and of at in on for bar bars club cafe coffee restaurant grill grille kitchen company shop house studio studios center centre theatre theater gallery inc llc dance museum brewery brewing beer wine winery pub tavern lounge room hall art arts music food pizza
 school academy park market community san saint new fort city county north south east west downtown sport sports games books book national american""".split())


def sold(text):
    """Whether an address was sold to someone else. Many small sites are full of hidden links that somebody smuggled in, and are still what they were: so it counts what a page calls itself."""
    low = text.lower()
    if any(w in low for w in PARKED):
        return True
    if not any(w in low for w in SOLD):
        return False
    head = " ".join([*re.findall(r"<title[^>]*>([^<]*)<", low), *re.findall(r"<meta[^>]*(?:description|title)[\"'][^>]*>", low), *re.findall(r"(?s)<h1[^>]*>(.*?)</h1>", low)])
    return any(re.search(rf"\b{w}", head) for w in SOLD) or bool(re.search(r"\b(situs|judi|gacor|togel|game online|slot(?!s? cars?))\b", head))


def left_alone(address, city=""):
    """Whether somebody looked at this calendar and decided against it, for everywhere or for one city."""
    if address.count("/") < 2:
        return False
    house = address.split("/")[2].split(":")[0].lower().removeprefix("www.")
    return house in NOT or f"{city}/{house}" in NOT or bool(TERMS.search(house) or ABROAD.search(house))


def told_apart(name, city=""):
    """The words of a name that no other place shares."""
    words = re.findall(r"[a-z0-9]+", re.sub(r"['\u2019]", "", unescape(name).lower()))
    towns = set(re.findall(r"[a-z]+", city.lower()))
    return [w for w in words if len(w) > 2 and w not in PLAIN and w not in towns] or [w for w in words if len(w) > 2 and w not in ("the", "and")] or words


def alike(name, site, city=""):
    """Whether an address speaks of the place itself, and not of whoever sells its tickets or writes about it."""
    said, words = re.sub(r"[^a-z0-9]", "", site.split("/")[2].lower().removeprefix("www.")), re.findall(r"[a-z0-9]+", re.sub(r"['\u2019]", "", unescape(name).lower()))
    first = said if "." not in site.split("/")[2] else re.sub(r"[^a-z0-9]", "", re.sub(r"\.[a-z]+(\.[a-z]{2})?$", "", site.split("/")[2].lower().removeprefix("www.")))
    return any(w in said for w in told_apart(name, city)) or len(words) > 2 and "".join(w[0] for w in words) in said or len(first) > 6 and first in "".join(words)


def shown(text):
    """The words of a page, without its programs."""
    return plain(re.sub(r"(?s)<(script|style)\b.*?</\1>", " ", text))


def titled(text, site, name):
    """What a site calls itself: the part of its title that its address repeats, or else the name the place is known by."""
    said = re.search(r"property=[\"']og:site_name[\"'][^>]*content=[\"']([^\"']{3,60})[\"']", text)
    title = re.search(r"<title[^>]*>([^<]{3,200})<", text)
    parts = ([plain(said[1])] if said else []) + (re.split(r"\s+[|\u2013\u2014\u00b7\u2022:-]\s+|\s*[|:]\s+", plain(title[1])) if title else [])
    first = re.sub(r"[^a-z0-9]", "", site.split("/")[2].lower().removeprefix("www.").rsplit(".", 1)[0])
    fits = [p for p in parts if 3 <= len(p) <= 60 and sum(len(w) for w in set(re.findall(r"[a-z0-9]{3,}", p.lower())) if w in first) * 2 >= len(first)]
    return min(fits, key=len) if fits else name


def owner(name, site, text, city="", zips=""):
    """Whose site this is: the place's own name, the name of the larger house it belongs to, or "" when it only writes about the place or is somewhere else."""
    low = shown(text)
    codes = {a or b for a, b in ADDRESS.findall(low + " ".join(re.findall(r"\"postalCode\"\s*:\s*\"\d{5}", text)))}
    if zips and codes and not {c[:3] for c in codes} & set(zips.split()):
        return ""
    if alike(name, site, city):
        return name
    if len([p for p in urllib.parse.urlsplit(site).path.split("/") if p]) > 1:
        return ""
    words, low = told_apart(name, city), re.sub(r"['\u2019]", "", low.lower())
    if sum(w in low for w in words) * 2 < len(words):
        return ""
    return titled(text, site, name)


def apart(la, lo, lb, lp):
    """Miles between two places."""
    f = math.pi / 180
    x = math.sin((la - lb) * f / 2) ** 2 + math.cos(la * f) * math.cos(lb * f) * math.sin((lo - lp) * f / 2) ** 2
    return 7918 * math.asin(math.sqrt(min(1, x)))


def bare(name):
    """A town's name as different calendars would write it."""
    name = re.sub(r",.*$|\b(city of|town of)\b", "", name.lower())
    return re.sub(r"[^a-z]", "", re.sub(r"\bsaint\b", "st", re.sub(r"\bfort\b", "ft", re.sub(r"\bmount\b", "mt", name))))


def inside(text, at):
    """What kind of calendar a page holds: [(reader, address)]."""
    low, root = text.lower(), "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(at))
    out = []
    for name in re.findall(r"webName['\"]?\s*:\s*['\"]([\w.-]+)|trumba\.com/calendars/([\w-]+)", text):
        out.append(("trumba", next(n for n in name if n)))
    if "localist" in low:
        out.append(("localist", root))
    if "eeventcaldata" in low or "communico" in low or ".libnet.info" in low:
        out += [("communico", "https://" + h) for h in dict.fromkeys(re.findall(r"//([\w-]+\.libnet\.info)", low))] or [("communico", root)]
    out += [("biblio", n) for n in dict.fromkeys(re.findall(r"//([\w-]+)\.bibliocommons\.com", low)) if n not in ("www", "gateway", "cdn", "help", "cdn-nerf", "resources")]
    out += [("libcal", "https://" + h) for h in dict.fromkeys(re.findall(r"//([\w.-]+\.libcal\.com)", low)) if not h.startswith(("static", "api", "s-", "www."))]
    if "event-text-holder" in text or "calendar-day-event" in text:
        return [*out, ("spothopper", at)]
    if described(text):
        out.append(("page", at))
    if CARRIES.search(text) and "spotapps.co" not in low:
        out.append(("carried", at))
    if "var livewhale" in low and (host := re.search(r'"host":"([\w.-]+)"', text)):
        out.append(("livewhale", "https://" + host[1]))
    out += [("crowdwork", n) for n in dict.fromkeys(re.findall(r"crowdwork\.com/(?:api/v2|v)/([\w-]{3,60})", low))]
    if "tnew-assets.com" in low:
        out.append(("tnew", root))
    if "plugins_events" in low and "simpleview" in low:
        out.append(("simpleview", root))
    if "calendar.aspx" in low and "civicplus" in low:
        out.append(("civicplus", root))
    if "part-month" in text and 'content="OpenCities' in text:
        out.append(("opencities", at))
    if 'class="calendar_eventlink"' in text and "Scheduled events" in text:
        out.append(("granicus", at))
    if "eventlist-event--upcoming" in text or "eventlist-title-link" in text:
        out.append(("squarespace", at))
    if '"scheduling"' in text and "wix" in low:
        out.append(("wix", at))
    for q in re.findall(r"calendar\.google\.com/calendar/(?:u/\d/|b/\d/)?(?:embed|htmlembed)\?([^\"'\s<>]+)", text):
        for who in urllib.parse.parse_qs(unescape(unescape(q))).get("src", []):
            if "holiday" not in who and "#" not in who:
                out.append(("ical", f"https://calendar.google.com/calendar/ical/{urllib.parse.quote(who, safe='')}/public/basic.ics#{at}"))
    for link in re.findall(r"href=[\"']((?:webcal|https?)(?:://|&#x3A;)[^\"']+)[\"']", text):
        link = unescape(link)
        if re.search(r"\.ics(\?|$)|[?&]ical=1|ical_subscribe|/ical/?$|action=export_events&no_html=true$", link) and not re.search(r"/events?/[^?]+/\?ical|outlook|addevent", link):
            out.append(("ical", re.sub("^(webcal|http)(?=:)" if at.startswith("https") else "^webcal", "https", link) + f"#{at}"))
    return list(dict.fromkeys(out))


def onward(text, at):
    """The links of a page that lead to what is on, the likeliest first."""
    host, best = urllib.parse.urlsplit(at).netloc.removeprefix("www."), {}
    for href, words in re.findall(r"<a\s[^>]*href=[\"']([^\"'#]+)[^>]*>(.*?)</a>", text, re.S | re.I):
        if not (MORE.search(words) or MORE.search(re.sub(r"[-_/]", " ", href)) or href.startswith("?")):
            continue  # most links of a page lead elsewhere
        words = plain(words)[:60]
        try:
            link = urllib.parse.urljoin(at, unescape(href).strip())
            p = urllib.parse.urlsplit(link)
        except ValueError:
            continue
        if p.scheme not in ("http", "https") or p.netloc.removeprefix("www.").split(".")[-2:] != host.split(".")[-2:] or re.search(r"\.(pdf|jpe?g|png|ics)$|private|catering|wedding|bookings?\b|book-?an?-?event|host-?an?-?event|gift|/cart|menu", link, re.I):
            continue
        if host.count(".") > 1 and p.netloc.removeprefix("www.") == host.split(".", 1)[1]:
            continue  # from tucson.nerdnite.com up to what all its cities share
        way = re.sub(r"[-_/]", " ", p.path)
        score = 4 * bool(FIRST.search(words)) + 3 * bool(FIRST.search(way)) + bool(MORE.search(words)) + bool(MORE.search(way)) - 2 * bool(re.search("private|party|parties|venue|rental|past", words + way, re.I)) - way.count(" ") * (0.4 if "spot_id" not in link else 2)
        link = link.split("#")[0]
        if score > 1 and link.rstrip("/") != at.rstrip("/"):
            best[link] = max(best.get(link, 0), score)
    return sorted(best, key=lambda k: (-best[k], len(k)))


def opened(web, site):
    """The first page of a place: (text, address it ended at). Addresses on maps are often old, so a page that is gone leads to the front door."""
    p, tries, wrong = urllib.parse.urlsplit(site), [site], None
    for one in tries:
        try:
            return web.text(one)
        except Broken as e:
            wrong, said = wrong or e, str(e)
            if len(tries) > 2:
                continue
            if "Hostname mismatch" in said or "Name or service" in said and p.netloc.count(".") < 3:
                tries.append(f"{p.scheme}://{p.netloc[4:] if p.netloc.startswith('www.') else 'www.' + p.netloc}{p.path}")
            elif re.search("answered (404|410)", said) and one == site and p.path.strip("/") and p.path.strip("/").count("/") < 1 and not re.search(r"location|store|cafes|restaurants", p.path):
                tries.append(f"{p.scheme}://{p.netloc}/")
            elif site.startswith("http://") and "answered" not in said and "Name or service" not in said:
                tries.append("https://" + site[7:])
    raise wrong


def look(web, place, zone, first, last, told, city="", sure=False, zips=""):
    """One place: the calendars that really hold something in the weeks ahead, as [(reader, address, number of events, evenings, an example, whose)], and how it went."""
    name, kind, site, lat, lon = place
    many = kind in ("civic", "university", "state") or bool(DISTRICT.search(name))
    if left_alone(site):
        told["left alone"] += 1
        return [], "left alone"
    try:
        text, at = opened(web, site)
    except (Broken, Closed) as e:
        told["closed" if isinstance(e, Closed) else "asked to wait" if "429" in str(e) else "no answer"] += 1
        return [], f"{type(e).__name__}: {e}"
    if sold(text):
        told["address sold"] += 1
        return [], "address sold"
    whose = "" if ELSEWHERE.search(urllib.parse.urlsplit(at).hostname or "") else name if sure else owner(name, site, text, city, zips)
    if not whose:
        told["someone else's site"] += 1
        return [], "someone else's site"
    root, tried, good, pages = "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(at)), set(), [], [(text, at)]
    if "wp-content" in text or "wp-json" in text:
        tries = [("tribe", root)]
    else:
        tries = []
    tries += inside(text, at)
    ahead = onward(text, at)[:3]

    def test(tries):
        for reader, address in tries:
            if (reader, address) in tried or len(tried) > 11:
                continue
            tried.add((reader, address))
            try:
                got = READERS[reader](web, address, first, last, zone)
            except (Broken, Closed):
                continue
            except Exception as e:  # a page nobody foresaw must not stop the round
                told[f"{reader} stumbled: {type(e).__name__}"] += 1
                continue
            if reader in ("carried", "written", "listing") and got and many and sum(bool(e.venue or e.beside) for e in got) < len(got) * (0.4 if reader == "listing" else 0.7):
                if reader == "written":
                    test([("placed", address)])
                continue  # a list of many places that does not say which
            if got:
                late = [e for e in got if e.start.hour >= 16] or (got[:1] if many and reader in ("listing", "placed", "opencities") else [])  # a visit opens only the first few of a city's events, a reading all of them
                e = (late or got)[0]
                good.append((reader, address, len(got), len(late), f"{e.start:%m-%d %H:%M} {e.title[:60]} @ {e.venue[:40]}", {e.start for e in got}, sum(not e.again for e in got)))

    test(tries)
    if not any(g[0] == "tribe" for g in good):
        for link in ahead:
            try:
                text, at = web.text(link)
            except (Broken, Closed):
                continue
            pages.append((text, at))
            test(inside(text, at))
            if good and max(g[3] for g in good) > 3:
                break
    if sum(g[3] for g in good) < 4:  # little or nothing made for programs: read what is written for people
        everywhere, once = " ".join(dict.fromkeys(a for _, a in pages)), sum(g[6] for g in good)
        test([("written", everywhere)])
        once = max([g[6] for g in good if g[0] == "written"] or [once])
        # many places give the hour of a show only on the show's own page
        if not any(g[3] for g in good) or len({(n.lower(), on) for text, at in dict((a, (t, a)) for t, a in pages).values() for n, on, *_ in plainly.promised(text, at, first, last)}) > max(2, once):
            test([("listing", everywhere)])
    elif not many:  # what comes back every week rarely stands in the calendar
        test([("weekly", " ".join(dict.fromkeys(a for _, a in pages)))])
    told["has a calendar" if good else "an events page, not readable" if ahead else "no events page"] += 1
    if not good and ahead:
        everything = " ".join(t[:150_000] for t, _ in pages[-2:]).lower()
        for sign, p in SIGNS.items():
            if any(w in everything for w in p.split("|")):
                told["unread: " + sign] += 1
                told["examples"].setdefault(sign, []).append(pages[-1][1])
    best, known = [], set()
    for g in sorted(good, key=lambda g: (-g[3], g[0] in ("page", "carried", "written", "listing", "weekly"))):  # the same events through two doors count once: the richest door wins
        if len(g[5] & known) < len(g[5]) * 0.6:
            best.append((*g[:5], whose))
            known |= g[5]
    return best[:3], "read" if good else "unread: " + " ".join(a for _, a in pages) if ahead else "no events page"


VISITS = 60  # at a time on each processor: four processors' worth is what a home connection carries with ease
DATED = re.compile(rb"20(26|27)-?(12|01|02)-?\d\d|\b(december|january|february|dec|jan|feb)\b\.?,?\s+\d{1,2}\b|\b(12|0?[12])/\d{1,2}(/(20)?2[67])\b", re.I)


def batch(job):
    """One processor's share of the visits: [(city, round, place, calendars, how it went)] and what there is to tell."""
    n, work, first, last, play, keep, until = job
    web, shelves, lock = Web(gap=0.6, wait=14, shelf=Shelf(play) if play else None), {}, threading.Lock()

    def one(visiting):
        place, which, spot = visiting
        tells = Counter()
        tells["examples"] = {}
        if time.time() > until:
            tells["no time left"] += 1
            return place[0], which, spot, [], "no time left", tells
        visit, began = Visit(web), time.time()
        try:
            good, how = look(visit, spot, place[6], first, last, tells, place[1], which.startswith(("found", "official", "known", "states")), ZIPS.get(place[0], ""))
        except Exception as e:  # one strange site must not cost what all the others said
            good, how = [], f"stumbled: {type(e).__name__}: {str(e)[:80]}"
            tells["stumbled"] += 1
        tells["seconds"] = time.time() - began
        # keep what a reader may still learn from: pages read as plain words, and unread ones that speak of a day to come
        if keep and (any(g[0] in ("carried", "written", "listing", "weekly", "spothopper") for g in good) or how.startswith("unread") and any(DATED.search(said[3]) for said in visit.read.values())):
            with lock:
                shelf = shelves.get(place[0]) or shelves.setdefault(place[0], Shelf(keep / f"{place[0]}-{n}.zip"))
            if shelf.size < 45_000_000:
                for url, said in visit.read.items():
                    shelf.put(url, *said)
        return place[0], which, spot, good, " ".join(how.replace("|", "/").split()), tells

    with ThreadPoolExecutor(VISITS) as pool:
        got = list(pool.map(one, work))
    for shelf in shelves.values():
        shelf.close()
    return got, web.told


def visits(work, first, last, out, record=False, play=None, until=1e12):
    """Visits places, [(city, round, place)], the most promising first. Writes found/<city>-<round>.txt and how/<city>-<round>.txt, and gives back
    what there is to tell of each round, and the places that asked us to come back later."""
    cores = 1 if len(work) < 200 else min(4, os.cpu_count() or 1)
    for folder in ("found", "how", "pages") if record else ("found", "how"):
        (out / folder).mkdir(exist_ok=True)
    jobs = [(n, work[n::cores], first, last, play, out / "pages" if record else None, until) for n in range(cores)]
    if cores > 1:
        with ProcessPoolExecutor(cores) as pool:
            shares = list(pool.map(batch, jobs))
    else:
        shares = [batch(jobs[0])]
    rounds, asked, later = {(place[0], which): [Counter(), {}, [], []] for place, which, _ in work}, Counter(), []
    cities = {place[0]: place for place, _, _ in work}
    for got, asks in shares:
        asked += asks
        for city, which, s, good, how, tells in got:
            told, examples, found, went = rounds[city, which]
            for sign, urls in tells.pop("examples").items():
                examples.setdefault(sign, []).extend(urls)
            told.update(tells)
            told["places with a site"] += 1
            went.append(f"{how} | {' | '.join(map(str, s))}")
            if "429" in how or "asked to wait" in how or "Temporary failure" in how:
                later.append((cities[city], which, s))
            for reader, address, n, late, example, whose in good:
                if late:
                    where = s[3] if s[4] == "-" else f"{s[3]},{s[4]}"
                    found.append((reader, address, f"{reader} {address} | {' '.join(whose.replace('|', ' ').split())} | {s[1]} | {where} | {late}/{n} | {example.replace('|', ' ')} | {s[2]}"))
    for (city, which), (told, _, found, went) in rounds.items():
        once = {(reader, address): line for reader, address, line in reversed(found)}
        (out / "found" / f"{city}-{which}.txt").write_text("\n".join(sorted(once.values())) + "\n")
        (out / "how" / f"{city}-{which}.txt").write_text("\n".join(sorted(went)) + "\n")
        told["seconds each"] = round(told.pop("seconds", 0) / max(1, told["places with a site"] - told["no time left"]), 1)
    return {name: (told, examples) for name, (told, examples, *_) in rounds.items()}, asked, later
