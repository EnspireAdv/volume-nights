"""Reads every calendar in found/ and writes the nights ahead.

index.json      when it was read, the first night, and for each city its file, how much is on each night, and the weather
<city>.json     the rows the app shows, the best of each night
state.json.gz   what each calendar said last, so a site that is down for a day does not empty a bar's week
report.txt      how each calendar did, and why things were left out
doubts.txt      evenings that contradict themselves or each other, and nights on pages nobody has touched for a year, for somebody to look at
tape.json.gz    only when asked for: everything as it was said, to try the rules on (tape.py)
"""
import gzip
import hashlib
import json
import os
import re
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import doubts, pick, plainly, readers, weekly
from .find import DISTRICT, left_alone
from .sift import GAME, apart, kind_of, sift
from .tape import Tape
from .web import Broken, Closed, Web

HERE = Path(__file__).parent
DATA = HERE.parent.parent / "data"
KEEP = 4  # days that the last good answer of a calendar still counts
MANY = {"civic", "state", "university", "library", "electronic", "tickets", "mics"}  # calendars that name a place with every event
READ = {"written", "page", "listing"}  # readers of pages made for people, where the others get lists made for programs
TOLD = {"written", "weekly"}  # readers of plain text, for whom "every Tuesday" is a date
REGIONS = {"atlanta": "Atlanta", "boston": "Massachusetts", "chicago": "CHI", "milwaukee": "CHI", "denver": "Denver", "detroit": "Detroit", "los-angeles": "LosAngeles", "san-diego": "LosAngeles", "miami": "Miami", "naples": "Miami", "phoenix": "Phoenix", "tucson": "Phoenix",
           "portland": "ORE", "san-francisco": "BayArea", "san-jose": "BayArea", "monterey": "BayArea", "seattle": "Seattle", "washington": "DC", "baltimore": "DC", "austin": "Texas", "dallas": "Texas", "houston": "Texas", "san-antonio": "Texas",
           "fort-worth": "Texas", "el-paso": "Texas"}

# Towns beside a city that have a page of their own in the list of open mics.
TOWNS = {"atlanta": "Decatur-GA Marietta-GA", "austin": "Round+Rock-TX", "boston": "Cambridge-MA Somerville-MA", "charlotte": "Matthews-NC", "chicago": "Evanston-IL Oak+Park-IL", "dallas": "Richardson-TX Plano-TX Garland-TX", "denver": "Lakewood-CO Arvada-CO Aurora-CO Littleton-CO",
         "detroit": "Ferndale-MI Royal+Oak-MI", "fort-worth": "Arlington-TX", "las-vegas": "Henderson-NV", "little-rock": "North+Little+Rock-AR", "los-angeles": "North+Hollywood-CA Santa+Monica-CA Burbank-CA Pasadena-CA Culver+City-CA Long+Beach-CA", "miami": "Miami+Beach-FL Coral+Gables-FL",
         "milwaukee": "Wauwatosa-WI West+Allis-WI Waukesha-WI", "naples": "Bonita+Springs-FL Fort+Myers-FL Estero-FL Marco+Island-FL",
         "monterey": "Salinas-CA Pacific+Grove-CA Carmel-CA Seaside-CA Marina-CA Moss+Landing-CA", "new-york": "Brooklyn-NY Queens-NY Astoria-NY", "phoenix": "Tempe-AZ Scottsdale-AZ Mesa-AZ Glendale-AZ Chandler-AZ Gilbert-AZ", "portland": "Beaverton-OR Vancouver-WA",
         "san-diego": "La+Mesa-CA Oceanside-CA Encinitas-CA Escondido-CA Carlsbad-CA El+Cajon-CA", "san-francisco": "Oakland-CA Berkeley-CA", "san-jose": "Campbell-CA Santa+Clara-CA Mountain+View-CA Los+Gatos-CA", "seattle": "Bellevue-WA Kirkland-WA", "washington": "Arlington-VA Alexandria-VA Silver+Spring-MD"}


