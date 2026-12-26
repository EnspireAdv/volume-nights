# The nights ahead

What is on in 37 places in the United States over the next 45 nights. The Volüme app shows it.

Every entry keeps the title its listing gave it and links to that listing. Nothing is described, rated or made up here: if a calendar does not say when and where, the entry stays out.

**The nights** are on the branch [`nights`](../../tree/nights), always only the latest reading:

- `index.json`: when it was read, the first night, how much is on in every place on every night, and the evening weather
- `<place>.json`: the things themselves, as `[night, how loud it may be, hours, title, venue, price, notes, link, starts, last hour worth going]`
- `report.txt`: how each calendar did, and why things were left out; `mornings.txt`: how the last readings went
- `doubts.txt`: evenings that contradict themselves or each other, and nights on pages nobody has touched for a year, for somebody to look at

## Where it comes from

The calendars of the venues, clubs, cities, libraries, universities and museums themselves (`tools/gather/found`), about 6,500 of them, and a few lists that are open to it: [19hz](https://19hz.info), [Open Mikes](https://openmikes.org), [Geeks Who Drink](https://www.geekswhodrink.com), [NYC Trivia League](https://nyctrivialeague.com), [MAHJ MAHJ](https://mahjmahj.co), Challenge Entertainment, NASA's [Night Sky Network](https://nightsky.jpl.nasa.gov) and [NYC Parks](https://data.cityofnewyork.us). Home games in basketball and hockey also come from the open schedules of [SportsDataverse](https://sportsdataverse.org) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), and the NFL's from that of [nflverse](https://github.com/nflverse) (CC BY 4.0), shortened to what is on in these places (`tools/gather/games.py`, `data/games.json`). Places were found on [Overture Maps](https://overturemaps.org), the weather comes from the [National Weather Service](https://www.weather.gov).

The reader keeps to what a site's robots.txt and terms ask, says that it is a program, and takes one page a second from a site at most. Sites that do not want this are not read (`TERMS` in `tools/gather/web.py`).

**You run one of these places and would rather not be here, or something is wrong?** Open an issue and it is taken out.

## How it runs

On a computer of our own, not on GitHub's, which are there for building and testing software.

- **Every morning:** `python -X utf8 tools/daily.py` fetches the latest program and the last reading, reads all calendars (about half an hour) and puts the new nights on the branch. If much less comes back than the day before, the old reading stays. `mornings.txt` on the branch says how each morning went.
- **On Windows** `tools/daily.ps1` sets that up: `powershell -ExecutionPolicy Bypass -File tools\daily.ps1 daily` (or `once`, or `off`). It needs Python and a git that may push here, and tries everything out before it plans anything.
- **Read by hand:** evenings that no program can read are in `data/cities.json`. `python tools/hand.py` writes them there, one a line, every week of a season, or out of `data/season-2026-27.txt`, the ice rinks and light walks of this winter with their hours.
- **Put right by hand:** names and places in `tools/gather/called.txt`, and in `weekly.txt` the weeks of houses whose page the program read wrongly, as the page tells them.
- **New calendars**, now and then and by hand: `python -X utf8 -m gather find --only monterey --out ../work/found` in `tools/` visits places and writes down which of them have a calendar with something on it. The places are in `official.txt`, `venues.txt`, `clubs.txt`, `states.txt` and on the map.

To try things out: `pip install -r tools/requirements.txt` (for `find` also `pyarrow numpy`), then in `tools/`: `python -X utf8 -m gather nights --only monterey --out ../work/try`.
