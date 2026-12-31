"""Puts right, night by night, what the reading got wrong.

    python -X utf8 tools/corrections.py FOLDER          puts the lists in FOLDER right, writes what it did into corrections.txt there, and tells it
    python -X utf8 tools/corrections.py FOLDER --look   only tells what it would do

corrections.json holds the corrections. Each one stands there because the page of the place itself, or of whoever runs the evening there, says it in plain words
for that very night, and because somebody opened that page and read it. What has to be worked out, or where two pages disagree, does not belong here.

    nr      its number, for the record
    city    as in the name of its list
    nights  the nights it is about: ["2026-12-29"], or {"from": "2026-12-28", "to": "2027-01-31", "on": "Fri Sat"}, without "on" for every one of them
    title, place, hour    the listing as it was read. hour is left out where the night goes whatever the hour, and a listing that doesn't match is left alone
    key     instead of title: the app's own number for that name at that place (beside.key), where the name had better not be repeated: a visitor's, for example
    now     "off", or what is right instead: {"hour": "19:30", "to": "21:30", "title": "...", "place": "...", "at": [latitude, longitude], "price": "...", "link": "..."}
            hour may be several, ["17:00", "19:15"], "open": "22:00" is for what is on all day until then, and "night": "2027-01-10" moves it to the night its page names,
            and "outdoors": false takes the weather away from what only sounds as if it were outside, "weekly": false the "every Thursday"
            from what runs for a few days only
            "until": "23:45" beside an hour is how long it is on at the least, where nobody says when it ends: the line doesn't show it, but the evening keeps it so long
    then    what a weekly evening's page says holds for the weeks behind the end of the list as well: [{"on": "Tue Wed", "to": "2027-03-31", "hour": "8:00", "link": "https://..."}].
            From the day after the last of its nights on, for as long as the same thing is read in the same words, hour and link, and no longer than "to"
    host    instead of nights, title, place and now: ["www-club-com.seatengine.com", "www.club.com"]. Every link of that city that leads to the first leads to the second,
            where the same pages stand under the place's own name
    add     instead of title, place and now: a listing the reading missed, for one night, {"loud": 97, "open": "21:00", "title": "...", "place": "...", "at": [...],
            "price": "...", "link": "...", "outdoors": true}. It stays away as soon as the reading has it by itself, which its name or its link tells;
            "alone": false says that several things of that night share the link. On a night that holds more than a screen it stands in front, the loudest first,
            or with "front": false behind the ones such a night opens with: an evening that the last lists had and this reading lost
            Called off after it was added: "now": "off" and "why" beside it, so that whoever has saved it hears so
    says, link, read      the page's own words, the page, and when it was read
    why     in a word or two what is behind an "off", as the app may say it to somebody who has saved the evening: "High wind". "" where the page gives no reason, null where nothing was called off and only the listing was wrong
    by      with "add": who found it, ["The Bold Italic", "https://events.thebolditalic.com/"], for the small line under the open evening (found.py)
    twin    true where an "off" only takes away one of two listings of the same evening, or something that is on beyond the city's reach, and "says" doesn't put it that way.
            Or the title of the listing that stays, where it stands at another house or shares no word with this one. false: it isn't on at all
    moved   true where another "place" is not a better name but really somewhere else
    was     where a correction was changed after it had been live: the app's own numbers for the names that it gave before (beside.key), so that a phone knows the listing again

Last of all the films go, in every city: films.py tells which listings are some, by the names they have once the corrections are through.

It works on finished lists, so it reads nothing, changes nothing about the reading, and takes a second. The daily reading runs it before it sends the new lists.
"""
import argparse
import functools
import hashlib
import json
import re
import shutil
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import beside
import films
import found as finders
from gather import areas, kinds
from gather.nights import folded
from words import LABEL, bare, once, title

HERE = Path(__file__).resolve().parent
DAYS = "Mon Tue Wed Thu Fri Sat Sun".split()
OPENS = 50  # as many things as the app has up when it opens a night that holds more than a screen


@functools.lru_cache(maxsize=None)  # the same names are asked for once per correction, 26 million times in all
def plain(text):
    """A name without what may change from one reading to the next: capitals, accents of punctuation, a "the" in front."""
    return re.sub(r"^the ", "", " ".join(re.findall(r"[^\W_]+", re.sub(r"['\u2019]", "", text.lower()))))


def nights_of(c):
    """The nights a correction is about, as a test."""
    n = c["nights"]
    if isinstance(n, list):
        return lambda day: str(day) in n
    return lambda day: n["from"] <= str(day) <= n["to"] and DAYS[day.weekday()] in n.get("on", " ".join(DAYS))