def calendars(place, found=None):
    """What to read for one city: [(reader, address, name, kind, lat, lon)]. Only what stands in a folder of its own, if there is one."""
    out, seen = [], set()
    for f in sorted((found or HERE / "found").glob("*.txt"), key=lambda f: (f.stem.rpartition("-")[2] in ("map", "tables", "rest"), f.name)):  # what somebody wrote down knows a name better than the map
        ours = f.name.startswith(f"{place[0]}-")
        if not ours and not f.name.endswith("-states.txt"):
            continue
        for line in f.read_text().splitlines():
            if "|" not in line or line.startswith("#"):
                continue
            way, name, kind, at, *_ = (x.strip() for x in line.split("|"))
            if kind == "state":  # it stands in the list of one city, and names all the cities it serves
                if place[0] not in at.split():
                    continue
                at = f"{place[4]},{place[5]}"
            elif not ours:
                continue
            reader, address = way.split(" ", 1)
            address = " ".join(x for n, x in enumerate(address.split(" ")) if not n or not left_alone(x, place[0]))
            same = reader, " ".join(x.rstrip("/") for x in address.split())  # one house may stand on the map under two names
            if same not in seen and not left_alone(address.split(" ")[0], place[0]):
                seen.add(same)
                out.append((reader, address, name, kind, *map(float, at.split(","))))
    fed = {x[1].split("/")[2].removeprefix("www.") for x in out if x[0] == "tribe"}
    out = [x for x in out if not (x[0] == "ical" and "ical=1" in x[1] and x[1].split("/")[2].removeprefix("www.") in fed)]  # the same calendar once more as a file, sometimes by another clock
    if found:
        return out
    if place[0] in REGIONS:
        out.append(("nineteen", REGIONS[place[0]], "19hz", "electronic", place[4], place[5]))
    out.append(("openmikes", f"{place[1].removesuffix(' County').replace(' ', '+')}-{place[3]} {TOWNS.get(place[0], '')}".strip(), "openmikes.org", "mics", place[4], place[5]))
    out.append(("geeks", "all", "Geeks Who Drink", "mics", place[4], place[5]))
    out.append(("mahj", "all", "MAHJ MAHJ", "mics", place[4], place[5]))
    out.append(("challenge", "all", "Challenge Entertainment", "mics", place[4], place[5]))
    out.append(("nightsky", "all", "Night Sky Network", "mics", place[4], place[5]))
    if place[0] == "new-york":
        out.append(("nycparks", "all", "NYC Parks", "civic", place[4], place[5]))
        out.append(("nyctrivia", "all", "NYC Trivia League", "mics", place[4], place[5]))
    return out


def by_hand(cities, key, first, nights):
    """The rows that were read by hand or, where a city has a link base, through a search on that site, as long as their night has not passed.
    Where they come from somewhere else (games.py), s says so, and a last number in a row says how good it is."""
    out = []
    for z in cities:
        if z["k"] == key:
            shift = (date(2026, 12, 24) - first).days
            for e in z["e"]:
                link = e[7] if e[7].startswith("https:") else z["b"] + e[7]
                if 0 <= e[0] + shift < nights:
                    out.append(([e[0] + shift, *e[1:7], link, *e[8:10]], *(e[10:] or [60]), kind_of(f"{e[3]} {e[4]}"), "search" if z["b"] and link.startswith(z["b"]) else z.get("s", "hand")))
    return out


def tickets(web, places, first, last, report):
    """Ticketmaster's file for the whole country, split by city."""
    key, out = os.environ.get("TICKETMASTER_KEY", "").strip(), defaultdict(list)
    if not key:
        report.append("Ticketmaster: no key yet")
        return out
    near, n = defaultdict(list), 0
    for p in places:
        near[p[3]].append(p)
    for beside, of in {"NJ": "NY PA", "PA": "PA", "MD": "DC MD", "VA": "DC", "IN": "IL KY IN", "WI": "IL", "MS": "TN", "SC": "NC", "WA": "OR WA", "NH": "MA", "RI": "MA", "KY": "KY", "AR": "TN AR", "NM": "TX", "DE": "PA", "CT": "NY", "OH": "OH", "DC": "MD DC"}.items():
        for s in of.split():
            near[beside] += [p for p in places if p[3] == s and p not in near[beside]]
    try:
        for e, state, _, _ in readers.ticketmaster(web, key, first, last):
            n += 1
            if e.lat and e.lon:
                for p in near.get(state, ()):
                    if apart(p[4], p[5], e.lat, e.lon) < 32:
                        out[p[0]].append(e)
    except (Broken, Closed, OSError, ValueError) as error:
        report.append("Ticketmaster: " + str(error).replace(key, "(key)"))
    report.append(f"Ticketmaster: {n} events in the country in these weeks, {sum(map(len, out.values()))} near our cities")
    return out


