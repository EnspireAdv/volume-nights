"""The rules on the things of one evening, on a computer of our own, after the morning reading. They only write down what they find: the lists stay as
they are.

    python -X utf8 -m check NIGHTS NOTES                            tonight, in the places where the rules are being tried
    python -X utf8 -m check NIGHTS NOTES --night 1 --only naples    tomorrow, in Naples

NIGHTS is the folder of the lists. NOTES gets two files for every evening: 2026-12-29.json holds each thing with its verdict, the words that this rests
on and their page. 2026-12-29.txt says the same to a reader: what is wrong, what is open, and what to look at again on the day. With --keep it also gets
2026-12-29.zip, the pages behind everything that isn't right, for whoever wants to read them.
"""
import argparse
import gzip
import json
import re
import threading
import time
import zlib
from collections import Counter, OrderedDict, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from gather import readers
from gather.tape import Shelf, lean
from gather.web import Broken, Closed, Web
from places import PLACES
import weather

from . import absent, desk, page as pages, rules, sky, source

TRIED = "san-francisco dallas new-york los-angeles monterey little-rock naples".split()  # until the verdicts have proved themselves
NATION = {"geeks", "mahj", "challenge", "nightsky"}  # lists of the whole country: one answer for every city
AHEAD = timedelta(13)  # how far a calendar is read
AT_ONCE = 48  # pages that are asked for side by side, each site on its own one at a time
NAMES, ZONES, SPOTS = {p[0]: p[1] for p in PLACES}, {p[0]: p[6] for p in PLACES}, {p[0]: (p[4], p[5]) for p in PLACES}


def load(file):
    return json.loads(file.read_text(encoding="utf-8"))


class Lists:
    """What the morning reading left: everything that is up, and which calendars named it."""

    def __init__(self, folder):
        self.first = date.fromisoformat(load(folder / "index.json")["first"])
        self.state = json.loads(gzip.decompress((folder / "state.json.gz").read_bytes()))
        self.rows = {}
        for city in ZONES:
            if (folder / f"{city}.json").exists():
                more = folder / f"more-{city}.json"
                self.rows[city] = load(folder / f"{city}.json") + [r for day in (load(more)["nights"].values() if more.exists() else ()) for r in day[0]]

    def calendars(self, city, day):
        """The calendars that named something of this evening: [(reader, address)]."""
        rows = [r for r in self.rows[city] if r[0] == (day - self.first).days]
        links, names = {r[7] for r in rows}, {(r[3], r[4]) for r in rows}
        return [tuple(mark.split(" ", 2)[1:]) for mark, kept in self.state.items()
                if mark.startswith(f"{city} ") and any(d == str(day) and (r[7] in links or (r[3], r[4]) in names) for d, r, *_ in kept[1])]


class Pages(Web):
    """The pages of one reading, each asked for once and kept, packed. Only the ones that were looked at last stay open: an open page weighs ten times as much."""

    OPEN = 250

    def __init__(self, first):
        super().__init__(patience=300)
        self.first, self.kept, self.why, self.opened, self.turn, self.one = first, {}, {}, OrderedDict(), defaultdict(threading.Lock), threading.Lock()
        self.nation = {}  # what the lists of the whole country said, for the cities that come later

    def forget(self):
        """Makes room for the next cities. What a site's robots.txt says, and when its turn comes, stays known."""
        for x in self.kept, self.why, self.opened, self.turn:
            x.clear()

    def _turn(self, site):
        """A site that has said no once isn't asked for another page that day."""
        if site.get("no"):
            raise Closed(f"{site['root']} said no")
        super()._turn(site)

    def _read(self, url, accept, cap, send=None, **more):
        said = super()._read(url, accept, cap, send, **more)
        if not url.endswith("/robots.txt"):
            if said[0] in (401, 403) and not self.shelf:
                self._site(url)["no"] = True
            if send is None:
                self.keep(said, url)
        return said

    def keep(self, said, address):
        status, at, kind, body = said
        page = status, at, kind, zlib.compress(lean(body) if "html" in kind else body[:3_000_000], 1)
        for key in {desk.bare(address), desk.bare(at)}:
            if key not in self.kept or status < 400:
                self.kept[key] = page

    def fetch(self, address):
        """Asks for a page that isn't there yet, and remembers why where it doesn't come."""
        key = desk.bare(address)
        with self.turn[key]:
            if key not in self.kept and key not in self.why:
                try:
                    self.keep(self.get(address), address)
                except (Broken, Closed, ValueError) as e:
                    self.why[key] = f"{type(e).__name__}: {str(e)[:120]}"

    def page(self, address):
        """(Page, "") or (None, why there is none)."""
        key = desk.bare(address)
        self.fetch(address)
        with self.turn[key]:
            with self.one:
                if key in self.opened:
                    self.opened.move_to_end(key)
                    return self.opened[key]
            status, at, _, body = self.kept.get(key) or (0, "", "", zlib.compress(b""))
            text = zlib.decompress(body).decode("utf-8", "replace")
            page = (None, self.why.get(key) or f"answer {status}") if not 0 < status < 400 or len(text) < 200 else (pages.Page(address, at, text, self.first, self.first + AHEAD), "")
            with self.one:
                self.opened[key] = page
                while len(self.opened) > self.OPEN:
                    self.opened.popitem(last=False)
            return page


