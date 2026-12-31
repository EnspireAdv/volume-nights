"""python3 -m gather find|together|samples|nights|games [--only city,city] [--out folder] [--record | --play what was kept], run from tools/."""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent.parent))

from places import PLACES  # noqa: E402

from . import find, games, nights, overture  # noqa: E402
from .web import Broken, Closed, Web  # noqa: E402

HERE = Path(__file__).parent
AHEAD = 45


def window():
    """Tonight and the nights after it. The day turns at four in the morning, in the middle of the country."""
    today = (datetime.now(ZoneInfo("America/Chicago")) - timedelta(hours=4)).date()
    return today, today + timedelta(AHEAD - 1)


def listed(file):
    """official.txt, venues.txt or clubs.txt as {city: [(name, kind, address, lat, lon)]}."""
    out, key = {}, None
    middle = {p[0]: (p[4], p[5]) for p in PLACES}
    for line in (HERE / file).read_text().splitlines():
        if line.startswith("@"):
            key = line[1:].strip()
        elif "|" in line and not line.startswith("#"):
            name, kind, address = (x.strip() for x in line.split("|"))
            out.setdefault(key, []).append((name, kind, address, *middle[key]))
    return out


def states():
    """states.txt as {the first city a list is for: [(name, kind, address, all its cities, "-")]}: one visit serves every city of a state."""
    out, keys = {}, ""
    for line in (HERE / "states.txt").read_text().splitlines():
        if line.startswith("@"):
            keys = line[1:].strip()
        elif "|" in line and not line.startswith("#"):
            out.setdefault(keys.split()[0], []).append((*(x.strip() for x in line.split("|")), keys, "-"))
    return out


def known():
    """The places in venues.txt and those whose pages were read by hand, as {city: [(name, kind, address, lat, lon)]}."""
    out, rows = listed("venues.txt"), {z["k"]: z["e"] for z in json.loads((HERE.parent.parent / "data" / "cities.json").read_text())}
    for p in PLACES:
        by = {}
        for e in rows[p[0]]:
            if e[7].startswith("https://"):
                by.setdefault("https://" + e[7].split("/")[2], []).append(e[4])
        have = {x[2].split("/")[2].removeprefix("www.") for x in out.get(p[0], [])}
        for site, venues in by.items():
            if site[8:].removeprefix("www.") in have:
                continue
            name = max(set(venues), key=venues.count)
            if find.ELSEWHERE.search(site.split("/")[2]) or "venunite" in site or not find.alike(name, site, p[1]):
                continue
            kind = "civic" if len(set(venues)) > 3 else next((k for k, w in [("comedy", "comedy|improv|helium|laugh|punch line|funny"), ("theater", "theat|playhouse|opera|ballet|symphony|stage|performing"), ("museum", "museum|art center|institute"), ("brewery", "brew|ale"), ("sport", "arena|stadium"), ("library", "library")] if re.search(w, name, re.I)), "music")
            out.setdefault(p[0], []).append((name, kind, site, p[4], p[5]))
    return out


def samples(out):
    """Saves the start of every page in samples.txt, for writing a reader."""
    web = Web(wait=30)
    (out / "samples").mkdir(parents=True, exist_ok=True)
    lines = [x for x in (HERE / "samples.txt").read_text().splitlines() if x.startswith("http")]

    def one(job):
        n, url = job
        try:
            if " => " in url:  # a first page that holds a word which the second one needs
                url, word, then = url.split(" => ")
                url = then.replace("{}", (re.search(word, web.text(url)[0]) or ["", ""])[1])
            status, at, kind, body = web.get(url)
            text = f"{status} {kind} {len(body)} {at}\n" + body[:1_500_000].decode("utf-8", "replace")
        except (Broken, Closed) as e:
            text = f"{type(e).__name__} {e} {url}"
        (out / "samples" / f"{n:02d}.txt").write_text(text)
        return f"{n:02d} {text.splitlines()[0][:200]}"

    with ThreadPoolExecutor(12) as pool:
        print("\n".join(pool.map(one, enumerate(lines))))


def before(play, name):
    """The places of an earlier round, from its how/ file, when its pages are played back."""
    out, how = [], play.parent / "how" / f"{name}.txt"
    for line in how.read_text().splitlines() if how.exists() else ():
        if line.count(" | ") < 5:
            continue
        _, *title, kind, site, lat, lon = line.split(" | ")
        title = " ".join(title)
        out.append((title, kind, site, lat, lon) if lon == "-" else (title, kind, site, float(lat), float(lon)))
    return out