def folded(rows, nights):
    """How much the map should say is on each night: like the app, what was already on in the days before stays out unless little else is new.
    For the first three nights by the hour until which it is worth going, so the map can count down through the evening."""
    last, new, everything = {}, [Counter() for _ in range(nights)], [Counter() for _ in range(nights)]
    for e in sorted(rows, key=lambda e: e[0]):
        k = (e[3], e[4])
        again = k in last and e[0] - last[k] < 4
        last[k] = e[0]
        end = min(27, int(e[9] * 2) / 2)
        everything[e[0]][end] += 1
        if not again:
            new[e[0]][end] += 1
    out = []
    for d in range(nights):
        c = new[d] if sum(new[d].values()) >= 5 else everything[d]
        out.append([x for end in sorted(c) for x in (end, c[end])] if d < 3 else sum(c.values()))
    return out


def most_memory():
    """The most memory this program has held at one time, in MB, so that the log tells what a morning costs the computer. 0 when it cannot say."""
    try:
        if os.name != "nt":
            import resource
            return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
        import ctypes
        from ctypes import wintypes

        class Held(ctypes.Structure):  # what Windows calls PROCESS_MEMORY_COUNTERS
            _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD), ("most", ctypes.c_size_t), ("now", ctypes.c_size_t), ("others", ctypes.c_size_t * 6)]

        kernel, held = ctypes.WinDLL("kernel32"), Held()
        held.size = ctypes.sizeof(Held)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        kernel.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Held), wintypes.DWORD]
        return round(held.most / 2**20) if kernel.K32GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(held), held.size) else 0
    except (ImportError, OSError, AttributeError, ValueError):
        return 0


