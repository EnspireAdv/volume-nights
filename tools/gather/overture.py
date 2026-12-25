"""Places to go out, from Overture Maps: the open map that Meta, Microsoft, Amazon and others publish anew every month.

It lists every bar, club, theater and restaurant with the address of its own site, which is all it is used for here. Only the
parts of its public files that cover our cities are read. Needs pyarrow and numpy.
"""
import io
import math
import re
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from statistics import median

from places import PLACES

from .web import AGENT, Broken

STORE = "https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/"
COLUMNS = ["confidence", "websites", "names.primary", "operating_status", "taxonomy.primary", "taxonomy.hierarchy", "addresses.list.element.locality", "addresses.list.element.country", "bbox.xmin", "bbox.ymin"]
KINDS = {word: kind for kind, words in {
    "club": "dance_club nightlife_venue karaoke_venue gay_bar", "music": "music_venue jazz_and_blues_venue vinyl_record_store", "comedy": "comedy_club", "theater": "theatre_venue performing_arts_venue auditorium opera_house amphitheater",
    "arts": "cultural_center festival_venue arts_and_crafts_space artist_studio cooking_school", "gallery": "art_gallery", "brewery": "brewery", "winery": "winery", "cinema": "movie_theater drive_in_theater",
    "bar": "bar cocktail_bar sports_bar pub irish_pub dive_bar beer_bar wine_bar beer_garden gastropub lounge hotel_bar distillery hookah_bar whiskey_bar tiki_bar bar_and_grill_restaurant", "museum": "museum art_museum contemporary_art_museum history_museum planetarium aquarium science_museum",
    "garden": "botanical_garden zoo", "dance": "dance_studio", "books": "bookstore comic_books_store used_bookstore", "games": "arcade bowling_alley pool_billiards pool_hall bingo_hall hobby_shop", "sport": "stadium_arena ice_skating_rink roller_skating_rink skating_rink",
    "community": "community_center social_club veterans_organization fraternal_organization", "market": "farmers_market night_market flea_market", "hall": "event_venue fairgrounds"}.items() for word in words.split()}
# Food that nobody spends an evening over.
QUICK = {"fast_food_restaurant", "ice_cream_shop", "donut_shop", "smoothie_juice_bar", "food_truck_stand", "sandwich_shop", "delicatessen", "candy_store", "bubble_tea_shop", "dessert_shop", "frozen_yogurt_shop", "cupcake_shop", "bagel_shop", "chocolatier", "gelato_shop", "food_court", "cafeteria"}


class Far(io.RawIOBase):
    """A file on the open map's server, read in pieces."""

    def __init__(self, key, size):
        self.key, self.size, self.at = key, size, 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def seek(self, to, how=0):
        self.at = to if how == 0 else self.at + to if how == 1 else self.size + to
        return self.at

    def tell(self):
        return self.at

    def read(self, n=-1):
        n = self.size - self.at if n is None or n < 0 else min(n, self.size - self.at)
        if n <= 0:
            return b""
        piece = fetch(STORE + self.key, {"Range": f"bytes={self.at}-{self.at + n - 1}"})
        self.at += len(piece)
        return piece


def fetch(url, more={}):
    for turn in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT, **more}), timeout=60) as a:
                return a.read()
        except OSError as e:
            error = e
            time.sleep(1 + 2 * turn)
    raise Broken(f"the open map did not answer: {error}")


def folder(prefix):
    return fetch(f"{STORE}?list-type=2&delimiter=/&prefix={prefix}").decode()