def again(city):
    """The sites whose calendars are in found/ already, to look at them once more when the readers have learned something."""
    out = {}
    for f in sorted((HERE / "found").glob(f"{city}-*.txt")):
        for line in f.read_text().splitlines():
            if len(p := line.split(" | ")) > 6 and p[2] != "state":
                out.setdefault(p[6], (p[1], p[2], p[6], *map(float, p[3].split(","))))
    return list(out.values())


# Whose turn comes first in a search, in case the time runs out: the newest places, San Diego, and the ones with little to do so far. The daily look also takes in
# what nobody has got an answer from yet there, the places of the open map in rest/.
THOROUGH = ("santa-cruz", "naples", "milwaukee", "san-diego", "monterey", "el-paso", "little-rock", "memphis", "louisville", "tucson", "jacksonville", "detroit", "san-jose", "oklahoma-city")


def waiting(lists, places, day):
    """Of the places on our lists the ones that have no calendar in found/ yet: all of them, or the seventh whose turn it is on this day of the week."""
    has = {p[0]: {host(x) for f in (HERE / "found").glob(f"{p[0]}-*.txt") for x in re.findall(r"https?://[^\s|]+", f.read_text())} for p in places}
    return {which: {city: [s for s in by.get(city, []) if host(s[2]) not in seen and not find.left_alone(s[2], city) and day in ("all", str(zlib.crc32(host(s[2]).encode()) % 7))]
                    for city, seen in has.items()} for which, by in lists.items()}


def searching(out, places, rounds, record, play, most, until, own, day=""):
    """Looks at every official calendar, every place we know and every place on the open map, and writes found/<city>-<round>.txt.
    A city in own gets only the rounds that are named there."""
    usual, rounds = rounds, [r for r in ("found", "official", "known", "clubs", "states", "rest", "map", "tables") if r in rounds or any(r in some for some in own.values())]
    first, last = window()
    lists, report, asked = {"official": listed("official.txt"), "known": known(), "clubs": listed("clubs.txt"), "states": states()}, [], Counter()
    if "rest" in rounds and not play:
        lists["rest"] = {p[0]: [(" | ".join(title), kind, site, float(lat), float(lon)) for *title, kind, site, lat, lon in (x.split(" | ") for x in f.read_text().splitlines())]
                         for p in places if (f := HERE / "rest" / f"{p[0]}.txt").exists()}
    if day:
        lists = waiting(lists, places, day)
    if not play and {"map", "tables"} & set(rounds):
        began = time.time()
        there = overture.around(places, find.REACH)
        for which in ("map", "tables"):
            lists[which] = {key: around[which] for key, around in there.items()}
        (out / "places").mkdir(exist_ok=True)
        for key, around in there.items():
            (out / "places" / f"{key}-towns.json").write_text(json.dumps(around["towns"], ensure_ascii=False, separators=(",", ":")))
        print("the open map took", round(time.time() - began), "seconds:", {k: (len(v["map"]), len(v["tables"]), len(v["towns"])) for k, v in there.items()}, flush=True)
    if "found" in rounds and not play:
        lists["found"] = {p[0]: again(p[0]) for p in places}
    work = []
    for which in rounds:  # every city gets its most promising places first, in case the time runs out
        for place in sorted(places, key=lambda p: THOROUGH.index(p[0]) if p[0] in THOROUGH else len(THOROUGH)):
            if which not in own.get(place[0], usual):
                continue
            spots = before(play, f"{place[0]}-{which}") if play else lists[which].get(place[0], [])
            seen = {host(s[2]) for r in rounds[:rounds.index(which)] for s in lists.get(r, {}).get(place[0], [])}
            spots = sorted((s for s in spots if host(s[2]) not in seen), key=lambda s: zlib.crc32(s[2].encode()))  # one builder's sites are not all asked at once, and a part is a fair sample
            work += [(place, which, s) for s in (spots[:most] if most else spots)]
    turn = ""
    while work:
        told, some, later = find.visits(work, first, last, out, record and not turn, play, until)
        asked.update(some)
        for (city, which), (tells, examples) in told.items():
            report.append(f"{city}-{which}: " + ", ".join(f"{k} {v}" for k, v in tells.most_common()))
            print(report[-1], flush=True)
            report.extend(f"    {sign}: " + " ".join(dict.fromkeys(urls[:6])) for sign, urls in examples.items())
        (out / "found.txt").write_text("\n".join(report) + "\n")
        if turn or play:
            break
        turn, work = "again", [(place, f"{which}-again", s) for place, which, s in later]  # those who asked us to come back later
    print(dict(asked))


def host(site):
    return site.split("/")[2].lower().removeprefix("www.")




