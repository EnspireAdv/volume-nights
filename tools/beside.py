"""What a phone can't tell from the lists alone, in beside/<city>.json, for the Android app's notes about what somebody has saved there.

corrections.py writes it together with the lists it has put right, so it belongs to exactly one list: f is the same as that city's f in index.json, and where it isn't,
the app says nothing.

    k      {"3": "aab-l..."}: a letter for every listing of a night, in the order of its list, the rest of a big night behind it. a is the first kind in gather/kinds.py, - is none
    went   what became of a listing that was put right and isn't there under its name any more: [its night, its key, how, ...]
           "off", "High wind"            it doesn't happen, and why, where the page says so in a word or two
           "wrong"                       it never was on that night
           "at", "2026-12-31", key       it takes place somewhere else, or on another night
           "as", "2026-12-31", key       the same evening under its right name, or beside it under another one. Without the last two it is on, and that is all there is to say

A key is what the app makes of a name and a place. Nothing here says who has saved what: that stays on the phone.

index.json gets the shorter half of it, for the page itself: s of a city, {"its key now": "the keys it had before"}, so that a listing with a better name isn't new to
somebody who has seen it, and what they kept or sent under the old name is still there.
"""
import json
import re
from datetime import timedelta
from pathlib import Path

from gather import areas, kinds
from words import once

TWICE = re.compile(r"stands? (once more|beside|as)\b|\bsame (evening|night|show|event|thing|run|class|party|dinner|music|session|quiz|trivia|game|run)\b|(second|two|three) times?\b|twice|\bstays?\b"
                   r"|its own (row|line|listing)|\bis up\b", re.I)
CANCELLED = re.compile(r"cancel|called off|postponed|\bclos(ed|ing)\b|on (pause|break|hiatus)\b|dates off|\bno events? (on|this|until)\b|\bno (\w+ ){0,3}(trivia|shows?|class(es)?|danc(e|es|ing)|music|karaoke|bingo)\b"
                       r"|\bno \w+ on (mon|tues|wednes|thurs|fri|satur|sun)day|\bnot on (jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", re.I)
OUT = re.compile(r"(\d+) miles\b", re.I)  # beyond the reach of the city's list, and on all the same
NEAR = 40  # farther away than that it isn't the house somebody took it for


def key(title, place):
    """The app's own number for a name at a place (hash in app.js)."""
    h = 2166136261
    said = f"{title}|{place}".encode("utf-16-le")
    for low, high in zip(said[::2], said[1::2]):
        h = ((h ^ (low | high << 8)) * 16777619) & 0xFFFFFFFF
    out = ""
    while h:
        h, n = divmod(h, 36)
        out = "0123456789abcdefghijklmnopqrstuvwxyz"[n] + out
    return out or "0"


def letters(city):
    """The kinds of everything, night by night."""
    town, nights = areas.Town(city.key), {}
    for row in city.rows:
        nights.setdefault(row[0], []).append(row)
    out = {}
    for night, rows in sorted(nights.items()):
        if big := city.order(night):
            rest, order, sorts, _ = big
            by = dict(zip(order, sorts))
            some = [by.get(n, -1) for n in range(len(rows) + len(rest))]
        else:
            some = [kinds.kind([row[0], 0, *row[2:]], "other", town.where(row, {})[1]) for row in rows]  # loudness alone is no kind
        out[night] = "".join("-" if n < 0 else chr(97 + n) for n in some)
    return out


def twin(city, old, plain, named=True):
    """The listing that an evening stands under as well: at the same house, at the same time, or with that hour as its second show. named: its title, where the correction tells."""
    if isinstance(named, str):
        same = [row for row in city.every() if row[0] == old[0] and plain(row[3]) == plain(named)]
        return min(same, key=lambda row: abs(row[8] - old[8]), default=None)
    place, words = plain(old[4]), set(plain(old[3]).split())
    near = [row for row in city.every() if row[0] == old[0] and (abs(row[8] - old[8]) <= 1 or old[2] in re.findall(r"\d+:\d\d", row[2]) and " and " in row[2])
            and (plain(row[4]) in place or place in plain(row[4]))]
    rank = [(-len(words & set(plain(row[3]).split())), abs(row[8] - old[8])) for row in near]  # the most words in common, then the nearest hour
    return near[rank.index(min(rank))] if rank and rank.count(min(rank)) == 1 else None


