"""The websites of the houses themselves, as the morning reading knows them: the calendars it found (found/), the places of the open map that have a
website but no calendar (rest/), and those written down by hand (venues.txt)."""
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from places import PLACES

from . import absent, source

GATHER = Path(__file__).parents[1] / "gather"
CITIES = sorted((p[0] for p in PLACES), key=len, reverse=True)  # "new-york" before "york"
# What a house's name may carry on one list and lack on another.
LOOSE = set("the and of at in on bar grill grille restaurant cafe club lounge pub irish tavern brewery brewing company co taproom kitchen saloon hall music live nyc sf la inc llc original".split())


def _word(text):
    return [absent.stem(w) for w in re.findall(r"[a-z0-9&]+", re.sub(r"['\u2019]s?\b", "", text.lower()))]


@lru_cache(None)
def known():
    """{city: [(the words of a house's name, its addresses)]}"""
    out = defaultdict(list)
    for f in sorted(GATHER.glob("found/*.txt")):
        city = next((c for c in CITIES if f.stem.startswith(f"{c}-")), None)
        for line in f.read_text(encoding="utf-8").splitlines():
            x = [y.strip() for y in line.split(" | ")]
            if city and len(x) > 5:
                out[city].append((_word(x[1]), [a for a in [*x[0].split()[1:], x[-1]] if a.startswith("http")]))
    for f in sorted(GATHER.glob("rest/*.txt")):
        for line in f.read_text(encoding="utf-8").splitlines():
            x = [y.strip() for y in line.split(" | ")]
            if len(x) > 2 and x[2].startswith("http"):
                out[f.stem].append((_word(x[0]), [x[2]]))
    city = None
    for line in (GATHER / "venues.txt").read_text(encoding="utf-8").splitlines():
        x = [y.strip() for y in line.split(" | ")]
        if line.startswith("@"):
            city = line[1:].strip()
        elif city and len(x) > 2 and not line.startswith("#"):
            out[city].append((_word(x[0]), [x[2]]))
    return out


def _same(a, b):
    """Whether two names are one house's: the same words, but for "Bar", "The" or the town; and "Links Club Golf" for "Links Club"."""
    mine, theirs = [w for w in a if w not in LOOSE], [w for w in b if w not in LOOSE]
    if not mine or not theirs or mine[0] != theirs[0]:
        return False
    if set(mine) == set(theirs):
        return True
    small, large = sorted((set(mine), set(theirs)), key=len)
    return len(small) > 1 and small < large and len(large - small) < 3


@lru_cache(None)
def homes(city, place):
    """The addresses of a house's own websites, the likeliest first."""
    name, out = _word(place.split(",")[0]), {}
    for other, addresses in sorted(known().get(city, []), key=lambda x: len(set(x[0]) ^ set(name))):
        if _same(name, other):
            for a in addresses:
                if source.whose(a) not in source.OTHERS and not re.search(r"facebook|instagram|yelp|linktr", a):
                    out.setdefault(a)
    return list(out)[:5]