def one_more_look(out, places, before, minutes):
    """Looks again at the places on our lists that have no calendar yet, all of them the first time and then each once a week, and reads what can be read
    there now. It all goes to <out>/new, where somebody checks it before it joins found/ and the nights. Each half is a program of its own with a time
    limit: no strange page may cost the nights."""
    new, seen = out / "new", Path(tempfile.mkdtemp())
    new.mkdir(exist_ok=True)
    day = date.today().weekday() if before and (before / "new").exists() else "all"
    rounds = ["known", "official", "clubs", "states"]
    only = ",".join(f"{p[0]}:{'+'.join([*rounds, 'rest'])}" if p[0] in THOROUGH else p[0] for p in places)
    try:
        for job in (["find", "--waiting", day, "--rounds", ",".join(rounds), "--minutes", minutes, "--out", seen], ["nights", "--found", seen / "found", "--out", new]):
            with open(seen / "said.txt", "w") as said:
                subprocess.run([str(x) for x in (sys.executable, "-X", "utf8", "-m", "gather", *job, "--only", only)], cwd=HERE.parent, stdin=subprocess.DEVNULL, stdout=said,
                               stderr=subprocess.STDOUT, timeout=60 * minutes * 2, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        went = "looked at"
    except (OSError, subprocess.SubprocessError) as e:
        went = f"{type(e).__name__} while looking at"
    for f in new.glob("*.json"):
        f.unlink()  # the app would not look for them, but somebody else might take them for the nights
    here = lambda text: re.sub(r"[A-Za-z]:\\[^|'\"\n]*", "...", text)  # it goes on a public page, without the folders of this computer
    count = []
    for folder in ("how", "found"):
        lines = [f"{f.stem} | {here(line)}" for f in sorted((seen / folder).glob("*.txt")) for line in f.read_text().splitlines() if line]
        (new / f"{folder}.txt").write_text("\n".join(lines) + "\n")
        count.append(len(lines))
    line = f"{went} {count[0]} places without a calendar, {count[1]} calendars there now"
    said = (seen / "said.txt").read_text(errors="replace") if (seen / "said.txt").exists() else ""
    (new / "went.txt").write_text(f"{line}\n\n{here(said)[-3000:]}\n")
    shutil.rmtree(seen, ignore_errors=True)
    print(line)


# Why a visit may well end better another time.
PASSING = re.compile(r"no time left|429|asked to wait|timed out|took too long|Temporary failure|stumbled|address sold|answered 5\d\d|reset by peer|without respo")


def richer(before, now):
    """What a site's calendars are after another look. What was known stays beside what was found now if it held much more."""
    holds = lambda lines: max((int(m[1]) for x in lines if (m := re.search(r" \| (\d+)/\d+ \| ", x))), default=0)
    return now + [x for x in before if x not in now] if holds(before) > 1.5 * holds(now) + 1 else now


def together(folders, places):
    """Adds what several searches found to found/, city by city. The last search that found something on a site decides about it, so a site that was down keeps its calendar.
    The places of the map that gave no answer for a passing reason go to rest/, for the round of that name."""
    lists = {"official": listed("official.txt"), "known": known(), "clubs": listed("clubs.txt"), "states": states()}
    for place in places:
        told, newer = [], {}
        waiting = HERE / "rest" / f"{place[0]}.txt"
        rest = {(p[-3], f"{p[-2]},{p[-1]}"): x for x in (waiting.read_text().splitlines() if waiting.exists() else ()) if len(p := x.split(" | ")) > 4}
        for which in ("found", "official", "known", "clubs", "states", "map", "tables", "rest"):
            has, file = {}, HERE / "found" / f"{place[0]}-{which}.txt"  # what each site holds: {(site, lat): [lines]}
            still = {s[2] for s in lists[which].get(place[0], [])} if which in lists else None
            for x in file.read_text().splitlines() if file.exists() else ():
                if len(p := x.split(" | ")) > 6 and (still is None or p[6] in still):  # what is known so far, but for places that were taken off a list
                    has.setdefault((p[6], p[3]), []).append(x)
            for folder in folders:
                for name in (f"{place[0]}-{which}.txt", f"{place[0]}-{which}-again.txt"):
                    how, found = folder / "how" / name, folder / "found" / name
                    if not how.exists():
                        continue
                    lines = [x for x in found.read_text().splitlines() if "|" in x] if found.exists() else []
                    for went in how.read_text().splitlines():
                        if went.count(" | ") < 5:
                            continue
                        said, *title, kind, site, lat, lon = went.split(" | ")
                        where = lat if lon == "-" else f"{lat},{lon}"
                        if "not on the shelf" in said:
                            continue
                        if which in ("map", "tables", "rest") and not ("no time left" in said and (site, where) in has):
                            rest.pop((site, where), None)
                            if PASSING.search(said):
                                rest[site, where] = f"{' | '.join(title)} | {kind} | {site} | {lat} | {lon}"
                        if said.startswith(("Broken", "Closed", "no time left", "stumbled")) or said.startswith(("unread", "no events page")) and has.get((site, where)):
                            continue  # one bad moment costs no calendar: whether it stays empty shows in the daily reading
                        has[site, where] = richer(has.get((site, where), []), [x for x in lines if (p := x.split(" | "))[2] == kind and p[3] == where and (p[6] == site if len(p) > 6 else which in ("map", "tables") or host(site) in p[0] or p[1] == title[0])])
            if which == "found":  # a second look at sites that are in the other lists
                newer = {site: lines for (site, _), lines in has.items()}
                continue
            has = {(site, where): richer(lines, newer.get(site, lines)) if lines else lines for (site, where), lines in has.items()}
            out = sorted({" | ".join(line.split(" | ")[:6]) + f" | {site}" for (site, _), lines in has.items() for line in lines if not find.left_alone(line.split(" ")[1], place[0])})
            if has:
                file.parent.mkdir(exist_ok=True)
                file.write_text("\n".join(out) + "\n")
            told.append(f"{which} {len(out)} of {len({s for s, lines in has.items() if lines})} sites, {len(has)} answered")
        if rest or waiting.exists():
            waiting.parent.mkdir(exist_ok=True)
            waiting.write_text("".join(x + "\n" for x in sorted(rest.values())))
        print(f"{place[0]}: " + ", ".join(told) + f", {len(rest)} to try again")
        for folder in folders:
            towns = folder / "places" / f"{place[0]}-towns.json"
            if towns.exists():
                (HERE / "places").mkdir(exist_ok=True)
                (HERE / "places" / towns.name).write_bytes(towns.read_bytes())


def by_hand(file):
    """The rows that were read by hand, and the home games beside them."""
    beside = file.with_name("games.json")
    return [z for f in (file, beside) if f == file or f.exists() for z in json.loads(f.read_text(encoding="utf-8"))]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("do", choices=["find", "samples", "nights", "together", "games"])
    p.add_argument("--only", default="", help="the cities; for find with rounds of their own if need be, like san-diego:official+clubs")
    p.add_argument("--out", default="/tmp/nights")
    p.add_argument("--before", default="", help="the folder of the last reading, for sites that are down today")
    p.add_argument("--rounds", default="official,known,clubs,states,map,tables", help="find: what to look at; found stands for the calendars that are known already, rest for the places that gave no answer")
    p.add_argument("--waiting", default="", help="find: only the places that have no calendar yet, all of them or the seventh of one day, 0 for Monday to 6")
    p.add_argument("--found", default="", help="nights: only the calendars in this folder, and nothing else")
    p.add_argument("--more", type=float, default=25, help="nights: look so many minutes at the places that have no calendar yet; 0 leaves that out")
    p.add_argument("--most", type=int, default=0, help="find: at most this many places in every round, a sample for a trial")
    p.add_argument("--minutes", type=float, default=80, help="find: stop looking after so many minutes and keep what was found")
    p.add_argument("--record", action="store_true", help="also keep what was read: nights in tape.json.gz, find in pages/")
    p.add_argument("--hand", default=str(HERE.parent.parent / "data" / "cities.json"), help="nights: the rows that were read by hand; games.json beside it holds the home games")
    p.add_argument("--of", default="", help="together: the folders of the searches, the latest last; games: the folder with the schedules")
    p.add_argument("--play", default="", help="try things out on what was kept, a tape.json.gz or a folder of pages, instead of reading anything")
    a = p.parse_args()
    out, began = Path(a.out), time.time()
    only = {k.split(":")[0]: k.split(":")[1].split("+") if ":" in k else None for k in re.split(r"[\s,]+", a.only) if k}
    places = [x for x in PLACES if not only or x[0] in only]
    out.mkdir(parents=True, exist_ok=True)
    first, last = window()
    play = Path(a.play) if a.play else None
    {"find": lambda: searching(out, places, a.rounds.split(","), a.record, play, a.most, began + a.minutes * 60, {k: v for k, v in only.items() if v}, a.waiting), "samples": lambda: samples(out),
     "together": lambda: together([Path(f) for f in a.of.split(",")], places),
     "nights": lambda: nights.gather(out, places, first, last, Path(a.before) if a.before else None, play, a.record, [] if a.found else by_hand(Path(a.hand)), Path(a.found) if a.found else None),
     "games": lambda: (HERE.parent.parent / "data" / "games.json").write_text(games.made(Path(a.of)), encoding="utf-8")}[a.do]()
    if a.do == "nights" and a.more and not (play or a.found):
        try:
            one_more_look(out, places, Path(a.before) if a.before else None, a.more)
        except Exception as e:  # the nights are there already
            print("the look at places without a calendar broke off:", type(e).__name__, e)
    print("took", round(time.time() - began), "seconds")


if __name__ == "__main__":
    main()
