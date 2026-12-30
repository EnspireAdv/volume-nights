"""Who found an evening, for the smallest line under an open event: "Found by The Bold Italic, confirmed by the venue."

index.json gets it as b of a city: {"the title as listed": ["the creator's name", "their page, https"]}. A city without any has no b, and the app shows nothing.
Two ways lead here. An evening that was added by hand says it in its correction ("by": ["The Bold Italic", "https://events.thebolditalic.com/"]). What gather/creators.py read
says it in the notes of state.json.gz, and only counts where no other calendar of that city has the same evening. Two evenings with one title, of which a creator found only one,
get no line at all: a wrong thank-you is worse than none.
"""
import gzip
import json
from collections import defaultdict
from datetime import timedelta


def of(city, corrections, notes, state, alike, who):
    """{title: [name, page]} of one city, whose lists have been put right already."""
    hand = {(c["add"]["title"], c["add"]["link"]): c["by"] for c in corrections if c.get("by") and c.get("add") and c["city"] == city.key}
    by = {link.split("#")[0].rstrip("/"): note["by"] for link, note in notes.items() if note.get("by")}
    others = defaultdict(list)
    for mark, last in state.items() if by else ():
        if mark.startswith(f"{city.key} ") and not mark.startswith(f"{city.key} creators "):
            for day, row, *_ in last[1]:
                others[day].append(row)
    out, all_of = {}, defaultdict(set)
    for row in city.every():
        day, title, link = str(city.first + timedelta(row[0])), row[3], row[7]
        name = hand.get((title, link))
        page = by.get(link.rstrip("/"))
        if not name and page and not any(o[7].rstrip("/") == link.rstrip("/") or alike(title, o[3]) and abs(o[8] - row[8]) < 2 for o in others[day]):
            name = [who(page), page]
        all_of[title].add(bool(name))
        if name:
            out[title] = list(name)
    return {title: name for title, name in sorted(out.items()) if all_of[title] == {True}}


def write(folder, cities, index, corrections):
    """b of every city, and creators.txt, what creators name and the lists don't have. Call it after the corrections and before index.json is written for the last time."""
    try:
        from gather.creators import alike, waiting, who
        state = json.loads(gzip.decompress((folder / "state.json.gz").read_bytes()))
    except (ImportError, OSError, ValueError):  # without the reader, or without what the reading remembered, there are still the ones added by hand
        alike = waiting = who = None
        state = {}
    notes = state.pop("notes", {})
    for x in ("rules", "look"):
        state.pop(x, None)
    rows = defaultdict(list)
    for city in cities:
        about = index["cities"][city.key]
        about.pop("b", None)
        if found := of(city, corrections, notes, state, alike, who):
            about["b"] = found
        for row in city.every() if waiting else ():
            rows[str(city.first + timedelta(row[0]))].append((row[3], row[4]))
    if waiting and (lines := waiting(notes, cities[0].first, rows)):
        head = "What creators name, no page of a house confirms and no list has: day | title | place | why | the house's page | the creator's page"
        (folder / "creators.txt").write_text("\n".join([head, *lines]) + "\n", encoding="utf-8")
