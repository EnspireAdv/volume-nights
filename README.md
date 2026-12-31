# The nights ahead

What is on in 38 places in the United States over the next 45 nights. The Volüme app shows it.

Every entry keeps the title its listing gave it and links to that listing. Nothing is described, rated or made up here: if a calendar does not say when and where, the entry stays out.

**The nights** are on the branch [`nights`](../../tree/nights), always only the latest reading:

- `index.json`: when it was read, the first night, how much is on in every place on every night, the evening weather, and for listings whose title or place was put right by hand the numbers of the names they had before (`s`), so that whoever keeps a mark on one finds it again
- `<place>.json`: the things themselves, as `[night, how loud it may be, hours, title, venue, price, notes, link, starts, last hour worth going]`
- `more-<place>.json`: the nights that hold more than 60 things, whole. For each of them what the list above leaves out, the numbers of all things from the best to the least (first those in the list, in its order, then the ones here), and for each its kind of evening and its part of the city, both by number, with the names, the middle of every part and the outlines of the counties beside them
- `report.txt`: how each calendar did, what it cost, and why things were left out; `mornings.txt`: how the last readings went
- `corrections.txt`: what was put right by hand in this reading, each with the words of the page that says so
- `look.txt`: the one page to read once a week, with what is new since the last look and probably wrong; `doubts.txt`: every evening that contradicts itself or another one, and nights on pages nobody has touched for a year

## Where it comes from

The calendars of the venues, clubs, cities, libraries, universities and museums themselves (`tools/gather/found`), about 6,500 of them, and a few lists that are open to it: [19hz](https://19hz.info), [Open Mikes](https://openmikes.org), [Geeks Who Drink](https://www.geekswhodrink.com), [NYC Trivia League](https://nyctrivialeague.com), [MAHJ MAHJ](https://mahjmahj.co), Challenge Entertainment, NASA's [Night Sky Network](https://nightsky.jpl.nasa.gov) and [NYC Parks](https://data.cityofnewyork.us). Home games in basketball and hockey also come from the open schedules of [SportsDataverse](https://sportsdataverse.org) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), and the NFL's from that of [nflverse](https://github.com/nflverse) (CC BY 4.0), shortened to what is on in these places (`tools/gather/games.py`, `data/games.json`). Places were found on [Overture Maps](https://overturemaps.org), the weather comes from the [National Weather Service](https://www.weather.gov). The neighborhoods (`tools/gather/areas.txt`) mostly come from Overture Maps as well, with data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) (ODbL), and the counties (`data/outlines.json`) from the Census Bureau's boundary files, by way of [us-atlas](https://github.com/topojson/us-atlas).

The reader keeps to what a site's robots.txt and terms ask, says that it is a program, and takes one page a second from a site at most. Sites that do not want this are not read (`TERMS` in `tools/gather/web.py`).

**You run one of these places and would rather not be here, or something is wrong?** Open an issue and it is taken out.

## How it runs

On a computer of our own, not on GitHub's, which are there for building and testing software.

- **Every morning:** `python -X utf8 tools/daily.py` fetches the latest program and the last reading, reads the calendars and puts the new nights on the branch. A calendar that had nothing new to say about the next two weeks rests for up to three mornings, unless something of its own is on tonight. After a change to the program or its lists everything is read once. If much less comes back than the day before, the old reading stays. `mornings.txt` on the branch says how each morning went.
- **On Windows** `tools/daily.ps1` sets that up: `powershell -ExecutionPolicy Bypass -File tools\daily.ps1 daily` (or `once`, or `off`). It needs Python and a git that may push here, and tries everything out before it plans anything.
- **Once a week** somebody reads `mornings.txt` and `look.txt`, looks up the dozen evenings picked by chance, puts right what is wrong, and writes the day into `tools/gather/looked.txt`, from which the next page counts.
- **Read by hand:** evenings that no program can read are in `data/cities.json`. `python tools/hand.py` writes them there, one a line, every week of a season, or out of `data/season-2026-27.txt`, the ice rinks and light walks of this winter with their hours.
- **Put right by hand:** names and places in `tools/gather/called.txt`, and in `weekly.txt` the weeks of houses whose page the program read wrongly, as the page tells them.
- **Put right for single nights:** `tools/corrections.json`, for "closed on December 29" or another hour on one evening. Something stands there only when the page of the place itself, or of whoever runs the evening there, says it in plain words for that very night and somebody has read it. `tools/corrections.py` puts it into the finished lists, every morning again, and tells in `corrections.txt` what it did. What a page says of every Tuesday goes on for the Tuesdays that come into the list later, as long as the same thing is read there. The branch keeps every morning twice, first as it was read, then as it is shown, so whatever was put right can be taken back.
- **No films:** the app shows things people do together, and no films, wherever they run. `tools/films.py` tells which listings are some, by `tools/films.txt` house by house and otherwise by title, link and place, and `tools/corrections.py` leaves them out of the finished lists, every morning again. Whatever is live stays, also in an old cinema.
- **Checking an evening:** `python -X utf8 -m check NIGHTS NOTES` in `tools/` opens the pages behind everything that is up for one evening and holds each thing against seven rules: is it still on, at this hour, at this place, sold out, up once only. It writes notes with the page's words and changes no list. Being tried in seven places.
- **Neighborhoods and kinds of evening** only matter on nights that hold more than 60 things. `tools/gather/areas.txt` has the parts of every city, `spots.txt` the places whose own calendar doesn't tell where they are, `kinds.py` the rules for the kinds. `report.txt` says how many things belong nowhere.
- **New calendars**, now and then and by hand: `python -X utf8 -m gather find --only monterey --out ../work/found` in `tools/` visits places and writes down which of them have a calendar with something on it. The places are in `official.txt`, `venues.txt`, `clubs.txt`, `states.txt` and on the map.

To try things out: `pip install -r tools/requirements.txt` (for `find` also `pyarrow numpy`), then in `tools/`: `python -X utf8 -m gather nights --only monterey --out ../work/try`.