def gather(out, places, first, last, before, play=None, record=False, cities=(), found=None):
    tape = Tape(play)
    first, last = tape.window(first, last)
    nights = (last - first).days + 1
    web, report, began = Web(gap=1.0, wait=25), [], time.time()
    old = {}
    if before and (before / "state.json.gz").exists():
        old = json.loads(gzip.decompress((before / "state.json.gz").read_bytes()))
        web.notes = {link: said for link, said in old.pop("notes", {}).items() if max(said["hours"]) >= str(first)}
    today, state = str(datetime.now(timezone.utc).date()), {}
    towns = {p[0]: json.loads(f.read_text()) if (f := HERE / "places" / f"{p[0]}-towns.json").exists() else {} for p in places}

    turns, heard = {}, {}

    def ask(reader, address, kind, zone):
        """What a calendar says. One that serves several cities is asked once, and all of them listen."""
        if kind != "state" and reader not in ("geeks", "mahj", "challenge", "nightsky"):
            return readers.READERS[reader](web, address, first, last, zone)
        with turns.setdefault((reader, address), threading.Lock()):
            if (reader, address) not in heard:
                heard[reader, address] = readers.READERS[reader](web, address, first, last, zone)
            return heard[reader, address]

    def one(job):
        place, (reader, address, name, kind, lat, lon) = job
        mark, why = f"{place[0]} {reader} {address}", Counter()
        source = dict(name=name, kind=kind, lat=lat, lon=lon, many=kind in MANY or bool(DISTRICT.search(name)), towns=towns[place[0]], dated=reader not in ("written", "weekly"))
        try:
            got = weekly.put_right(tape.hear(mark, lambda: ask(reader, address, kind, place[6])), place[0], address, first, last)
            if kind in ("bar", "brewery", "winery", "restaurant", "cafe"):
                source["games"] = len({e.title for e in got if re.search(r"\bvs?\b", e.title) or GAME.search(e.title)})
            finds = [f for f in (sift(e, place, source, first, nights, why) for e in got) if f]
            if reader in READ:
                finds = pick.turned(pick.named(finds), name)
            if reader == "written":
                finds = pick.on_its_day(finds, first)
            if reader == "written" and kind not in ("cinema", "comedy"):
                finds = pick.once(finds)
            state[mark] = [today, [[str(first + timedelta(f[0][0])), *f] for f in finds]]
            return place, name, kind, finds, f"{len(finds):4d} of {len(got):4d}  {mark}  {dict(why.most_common(3)) if why else ''}"
        except (Broken, Closed) as e:
            said = f"{type(e).__name__}: {str(e)[:80]}"
        except Exception as e:  # one strange page must not cost everyone their night
            said = f"stumbled: {type(e).__name__}: {str(e)[:80]}"
        day, kept = old.get(mark, ["2000-01-01", []])
        if day < str(date.fromisoformat(today) - timedelta(KEEP)):
            return place, name, kind, [], f"   - {mark}  {said}"
        state[mark] = [day, kept]
        finds = []
        for d, row, good, k in kept:
            n = (date.fromisoformat(d) - first).days
            if 0 <= n < nights:
                finds.append(([n, *row[1:]], good, k))
        return place, name, kind, finds, f"   = {mark}  {said}; kept {len(finds)} from {day}"

    jobs = [(p, c) for p in places for c in calendars(p, found)]
    with ThreadPoolExecutor(160) as pool:
        sold = {} if tape.playing or found else pool.submit(tickets, web, places, first, last, report)
        answers = list(pool.map(one, jobs))
        sold = {p[0]: tape.hear(f"{p[0]} tickets", lambda: sold.result().get(p[0], [])) for p in places} if not found else {}
    if record:
        tape.save(out / "tape.json.gz")
    by, lines = defaultdict(list), defaultdict(list)
    for n, (place, name, kind, finds, line) in enumerate(answers):
        by[place[0]] += [(*f, "civic" if kind in MANY else "place", (jobs[n][1][0] in READ, n, jobs[n][1][0] in TOLD)) for f in finds]
        lines[place[0]].append(line)

    air = json.loads((DATA / "weather.json").read_text()) if (DATA / "weather.json").exists() else {}
    index = {"v": 1, "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "first": str(first), "n": nights, "cities": {}}
    days = [str(first + timedelta(n)) for n in range(nights)]
    for place in places:
        key, why = place[0], Counter()
        source = dict(name="", kind="tickets", lat=place[4], lon=place[5], many=True, towns=towns[key])
        seats = [(*f, "tickets") for f in (sift(e, place, source, first, nights, why) for e in sold.get(key, [])) if f]
        hand = by_hand(cities, key, first, nights)
        finds = pick.join(pick.by_its_calendar(by[key]) + seats + hand, place[1])
        seen = set()
        if before and (before / f"{key}.json").exists():
            seen = {(e[3], e[4]) for e in json.loads((before / f"{key}.json").read_text())}
        rows, dropped = pick.best(finds, lambda d: pick.room_on(first + timedelta(d)), seen)
        text = json.dumps(rows, ensure_ascii=False, separators=(",", ":"))
        (out / f"{key}.json").write_text(text)
        sky = [(air.get(key) or {}).get("nights", {}).get(d, "") for d in days]
        while sky and not sky[-1]:
            sky.pop()
        index["cities"][key] = {"f": hashlib.sha256(text.encode()).hexdigest()[:10], "w": sky, "c": folded(rows, nights)}
        count = Counter(e[0] for e in rows)
        report += ["", f"== {place[1]}: {len(rows)} shown ({dropped} more were found), {len(by[key])} from calendars, {len(seats)} from Ticketmaster, {len(hand)} read by hand or searched, {round(len(text) / 1024)} KB",
                   "   nights: " + " ".join(str(count[d]) for d in range(nights)), "   tickets left out: " + str(dict(why.most_common(8)))] + sorted(lines[key], reverse=True)
    (out / "index.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")))
    state["notes"] = web.notes
    (out / "state.json.gz").write_bytes(gzip.compress(json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode(), 6))
    total = sum(1 for p in places for _ in json.loads((out / f"{p[0]}.json").read_text()))
    head = f"{total} things to do in {len(places)} places, {len(jobs)} calendars, {sum(1 for a in answers if a[3])} of them with something on, {dict(web.told)}, {round(time.time() - began)} seconds, {most_memory()} MB of memory at most"
    (out / "report.txt").write_text("\n".join([head, *report]) + "\n")
    (out / "doubts.txt").write_text(doubts.told(state, plainly.aged))
    print(head)
