"""Home games of the season ahead: the NBA, the NHL, the PWHL and the colleges' basketball, out of the open schedules of SportsDataverse
(https://sportsdataverse.org, CC BY 4.0), and the NFL, out of those of nflverse (https://github.com/nflverse, CC BY 4.0). Their owners ask to
keep what was downloaded instead of fetching it over and over, so this runs now and then by hand, and the mornings read what it left in
data/games.json, in the form of data/cities.json.

    python -m gather games --of <folder>

The folder holds five files from https://github.com/sportsdataverse/sportsdataverse-data/releases: nba_schedule_2027.csv, nhl_schedule_2027.csv,
pwhl_schedule_2027.csv, mbb_schedule_2027.csv and wbb_schedule_2027.csv. The sixth is games.csv, from the release "schedules" of
https://github.com/nflverse/nflverse-data/releases.
"""
import csv
import json
import math
import re
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from places import PLACES

from .readers import BORDERS

HERE = Path(__file__).parent
ESPN = "https://www.espn.com/{}/game/_/gameId/{}"
PUCK = "https://www.thepwhl.com/en/stats/game-center/{}"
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
# The women's league, by the towns its list names. It gives the hours of New York, days without their year, and halls with their town but not the state.
PWHL = {"Boston": "Boston Fleet", "Detroit": "Detroit Clutch", "Hamilton": "Hamilton Havoc", "Minnesota": "Minnesota Frost", "Montréal": "Montréal Victoire", "New York": "New York Sirens",
        "Ottawa": "Ottawa Charge", "San Jose": "San Jose Sea Lions", "Seattle": "Seattle Torrent", "Toronto": "Toronto Sceptres", "Vancouver": "Vancouver Goldeneyes", "Vegas": "Vegas Vanguards"}
STATES = {**dict(RINKS.values()), "Henderson": "NV"}
# The NFL's names teams by their towns too, and gives the hours of New York.
NFL = dict(ARI="Cardinals", ATL="Falcons", BAL="Ravens", BUF="Bills", CAR="Panthers", CHI="Bears", CIN="Bengals", CLE="Browns", DAL="Cowboys", DEN="Broncos", DET="Lions", GB="Packers", HOU="Texans",
           IND="Colts", JAX="Jaguars", KC="Chiefs", LA="Rams", LAC="Chargers", LV="Raiders", MIA="Dolphins", MIN="Vikings", NE="Patriots", NO="Saints", NYG="Giants", NYJ="Jets", PHI="Eagles",
           PIT="Steelers", SEA="Seahawks", SF="49ers", TB="Buccaneers", TEN="Titans", WAS="Commanders")
STADIUMS = {"State Farm Stadium": ("Glendale", "AZ"), "Mercedes-Benz Stadium": ("Atlanta", "GA"), "M&T Bank Stadium": ("Baltimore", "MD"), "Bank of America Stadium": ("Charlotte", "NC"),
            "Soldier Field": ("Chicago", "IL"), "AT&T Stadium": ("Arlington", "TX"), "Empower Field at Mile High": ("Denver", "CO"), "Ford Field": ("Detroit", "MI"), "Reliant Stadium": ("Houston", "TX"),
            "Lucas Oil Stadium": ("Indianapolis", "IN"), "EverBank Stadium": ("Jacksonville", "FL"), "SoFi Stadium": ("Inglewood", "CA"), "Allegiant Stadium": ("Las Vegas", "NV"),
            "Hard Rock Stadium": ("Miami Gardens", "FL"), "Gillette Stadium": ("Foxborough", "MA"), "MetLife Stadium": ("East Rutherford", "NJ"), "Lincoln Financial Field": ("Philadelphia", "PA"),
            "Lumen Field": ("Seattle", "WA"), "Levi's Stadium": ("Santa Clara", "CA"), "Nissan Stadium": ("Nashville", "TN"), "Northwest Stadium": ("Landover", "MD")}
HALLS = {"Cabot Center": "Solomon Court"}  # as the house itself calls the floor
ALSO = {"san-jose": {"stanford"}}  # just outside the circle, and still the town's own team
AWAY = {"Levi's Stadium": "san-francisco", "Gillette Stadium": "boston"}  # the same, for a stadium whose town has other teams too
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
    for x in csv.DictReader(open(folder / "pwhl_schedule_2027.csv", encoding="utf-8")):
        hall, _, town = x["venue"].partition(" | ")
        if town in STATES and x["home_team"] in PWHL and x["away_team"] in PWHL and re.fullmatch(r"\d+:\d\d [ap]m E[SD]T", x["game_status"]):
            day = x["game_date"].split(", ")[1]
            year = int(x["season"]) - (day[:3] in ("Sep", "Oct", "Nov", "Dec"))
            at = datetime.strptime(f"{day} {year} {x['game_status'][:-4]}", "%b %d %Y %I:%M %p").replace(tzinfo=ZoneInfo("America/New_York"))
            yield at.isoformat(), f"{PWHL[x['home_team']]} vs {PWHL[x['away_team']]}", hall, town, STATES[town], "Women's pro hockey", (62, 64), PUCK.format(x["game_id"])
    weeks = {}
    for x in csv.DictReader(open(folder / "games.csv", encoding="utf-8")):
        if not x["home_score"] and x["gametime"]:
            weeks.setdefault((x["season"], x["week"]), []).append(x)
    for games in weeks.values():
        if len(games) > 1 and len({(x["gameday"], x["gametime"]) for x in games}) == 1:
            continue  # the last week, before the league has given its games their days and hours
        for x in games:
            if x["stadium"] in STADIUMS:
                at = datetime.fromisoformat(f"{x['gameday']}T{x['gametime']}").replace(tzinfo=ZoneInfo("America/New_York"))
                yield at.isoformat(), f"{NFL[x['home_team']]} vs {NFL[x['away_team']]}", x["stadium"], *STADIUMS[x["stadium"]], "NFL football", (70, 74), ESPN.format("nfl", x["espn"])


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
        for key, miles in [*where[town, state], *([(AWAY[hall], 16)] if hall in AWAY else [])]:
            start = datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(zones[key])
            hour = round(start.hour + start.minute / 60, 2)
            if hour < (12 if start.weekday() > 4 or start.date() in FREE else 16):
                continue
            out[key].append([(start.date() - EPOCH).days, loud, f"{(start.hour - 1) % 12 + 1}:{start.minute:02d}", title, HALLS.get(hall) or re.sub(r" \([^)]*\)$", "", hall), kind, "", link, hour, hour + 0.75,
                             round(good + (3 if 18 <= hour <= 21 else -4 if hour < 16.5 else 0) - 0.4 * miles)])
    cities = [{"k": key, "b": "", "s": "games", "e": paired(rows)} for key, rows in out.items() if rows]
    return "[\n" + ",\n".join(json.dumps(z, ensure_ascii=False, separators=(",", ":")) for z in cities) + "\n]\n"