def again(c, day, row):
    """Whether a weekly evening that was put right comes back on a later week, read just as it was then."""
    return any(max(c["nights"]) < str(day) <= t["to"] and DAYS[day.weekday()] in t["on"] and (row[2], row[7]) == (t["hour"], t["link"]) for t in c.get("then", ()))


def number(clock):
    h, m = map(int, clock.split(":"))
    return h + m / 60


def written(clock):
    """An evening hour as the lists write it."""
    h, m = map(int, clock.split(":"))
    return f"{(h - 1) % 12 + 1}:{m:02d}"


def right(row, now, first):
    """The listing as it should be."""
    new = list(row)
    if "night" in now:
        new[0] = (date.fromisoformat(now["night"]) - first).days
    if isinstance(now.get("hour"), list):
        some = [written(hour) for hour in now["hour"]]
        start, last = number(now["hour"][0]), number(now["hour"][-1])
        last += 24 * (last < start)  # a late show after midnight still belongs to this evening
        new[2] = ", ".join(some[:-1]) + " and " + some[-1] + " AM" * (last > 24)
        new[8], new[9] = start, last + 0.75
    elif "hour" in now:
        start = number(now["hour"])
        new[2], new[8], new[9] = written(now["hour"]), start, start + 0.75
        if "to" in now:
            end = number(now["to"]) + 24 * (number(now["to"]) < start)
            new[2], new[9] = f"{new[2]} to {written(now['to'])}{' AM' if end > 24 else ''}", max(end - 0.75, start)
        elif "until" in now:  # it is still on then, and nobody says when it ends
            new[9] = number(now["until"]) + 24 * (number(now["until"]) < start) - 0.75
    elif "open" in now:
        end = number(now["open"]) + 24 * (number(now["open"]) < 17)
        new[2], new[8], new[9] = f"Open to {written(now['open'])}{' AM' if end >= 24 else ''}", 17.0, end - 0.75
    for n, x in ((3, "title"), (4, "place"), (5, "price"), (7, "link")):
        new[n] = now.get(x, new[n])
    if "outdoors" in now:
        new[6] = new[6].replace("O", "") + "O" * now["outdoors"]
    if "weekly" in now:
        new[6] = "W" * now["weekly"] + new[6].replace("W", "")
    return new


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:10]


def packed(what):
    return json.dumps(what, ensure_ascii=False, separators=(",", ":"))


