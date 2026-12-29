"""Whose page it is that speaks of an evening: the house's own, the organizer's, a ticket seller's, a city's, a tourist board's, or somebody's list."""
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from . import absent

OWN = "house", "maker", "seller", "official"  # what counts as proof on its own
OTHERS = "visitors", "list"  # and what doesn't


def host(address):
    return urlsplit(address if "//" in address else f"//{address}").netloc.lower().removeprefix("www.")


@lru_cache(None)
def named(one=False):
    """What sources.txt says: {website: whose it is}, or with one: {website: the first website of its publisher}."""
    out = {}
    for line in (Path(__file__).parent / "sources.txt").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            whose, sites = line.split("|")
            if (whose.strip() == "one") == one:
                out |= dict.fromkeys(sites.split(), sites.split()[0] if one else whose.strip())
    return out


def _known(address, names):
    parts = host(address).split(".")
    return next((known for n in range(len(parts)) if (known := names.get(".".join(parts[n:])))), None)


@lru_cache(None)
def whose(address, places=1):
    """Whose page an address is. places: at how many places the evenings are that this website brings."""
    return _known(address, named()) or ("house" if places < 3 else "list")


def publisher(address):
    """Who stands behind a website; two of the same publisher are one source."""
    return _known(address, named(one=True)) or ".".join(host(address).split(".")[-2:])


def belongs(address, title, place):
    """Whether a website is the place's own: its address and its page's title hold every word by which the place goes."""
    flat, own = re.sub(r"[^a-z0-9]", "", f"{host(address)}{title}".lower()), {w for w in absent.words(place) if len(w) > 3 and not _HOUSE.fullmatch(w)}
    return bool(own) and all(w in flat for w in own) or re.sub(r"[^a-z0-9]", "", place.lower())[:12] in flat


_HOUSE = re.compile(r"grill|restaurant|cafe|club|lounge|center|centre|theat(?:er|re)|brewery|brewing|studio|company|tavern|taproom|hall|house|downtown|north|south|east|west")
