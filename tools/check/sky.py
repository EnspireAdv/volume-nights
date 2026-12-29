"""What the weather will be in the evening, for what happens outdoors. The National Weather Service gives it away: no key, and free to use for anything
(https://www.weather.gov/documentation/services-web-api). It looks a week ahead; what lies further off is not known."""
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

HOME = "https://api.weather.gov"
LIKELY = 50  # from how many percent on rain counts as likely
# Warnings that close what is outdoors. A watch or an advisory doesn't, and high surf only closes the beach.
_STORM = re.compile(r"\b(?:high wind|extreme wind|storm|tornado|hurricane|blizzard|flash flood|flood|extreme cold|extreme heat|red flag)\b.*\bwarning$", re.I)
_SURF = re.compile(r"\b(?:surf|coastal|lakeshore|marine|gale|seas)\b", re.I)


@dataclass(frozen=True)
class Weather:
    """The weather of one evening. rain: the chance of it, in percent, at its likeliest hour. said: the forecast's words for that hour. storm: the
    warning that is out for the evening."""
    rain: int
    said: str
    wind: str
    storm: str = ""

    def __str__(self):
        return self.storm or f"{self.said.lower()}, {self.rain}%"


class Sky:
    """The forecasts of all places. ask(address): the answer's JSON, already read. spots: {city: (latitude, longitude)}."""

    def __init__(self, ask, spots):
        self.ask, self.spots, self.kept = ask, spots, {}

    def _city(self, city):
        """([(hour, chance of rain, words, wind)], [(warning, from, until)]), all in the city's own time."""
        if city not in self.kept:
            at = "{:.4f},{:.4f}".format(*self.spots[city])
            when = lambda x: datetime.fromisoformat(x).replace(tzinfo=None)
            try:
                hours = self.ask(self.ask(f"{HOME}/points/{at}")["properties"]["forecastHourly"])["properties"]["periods"]
                hours = [(when(h["startTime"]), h["probabilityOfPrecipitation"]["value"] or 0, h["shortForecast"], h["windSpeed"]) for h in hours]
                out = [x["properties"] for x in self.ask(f"{HOME}/alerts/active?point={at}")["features"]]
                out = [(x["event"], when(x["onset"] or x["effective"]), when(x["ends"] or x["expires"])) for x in out]
                self.kept[city] = hours, out
            except (KeyError, TypeError, ValueError, OSError):  # no answer today: then nothing is known about the weather
                self.kept[city] = [], []
        return self.kept[city]

    def evening(self, city, night, start, end=None):
        """The weather from the hour an evening begins until it ends, three hours later at most: Weather, or None where no forecast reaches it."""
        hours, warnings = self._city(city)
        begin = datetime(night.year, night.month, night.day) + timedelta(minutes=start)
        until = begin + timedelta(minutes=min(180, max(60, (end or start + 120) - start)))
        during = [h for h in hours if begin - timedelta(hours=1) < h[0] < until]
        if not during:
            return None
        worst = max(during, key=lambda h: h[1])
        storm = next((name for name, a, b in warnings if _STORM.search(name) and not _SURF.search(name) and a < until and b > begin), "")
        return Weather(worst[1], worst[2], worst[3], storm)


_OUTSIDE = re.compile(r"\b(?:lights|lantern\w*|\w*lights(?:cape)?|illuminat\w+|ice (?:rink|skat\w+)|(?:ice )?rink|skating|holiday market|christmas market|night market|flea market|drive[- ]thru|drive[- ]through|bonfire|campfire|outdoors?|open[- ]air|star ?gazing|night sky|telescopes?|(?:pub|group|social|night|club|monday|tuesday|wednesday|thursday|friday|saturday|sunday|fun|easy|trail|track) run|runs?|run(?:ning)? club|bike ride|night ride|hike|walking tour|ghost tour|zoo|garden|(?:winter|christmas|holiday) wonderland|farmers'? market|food trucks?|tree lighting|parade|fireworks|caroling)\b", re.I)
_INSIDE = re.compile(r"\b(?:indoors?|drag|comedy|trivia|karaoke|film|movie|screening|exhibit\w*|class|workshop|roller|open mic|bingo|concert|(?:beer|square|winter) garden|run of show|dry run)\b", re.I)
CLOSES = re.compile(r"\b(?:weather permitting|weather dependent|depend\w* on (?:the )?weather|(?:closed?|closes|cancel+ed|not open|no (?:show|lights|music)) (?:on|in|during|for|when|if|due to)[^.]{0,30}\b(?:rain\w*|weather|storms?|winds?)|rainy (?:nights?|days?)|in (?:the )?(?:case|event) of (?:rain|inclement|bad)|if it rains|inclement weather|rain(?:ed)? out)\b", re.I)
ANYWAY = re.compile(r"\brain or shine\b|\bcovered\b[^.]{0,20}\b(?:rink|area|patio)\b", re.I)


def outdoors(title):
    """Whether an evening is outdoors, by its name."""
    return bool(_OUTSIDE.search(title)) and not _INSIDE.search(title)


def doubt(e, weather, lines):
    """Why an evening that is on should be looked at once more on its day, or "". weather: of its hours. lines: what its pages say."""
    if not weather or not (weather.storm or weather.rain >= LIKELY):
        return ""
    says = next((x for x in lines if CLOSES.search(x) and not ANYWAY.search(x) and len(x) < 500), "")
    if not says and not outdoors(e.title):
        return ""
    if not weather.storm and not says and any(ANYWAY.search(x) for x in lines):
        return ""
    return f"outdoors, {weather}" + (f", and its page says: {CLOSES.search(says)[0]}" if says else "")