class City:
    """The list of one city together with the rest of its big nights, night by night."""

    def __init__(self, folder, key, first, nights=45):
        self.key, self.first, self.nights, self.file, self.more = key, first, nights, folder / f"{key}.json", folder / f"more-{key}.json"
        self.rows = json.loads(self.file.read_text(encoding="utf-8"))
        self.big = json.loads(self.more.read_text(encoding="utf-8")) if self.more.exists() else None

    def day(self, row):
        return self.first + timedelta(row[0])

    def every(self):
        return self.rows + [row for night in (self.big or {"nights": {}})["nights"].values() for row in night[0]]

    def change(self, old, new):
        """Puts new in the place of old, or takes it out where new is None. The order of a night stays as it is."""
        for rows in [self.rows, *(night[0] for night in (self.big or {"nights": {}})["nights"].values())]:
            for n, row in enumerate(rows):
                if row is old:
                    if new is None or new[0] != old[0]:
                        self.drop(old)
                        del rows[n]
                    else:
                        rows[n] = new
                    break
        if new and new[0] != old[0] and not self.behind(new):
            self.put(new)

    def put(self, new):
        """Puts something into the list where its loudness and its name belong. Nothing else moves, for a big night counts its things by their places."""
        n = next((n for n, row in enumerate(self.rows) if (row[0], row[1], row[3]) > (new[0], new[1], new[3])), len(self.rows))
        self.rows.insert(n, new)

    def order(self, night):
        """What a night that holds more than a screen has beside its list: the rest of its rows, then the numbers, kinds and parts of all of them, best first. None on any other."""
        return (self.big or {"nights": {}})["nights"].get(str(night))

    def room(self, night):
        """Whether something can move to a night: it has to be one of those the list holds, with less on than fits on a screen, or else with an order it can stand in."""
        return 0 <= night < self.nights and (bool(self.order(night)) or sum(row[0] == night for row in self.every()) < areas.SCREEN)

    def top(self, new, at):
        """Puts something onto a night that holds more than a screen, in front of everything else on it."""
        if not (night := self.order(new[0])):
            return False
        self.put(new)
        here = next(n for n, row in enumerate(row for row in self.rows if row[0] == new[0]) if row is new)
        part, house = areas.Town(self.key).where(new, {new[4]: (tuple(at), "")})
        rest, order, sorts, parts = night
        order[:] = [here, *(n + (n >= here) for n in order)]
        sorts.insert(0, kinds.kind(new, "seasonal" if new[6] else "other", house))
        parts.insert(0, part)
        return True

    def behind(self, new, at=None):
        """Puts something onto a night that holds more than a screen, right behind the ones it opens with."""
        if not (night := self.order(new[0])):
            return False
        part, house = areas.Town(self.key).where(new, {new[4]: (tuple(at), "")} if at else {})
        rest, order, sorts, parts = night
        for x, what in (order, sum(row[0] == new[0] for row in self.rows) + len(rest)), (sorts, kinds.kind(new, "other", house)), (parts, part):
            x.insert(OPENS, what)
        rest.append(new)
        return True

    def has(self, new):
        """Whether the same thing is up on that night already."""
        return any(row[0] == new[0] and plain(row[3]) == plain(new[3]) and plain(row[4]) == plain(new[4]) for row in self.every())

    def drop(self, old):
        """Takes something out of the numbers of its night, before it leaves the list itself."""
        if night := self.order(old[0]):
            rest, order, kinds, parts = night
            gone = next(n for n, row in enumerate([row for row in self.rows if row[0] == old[0]] + rest) if row is old)
            at = order.index(gone)
            for x in order, kinds, parts:
                del x[at]
            order[:] = [n - (n > gone) for n in order]

    def moved(self, row, at):
        """Writes down the part of the city that something is really in."""
        if at and (night := self.order(row[0])):
            n = next(n for n, x in enumerate([x for x in self.rows if x[0] == row[0]] + night[0]) if x is row)
            part, _ = areas.Town(self.key).where(row, {row[4]: (tuple(at), "")})
            night[3][night[1].index(n)] = part

    def save(self, index):
        """Writes the list, and what the overview says about it. A night that fits on a screen now is no big one any more."""
        at = index["cities"][self.key]
        if self.big:
            for day, (rest, order, *_) in list(self.big["nights"].items()):
                if len(order) <= areas.SCREEN:
                    for row in rest:
                        self.put(row)
                    del self.big["nights"][day]
        text = packed(self.rows)
        self.file.write_text(text, encoding="utf-8")
        at.update(f=digest(text), c=folded(self.rows, index["n"]))
        if self.big and self.big["nights"]:
            self.big["f"] = at["f"]
            whole = packed(self.big)
            self.more.write_text(whole, encoding="utf-8")
            at.update(m=digest(whole), all=folded(self.every(), index["n"]))
        elif self.big:
            self.more.unlink()
            at.pop("m", None), at.pop("all", None)


def told(row, day=None):
    if row is None:
        return "wasn't there"
    return " · ".join(x for x in (day and f"on {day}", row[2], row[3], row[4], row[5]) if x)


def became(new, old, first):
    """What it says now, with the night only where that is another one, and the link only where nothing else is."""
    if not new:
        return "off"
    if old is None:
        return told(new)
    return f"leads to {new[7]}" if new[:7] == old[:7] else told(new, new[0] != old[0] and first + timedelta(new[0]))


def rehost(city, c, done):
    """The same pages under the place's own name, for whatever leads there, also where the listing was put right already."""
    was, now = c["host"]
    found = False
    for row in city.every():
        if re.match(rf"https?://{re.escape(was)}/", row[7]):
            new = [*row[:7], re.sub(rf"^https?://{re.escape(was)}/", f"https://{now}/", row[7]), *row[8:]]
            city.change(row, new)
            n = next((n for n, x in enumerate(done) if x[4] is row), None)
            if n is None:
                done.append((c, city.key, city.day(row), row, new))
            else:
                done[n] = (*done[n][:4], new)
            found = True
    return found


def added(city, c, first):
    """A listing the reading missed, or None: it has it by now, the night isn't in the list, or there is no room on it."""
    a = c["add"]
    night = (date.fromisoformat(c["nights"][0]) - first).days
    new = right([night, a["loud"], "", "", "", "", "O" if a.get("outdoors") else "", "", 0, 0], a, first)
    if not 0 <= night < city.nights or city.has(new) or a.get("alone", True) and any(row[0] == night and row[7].split("?")[0] == new[7].split("?")[0] for row in city.every()):
        return None
    if c.get("now") != "off" and not (city.top if a.get("front", True) else city.behind)(new, a["at"]):
        city.put(new)  # where exactly a screen is on, too: without an order the app has everything up
    return new


