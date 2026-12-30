"""Which listings are evenings in front of a screen. The app shows no films, wherever they run: in a cinema, a library, a bar, a museum or a park. Whatever is live stays, also
in an old cinema, and so does what people do around films: a quiz, a class, a talk, a club that meets to discuss. films.txt has the first word, house by house; what it says
nothing about is told by its title, its link and the name of its place."""
import re
from pathlib import Path


def _lines():
    """The lines of films.txt. One that can't be read is left out and told, for the lists are worth more than any single line."""
    out = []
    for line in (Path(__file__).parent / "films.txt").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            try:
                where, what, says = (x.strip() for x in line.split(" | "))
                out.append((where.lower(), re.compile(what, re.I), {"film": "film", "mostly": "mostly", "live": "live"}[says]))
            except (KeyError, ValueError, re.error) as e:
                print(f"films.txt: {line}: {type(e).__name__}: {e}")
    return out


LINES = _lines()
# What a title says for sure when a film is shown: "Movie Night: ...", "Film Screening", "16mm", or the year of the film behind its name,
SURE = re.compile(r"^(?!.{0,40}(trivia|quiz|bingo|books?\b|music|songs?\b|sounds?\b|scores?\b|concert))[^:]{0,40}\b(movies?|films?|cinema|screenings?|documentary)( (night|screening|matinee|club|series|discussion))?\s*[:|]"
                  r"|\b(film|movie|documentary|cinema)s? (screening|festival|fest|tour|premiere|marathon|matinee)s?\b|\bscreening (of|and|&|\+|with)\b|\bconcert (film|movie|screening)\b|\b(film|movie|documentary) (with|and|&|\+) (a )?(panel|talk|discussion|conversation|q ?& ?a|director|filmmaker)\b|rocky horror picture show|\b(16|35|70) ?mm\b"
                  r"|\((19[1-9]\d|20[01]\d|202[0-5])\)|\((19|20)\d\d, [a-z][^)]*\)|\w ?[-\u2013\u2014:|(] ?((film|movie|documentary) )?screening\)?$", re.I)
# what only sounds like one,
SHOWN = re.compile(r"\bscreenings?\b|\bmovies?\b|\bfilms?\b|\bfilmfest|\bcinemas?\b|\bcin[eé][- ]?club|\bcinemath[eè]que|\bdocumentar(y|ies)\b", re.I)
# what stands in its address,
PAGE = re.compile(r"/(films?|movies?|screenings?|cinema|now-playing|showtimes)/|film-series|film-screening|movie-night|-film(-|/|$)|-movie(-|/|$)|-screening(-|/|$)", re.I)
# what its place is called,
HOUSE = re.compile(r"\bcinemas?\b|\bcineplex|\bdrive-in\b|\bfilm (center|forum|house|society)\b|\bfilmhouse|\bmovie (theater|theatre|house)s?\b|\balamo drafthouse|\blook dine-in|\bamc\b|\bregal (cinema|theat)|\bcinemark\b", re.I)
# and what tells of something else, however much of the rest is there.
LIVE = re.compile(r"\btrivia|\bquiz|\bbingo|jeopardy|bar league|karaoke|\bin concert\b|\bconcerts?\b|\balbum\b|live (music|band|jazz|podcast|on ?stage|comedy)|\borchestra|\bsymphon|\bcomedy\b|stand[- ]?up|\bimprov|"
                  r"\bdrag\b|burlesque|cabaret|\bworkshops?\b|\bclass(es)?\b|\bcourse\b|\bintro to\b|\blectures?\b|\btalks?\b|\bpanel\b|\bspeakers?\b|\bbooks?\b|\bmeet-?ups?\b|\bnetwork|\bindustry\b|\bmixer\b|\bdjs?\b|"
                  r"\btours?\b|\brave\b|\bmusical\b|\bpainting\b|\bcrafts?\b|\bdraft\b|\bauditions?\b|\bpart(y|ies)\b|\bdanc(e|es|ing)\b|\btribute\b|philharmonic|\bchoir|\bchorus|\bchorale|\bbands?\b|\bquartet|"
                  r"\bsongs? (of|from)\b|\bmusic (of|from|by)\b|\b(movie|film|cinema) (music|scores?|soundtracks?|songs?|themes?)\b", re.I)


def verdict(city, row, whole=""):
    """What a listing tells of itself: 2 a film, says films.txt or its own name, 1 it sounds like one or runs in a cinema, 0 nothing about films, -1 its title names something live,
    -2 it is live, says films.txt. whole: the name its page gives it, which may tell more than the tidied one ("... - Screening")."""
    title, place, link = row[3], row[4], row[7]
    at, name = f"{city}/{link}".lower(), f"{title} @ {place}"
    says = next((says for where, what, says in LINES if (where == "*" or (where[2:] in place.lower() if where.startswith("@ ") else where in at)) and what.search(name)), None)
    if says in ("film", "live"):
        return 2 if says == "film" else -2
    if SURE.search(title) or SURE.search(whole):
        return 2
    if LIVE.search(title):
        return -1
    return int(bool(says or SHOWN.search(title) or PAGE.search(link.split("?")[0]) or HOUSE.search(place)))


def film(city, row, whole=""):
    """Whether a listing is a film."""
    return verdict(city, row, whole) > 0


def together(verdicts):
    """Whether an evening is a film that several calendars tell of: the surest has the word, and of two who are as sure the one who knows it to be live."""
    return max(verdicts, key=lambda v: (abs(v), v < 0)) > 0
