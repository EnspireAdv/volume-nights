"""Writes what somebody read on a page into data/cities.json, for evenings that no program can read. Run it from anywhere:

    python tools/hand.py evenings denver lines.txt    single evenings
    python tools/hand.py weeks denver lines.txt       what is on every week
    python tools/hand.py season data/season-2026-27.txt    rinks and lights, open on most evenings of a season. --try only shows

A line holds what stands between the bars, and one that starts with # is a remark. Hours are written as people say them, 8:00 or 12:30 AM; what
is after midnight belongs to the evening before. The title is the listing's own, and the link leads to it.

    evenings   12-31 | 8:00 to 1:00 AM | title | place, or = for the one above | price | link | how loud it is, 38 to 74 (60)
    weeks      Fri Sat | 7:00 to 10:00 | title | place | price | link | how loud | 12-26..02-06, the first and the last night | 01-15 nights without it
    season     denver | title | place | price | link | how loud | the hours of its nights, joined with ; and later ones win:
               12-26..01-03 open 21:00 ; Fri Sat 12-26..01-03 17:00-21:30 ; 12-31 shut
"""
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "cities.json"
EPOCH = date(2026, 12, 24)  # the day from which the file counts
DAYS = "Mon Tue Wed Thu Fri Sat Sun".split()


def day(text):
    """12-31 as a date. The file is about one winter, so the first half of the year is the next one."""
    month, number = map(int, text.split("-"))
    return date(EPOCH.year + (month < 7), month, number)


def span(text):
    """12-26..01-03, or one night alone, as a list of dates."""
    first, _, last = text.partition("..")
    first, last = day(first), day(last or first)
    return [first + timedelta(n) for n in range((last - first).days + 1)]


def hour(text):
    """8:00 as 20.0, and 12:30 AM as 24.5."""
    h, m, late = re.fullmatch(r"(\d{1,2}):(\d\d)( AM)?", text.strip()).groups()
    return int(h) % 12 + (24 if late else 12) + int(m) / 60


def said(clock):
    """21:30 as people say it, with the hour as a number: ("9:30", 21.5)."""
    h, m = map(int, clock.split(":"))
    return f"{(h - 1) % 12 + 1}:{m:02d}{' AM' if h >= 24 else ''}", h + m / 60


def row(on, loud, hours, title, place, price, outside, link, start, end):
    if not link.startswith("https://") or not title or not place or not 12 <= start < end + 1 or on < EPOCH:
        raise SystemExit(f"something is missing or wrong here: {on} | {hours} | {title} | {place} | {link}")
    return [(on - EPOCH).days, int(loud or 60), hours, title, place, price, outside, link, round(float(start), 2), round(float(end), 2)]


def evening(on, hours, title, place, price, link, loud):
    """A row, out of hours like "8:00", "8:00 and 10:30" or "8:00 to 1:00 AM". It fades three quarters of an hour after its last start, or before its end."""
    times = [hour(x) for x in re.split(r" to | and ", hours)]
    end = times[-1] + (24 if times[-1] < times[0] else 0) - .75 if " to " in hours else times[-1] + .75
    return row(on, loud, hours.replace(" AM", ""), title, place, price, "", link, times[0], end)


def evenings(lines):
    place = ""
    for p in lines:
        on, hours, title, where, price, link, loud = (p + [""] * 7)[:7]
        place = place if where in ("", "=") else where
        yield evening(day(on), hours, title, place, price, link, loud)


def weeks(lines):
    for p in lines:
        names, hours, title, place, price, link, loud, nights, without = (p + [""] * 9)[:9]
        off = {day(x) for x in without.split()} | {date(2026, 12, 31), date(2027, 1, 1)}
        for on in span(nights):
            if DAYS[on.weekday()] in names.split() and on not in off:
                yield evening(on, hours, title, place, price, link, loud)


def season(lines):
    """[(city, title, place, its rows)]"""
    for city, title, place, price, link, loud, spans in lines:
        nights = {}
        for part in spans.split(";"):
            words = part.split()
            names = [x for x in words if x in DAYS]
            when, *how = [x for x in words if x not in DAYS]
            nights.update((on, how) for on in span(when) if not names or DAYS[on.weekday()] in names)
        rows = []
        for on, how in sorted(nights.items()):
            if how[0] == "open":
                last, end = said(how[1])
                rows.append(row(on, loud, f"Open to {last}", title, place, price, "O", link, 17, end - .75))
            elif how[0] != "shut":
                (first, start), (last, end) = map(said, how[0].split("-"))
                rows.append(row(on, loud, f"{first} to {last}", title, place, price, "O", link, start, end - .75))
        yield city, title, place, rows


def main(what, *rest):
    cities = json.loads(DATA.read_text(encoding="utf-8"))
    by = {c["k"]: c["e"] for c in cities}
    lines = [[x.strip() for x in line.split(" | ")] for line in Path(rest[-1]).read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]
    if what == "season":
        for city, title, place, rows in season(lines):
            before = len(by[city])
            by[city][:] = [e for e in by[city] if (e[3], e[4]) != (title, place)]
            gone = before - len(by[city])
            by[city] += rows
            print(f"{city}: {title}, {len(rows)} nights" + (f" instead of {gone}" if gone else ""))
    else:
        city = rest[0]
        have = {(e[0], e[3].lower(), e[4].lower()) for e in by[city]}
        for e in {"evenings": evenings, "weeks": weeks}[what](lines):
            if (e[0], e[3].lower(), e[4].lower()) in have:
                print(f"there already: {EPOCH + timedelta(e[0])} {e[3]}")
            else:
                by[city].append(e)
        print(f"{city}: {len(by[city]) - len(have)} more, {len(by[city])} in all")
    for rows in by.values():
        rows.sort(key=lambda e: e[0])
    return cities


if __name__ == "__main__":
    words = [x for x in sys.argv[1:] if x != "--try"]
    if len(words) != {"evenings": 3, "weeks": 3, "season": 2}.get(words[0] if words else "", -1):
        sys.exit(__doc__)
    made = main(*words)
    if "--try" not in sys.argv:
        DATA.write_text(json.dumps(made, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