@lru_cache(maxsize=None)
def called(place, town, label=""):
    """All the ways a correction may have written this place: as it stands, without a label or a legal ending, cut short as it was until January 2027, or the house without the room."""
    return frozenset(plain(name) for name in (place, bare(place), once(place, town, label), place.rpartition(", ")[2]))


@lru_cache(maxsize=None)
def house(place):
    """A chain's name without the part of town behind it. Corrections older than January 2027 only knew "Painting with a Twist", so the link has to be the same, too."""
    return plain(place.partition(", ")[0])


def learned(corrections):
    """What the corrections taught about the name of a house: {(city, the place as they found it): the places they write instead}. Once the reading calls it so by itself, they must still find it."""
    out = {}
    for c in corrections:
        if isinstance(c.get("now"), dict) and "place" in c["now"]:
            out.setdefault((c["city"], plain(bare(c["place"]))), set()).add(plain(c["now"]["place"]))
    return out


def same(one, other):
    """Are these two links the same page?"""
    return bool(one) and one.split("?")[0].rstrip("/") == other.split("?")[0].rstrip("/")


def mend(city, c, first, mended, done, better=None, ways=(False, True)):
    """Does what one correction says, writes it down in done, and tells whether there was anything to do."""
    if "host" in c:
        return rehost(city, c, done)
    if "add" in c:
        if new := added(city, c, first):  # with "now": "off" the house has called it off since: the list goes without it, and whoever has saved it hears why
            done.append((c, city.key, city.day(new), *((new, None) if c.get("now") == "off" else (None, new))))
        return bool(new)
    about, town, said = nights_of(c), areas.NAMES[city.key], LABEL.sub("", c["place"])
    want, label = plain(bare(said)), c["place"][:len(c["place"]) - len(said)]
    better = (better or {}).get((c["city"], want), set())

    def is_it(row, day, anew):
        """anew: the reading names this house right by now, as a correction does, or with its part of town. Then it has to be the same page. The hour may be right by now, too."""
        names = called(row[4], town, label)
        if anew == "page":  # the house has got quite another name, but the page is the same and knows only this one house
            if not same(c.get("link"), row[7]) or len({r[4] for r in city.every() if id(r) not in mended and same(c["link"], r[7])}) > 1:
                return False
        elif not (better & names or want == house(row[4]) and same(c.get("link"), row[7]) if anew else want in names):
            return False
        if "key" in c:
            if c["key"] not in (beside.key(row[3], x) for x in {row[4], once(row[4], town), c["place"]}):
                return False
        elif plain(row[3]) != plain(c["title"]) and not (anew and plain(row[3]) == plain(title(c["title"], row[4], town))):
            return False  # "Jon Regen LIVE at Roxy Bar" is only "Jon Regen" once the place is right
        known = c.get("hour", row[2]) == row[2] or anew and c["now"] != "off" and "hour" in c["now"] and right(row, {"hour": c["now"]["hour"]}, first)[2] == row[2].split(" to ")[0]
        return about(day) and known or again(c, day, row)

    for anew in ways:
        found = False
        for row in city.every():
            day = city.day(row)
            if id(row) in mended or not is_it(row, day, anew):
                continue
            new = None if c["now"] == "off" else right(row, c["now"], first)
            if new == row:
                continue
            if new and new[0] != row[0] and (not city.room(new[0]) or city.has(new)):
                new = None  # not on this night in any case
            city.change(row, new)
            if new:
                mended.add(id(new))
                city.moved(new, c["now"].get("at"))
            done.append((c, city.key, day, row, new))
            found = True
        if found:
            return True
    return False


def screens(city, done):
    """Takes every film off a city's list, and writes it down in done: under the name it was read by where a correction has put it right, and not at all where one has added it."""
    wrote, film = {id(new): n for n, (*_, new) in enumerate(done) if new}, kinds.NUMBER["Film"]
    for row in city.every():
        if films.film(city.key, row):
            about = {"nr": 0, "film": True, "city": city.key, "now": "off", "says": "a film, and the app shows none", "link": row[7], "read": str(city.first)}
            n = wrote.get(id(row))
            what = (about, city.key, city.day(row), row, None) if n is None else (about, *done[n][1:4], None)
            city.change(row, None)
            if n is None:
                done.append(what)
            else:
                done[n] = what
    done[:] = [x for x in done if x[3] or x[4]]
    town = areas.Town(city.key)
    for night, (rest, order, sorts, _) in (city.big or {"nights": {}})["nights"].items():  # what is live in a cinema was read as a film as well
        if film in sorts:
            rows = [row for row in city.rows if row[0] == int(night)] + rest
            sorts[:] = [kinds.kind(rows[n], "other", town.where(rows[n], {})[1]) if kind == film else kind for n, kind in zip(order, sorts)]