def hear(web, lists, cities, day):
    """What the calendars that named something of this evening say of it now: {city: [(reader, address, Event)]}, and under "" what lists of the whole
    country say, wherever it is."""
    marks = {city: lists.calendars(city, day) for city in cities}
    zone = {mark: ZONES[city] for city, its in marks.items() for mark in its}

    def one(mark):
        reader, address = mark
        if mark in web.nation:
            return web.nation[mark]
        try:
            said = [(reader, address, e) for e in readers.READERS[reader](web, address, web.first, web.first + AHEAD, zone[mark]) if str(e.start)[:10] == str(day)]
            if reader in NATION:
                web.nation[mark] = said
            return said
        except Exception as e:  # it takes no part then; its pages are asked for again where a verdict needs them
            web.why[" ".join(mark)] = f"{type(e).__name__}: {str(e)[:120]}"
            return []

    with ThreadPoolExecutor(AT_ONCE) as pool:
        said = dict(zip(zone, pool.map(one, zone)))
    return {city: [x for mark in its for x in said[mark]] for city, its in marks.items()} | {"": [x for mark in zone if mark[0] in NATION for x in said[mark]]}


def told(heard, e):
    """What the calendars said of one evening: [(reader, address, title, day and hour, venue, link)]."""
    want, here = pages.every(e.title), rules.whereabouts(e.place)
    out, known = [], {(reader, x.venue) for reader, _, x in heard[e.city]}
    for reader, address, x in heard[e.city]:
        same, share = bool(x.url) and desk.bare(x.url) == desk.bare(e.link), len(want & pages.every(x.title)) / max(1, len(want))
        if share >= .6 and (same or pages.every(x.venue) & pages.every(e.place)) or same and share >= .3:
            out.append((reader, address, x))
    for reader, address, x in heard[""]:  # where no calendar of the city's own brought the list, only the very same house counts
        there, begins = rules.whereabouts(x.venue), x.start.hour * 60 + x.start.minute
        if (reader, x.venue) not in known and here and there and (here == there or min(len(here), len(there)) > 1 and (here <= there or there <= here)):
            if len(want & pages.every(x.title)) >= .6 * max(1, len(want)) and abs(begins - e.start) < 60:
                out.append((reader, address, x))
    return [(reader, address, x.title, x.start.isoformat(" ", "minutes"), x.venue or "", x.url or "") for reader, address, x in out]


class Naming:
    """Which of the pages that were read hold an evening's own words, where these are rare: another page may know it, too."""

    def __init__(self, web):
        self.words, self.sites = defaultdict(set), defaultdict(set)
        for key, (status, at, kind, _) in list(web.kept.items()):
            page = web.page(at)[0] if status < 400 and "html" in kind else None
            if page:
                self.sites[source.host(at)].add(at)
                for w in set().union(*(absent.words(x) for x in page.lines if len(x) < 300)):
                    self.words[w].add(at)

    def __call__(self, e):
        words = absent.words(e.title)
        out = sorted(at for at in self.sites[source.host(e.link)] if desk.bare(at) != desk.bare(e.link) and all(at in self.words[w] for w in words))[:8]
        own = [w for w in words - absent.GENERAL - absent.ANYTHING if len(w) > 4]
        if any(len({source.host(at) for at in self.words[w]}) < 6 for w in own):
            out += sorted(at for at in set.intersection(*(self.words[w] for w in own)) if source.host(at) != source.host(e.link))[:6]
        return out


def forecasts():
    """The forecasts, asked for the way the morning reading asks for them: it is a service for programs, and a few questions a day are what it is there for."""
    return sky.Sky(weather.get, SPOTS)


def together(evenings, most=300):
    """The cities in groups that are looked at one after the other, because the pages of all of them would not fit into the memory of a computer that has
    other things to do."""
    out = []
    for city in sorted(evenings, key=lambda c: -len(evenings[c])):
        group = next((g for g in out if sum(len(evenings[c]) for c in g) + len(evenings[city]) <= most), None)
        if group is None:
            out.append([city])
        else:
            group.append(city)
    return out


def put_by(web, found, shelf):
    """Keeps the pages behind what isn't right."""
    for e, v in found:
        if v.result != rules.RIGHT:
            for key in {desk.bare(at) for at in (e.link, v.at, desk.front(e.link), *(p.at for p in v.proofs)) if at}:
                if key in web.kept and key not in shelf.index:
                    status, at, kind, body = web.kept[key]
                    shelf.put(key, status, at, kind, zlib.decompress(body))


