# The nights ahead

What is on in 35 places in the United States over the next 45 nights. The Volüme app shows it.

Every entry keeps the title its listing gave it and links to that listing. Nothing is described, rated or made up here: if a calendar does not say when and where, the entry stays out.

**The nights** are on the branch [`nights`](../../tree/nights), always only the latest reading:

- `index.json`: when it was read, the first night, how much is on in every place on every night, and the evening weather
- `<place>.json`: the things themselves, as `[night, how loud it may be, hours, title, venue, price, notes, link, starts, last hour worth going]`
- `report.txt`: how each calendar did, and why things were left out

## Where it comes from

The calendars of the venues, clubs, cities, libraries, universities and museums themselves (`tools/gather/found`), about 7,000 of them, and a few lists that are open to it: [19hz](https://19hz.info), [Open Mikes](https://openmikes.org), [Geeks Who Drink](https://www.geekswhodrink.com), [NYC Trivia League](https://nyctrivialeague.com) and [NYC Parks](https://data.cityofnewyork.us). Places were found on [Overture Maps](https://overturemaps.org), the weather comes from the [National Weather Service](https://www.weather.gov).

The reader keeps to what a site's robots.txt and terms ask, says that it is a program, and takes one page a second from a site at most. Sites that do not want this are not read (`TERMS` in `tools/gather/web.py`).

**You run one of these places and would rather not be here, or something is wrong?** Open an issue and it is taken out.

## How it runs

- **Nights** (`.github/workflows/nights.yml`), started by nobody at the moment: `python3 -m gather nights`. The daily reading is to move to a computer of our own, because GitHub's are meant for building and testing software.
- **Find** (`.github/workflows/find.yml`), by hand: visits places and writes down which of them have a calendar with something on it. The places are in `official.txt`, `venues.txt`, `clubs.txt`, `states.txt` and on the map.

To try things out: `pip install lxml pyarrow numpy`, then in `tools/`: `python3 -m gather nights --only monterey --out /tmp/nights`.
On Windows: `pip install lxml tzdata certifi`, then `python -X utf8 -m gather nights --only monterey --out ..\nights`.
