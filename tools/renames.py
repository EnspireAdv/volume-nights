"""What a change of the reading program's own naming does to the listings: which had another name or place before. For the day the change goes live.

    python renames.py BEFORE AFTER

BEFORE and AFTER are the lists of one and the same morning, put right by corrections.py: once as the old program reads the kept pages, once as the new one does.
Writes renamed.json, {city: {"key now": "the keys before"}}. beside.py hands these on to the phones for as long as the listings are in the lists, so that nothing
looks new only because it is named better, and what somebody kept or sent under the old name is still there. A key is what the app makes of a name and a place.
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

import beside

HERE = Path(__file__).parent


def rows(folder, city):
    """Everything of one city, also what only the small wave shows."""
    listed = json.loads((folder / f"{city}.json").read_text(encoding="utf-8"))
    more = folder / f"more-{city}.json"
    return listed + [row for night in (json.loads(more.read_text(encoding="utf-8"))["nights"].values() if more.exists() else ()) for row in night[0]]


def pairs(before, after):
    """The listings that go by another name now: (the old row, the new one). The same evening is the same night, hour and page."""
    was, now = defaultdict(list), defaultdict(list)
    for rows_, by in ((before, was), (after, now)):
        for row in rows_:
            by[row[0], row[8], row[7]].append(row)
    for spot, new in now.items():
        names = {(row[3], row[4]) for row in new}
        old = [row for row in was.get(spot, ()) if (row[3], row[4]) not in names]
        new = [row for row in new if (row[3], row[4]) not in {(x[3], x[4]) for x in was.get(spot, ())}]
        for one in old:
            other = next((x for x in new if x[3] == one[3]), None) or next((x for x in new if x[4] == one[4]), None) or (new[0] if len(old) == len(new) == 1 else None)
            if other:
                yield one, other


def main():
    before, after = map(Path, sys.argv[1:3])
    found = {}
    for city in sorted(json.loads((after / "index.json").read_text(encoding="utf-8"))["cities"]):
        known = defaultdict(dict)
        for old, new in pairs(rows(before, city), rows(after, city)):
            known[beside.key(new[3], new[4])][beside.key(old[3], old[4])] = 1
        if known:
            found[city] = {now: " ".join(old) for now, old in sorted(known.items())}
    (HERE / "renamed.json").write_text(json.dumps(found, separators=(",", ":")).replace("},", "},\n") + "\n", encoding="utf-8")
    print(sum(map(len, found.values())), "names in", len(found), "cities")


if __name__ == "__main__":
    main()