def check(lists, cities, day, web=None, shelf=None):
    """[(Evening, Verdict)] for everything of one evening in these cities, and what fetched their pages. shelf: where to keep the pages of what isn't right."""
    web = web or Pages(lists.first)
    evenings = {city: [rules.Evening.row(city, r, lists.first) for r in lists.rows[city] if r[0] == (day - lists.first).days] for city in cities}
    heard, out = {}, {}
    table = desk.Desk(web.page, lambda e: told(heard, e), [(city, r[4], r[7]) for city, rows in lists.rows.items() for r in rows], ZONES, forecasts())
    for group in together(evenings):
        web.forget()
        heard.clear()
        heard.update(hear(web, lists, group, day))
        links = {e.link for city in group for e in evenings[city]}
        with ThreadPoolExecutor(AT_ONCE) as pool:
            list(pool.map(web.fetch, sorted(links | {desk.front(at) for at in links})))
        naming = Naming(web)
        for city in group:
            with ThreadPoolExecutor(8) as pool:
                verdicts = list(pool.map(lambda e: table.verdict(e, naming), evenings[city]))
            rules.without_listed(evenings[city], verdicts)
            for i, (_, why) in rules.twice(evenings[city], verdicts).items():
                verdicts[i].result, verdicts[i].why = rules.WRONG, f"twice: {why}"
            out[city] = list(zip(evenings[city], verdicts))
            if shelf:
                put_by(web, out[city], shelf)
    return [x for city in cities for x in out[city]], web


_PRIVATE = re.compile(r"[\w.+-]+ ?@ ?[\w-]+(?: ?\.[\w-]+)+|(?<![\d/-])(?:\+?1[ .-]?)?(?:\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4}(?!\d)")


def discreet(text):
    """The words of a page without the addresses and numbers of people. They are of no use here."""
    return _PRIVATE.sub("[...]", text)


def receipt(e, v):
    """A thing with its verdict, and what this rests on."""
    return {"city": e.city, "time": e.time, "title": e.title, "place": e.place, "link": e.link, "verdict": v.result, "why": discreet(v.why), "says": discreet(v.said[:400]),
            "page": v.at, "notes": v.notes, "again": v.again, "pages": [[p.whose, p.says, p.how, p.at, discreet(p.said[:200])] for p in v.proofs]}


def told_in_words(day, things, at):
    """The notes of an evening, to read."""
    count = Counter(x["verdict"] for x in things)
    sold, again = sum(any("sold out" in n for n in x["notes"]) for x in things), [x for x in things if x["again"]]
    still = len(things) - count[rules.RIGHT] - count[rules.WRONG]
    head = f"{len(things)} things on {day:%A, %B} {day.day}: {count[rules.RIGHT]} right, {sold} of them sold out, {count[rules.WRONG]} wrong, {still} open, {len(again)} to look at again that day"
    out = [head, f"Read on {at:%Y-%m-%d} at {at:%H:%M} UTC."]
    for name, some in ("WRONG", [x for x in things if x["verdict"] == rules.WRONG]), ("OPEN", [x for x in things if x["verdict"] not in (rules.RIGHT, rules.WRONG)]), ("AGAIN ON THE DAY", again):
        out += ["", f"{name}: {len(some)}"]
        for x in some:
            out += [f"  {NAMES[x['city']]}, {x['time']}: {x['title']} @ {x['place']}", f"      {x['again'] if some is again else x['why'] or x['verdict']}", *([f"      \"{x['says']}\""] if x["says"] else []), f"      {x['page'] or x['link']}"]
    return "\n".join(out) + "\n"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("nights", type=Path)
    p.add_argument("notes", type=Path)
    p.add_argument("--night", type=int, default=0, help="0 is the first night of the lists")
    p.add_argument("--only", help="cities, with commas between them")
    p.add_argument("--keep", action="store_true", help="keep the pages of what isn't right")
    a = p.parse_args()
    began, lists = time.time(), Lists(a.nights)
    day = lists.first + timedelta(a.night)
    a.notes.mkdir(parents=True, exist_ok=True)
    shelf = Shelf(a.notes / f"{day}.zip") if a.keep else None
    found, web = check(lists, a.only.split(",") if a.only else TRIED, day, shelf=shelf)
    if shelf:
        shelf.close()
    things, at = [receipt(e, v) for e, v in found], datetime.now(timezone.utc)
    (a.notes / f"{day}.json").write_text(json.dumps({"day": str(day), "read": at.isoformat(timespec="minutes"), "things": things}, ensure_ascii=False, indent=1), encoding="utf-8")
    words = told_in_words(day, things, at)
    (a.notes / f"{day}.txt").write_text(words, encoding="utf-8")
    print(f"{words.splitlines()[0]}; {web.told['asked']} requests, {web.told['bytes'] >> 20} MB, {time.time() - began:.0f} seconds")


if __name__ == "__main__":
    main()
