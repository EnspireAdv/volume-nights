"""Where the pages for the rules come from, and in which order they are read: the evening's own page, the calendars that named it, and only where these
don't settle it the links beside it, the front page of its house, and whatever else was read that night and names it."""
import re
from collections import Counter, defaultdict
from urllib.parse import urlsplit

from . import further, houses, page as pages, rules, sky as weather, source

# Readers of the morning reading that take evenings from data, not from a page's text. What the others found is their reading, and has to be read again.
DATA = set("tribe wix communico simpleview squarespace tnew ical trumba nycparks nineteen geeks challenge nyctrivia mahj page".split())
LISTS = {"nineteen": "https://19hz.info/", "mahj": "https://mahjmahj.co/"}  # those that read somebody's list
WEEKS = {"geeks", "nyctrivia"}  # and those that only know the weekday


def front(address):
    return "{0.scheme}://{0.netloc}/".format(urlsplit(address))


def bare(address):
    """An address without what may differ between two links to the same page."""
    return re.sub(r"^https?://(?:www\.)?", "", address.split("#")[0]).rstrip("/").lower()


def ours(e, venue, link):
    """Whether an entry of a calendar is about this evening's place. A quiz company's list holds every bar, and a chain has several houses."""
    if not venue or link and bare(link) == bare(e.link):
        return True
    a, b = rules.whereabouts(e.place), rules.whereabouts(venue)
    if link and source.host(link) == source.host(e.link) and source.whose(link) == "maker":
        return a == b
    return bool(a & b) and (a <= b or b <= a or len(a & b) > 1)


class Desk:
    """All that is known in one night. ask(address): the page there, or the reason why there is none. told(evening): what the calendars said of it,
    [(reader, address, title, day and hour, venue, link)]. everything: all evenings of all lists, as (city, place, link). sky: the forecasts (sky.py)."""

    def __init__(self, ask, told, everything, zones, sky=None, more=14):
        self.ask, self.told, self.zones, self.sky, self.more = ask, told, zones, sky, more
        self.at, self.homes = defaultdict(set), defaultdict(Counter)
        for city, place, link in everything:
            self.at[source.host(link)].add(place.lower())
        for city, place, link in everything:
            if self.whose(link) == "house":
                self.homes[city, place.lower()][front(link)] += 1

    def whose(self, address):
        return source.whose(address, len(self.at[source.host(address)]))

    def of_the_house(self, address, e):
        """Whether a website is the place's own, by its address and its title."""
        page = self.ask(address)[0]
        return page is not None and source.belongs(address, page.title, e.place)

    def proof(self, e, address, silent=True, strict=False):
        page, why = self.ask(address)
        whose = self.whose(address)
        if page is None:
            return rules.Proof(address, whose, "shut", why)
        alone = whose == "house" or len(self.at[source.host(address)]) < 3 or pages.every(e.place) <= pages.every(page.title)
        found = rules.proof(page, e, whose, alone, self.zones[e.city], strict)
        found.at = address
        return found if silent or found.says != "silent" else None

    def verdict(self, e, naming=lambda e: ()):
        """The verdict on an evening. naming(evening): addresses of pages that were read already and hold its name."""
        out = self._verdict(e, naming)
        if self.sky and out.result != rules.WRONG:
            said = [x for at in dict.fromkeys([e.link, *(p.at for p in out.proofs if p.says == "on" and p.whose in ("house", "maker"))]) if (page := self.ask(at)[0]) for x in page.lines]
            out.again = weather.doubt(e, self.sky.evening(e.city, e.night, e.start, e.end), said)
        return out

    def _verdict(self, e, naming):
        proofs, seen = [self.proof(e, e.link)], {e.link}
        for reader, address, title, when, venue, link in self.told(e):
            if not ours(e, venue, link):
                continue
            at = LISTS.get(reader) or (address if "//" in address else link or e.link)
            whose = "list" if reader in LISTS else self.whose(address.split()[0] if "." in address else at)
            if reader in DATA and rules.alike(title, e.title):
                minutes = int(when[11:13]) * 60 + int(when[14:16]) if len(when) > 15 else None
                same = minutes is not None and abs(minutes - e.start) < 2
                if not any(p.said.startswith(f"{title} | 2") and p.whose == whose for p in proofs):
                    proofs.append(rules.Proof(at, whose, "on" if same or minutes is None else "hour", f"{title} | {when[:16]} | {venue}", "weekly" if reader in WEEKS else "data", same, minutes))
                if whose == "maker" and link and link not in seen:  # a quiz company's own page of that bar: "No event on December 28th"
                    seen.add(link)
                    proofs.append(self.proof(e, link))
            for at in () if reader in DATA else address.split():  # a calendar may be several pages
                if "//" in at and at not in seen:
                    seen.add(at)
                    proofs.append(self.proof(e, at))
        out = rules.judge(e, proofs)
        if out.result == rules.WRONG or out.result == rules.RIGHT and any(p.how in ("data", "dated") for p in out.proofs if p.says == "on" and p.whose in source.OWN):
            return out
        named, links, homes = (), {}, [*(h for h, _ in self.homes[e.city, e.place.lower()].most_common(2)), *houses.homes(e.city, e.place)]
        opened = {p.at: self.ask(p.at)[0] for p in proofs if p.says != "shut"}
        if out.result == rules.RIGHT:  # by its weekday alone: does the house's front page close it tonight, or its calendar leave it out?
            own = [p for p in proofs if p.whose in ("house", "maker")]
            more = [front(p.at) for p in own][:1] + homes[:2] + [at for p in own if opened.get(p.at) for at in further.calendars(opened[p.at], 2)][:3]
        else:
            links = further.also(e, out, opened, homes)
            named = naming(e)
            more = [*named, *links]
        for address in [a for a in dict.fromkeys(more) if a not in seen][: self.more]:
            seen.add(address)
            whose = self.whose(address)
            stranger = whose != "house" or out.result != rules.RIGHT and address in named and address not in homes and source.host(address) not in {source.host(p.at) for p in proofs} and not self.of_the_house(address, e)
            found = self.proof(e, address, silent=False, strict=stranger)
            if not found or found.says == "shut" or found.says in ("named", "other", "gone", "hour", "past") and (stranger or out.result == rules.RIGHT):
                continue
            if found.says != "on" and links.get(address) and not self.of_the_house(address, e):
                continue  # in a guide to a town's quiz nights the link beside one bar may lead to its neighbor
            proofs.append(found)
            better = rules.judge(e, proofs)
            if better.result == rules.WRONG or better.result == rules.RIGHT and out.result != rules.RIGHT:
                return better
            out = better
        return out