def around(places, reach):
    """For each place: {"map": places to go out, "tables": cafes and restaurants, "towns": {name: [lat, lon]}}, the first two as [(name, kind, site, lat, lon)]."""
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    release = sorted(re.findall(r"<Prefix>(release/\d[^<]+/)</Prefix>", folder("release/")))[-1]
    listing = folder(f"{release}theme=places/type=place/")
    boxes = []
    for p in places:
        up = reach.get(p[0], 16) * 1.3 / 111.2
        wide = up / math.cos(math.radians(p[4]))
        boxes.append((p[5] - wide, p[4] - up, p[5] + wide, p[4] + up))

    def inside(key, size):
        """The pieces of one file that touch one of our cities."""
        file = pq.ParquetFile(Far(key, size))
        names = [file.metadata.row_group(0).column(i).path_in_schema for i in range(file.metadata.num_columns)]
        at = [names.index("bbox." + n) for n in ("xmin", "ymin", "xmax", "ymax")]
        for r in range(file.metadata.num_row_groups):
            s = [file.metadata.row_group(r).column(i).statistics for i in at]
            if any(s[0].min <= b[2] and s[2].max >= b[0] and s[1].min <= b[3] and s[3].max >= b[1] for b in boxes):
                yield key, size, file.metadata, r

    def rows(piece):
        key, size, about, r = piece
        t = pq.ParquetFile(Far(key, size), metadata=about).read_row_group(r, columns=COLUMNS)
        x, y = (pc.struct_field(t["bbox"], n) for n in ("xmin", "ymin"))
        near = None
        for b in boxes:
            here = pc.and_(pc.and_(pc.greater_equal(x, b[0]), pc.less_equal(x, b[2])), pc.and_(pc.greater_equal(y, b[1]), pc.less_equal(y, b[3])))
            near = here if near is None else pc.or_(near, here)
        return t.filter(near)

    with ThreadPoolExecutor(24) as pool:
        files = list(zip(re.findall("<Key>([^<]+)", listing), map(int, re.findall("<Size>([^<]+)", listing))))
        pieces = [p for found in pool.map(lambda f: list(inside(*f)), files) for p in found]
        t = pa.concat_tables(pool.map(rows, pieces))
    field = lambda column, name: pc.struct_field(t[column], name).to_pylist()
    return sort(places, reach, zip(field("names", "primary"), field("taxonomy", "primary"), field("taxonomy", "hierarchy"), t["websites"].to_pylist(), t["confidence"].to_pylist(), t["operating_status"].to_pylist(), t["addresses"].to_pylist(), field("bbox", "ymin"), field("bbox", "xmin")))


def sort(places, reach, rows):
    from .find import ELSEWHERE, apart, bare
    from .sift import out_of_reach

    out, hosts, spots, towns = {p[0]: {"map": [], "tables": [], "towns": {}} for p in places}, Counter(), [], defaultdict(list)
    for name, kind, above, sites, sure, state, where, lat, lon in rows:
        where = (where or [{}])[0] or {}
        if where.get("country") not in (None, "US"):
            continue
        near = [p for p in places if abs(p[4] - lat) < 0.8 and apart(p[4], p[5], lat, lon) * 1.609 <= reach.get(p[0], 16) * 1.3]
        for p in near:
            if where.get("locality"):
                towns[p[0], bare(where["locality"])].append((lat, lon))
        site = (sites or [""])[0]
        site = site if re.match("https?://", site) else "https://" + site
        try:
            host = urllib.parse.urlsplit(site).netloc.lower().removeprefix("www.")
        except ValueError:
            continue
        hosts[host] += 1
        table = kind not in KINDS and (above or [""])[0] == "food_and_drink" and kind not in QUICK
        if name and "." in host and not ELSEWHERE.search(host) and (kind in KINDS or table) and sure > 0.4 and state not in ("permanently_closed", "temporarily_closed"):
            what = KINDS.get(kind) or ("cafe" if re.search("cafe|coffee|tea|bakery", kind) else "restaurant")
            spots.append((near, table, sure, host, (name, what, site, round(lat, 4), round(lon, 4))))
    others = {(p[0], bare(q[1])) for p in places for q in PLACES if out_of_reach(q[1], p)}
    for (key, town), at in towns.items():
        if len(at) > 25 and len(town) > 2 and (key, town) not in others:  # some shops in Dallas are filed under Houston
            out[key]["towns"][town] = [round(median(a), 3) for a in zip(*at)]
    seen = set()
    for near, table, sure, host, spot in sorted(spots, key=lambda s: -s[2]):
        for p in near:
            # one site for many branches says nothing about any one of them
            if hosts[host] < 5 and (p[0], host) not in seen and apart(p[4], p[5], spot[3], spot[4]) * 1.609 <= reach.get(p[0], 16):
                seen.add((p[0], host))
                out[p[0]]["tables" if table else "map"].append(spot)
    return out