def put_right(folder, corrections, look=False):
    """Every listing that was put right: (the correction, its city, its night, the old row, the new one or None), and the corrections that found nothing."""
    index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
    first = date.fromisoformat(index["first"])
    done, idle, better = [], [], learned(corrections)
    for key in sorted(index["cities"]):
        city, before = City(folder, key, first, index["n"]), len(done)
        mended, left = set(), []  # listings a correction has written. Only what was read is looked for, or one correction would undo another
        for c in sorted((c for c in corrections if c["city"] == key), key=lambda c: ("host" in c, "night" in c.get("now", ""), "then" in c, c.get("add", {}).get("loud", 0))):  # what moves waits until its place is free, a night that is named goes before the weeks a weekly line carries on for, and of what is added the biggest comes last, so it stands in front
            try:
                found = mend(city, c, first, mended, done, better)
            except (AttributeError, KeyError, StopIteration, TypeError, ValueError) as e:  # a slip in one of them is no reason to go without the others
                print(f"{c.get('nr')} can't be read: {type(e).__name__}: {e}")
                found = None
            if not found:
                left.append((c, found))
        idle += [c for c, found in left if found is None or "host" in c or "add" in c or not mend(city, c, first, mended, done, better, ("page",))]  # the others know their listing better
        screens(city, done)
        if len(done) > before and not look:
            city.save(index)
    if done and not look:
        index["read"] = index.get("read", index["at"])  # the hour of the reading. "at" tells a phone that there is something newer
        index["at"] = f"{datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}"
        (folder / "index.json").write_text(packed(index), encoding="utf-8")
        head = "What was put right by hand in this reading, because the page itself says so for that very night: night | city | as it was read | now | the page's words | the page"
        lines = [f"{day} | {key} | {told(old and 'key' in c and [*old[:3], '...', *old[4:]] or old)} | {became(new, old, first)} | {c['says']} | {c['link']}" for c, key, day, old, new in sorted(done, key=lambda x: (x[2], x[1], x[0]["nr"])) if "film" not in c]
        (folder / "corrections.txt").write_text("\n".join([head, *lines]) + "\n", encoding="utf-8")
        try:
            beside.write(folder, [City(folder, key, first, index["n"]) for key in index["cities"]], index, done, plain)
            (folder / "index.json").write_text(packed(index), encoding="utf-8")  # with the names that listings had before
        except (AttributeError, IndexError, KeyError, StopIteration, TypeError, ValueError) as e:  # the lists are worth more than what stands beside them
            print(f"nothing beside the lists: {type(e).__name__}: {e}")
            shutil.rmtree(folder / "beside", ignore_errors=True)
        try:
            finders.write(folder, [City(folder, key, first, index["n"]) for key in index["cities"]], index, corrections)
            (folder / "index.json").write_text(packed(index), encoding="utf-8")  # with who found an evening
        except (AttributeError, IndexError, KeyError, StopIteration, TypeError, ValueError) as e:
            print(f"nobody is named as the finder: {type(e).__name__}: {e}")
    return done, idle


def main():
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("--look", action="store_true", help="only tell what would change")
    p.add_argument("--record", type=Path, help="a file for the old and the new rows, so that each of them can be put back")
    a = p.parse_args()
    corrections = json.loads((HERE / "corrections.json").read_text(encoding="utf-8"))
    done, idle = put_right(a.folder, corrections, a.look)
    first = date.fromisoformat(json.loads((a.folder / "index.json").read_text(encoding="utf-8"))["first"])
    for c, key, day, old, new in done:
        print(f"{c['nr']:4} {day} {key}: {told(old)}  ->  {became(new, old, first)}")
    for c in idle:
        print(f"{c['nr']:4} found nothing: {c['city']}, {c.get('title') or c.get('key') or c.get('host') or c['add']['title']} @ {c.get('place')}, {c.get('nights')}")
    if a.record:
        a.record.write_text(json.dumps([{"nr": c["nr"], "city": key, "night": str(day), "old": old, "new": new, "says": c["says"], "link": c["link"], "read": c["read"]} for c, key, day, old, new in done],
                                       ensure_ascii=False, indent=1), encoding="utf-8")
    out = sum("film" in c for c, *_ in done)
    print(f"{len(done) - out} listings put right by {len(corrections) - len(idle)} corrections, {sum(new is None for *_, new in done) - out} of them off, and {out} films left out")


if __name__ == "__main__":
    main()
