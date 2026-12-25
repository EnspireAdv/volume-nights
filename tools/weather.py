"""Evening forecasts for every place, from the National Weather Service. Writes data/weather.json."""
import json
import pathlib
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from gather.web import trusted
from places import PLACES

OUT = pathlib.Path(__file__).parent.parent / "data" / "weather.json"


def get(url):
    for wait in (0, 2, 5):
        time.sleep(wait)
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "EveningCalendar/1.0", "Accept": "application/geo+json"})
            with urllib.request.urlopen(request, timeout=30, context=trusted()) as answer:
                return json.load(answer)
        except OSError as error:
            last = error
    raise last


def words(text):
    text = text.lower().replace("chance ", "chance of ").replace("chance of of", "chance of")
    return text[0].upper() + text[1:]


def evenings(place):
    key, _, _, _, lat, lon, _, _ = place
    nights = {}
    try:
        link = get(f"https://api.weather.gov/points/{lat:.2f},{lon:.2f}")["properties"]["forecast"]
        periods = get(link)["properties"]["periods"]
    except (OSError, ValueError, KeyError) as error:  # one city without a new forecast keeps its last one
        print(key, error)
        return key, before.get(key, {"link": "", "nights": {}})
    for period in periods:
        if not period["isDaytime"]:
            nights[period["startTime"][:10]] = f"{words(period['shortForecast'])}, {period['temperature']}°"
    return key, {"link": link, "nights": nights}


if __name__ == "__main__":
    OUT.parent.mkdir(exist_ok=True)
    before = json.loads(OUT.read_text()) if OUT.exists() else {}
    with ThreadPoolExecutor(8) as pool:
        found = dict(pool.map(evenings, PLACES))
    OUT.write_text(json.dumps(found, indent=1, ensure_ascii=False))
    print(sum(1 for v in found.values() if v["nights"]), "places;", {k: next(iter(v["nights"].items()), None) for k, v in found.items()})
