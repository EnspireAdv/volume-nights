"""Home games of the season ahead: the NBA, the NHL and the colleges' basketball, out of the open schedules of SportsDataverse
(https://sportsdataverse.org, CC BY 4.0). Its owners ask to keep what was downloaded instead of fetching it over and over, so this runs now
and then by hand, and the mornings read what it left in data/games.json, in the form of data/cities.json.

    python -m gather games --of <folder>

The folder holds four files from https://github.com/sportsdataverse/sportsdataverse-data/releases: nba_schedule_2027.csv, nhl_schedule_2027.csv,
mbb_schedule_2027.csv and wbb_schedule_2027.csv.
"""
import csv
import json
import math
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from places import PLACES

from .readers import BORDERS

HERE = Path(__file__).parent
ESPN = "https://www.espn.com/{}/game/_/gameId/{}"
# file: (how its games are called, the sport's name in ESPN's links, how loud and how good, and the same where the big conferences play).
# How good only matters where a night has more than it can hold: there the small gyms make room.
LEAGUES = {"nba": ("NBA basketball", "nba", (64, 68), (64, 68)), "mbb": ("Men's college basketball", "mens-college-basketball", (56, 48), (62, 55)),
           "wbb": ("Women's college basketball", "womens-college-basketball", (52, 46), (58, 52))}
BIG = {"2", "4", "7", "8", "23"}  # ESPN's numbers for the ACC, the Big East, the Big Ten, the Big 12 and the SEC
# The NHL's list names teams by their towns, of which New York has two, and halls without theirs.
NHL = dict(ANA="Ducks", BOS="Bruins", BUF="Sabres", CAR="Hurricanes", CBJ="Blue Jackets", CGY="Flames", CHI="Blackhawks", COL="Avalanche", DAL="Stars", DET="Red Wings", EDM="Oilers", FLA="Panthers", LAK="Kings", MIN="Wild",
           MTL="Canadiens", NJD="Devils", NSH="Predators", NYI="Islanders", NYR="Rangers", OTT="Senators", PHI="Flyers", PIT="Penguins", SEA="Kraken", SJS="Sharks", STL="Blues", TBL="Lightning", TOR="Maple Leafs", UTA="Mammoth",
           VAN="Canucks", VGK="Golden Knights", WPG="Jets", WSH="Capitals")
RINKS = {"Honda Center": ("Anaheim", "CA"), "TD Garden": ("Boston", "MA"), "Nationwide Arena": ("Columbus", "OH"), "United Center": ("Chicago", "IL"), "Ball Arena": ("Denver", "CO"), "American Airlines Center": ("Dallas", "TX"),
         "Little Caesars Arena": ("Detroit", "MI"), "Amerant Bank Arena": ("Sunrise", "FL"), "Crypto.com Arena": ("Los Angeles", "CA"), "Prudential Center": ("Newark", "NJ"), "Bridgestone Arena": ("Nashville", "TN"),
         "UBS Arena": ("Elmont", "NY"), "Madison Square Garden": ("New York", "NY"), "Xfinity Mobile Arena": ("Philadelphia", "PA"), "Climate Pledge Arena": ("Seattle", "WA"), "SAP Center at San Jose": ("San Jose", "CA"),
         "T-Mobile Arena": ("Las Vegas", "NV"), "Capital One Arena": ("Washington", "DC")}
HALLS = {"Cabot Center": "Solomon Court"}  # as the house itself calls the floor
ALSO = {"san-jose": {"stanford"}}  # just outside the circle, and still the town's own team
EPOCH = date(2026, 12, 24)  # the day from which data/cities.json counts
FREE = {date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 18), date(2027, 2, 15)}  # days when many have the afternoon off


def bare(town):
    return re.sub(r"[^a-z]", "", town.lower())


def near(town, state):
    """The cities, of ours, that a town belongs to or lies around, with the miles between them."""
    out = []
    for key, name, _, home, lat, lon, *_ in PLACES:
        if state in (home, *BORDERS.get(key, "").split()):
            around = json.loads(f.read_text()) if (f := HERE / "places" / f"{key}-towns.json").exists() else {}
            if bare(town) == bare(name):
                out.append((key, 0))
            elif bare(town) in around:
                there = around[bare(town)]
                out.append((key, 69 * math.hypot(there[0] - lat, (there[1] - lon) * math.cos(math.radians(lat)))))
            elif bare(town) in ALSO.get(key, ()):
                out.append((key, 16))
    return out


def told(folder):
    """Every game with a set hour: (its start in UTC, title, hall, town, state, what it is, (how loud, how good), link)."""
    for league, (kind, sport, small, big) in LEAGUES.items():
        for x in csv.DictReader(open(folder / f"{league}_schedule_2027.csv", encoding="utf-8")):
            if x["time_valid"] != "true" or x["status_type_name"] != "STATUS_SCHEDULED" or not x["venue_full_name"]:
                continue
            home, away = (x["home_name"], x["away_name"]) if league == "nba" else (x["home_location"], x["away_location"])
            if not home or not away or "TBD" in home + away:
                continue
            yield x["date"], f"{home} vs {away}", x["venue_full_name"], x["venue_address_city"], x["venue_address_state"], kind, big if x.get("home_conference_id") in BIG else small, ESPN.format(sport, x["id"])
    for x in csv.DictReader(open(folder / "nhl_schedule_2027.csv", encoding="utf-8")):
        if x["game_state"] == "FUT" and x["venue"] in RINKS and x["home_team_abbr"] in NHL and x["away_team_abbr"] in NHL:
            yield x["game_time"], f"{NHL[x['home_team_abbr']]} vs {NHL[x['away_team_abbr']]}", x["venue"], *RINKS[x["venue"]], "NHL hockey", (64, 68), f"https://www.nhl.com/gamecenter/{x['game_id']}"


def paired(rows):
    """The rows of one city, with the women's and the men's game of one day, between the same two colleges in the same hall, as one evening."""
    out = {}
    for row in sorted(rows, key=lambda x: (x[0], x[8])):
        first = out.setdefault((row[0], row[3], row[4]), row)
        if first is not row:
            first[2], first[5], first[9], first[10] = f"{first[2]} and {row[2]}", f"{first[5]}, then the {'women' if row[5].startswith('W') else 'men'}'s", row[9], max(first[10], row[10])
    return list(out.values())


def made(folder):
    """data/games.json as text: the rows of each city, evenings, and afternoons at weekends and on holidays."""
    zones, out, where = {p[0]: ZoneInfo(p[6]) for p in PLACES}, {p[0]: [] for p in PLACES}, {}
    for at, title, hall, town, state, kind, (loud, good), link in told(folder):
        if (town, state) not in where:
            where[town, state] = near(town, state)
        for key, miles in where[town, state]:
            start = datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(zones[key])
            hour = round(start.hour + start.minute / 60, 2)
            if hour < (12 if start.weekday() > 4 or start.date() in FREE else 16):
                continue
            out[key].append([(start.date() - EPOCH).days, loud, f"{(start.hour - 1) % 12 + 1}:{start.minute:02d}", title, HALLS.get(hall) or re.sub(r" \([^)]*\)$", "", hall), kind, "", link, hour, hour + 0.75,
                             round(good + (3 if 18 <= hour <= 21 else -4 if hour < 16.5 else 0) - 0.4 * miles)])
    cities = [{"k": key, "b": "", "s": "games", "e": paired(rows)} for key, rows in out.items() if rows]
    return "[\n" + ",\n".join(json.dumps(z, ensure_ascii=False, separators=(",", ":")) for z in cities) + "\n]\n"
