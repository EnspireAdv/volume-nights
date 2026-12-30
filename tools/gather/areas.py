"""Which part of the city everything is in. Only the nights that hold more than a screen need it (beyond, below): there the app opens with the best of the night,
and takes all of it apart by neighborhood and by kind of evening.

areas.txt: the parts of every city, as people there say it. spots.txt: where places stand whose own calendar doesn't tell. data/outlines.json: the counties around
every city, from the Census Bureau's boundary files. All of this sorts what was read already, so a change here needs no new reading (rules in nights.py)."""
import json
import math
import re
from pathlib import Path

from places import PLACES
from words import once

from . import kinds

HERE = Path(__file__).parent
NAMES = {p[0]: p[1] for p in PLACES}
SCREEN = 60  # as many things as a phone shows without crowding. a night with more is a big one
FAR = 26  # kilometers from the nearest neighborhood on the list, from where on something is in no part of the city any more
STUDIO = re.compile(r"paintingwithatwist\.com/studio/([a-z0-9-]+)")  # all of them have the same name


def km(a, b):
    return math.hypot((a[0] - b[0]) * 111.2, (a[1] - b[1]) * 111.2 * math.cos(math.radians(a[0])))


def point(text):
    return tuple(map(float, text.split(","))) if text else None


class Town:
    """One city: its parts, and where its places stand."""

    def __init__(self, city):
        self.name, self.parts, self.around, self.spots, mine = NAMES[city], [], [], {}, False
        for line in (HERE / "areas.txt").read_text(encoding="utf-8").splitlines():
            if not line or line.startswith("#"):
                continue
            if "|" not in line:
                mine = line == city
            elif mine:
                name, short, say, middle, belong = (x.strip() for x in line.split("|"))
                self.around += [(point(x.rsplit(" ", 1)[1]), len(self.parts)) for x in belong.split("; ")]
                self.parts.append([name, *point(middle), short, say])
        for line in (HERE / "spots.txt").read_text(encoding="utf-8").splitlines():
            if line.startswith(f"{city} | "):
                _, place, at, house = line.split(" | ") if not line.endswith(" |") else [*line[:-2].split(" | "), ""]
                self.spots[place] = point(at.strip()), house
        self.land = json.loads((HERE.parent.parent / "data" / "outlines.json").read_text()).get(city, [])

    def where(self, row, homes):
        """The number of the part of the city something is in, or -1, and what kind of house it is on in. homes: {place: (its spot, its kind)}, from its own calendar."""
        studio = STUDIO.search(row[7])
        names = dict.fromkeys((row[4], once(row[4], self.name), row[4].partition(", ")[0] if studio else row[4]))
        at, house = next((x for n in names if (x := self.spots.get(f"{n}|{studio[1]}" if studio else n))), None) or homes.get(row[4]) or (None, "")
        far, part = min(((km(at, a), n) for a, n in self.around), default=(FAR, -1)) if at else (FAR, -1)
        return part if far < FAR else -1, house


def beyond(city, listed, whole, homes):
    """What the app needs for the nights that hold more than a screen, or None where there is no such night. listed: the rows in the list of this city, whole: {night: everything
    on it, best first}, as pick.best tells. For each of these nights, four things: the rows that the list leaves out; the numbers of all things on it, best first (the ones in the
    list count first, in their order there, then those four lines up); and for each of these its kind and its part of the city."""
    whole = {day: night for day, night in whole.items() if len(night) > SCREEN}
    if not whole:
        return None
    town, nights = Town(city), {}
    for day, night in sorted(whole.items()):
        number = {id(row): n for n, row in enumerate(row for row in listed if row[0] == day)}
        rest = [row for row, *_ in night if id(row) not in number]
        number.update({id(row): n for n, row in enumerate(rest, len(number))})
        at = [town.where(row, homes) for row, *_ in night]
        nights[day] = [rest, [number[id(row)] for row, *_ in night], [kinds.kind(row, guess, house) for (row, _, guess, *_), (_, house) in zip(night, at)], [part for part, _ in at]]
    return {"v": 1, "kinds": kinds.KINDS, "parts": town.parts, "land": town.land, "nights": nights}