def still(c):
    """Whether an evening that was taken off the list is on all the same."""
    far = OUT.search(c["says"])
    return c.get("twin", int(far[1]) <= NEAR if far else bool(TWICE.search(c["says"])))


def went(city, done, plain):
    """What became of the listings that are gone from this city's list, one way or another."""
    out, there = [], {(row[0], key(row[3], row[4])) for row in city.every()}
    for c, _, day, old, new in done:
        for name in c.get("was", []) if new else []:  # a name that an earlier correction gave it
            if (new[0], name) not in there:
                out.append([str(day), name, "as", str(city.first + timedelta(new[0])), key(new[3], new[4])])
        if old is None or "film" in c:  # a film is on all the same, and nobody needs to hear that the lists hold none
            continue
        was = key(old[3], old[4])
        if (old[0], was) in there:  # another show of the same evening is still there
            continue
        now, how = c.get("now"), None
        if new is None and isinstance(now, dict) and "night" in now:  # it stood on the right night already
            title, place = now.get("title", old[3]), now.get("place", old[4])
            on = next((row for row in city.every() if str(city.day(row)) == now["night"] and (plain(row[3]), plain(row[4])) == (plain(title), plain(place))), None)
            how = ["at", now["night"], key(on[3], on[4])] if on else ["wrong"]
        elif new is None and still(c):
            on = twin(city, old, plain, c.get("twin")) if "twin" in c or not OUT.search(c["says"]) else None  # what lies too far away has no other listing here
            how = ["as", str(city.day(on)), key(on[3], on[4])] if on else ["as"]
        elif new is None:
            off = c["why"] is not None if "why" in c else bool(CANCELLED.search(c["says"])) and not OUT.search(c["says"])
            how = ["off", c.get("why") or ""] if off else ["wrong"]
        elif new[0] != old[0] or key(new[3], new[4]) != was:
            how = ["at" if c.get("moved") or new[0] != old[0] else "as", str(city.first + timedelta(new[0])), key(new[3], new[4])]
        if how:
            out.append([str(day), was, *how])
    return out


def renamed():
    """What the reading program itself began to name otherwise, by renames.py: {city: {"key now": "the keys before"}}."""
    try:
        return json.loads((Path(__file__).parent / "renamed.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def names(gone, city):
    """The names that a listing had before, for each of those that go by another one now: {its key: "the older keys"}. What has moved to another night or house stays out: that is news."""
    out, known = {}, renamed().get(city.key, {})
    for row in city.every():
        now = key(row[3], row[4])
        if (cut := once(row[4], areas.NAMES[city.key])) != row[4]:
            out.setdefault(now, {})[key(row[3], cut)] = 1
        if now in known:
            out.setdefault(now, {}).update(dict.fromkeys(known[now].split()))
    for day, was, how, *to in gone:
        if how == "as" and len(to) == 2 and to[0] == day and to[1] != was:
            out.setdefault(to[1], {})[was] = 1
    return {now: " ".join(before) for now, before in sorted(out.items())}


def write(folder, cities, index, done, plain):
    """One file for every city, beside the lists, and what the page itself needs of it in the index."""
    (folder / "beside").mkdir(exist_ok=True)
    for city in cities:
        about = index["cities"][city.key]
        what = {"v": 1, "f": about["f"], "k": letters(city), "went": went(city, [d for d in done if d[1] == city.key], plain)}
        (folder / "beside" / f"{city.key}.json").write_text(json.dumps(what, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        about.pop("s", None)
        if known := names(what["went"], city):
            about["s"] = known
