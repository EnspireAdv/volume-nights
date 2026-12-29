"""Where else to look when an evening's own page doesn't settle it: the links beside it, the frames in its page, and the pages of its house."""
import re
from urllib.parse import urljoin, urlsplit

from . import page as pages, source

_ELSEWHERE = re.compile(r"(?:^|\.)(?:google|goo|bit|facebook|instagram|twitter|x|tiktok|youtube|youtu|yelp|linkedin|pinterest|whatsapp|t|spotify|apple|threads|bsky|reddit|tripadvisor|opentable|resy|toasttab|doordash|ubereats|grubhub|wix|squarespace|wordpress|godaddy|mailchi|linktr|gstatic|googleapis|doubleclick|googletagmanager|vimeo|soundcloud|bandcamp|paypal|venmo|cloudflare|recaptcha|hcaptcha|stripe|shopify|elfsight|addtoany|sharethis|addevent|outlook|live|yahoo|waze|mapquest|bing|openstreetmap|mapbox|adobe|w3|schema|gravatar|jotform|typeform|formstack|constantcontact|klaviyo|wa|office|canva|issuu|simpleviewinc|evyy|eventbrite|ticketmaster)\.(?:com|ly|gle|be|me|to|co|it|org|net|gov|app|dev)$", re.I)


def plain(address):
    """An address without what only tells the website where a visitor came from."""
    return re.sub(r"[?&]$", "", re.sub(r"(?<=[?&])(?:utm_\w+|fbclid|gclid|mc_[ce]id|ref|referrer|aff|igsh?)=[^&#]*(?:&(?:amp;)?|$)", "", address.split("#")[0]))


def _links(page, look):
    """The links to other websites in the page's own block for an evening: first those right at its name."""
    k = look.lines[0]
    out = {}
    if not page.whose:
        return out
    for up, (a, b) in zip(_boxes(page, k), page.boxes(k)):
        if b - a > 40 and out or b - a > 90:
            break
        for x in up.iter("a"):
            at = plain(urljoin(page.at, x.get("href") or ""))
            site = source.host(at)
            if at.startswith("http") and "." in site and site != source.host(page.at) and not _ELSEWHERE.search(site) and not re.search(r"\.(?:jpe?g|png|gif|webp|svg|mp4)$|/share|intent/|mailto:", at, re.I):
                out.setdefault(at)
    return out


def _boxes(page, k):
    x, seen, out = page.whose[k], None, []
    while x is not None:
        if page.reach()[x] != seen:
            seen = page.reach()[x]
            out.append(x)
        x = x.getparent()
    return out


def frames(page):
    """Calendars that stand in a frame of the page, and are pages of their own."""
    out = {}
    for m in re.finditer(r"<iframe\b[^>]*?\b(?:data-)?src\s*=\s*[\"']([^\"']+)", page.text, re.I):
        at = urljoin(page.at, m[1].replace("&amp;", "&"))
        if at.startswith("http") and not re.search(r"google\.com/maps|youtube|vimeo|recaptcha|googletagmanager|doubleclick|spotify|facebook|soundcloud|/embed/v\d/place", at, re.I):
            out.setdefault(at)
    return out


def calendars(page, most=4):
    """The pages of the same website that are its calendars, by their addresses or by the words of the links to them."""
    out, here = {}, page.at.split("#")[0].rstrip("/")
    for x in page.whose[0].getroottree().iter("a") if page.whose else ():
        at, said = urljoin(page.at, x.get("href") or "").split("#")[0], x.text_content().strip()
        way = urlsplit(at).path.lower()
        if source.host(at) != source.host(page.at) or at.rstrip("/") == here or len(said) > 60 or re.search(r"\.(?:jpe?g|png|pdf|ics|xml)$|/(?:tag|author|feed|cart|login)\b|private|wedding|cater|corp|audition|inquir|booking|submit|add-your|post-an|past", f"{way} {said}", re.I):
            continue
        if re.search(r"event|calendar|happening|schedule|what-?s-?on|entertainment|live-?music|music|line-?up|weekly|trivia|karaoke|shows?\b|class", way) and way.count("/") < 4 and not re.search(r"\d{4}|(?:events?|shows?|listings?|event-details[\w-]*|venues?)/(?!calendar|list|upcoming|month|schedule|music)[^/]", way):
            out.setdefault(at)  # but not the page of one other evening
    order = lambda at: (not re.search(r"calendar|schedule", at, re.I), not re.search(r"event|music|weekly", at, re.I), len(at))
    return sorted(out, key=order)[:most]


def also(e, verdict, opened, homes=()):
    """The addresses that may settle an evening, the likeliest first: {address: whether only somebody else's list leads there}. opened: {address: Page} of
    what was read already. homes: websites of the same place."""
    out = {}
    for p in verdict.proofs:
        page = opened.get(p.at)
        if p.says == "shut":
            if not p.said.startswith(("Closed", "answer 40")):
                out.setdefault(p.at, False)  # it may have been busy
            continue
        if not page:
            continue
        looks = pages.looks(page, e.title, e.night, e.start)
        if p.whose in source.OTHERS and looks:
            for at in _links(page, looks[0]):
                out.setdefault(at, True)
        if p.whose in source.OWN and p.says in ("silent", "named", "other"):
            out |= dict.fromkeys(frames(page), False)
            if not _ELSEWHERE.search(source.host(page.at)):
                out.setdefault("{0.scheme}://{0.netloc}/".format(urlsplit(page.at)), False)
            out |= dict.fromkeys(calendars(page), False)
    for home in homes:
        out[home] = False
    return {at: linked for at, linked in out.items() if at not in opened}
