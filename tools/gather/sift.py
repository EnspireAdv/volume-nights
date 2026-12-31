"""Decides what belongs in a night: something an adult could walk into this evening, near this city, with an hour and a place.

One event becomes one row, the way the app reads it: [night, loudness, hours, title, place, price, flags, link, starts, last moment worth going].
Beside each row stands how good a find it is, for nights that hold more than anyone could look through.
"""
import json
import re
import zlib
from dataclasses import replace
from datetime import date, timedelta
from functools import lru_cache
from html import unescape
from pathlib import Path
from urllib.parse import unquote

from films import film
from words import MONTH, NO, NOWHERE, clock, noise, once, price, room, title

from places import PLACES

from .find import REACH, SOLD, apart, bare

# How loud a night usually is, by the kind of place that holds it.
USUAL = {"club": 88, "music": 66, "theater": 38, "arts": 30, "bar": 55, "brewery": 46, "winery": 30, "community": 26, "hall": 55, "library": 9, "cinema": 22, "museum": 16, "gallery": 14, "garden": 18, "games": 42,
         "dance": 60, "sport": 62, "books": 9, "market": 30, "cafe": 24, "restaurant": 34, "civic": 40, "university": 20, "comedy": 52, "electronic": 92, "words": 24, "state": 30, "mics": 48, "square": 42}
# How loud, by what Ticketmaster files it under.
TICKETS = [(r"metal|hard rock|punk", 92), (r"dance/electronic|electronic", 93), (r"hip-?hop|rap", 88), (r"latin|reggae", 80), (r"rock|pop|alternative", 80), (r"r&b|country", 72), (r"comedy", 52), (r"jazz", 56), (r"blues", 60), (r"folk", 48),
           (r"classical|opera|chamber", 34), (r"theatre|theater|magic|puppet|musical", 36), (r"ballet|dance", 38), (r"circus", 58), (r"basketball|hockey|football|soccer|wrestling|boxing|martial|motorsports|rodeo|lacrosse", 86), (r"music", 68), (r"sports", 66), (r"film", 22)]
# Not an evening out: errands, meetings, classes for credit, things for children.
DULL = re.compile(r"""\b(sacrament of|(christmas |holiday )?tree recycling|alumni\b.*\b(dinner|banquet|honors|happy hour|network\w*|round ?table|potluck|meeting|association|reception|mixer|brunch)|(dinner|banquet|network\w*|reception|mixer|connect with) .*\balumni|(improv|sketch|stand-?up|acting|writing|comedy|clown\w*) \d01|story ?times?|baby|preschool|pre-k|tweens?|ages? \d\b|[2-9] ?(yrs?(?! ann)|years?( old|\W+((and|&) )?(up|older)))\b|swim lessons?|learn to swim (group|class|lesson)|ages? 1[0-2]\b|homework|tutor(s|ing)?|citizenship|passports?|r[eé]sum[eé]s?|job (help|search|seekers?)|tech (help|support)|computer (basics|class(es)?|help|lab|skills)|(basic|intro\w*) (to )?(computers?|excel|word)
|((computers?|internet|chromebooks?|smart ?phones?|iphones?|e-?books?|libby)( (&|and) \w+)?|microsoft \w+) (basics?|101|class(es)?|training|savvy)|microsoft (powerpoint|excel|word|office)|(getting|get) started with computers|how to use your (smart ?)?phone|digital (literacy|drop-in)|learn about libby|library 101|computaci[oó]n b[aá]sica
|esl (class\w*|pre\w*|tests?)|english language learning|(conversational english|english conversation) class(es)?|conversational english|clases? de ingl[eé]s|driver'?s (test|license)|financial (literacy|advis[eo]rs?)|phases of an ira|long[- ]term care|home ?buyers? (101|class|workshop|seminar)|score mentoring|job resource\w*|triple p parenting|professional headshots
|(machine|cricut) reservations?|(building|neighborhood) library tour|library building tour|planning board|safety meeting|special dependent district|friends'? monthly meeting|small business cyber\w*|human trafficking|leukemia|bluey|stuffed animal sleepover
|board (meeting|of)|advisory (board|council)|neighborhood (association|council)\b(?!.*\b(party|social|picnic|potluck|concert|festival|night)\b)|public hearing|zoning (board|hearing|commission|meeting)|general body|gbm|(lab|board|delegate|watch|pta|hoa|abutters|team|rotary|task ?force|psa|election|association|fam|regular|assembly|alumni|roundtable|alliance) meeting|meeting: |sacrament meeting|(student|sunday|saturday|vigil|english|holy|candlelight|christmas( eve| day)?|midnight|daily|spanish|latin|\d\s*[ap]m) mass|\d+ ?wks\b|administrative hearings?|intake|music theory|(city|county|town|student|faculty) (council|senate)|council meeting|commission|committee|public hearing|task force|work session|office hours?|info(rmation)? session|(dissertation|thesis|phd|doctoral|masters?|final) defense|colloquium|deadline|last day (to|of|for)
|registration (opens|closes|deadline|begins|ends)|add/drop|classes (begin|end|resume)|(semester|term|quarter) (begins|ends|starts)|spring break|winter break|(staff|faculty|employee|membership|members?|union|department|annual|business) meeting|(staff|faculty|professional) development|new hires?|onboarding|community meeting|review board|goal group|parents'? night out|coaches lessons
|donation drive|vaccin\w*|flu shots?|(flu|health|legal|tax|law|dental) clinics?|health (fair|screening)|medicare|food (pantry|distribution|bank)|legal aid|notar(y|iz\w*)|warming (center|shelter)|test prep|senior planet|(sat|act|ged|gre) (prep|class)|legos?|minecraft|pok[eé]mon league|((day|summer|winter|kids'?|art|sports)|&|and) camps?|class(es)? (&|and) camps?|summer reading
|closures?|holiday hours|office closed|will close|(be|is|are) closed|closed (for|on|at)|no events?|private(?! (lives|eyes?|dancer)\b)|reserved|rental|hold for|placeholder|(test|dummy) event|for (\w+ (&|and) )?(graduate|undergraduate|grad|transfer|incoming|first[- ]year|international|doctoral|phd)( (&|and) \w+)? students?|untitled|gift (certificates?|cards?)|season tickets?|subscriptions?|voucher|will call|vip tickets?|bookmobile|meet (and|&) greet|early entry|fast ?lane|lounge access|table (reservations?|service)|bottle service|\d[- ]day pass(es)?|locker
|auditions?|auxiliary|\d+[- ]weeks? (series|course|program|workshops?|class\w*)|new session|session (starts|begins)|enroll\w*|orientation|bible study|prayer (meeting|group|service|circle)|aa (group )?meeting|al-?anon|narcotics anonymous|worship|sunday school|sermon|rosary|(choir|team|band|cast|orchestra|chorus) rehearsals?|stated meeting|lodge meeting|genealogy|(holy|catholic|latin|midnight|sunday|christmas) mass|vespers|(all night|eucharistic|perpetual) adoration|novena|eucharist|shabbat|torah|church service|communion|stations of the cross|caregivers?|dementia|alzheimer'?s|cancer|parkinson'?s|bereavement|12[- ]step|relapse|(support|recovery|grief|process|discussion) group|(dinner|meal|lunch) service|congregate meals?|soup kitchen|crisis|grief and loss|addiction|hiv|sti (screening|testing)s?|treatment|level (\d|i+|iv|v)|sobriety|weight watchers)\b""".replace("\n", ""), re.I)
# Evenings that are about nakedness or sex: this is for finding company, and everybody should feel at ease in it.
BLUSH = re.compile(r"\b(play part(y|ies)|kink (night|party|social|club|ball|extravaganza|\d+)|fetish|bdsm|bondage|shibari|naked (yoga|meet|night|men|karaoke|party|social)|nude (yoga|night|party|swim|social)|strip poker"
                   r"|smut slam|f?underwear (night|party|happy hour)|towel part(y|ies)|funderwear|underbear|jockstraps?|gear night|meet (&|and) sniff|bootblack\w*|leather (social|night|munch|happy hour)|leatherdyke|(queer|pet|pup|kink\w*|rope|poly\w*|group) munch|swinger lifestyle|sex (party|club))\b", re.I)
YOUNG = re.compile(r"\b(kid|child|(pre-?)?teen|youth|toddler|infant|newborn|pre-?school|pre-?k\b|k-\d|tween|famil|bab(y|ies)|elementary|middle school|high school|school[- ]age|grades? )", re.I)
GROWN = re.compile(r"\b(adult|all ages|everyone|public|community|general|anyone|senior|21|18)", re.I)
_FROM_TO = re.compile(r"\b(\d{1,2})(?:\.5)? ?(?:-|\u2013|\u2014|to|through|thru) ?(\d{1,2})\b")
_FROM = re.compile(r"\b(\d{1,2}) ?(?:y(?:ea)?rs?\.? ?)?(?:\+|(?:and|&|or) (?:up|over|older|above)\b)", re.I)
_UP_TO = re.compile(r"\b(?:under|up to|below|younger than) (?:the )?(?:ages? )?(?:of )?(?:\d|1[0-8])\b|\b(?:\d|1[0-8]) ?(?:and|&|or) (?:under|younger)\b", re.I)
# Made for children, though none of the plain words for them stands in the name: school grades, "Mommy & Me", and shows whose heroes only they know.
MADE_FOR = re.compile(r"\b(gr\.?|grades?) ?(k|pre-?k|\d{1,2})\b|\b\d(st|nd|rd|th) ?(-|\u2013|to|through|&|and) ?\d{1,2}(st|nd|rd|th) graders?\b|\b[A-Za-z]+kids\b|\b(mommy|daddy|mom|dad|mother|father|parent|caregiver)( ?(&|and|-|/|\+|\u2013) ?| )(me|sons?|daughters?|child|tots?|toddlers?|baby)\b"
                      r"|\b(blippi|paw patrol|sesame street|peppa pig|daniel tiger|cocomelon|baby shark|ms\.? rachel|dog man|cat kid comic|curious george|pete the cat|chicka chicka|lyle, lyle|wimpy kid|magic school bus|pinkalicious|elephant (&|and) piggie|hungry caterpillar|dragons love tacos|the wiggles|laurie berkner|junie b|mo willems|gruffalo|room on the broom|disney jr|disney junior)\b", re.I)
FAMILY = re.compile(r"^(?!.*\b(raising|parenting)\b).*\bfamil(y|ies)\b(?!('s)? (histor|trees?\b|search|recipe|law|caregiv|archiv|stor|photo|research|financ|medic|estate|legac|feud|business|matters))", re.I)  # a library's word for parents with children. elsewhere it is a band, or a night at the rink
THEIRS = re.compile(r"/(kids?|childrens?|teens?|tweens?|youth|family|families)(-(and|kids?|childrens?|teens?|youth|famil(y|ies)|events?|programs?|classes|activities|workshops))*/(?=[^/])", re.I)  # the shelf of a calendar where it lies
OURS = re.compile(r"\b(student|faculty|staff|employee|undergrad|graduate|alumni|current)", re.I)
EDGE = {"santa-cruz": 17.4}  # miles, where the usual reach would take in a neighbor: Watsonville's fairgrounds are in, Los Gatos, over the mountains, is San Jose's
NORTH = {"monterey": 36.88}  # latitude. from here on up it is Santa Cruz's list, which has been one of its own since New Year's Eve 2026
FAR = re.compile(r"\b(online|virtual|zoom|webinar|livestream|web ?ex|teams meeting|youtube|facebook live)\b", re.I)
OUT = re.compile(r"\b(hike|parade|fireworks|drive[- ]thru|ice rink|stargazing|bike ride|run club|(night|farmers'?) market|outdoors?|block party|street (fest(ival)?|fair|party)|walk (and|&) talk|walking (tour|group|club)"
                 r"|(art|gallery|wine|beach|pack|ghost|nature|bird|history|night|moonlight|full moon|destination|neighborhood|community|guided) walk|ghost tour|(holiday|christmas|garden|zoo|wild) ?lights|lightscape)\b", re.I)
# Words that say it only together with the place: "Skating" at a pond, "Garden" in a park. In a club they are a band's name, in a studio what gets painted.
AIRY = re.compile(r"\b(lights?|zoo|garden|skating|skate|walk)\b", re.I)
SKY = re.compile(r"\b(zoo|gardens?|parks?|plaza|square|arboretum|farms?|beach|island|harbou?r|street|avenue|lawn|pond|ranch|estates?|conservatory|speedway|trail|pier|waterfront|downtown|cemetery|stadium|grounds|coffee roasters|"
                 r"nature (center|preserve)|amphitheat(er|re)|patio|rooftop|canopy|light show|station|village|hotel del coronado|terrace|green|outside|fiesta de reyes)\b", re.I)
NEVER_OUT = re.compile(r"\b(painting with|bottle & bottega|pinot'?s|board & brush|united skates|great skate|skate (zone|country|center|city|land|world)|skateland|skating (center|palace)|roller\w*)\b", re.I)
ROOFED = re.compile(r"\b(librar(y|ies)|branch|theat(er|re)s?|cinemas?|arena|studios?|auditorium|playhouse|opera|indoors?|tap ?room|beer hall|convention center|expo center|ballroom|museum|center for the arts)\b", re.I)
NOT_OUT = re.compile(r"\b(paint(ing)?|film|screening|movie|book club|open mic|(garden|seed)\w* (plan(s|ning)?|design|talk|club)|indoors?|winter market|winter farmers'? market|line dancing|exhibition)\b", re.I)
STARS = re.compile(r"\b(stargazing|run club|bike ride|fireworks|outdoors?|parade|ghost|walking tour|(nature|bird|history|full moon) walk)\b", re.I)
WEEKLY = re.compile(r"\b(weekly|every (mon|tues|wednes|thurs|fri|satur|sun)day|(mon|tues|wednes|thurs|fri|satur|sun)days|(monday|tuesday|wednesday|thursday) nights?)\b", re.I)
# A room of a house, and words that stand where the name of a house should.
ROOM = re.compile(r"\b(rooms?|stage|screen|galler(y|ies)|pavilion|plaza|lounge|patio|tap ?room|upstairs|downstairs|rooftop|terrace|lobby|studio|auditorium|floor|level|foyer|courtyard|classroom|library|cellar|basement|mezzanine|education center|back ?yard|(living|front|back) room|parlor|loft|garage)\b", re.I)
HERE = re.compile(r"in[- ]?(store|person)|place|venue|location|main|here|on ?site|(our|the) (store|shop|bar|club|venue|gallery|theat(er|re)|brewery|taproom|museum)", re.I)
CALLED = [[x.strip() for x in line.split(" | ")] for line in (Path(__file__).parent / "called.txt").read_text().splitlines() if line.count(" | ") == 3 and not line.startswith("#")]
FAR_OFF = re.compile(r"(?:[(,@|\u2013-]|\b(?:in|at)\b|\d{4})\s*(?P<town>[A-Z][\w .'\u2019-]{2,24}), ?(A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|P[AR]|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY]"
                     r"|Ala|Ariz|Calif|Colo|Conn|Fla|Ill|Ind|Mich|Minn|Neb|Nev|Okla|Tenn|Tex|Wis|Israel|Italy|France|Germany|Spain|Canada|England|UK|Japan|China|Korea|Australia|Mexico|Ireland|Scotland|Portugal|Austria|Switzerland|Netherlands|Belgium|Sweden|Norway|Denmark|Finland|Poland|Greece|Turkey|Brazil|Argentina)\b\.?\)?\s*$")
# A town where the house should be, as the calendars of universities write it: "Chapel Hill, N.C.", or before the house, "Denver, Colo., Magness Arena".
STATES = {y: x[:2] for x in (
    "AL,Ala,Alabama AK,Alaska AZ,Ariz,Arizona AR,Ark,Arkansas CA,Calif,California CO,Colo,Colorado CT,Conn,Connecticut DC DE,Del,Delaware FL,Fla,Florida GA,Ga,Georgia HI,Hawaii ID,Idaho IL,Ill,Illinois IN,Ind,Indiana IA,Iowa "
    "KS,Kan,Kans,Kansas KY,Ky,Kentucky LA,La,Louisiana ME,Maine MD,Md,Maryland MA,Mass,Massachusetts MI,Mich,Michigan MN,Minn,Minnesota MS,Miss,Mississippi MO,Mo,Missouri MT,Mont,Montana NE,Neb,Nebraska NV,Nev,Nevada NH,NewHampshire "
    "NJ,NewJersey NM,NewMexico NY,NewYork NC,NorthCarolina ND,NorthDakota OH,Ohio OK,Okla,Oklahoma OR,Ore,Oregon PA,Pa,Pennsylvania RI,RhodeIsland SC,SouthCarolina SD,SouthDakota TN,Tenn,Tennessee TX,Tex,Texas UT,Utah VT,Vt,Vermont "
    "VA,Va,Virginia WA,Wash,Washington WV,WVa,WestVirginia WI,Wis,Wisconsin WY,Wyo,Wyoming").split() for y in x.split(",")}
IN_TOWN = re.compile(r"(?P<town>[A-Z][\w .'\u2019-]{2,28}), (?P<state>(?:[A-Z][a-z.]* ?){1,2}|[A-Z]{2})\s*(?:[,/]\s*(?P<house>.+))?")
SPORT = re.compile(r"\b(basketball|hockey|football|tennis|gymnastics|volleyball|wrestling|swimming|soccer|baseball|softball|lacrosse|golf|track|rowing|squash|fencing)\b", re.I)
# What stands where the place should: a telephone number, a map's coordinates, an hour, an address on the web, the piece of a sentence.
VAIN = re.compile(r"\W*(\(?\d{3}\)?[-. ]+\d{3}[-. ]\d{4}|-?\d+\.\d{4,}\W+-?\d+\.\d{4,}|\d{1,2}(:\d\d)?\s*[ap]\.?m\.?|(https?:)?//.*|\([^()]*\)|in[- ]?(store|person)|full venue|location in rsvp|see .*\b(link|description|details|website)\b.*|the .*\bare)\W*", re.I)
# what begins by day and is still on in the evening belongs to the evening, however early it began: a street party from four in the morning to nine at night is something to go to at six.
# opening hours, the kitchen's specials and a day full of football look just the same, though, so the name has to say what one would go for. six hours of music are still music, and a party may go on all day
PLAYS_ON = re.compile(r"\b(live|djs?|karaoke|trivia|bingo|open mic|jazz|blues|bluegrass|trio|quartet|quintet|band|concerts?|comedy|comedians?|drag|burlesque|salsa|bachata|swing|danc(e|es|ing)|mahjong|games? night|show ?tunes|piano|acoustic|after dark|rave|techno|house music|disco|orchestra|symphony)\b", re.I)
ALL_DAY = re.compile(r"\b(part(y|ies)|bash|\w*fest|festival|rave|gala|day one|industry night|pop-?up|celebration|day ?club|marathon|hair of the dog)\b", re.I)
ITS_EVE = re.compile(r"\bnew year['\u2019]?s?['\u2019]? eve\b|\bnye\b", re.I)
BY_DAY = re.compile(r"\b(football|nfl|nba|nhl|bowl|game ?day|(watch|viewing) part(y|ies)|tacos?|food trucks?|brunch|tastings?|menu|hours|open 12|open calls?|class(es)?|workshops?|rehearsals?|kids?|children|famil(y|ies)|funday|afternoon|matinees?|lunch|terms|conditions|reservations?|registration|to be announced|auditions?|tours?|lessons?|camps?|sale|closed)\b", re.I)
OPEN_LATE = re.compile(r"\brink\b|\bflower show\b|^(gallery|arts|civic|community|museum|square|market) .*\bfirst fridays?\b|^museum .*\b(late hours|open late)\b|^garden .*\b(christmas|holiday|winter)\b", re.I)  # what stands in front is the kind of house: in a bar, the first Friday is a price
SHUT = re.compile(r"\b(library|city hall|recreation|community (center|room)|senior center|museum)\b", re.I)  # they stay dark on Christmas Day and on New Year's Day, whatever the calendar repeats
HOUSE = re.compile(r".*\b(church|cathedral|synagogue|temple|chapel|hall|theat(er|re)|cent(er|re)|auditorium|library|school|h\.s\.|museum|park|club|bar|cafe|brewery|arena|stadium|pavilion|lounge|tavern|saloon|winery|vineyards?)[^,]*, (?P<town>[^,]+)(, [A-Z]{2})?", re.I)
# What calendars write when nobody gave a name.
NAMELESS = re.compile(r"\W*((buy|get) )?(tickets?|rsvp|event details?|register( now)?|(more )?info(rmation)?|details|event|untitled( event)?|t\.?b\.?[ad]\.?|to be announced|test|new event|sold out|event (title|name)|\d+ events?|(full |monthly )?(events? )?calendar|(special event|holiday|regular|normal|extended) hours|terms (and|&) conditions|terms of (use|service)|privacy policy)\W*", re.I)
# Lines that stand beside events and tell about the house, the door, the kitchen or the page.
IN_HOUSE = re.compile(r"/((under)?graduate|student)-organizations?/|/alumni-association/|/engage/event/|/(school-of-)?law/event/|/office-for-multicultural", re.I)  # the pages of a university for its own students
SAYS = re.compile(r"\b(live (music|jazz|blues|bands?|djs?|piano|comedy)|(jazz|blues|comedy|dance|salsa|tango|karaoke|trivia|bingo|game|chess|poker|movie) (nights?|jams?|sessions?|brunch)|open[- ]mic|karaoke|trivia|bingo)\b(?!\s+(club|bar|lounge|hall|room|cafe|studio|house|theat))", re.I)  # "Live jazz" at the House of Jazz says what there is, not only where
DOES = re.compile(r"\b(chess|improv|comedy ?sportz|dinner theat(er|re)|(salsa|bachata|swing|tango|contra|square|folk|line|latin|country)[- ]danc(e|es|ing|ers)|(run|running|cycling|hiking|walking|writers?|knitting|astronomy) (club|group)|hash house harriers)\b", re.I)  # a chess club or a troupe whose evening bears its own name: that is what there is
HOLLOW = re.compile(r"\W*(" + "|".join(x for x in (Path(__file__).parent / "hollow.txt").read_text().splitlines() if x and x[0] != "#").replace("MONTH", MONTH).replace("DAY", "(mon|tues|wednes|thurs|fri|satur|sun)day") + r")\W*", re.I)
# Two teams on the screens of a bar are no evening of its own, unless the bar makes one of them.
TEAM = r"(bills|dolphins|patriots|jets|ravens|bengals|browns|steelers|texans|colts|jaguars|titans|broncos|chiefs|raiders|chargers|cowboys|giants|eagles|commanders|bears|lions|packers|vikings|falcons|panthers|saints|buccaneers|bucs|cardinals|rams|49ers|niners|seahawks|celtics|nets|knicks|76ers|sixers|raptors|bulls|cavaliers|cavs|pistons|pacers|bucks|hawks|hornets|heat|magic|wizards|nuggets|timberwolves|wolves|thunder|blazers|jazz|warriors|clippers|lakers|suns|kings|mavericks|mavs|rockets|grizzlies|pelicans|spurs|bruins|sabres|red wings|canadiens|senators|lightning|maple leafs|hurricanes|blue jackets|devils|islanders|rangers|flyers|penguins|capitals|blackhawks|avalanche|stars|wild|predators|blues|ducks|flames|oilers|sharks|kraken|canucks|golden knights|mammoth)"
GAME = re.compile(rf"\b(?!(jazz|blues|magic|stars|wild|kings) (at|@|vs?\.?) (the )?(jazz|blues|magic|stars|wild|kings)\b){TEAM} (vs?\.?|at|@) ([\w.]+ ){{0,2}}{TEAM}\b", re.I)
SCREENS = re.compile(r"\b(ufc|wwe|boxing|fight|watch|viewing|party|trivia|battle|dj|djs|tribute|night|trip|bus|wrestl\w*|roller|derby)\b", re.I)
FOOTBALL = re.compile(r"(?!.*\b(party|karaoke|eve|trivia|bingo|live|music|band)\b)(.*\b(mon|thurs|sun|satur)day night football\b.*|.*\((cbb|cfb|nba|nfl|nhl|mlb|mls|ncaa\w*)\)|(cfp|college football playoffs?):? ((quarter|semi)-?finals?|first round|(national )?championship).*)", re.I)
# "Thursday Jazz Nights" and "Karaoke Saturdays" say themselves on which day they are; a name such as "Black Sunday" does not.
DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
ACTS = r"(open|jam|live|music|jazz|blues|karaoke|trivia|quiz\w*|bingo|comedy|poker|games?|wine|tacos?|salsa|bachata|tango|swing|acoustic|djs?|happy|social|residency|football|dinner|dance|craft|movie)"
OF_A_DAY = re.compile(rf"^(the |weekly |every )?(?P<before>{'|'.join(DAYS)})s?( nights?| evenings?| afternoons?)? {ACTS}\b|\b({ACTS}|first|second|third|fourth|last|[1-5](st|nd|rd|th)) (?P<after>{'|'.join(DAYS)})s?\b", re.I)
# What a holiday is called, and from when to when it may be called that.
FEASTS = [(re.compile(p, re.I), a, b) for p, a, b in (
    (r"new year'?s eve|\bnye\b|(?<!lunar )(?<!chinese )(?<!old )\bnew year'?s? (fireworks|party|bash|ball|gala|countdown|toast)\b", (12, 29), (1, 3)), (r"christmas eve\b", (12, 23), (12, 25)), (r"christmas (day|dinner|brunch|buffet|morning)\b", (11, 20), (12, 27)),
    (r"\b(hallowe'?en|friendsgiving|thanksgiving)\b", (9, 1), (12, 1)), (r"\b(gal|val)entine'?s\b", (1, 25), (2, 20)), (r"\bst\.? (patrick|paddy)", (2, 25), (3, 25)),
    (r"\bkentucky derby\b", (4, 15), (5, 10)), (r"\bcinco de mayo\b", (4, 25), (5, 8)), (r"\b(4th|fourth) of july\b", (6, 25), (7, 6)), (r"\bfall equinox\b", (9, 1), (10, 5)), (r"\bsummer (networking|solstice|kick-?off)\b", (5, 15), (9, 25)))]
# Towns that are never around the corner, unless they are the one that is asked for.
NAMES = {p[0]: p[1] for p in PLACES}
AWAY = {bare(p[1]) for p in PLACES} | {bare(x) for x in "Berlin,London,Paris,Madrid,Barcelona,Rome,Milan,Vienna,Munich,Hamburg,Amsterdam,Brussels,Copenhagen,Stockholm,Oslo,Dublin,Edinburgh,Glasgow,Manchester,Tokyo,Osaka,Seoul,Hong Kong,Singapore,Sydney,Melbourne,Toronto,Montreal,Vancouver,Mexico City,Brooklyn,Orlando,Tampa,St. Louis,Kansas City,Minneapolis,Milwaukee,Cleveland,Cincinnati,Pittsburgh,Buffalo,New Orleans,Salt Lake City,Sacramento,Albuquerque,Boise,Honolulu,Raleigh,Richmond,Providence,Hartford,Omaha,Des Moines,Madison,Birmingham,Anchorage,Scottsdale,Aspen,Palm Beach,West Palm Beach,Santa Fe,Palm Springs,Fort Lauderdale,East Hampton,Southampton,Beaumont,Corpus Christi,Bossier City,Shreveport,Lubbock,Amarillo,Waco,Killeen,College Station,Laredo,McAllen,Tulsa,Baton Rouge,Mobile,Tallahassee,Chattanooga,Knoxville,Lexington,Dayton,Toledo,Grand Rapids".split(",")}
# monqui.com/event/2000s-rave/spanish-ballroom/tacoma-washington/, how one ticket program writes its addresses.
LINKED = re.compile(r"https?://[^/]+/(?:(?:locations?|venues?|city|cities)/)?(?P<town>[a-z_-]{4,24})/[^/?#]", re.I)
LISTED = re.compile(r"/events?/[^/]+/[^/]+/(?P<town>[a-z-]+?)-(alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new-(hampshire|jersey|mexico|york)|(north|south)-(carolina|dakota)|ohio|oklahoma|oregon|pennsylvania|rhode-island|tennessee|texas|utah|vermont|(west-)?virginia|washington|wisconsin|wyoming|district-of-columbia)/?$")
# "Chess Nights at Mission Cantina", from a calendar of many places that names none.
AT = re.compile(r"(?P<what>.{4,}?) (?:at|@) (?P<where>(?:[Tt]he )?[A-Z][\w'\u2019&.-]*(?: [\w'\u2019&.-]+){0,4})")
# Every town around every city, to know the branch in Plano from the one down the road.
TOWNS = {town for f in (Path(__file__).parent / "places").glob("*-towns.json") for town in json.loads(f.read_text())}
# Titles that do not say who plays. Where a night is full, those that do come first.
NOBODY = re.compile(r"((free|weekly|nightly|daily|weekend|friday|saturday|sunday) )?(live|local|resident) (music|bands?|entertainment|djs?|acoustic( music)?|musicians?|piano)( playing| nights?| (fri|satur|sun)days?)*"
                    r"|djs?( nights?)?|music|piano bar", re.I)
# Nights that are about being with other people come first: they are what this app is for.
TOGETHER = re.compile(r"\b(trivia|quiz|bingo|karaoke|open mic|jam session|board games?|game night|chess|mahjong|run club|social|meet-?up|mixer|book club|silent book|salsa|bachata|swing|contra|square dance|line danc\w+|tango|two[- ]step|lessons?|workshop|craft\w*|knit\w*|stitch\w*|paint\w*|pottery|cooking|tasting"
                      r"|language exchange|conversation|supper club|potluck|storytelling|story slam|poetry slam|sing-?along|community|dance party|speed friending|singles|walk|ride|hike)\b", re.I)
# In the names of bands and of their tours these words say nothing about how loud it gets.
BAND = re.compile(r"\b(tours?|lights?|zoo|gardens?|lanterns?|markets?|runs?|walks?|hikes?|rides?|gallery|museum|quartet)\b")
KIND = [("trivia", r"trivia|quiz|bingo"), ("karaoke", r"karaoke|sing-?along"), ("games", r"games?\b|chess|mahjong|poker|pinball|arcade|d&d|dungeons"), ("dance", r"salsa|bachata|swing|contra|line danc|tango|two[- ]step|square dance|ballroom|dance (class|lesson|social)"),
        ("making", r"workshop|class|craft|knit|stitch|paint|pottery|draw|cooking|candle|wreath|sew"), ("words", r"book|author|reading|poetry|writ|lecture|talk|discussion|conversation|storytelling|story slam"), ("club", r"\bdjs?\b|dance party|rave|night ?club|techno|house music|electronic|afterparty"),
        ("comedy", r"comedy|comedian|stand-?up|improv"), ("film", r"film|movie|cinema|screening"), ("sport", r" vs\.? |sports|basketball|hockey|wrestling|boxing|roller derby|run club|yoga|climb"), ("stage", r"theatre|theater|musical|play\b|ballet|opera|drag|burlesque|cabaret|circus|magic"),
        ("table", r"dinner|supper|tasting|wine|beer|whiskey|cocktail|brunch|food|pairing"), ("classical", r"symphony|orchestra|quartet|choir|chorus|recital|classical|chamber"), ("music", r"music|concert|band|live|jazz|blues|open mic|jam|singer|songwriter|acoustic|rock|folk|country|hip-?hop"), ("art", r"art|gallery|museum|exhibit"), ("seasonal", r"lights|skating|festival|market|parade|fair")]


def outdoors(name, venue):
    """Whether an evening is under the sky. A word in the title is not enough: it may be a band ("Pretty Lights"), a picture ("Misty Hike") or a rink with a roof."""
    if NOT_OUT.search(name) or NEVER_OUT.search(venue) or ROOFED.search(venue) and not STARS.search(name):
        return False
    return bool(OUT.search(name) or AIRY.search(name) and SKY.search(venue))


def kind_of(text):
    return next((k for k, p in KIND if re.search(p, text, re.I)), "other")


@lru_cache(None)
def towns():
    """Where the towns of the country lie, {name: [(state, lat, lon)]}, from a list and from the map around our cities."""
    out = {}
    for line in (Path(__file__).parent / "towns.txt").read_text().splitlines():
        if line[0] != "#":
            name, _, spots = line.partition("|")
            out[name] = [(x[:2], *map(float, x[2:].split(","))) for x in spots.split()]
    for p in PLACES:
        if (f := Path(__file__).parent / "places" / f"{p[0]}-towns.json").exists():
            for name, spot in json.loads(f.read_text()).items():
                out.setdefault(name, []).append((p[3], *spot))
    return out


def out_of_reach(town, place, state=""):
    """Whether a town lies too far from a city for an evening. One that nobody knows may be a part of the city."""
    miles = [apart(place[4], place[5], lat, lon) for s, lat, lon in towns().get(bare(town), ()) if not state or s == state]
    return bool(miles) and min(miles) > max(40, REACH.get(place[0], 16) / 1.609 * 1.35 + 3)


MAGIC = re.compile(r"(casual |weekly |competitive )?(modern|pioneer|standard|pauper|c?edh|commander|legacy|vintage|draft|booster draft|sealed)( draft| league| night| tournament| showdown| party)?", re.I)


def for_whom(label):
    """Whom one label of a library means: "young", "grown", or nothing. "Teens (Ages 12 to 18)", "Young Adult (12-18)" and "Toddlers: 18 to 36 months" name an 18, but no
    grown-ups; "Families (All Ages)" are children with their parents."""
    label = re.sub(r"\byoung adults?\b", "teens", label, flags=re.I) if not (span := _FROM_TO.search(label)) or int(span[2]) < 20 else label
    if re.search(r"\b(adult|senior|elder|everyone|anyone|public|community|general)|\ball ages\b(?!\))", label, re.I):
        return "grown"  # "Kids of all ages" is everybody
    if span:
        return "young" if int(span[2]) < 20 or re.search(r"\bmonths?\b", label, re.I) else "grown"
    if since := _FROM.search(label):
        return "grown" if int(since[1]) > 11 else "young" if YOUNG.search(label) else ""
    if _UP_TO.search(label):
        return "young"
    if YOUNG.search(label):
        return "young"
    return "grown" if re.search(r"\ball ages\b", label, re.I) else ""


def whom(who):
    """What the labels of an audience mean, all of them together: {"young", "grown"} or a part of it."""
    return {for_whom(x) for x in re.split(r"[,;|](?![^(]*\))", who)} - {""}


def for_the_young(who):
    """Whether everybody a listing names as its audience is a child, a teenager or a family."""
    return whom(who) == {"young"}


def for_others(who):
    """Why a label of an audience leaves out nearly everybody, or nothing."""
    return "for children" if for_the_young(who) else "for members of the house" if who and OURS.search(who) and not GROWN.search(who) else ""


def nameless(text):
    """Whether a title is no name at all."""
    text = text.strip().replace("\u2019", "'")
    return bool(NAMELESS.fullmatch(text) or HOLLOW.fullmatch(text))


def told_apart(text):
    return set(re.findall(r"[^\W_]+", re.sub(r"['\u2019]", "", text.lower()))) - {"the", "a", "an", "at", "in", "of", "and", "on", "location", "event", "events", "live", "from", "ca"}


def misdated(text, night, films=False):
    """Whether a title names a weekday or a holiday that this night is not."""
    named = set(re.findall("|".join(DAYS), text.lower()))
    if len(named) == 1 and (said := OF_A_DAY.search(text)) and (said["before"] or said["after"]).lower() != DAYS[night.weekday()]:
        return True
    today = night.month, night.day
    return not films and any(p.search(text) and not (a <= today <= b if a <= b else today >= a or today <= b) for p, a, b in FEASTS)


# The kitchen on wheels that a brewery names for the evening, unless something else goes on with it.
TRUCK = re.compile(r"""(?!.*(\b(class|classes|nights?|trivia|party|contest|festival|fest|pairing|tasting|workshop|live|music|bands?|dj|vinyl|set|crawl|brunch|bingo|tour|making|competition|cook-?off|challenge|show|eve|market|comedy|run|social|pop-?up
|takeover|supper|dinner|experience|celebration|benefit|fundraiser|boil|feast|feat|luau|anniversary|release|tuesdays?|wednesdays?|thursdays?|sneak|service|tequila|margaritas?|blues|muay|with|vs|babylon|and pretzel)\b|:|w/))
.*\b(food trucks?|street food|kitchen|grill|burgers?|tacos?|taqueria|arepas?|bbq|cheesesteaks?|sandwich(es)?|empanadas?|pizz(a|eria)|chowder|hot dogs|smokehouse|catering|birria|lumpia|pupusas?|tamales|mariscos)\b.*""".replace("\n", ""), re.I)


LATER = re.compile(rf"\s*\((?:starts|starting|begins|beginning|opens|returns|resumes)\b[^)]*?(?P<on>{MONTH}\s+\d{{1,2}})[^)]*\)?", re.I)
# Links that only pass a page on: the page itself stands inside them.
SHARES = re.compile(r"^https?://(www\.)?(linkedin\.com/share|facebook\.com/share|(twitter|x)\.com/(intent|share)|pinterest\.com/pin/create|t\.me/share|reddit\.com/submit|wa\.me|api\.whatsapp\.com|calendar\.google\.com/calendar/(render|event)|outlook\.\w+\.com)", re.I)


def shared(link):
    """The page that a link passes on, where the link is a button for telling others about it."""
    if not SHARES.match(link):
        return link
    held = re.search(r"https?://[^\s&\"'<>]+", unquote(link.split("?", 1)[-1]))
    return held[0] if held else link


def month_day(text, near):
    """"January 11", in the year that lies closest to a day."""
    month, day = text.split()
    number = next((i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1) if month.lower().startswith(m)), 0)
    try:
        return min((date(near.year + y, number, int(day)) for y in (-1, 0, 1)), key=lambda d: abs(d - near))
    except ValueError:
        return None


def called(key, link, name, where, was=None):
    """The name of an evening and its place as called.txt wants them, or None if it should not be there at all.
    was: name and place as this gave them before. Then only what has changed since is looked at, without the lines about a link and those that
    leave out all but a few: these few were allowed the first time, and their names may be shorter by now."""
    here = f"{key}/{link}"
    for site, says, better, house in CALLED:
        if site not in here or was and better == "-" and "(?!" in says:
            continue
        if says[:2] == "@ ":
            text = f"@ {where}" if not was or where != was[1] else None
            if text and len(where) > 32 and not re.fullmatch(says, text):
                text = f"@ {once(where, NAMES[key])}"  # most of these lines were written when a place was cut after 32 letters
        elif says[:2] == "/ ":
            text = f"/ {link}" if not was else None
        else:
            text = name if not was or name != was[0] else None
        if text is not None and (m := re.fullmatch(says, text)):
            if better == "-":
                return None
            new = name if better == "=" else m.expand(better)
            before = better.split("\\")[0]
            if before in ("", better) or not name.startswith(before.rstrip(" :")) or not re.fullmatch(says, new):  # or else it is so already: "Dance class: Salsa"
                name = new
            where = where if house == "=" else m.expand(house)
    return name, where


def slipped(e, kind):
    """"9am to 2am": nobody dances for seventeen hours, so this is nine at night. On the first of January some do, unless they call it a night."""
    h, long = e.start.hour + e.start.minute / 60, (e.end - e.start).total_seconds() / 3600 if e.end else 0
    if kind not in ("electronic", "club") or not 5 <= h <= 10.5 or not 15 <= long <= 22 or not (kind == "electronic" or ALL_DAY.search(e.title) or PLAYS_ON.search(e.title) or re.search(r"\bnight\b", e.title, re.I)):
        return False
    return (e.start.month, e.start.day) != (1, 1) or bool(re.search(r"\bnight\b", e.title, re.I))


def till_noon(e, source, h, long):
    """Clubs that dance until noon, and a last evening that somebody wrote a day too late: when it begins is what counts. Ten to twelve hours are a house that is open, and no event."""
    if h < 17 or not 12 < long <= 36 or source["kind"] in ("museum", "library", "games") or e.again and not source.get("dated") and not e.sure:
        return False
    return not re.search(r"\b(pass(es)?|package|overnight|sleep-?overs?|camp\w*|adoration|retreat|\d+[- ](weeks?|days?))\b", e.title, re.I) and not BY_DAY.search(e.title)


def goes_on(e, source, long):
    """Is this, begun by day, still something to go to in the evening? The name says so, or a list that names nothing but parties."""
    if source["kind"] == "electronic":
        return True
    if BY_DAY.search(e.title) or e.again and not source.get("dated") and not e.sure:
        return False  # the week of a bar as somebody wrote it down: "3 to 7" stands beside the trivia, and means the happy hour
    if (e.start.month, e.start.day) == (12, 31) and ITS_EVE.search(e.title) and e.start.hour + long > 24:
        return True
    return bool(ALL_DAY.search(e.title) or long <= 6 and (PLAYS_ON.search(e.title) or re.search(r"\d ?[ap]m\b", e.title, re.I)))


def sift(e, place, source, first, nights, why):
    """One event as (row, how good a find, what kind), or None. source: name, kind, lat, lon, whether many places share it, and the towns around."""
    key, city = place[0], place[1]
    told = f"{e.title} {e.kinds}"
    if slipped(e, source["kind"]):
        e = replace(e, start=e.start + timedelta(hours=12))
    day, h = (e.start.date() - first).days, e.start.hour + e.start.minute / 60
    if h < 4:
        h, day = h + 24, day - 1

    def no(reason):
        why[reason] += 1

    def elsewhere(gone):  # "Haifa, Israel" is; "Comic Oasis, NV" is no town at all, but a shop in our own state
        town, state = bare(gone["town"]), STATES.get(gone[2], gone[2])
        if town in source["towns"] or bare(city) in town:
            return False
        return out_of_reach(town, place, state) if any(s == state for s, *_ in towns().get(town, ())) else state != place[3]

    if not 0 <= day < nights:
        return no("another night")
    e = replace(e, url=shared(unescape(e.url) if "&amp;" in e.url else e.url))
    if later := LATER.search(e.venue):  # "Keybar (Starts on January 11!)"
        if (on := month_day(later["on"], e.start.date())) and e.start.date() < on:
            return no("another night")
        e = replace(e, venue=e.venue[:later.start()])
    if not (right := called(key, e.url, e.title, e.venue)):
        return no("left out by hand")
    given = right[1] != e.venue  # called.txt says where it is
    e = replace(e, title=right[0], venue=right[1])
    if VAIN.fullmatch(e.venue):
        e = replace(e, venue="")
    only = IN_TOWN.fullmatch(e.venue)
    state = only and STATES.get(re.sub(r"\W", "", only["state"]))
    if state and bare(only["town"]) in towns():
        if out_of_reach(only["town"], place, state):
            return no("too far away")  # the team plays away
        e = replace(e, title=e.title.removesuffix(e.venue).rstrip(" ,@|\u2013-") or e.title, venue=only["house"] or (city if source["kind"] == "university" else ""))
    if source["kind"] == "university":
        if IN_HOUSE.search(e.url) or re.search(r"\bDSAS\b", e.kinds):  # how Santa Cruz marks what its student affairs do for students
            return no("for those who study there")
        if SPORT.search(e.title) and bare(e.venue) in towns() and bare(e.venue) != bare(city) and out_of_reach(e.venue, place):
            return no("too far away")
        if bare(e.title) in AWAY - {bare(city)}:
            return no("too far away")  # those who once studied here meet in Seattle
        if bare(e.venue) == bare(city):
            if re.search(r"\bat [A-Z]", e.title) or SPORT.search(e.title) and not re.search(r"\bvs?\b", e.title):
                return no("no place")  # in another hall of the city, and nobody says which
            e = replace(e, venue=source["name"])
    if len(e.title) < 3 or NO.search(e.title) or BLUSH.search(e.title) or DULL.search(e.title) or DULL.search(re.sub(r"[-_+]|%20", " ", e.url.split("?")[0].rstrip("/").rsplit("/", 1)[-1])):  # its address often says more than a name cut short
        return no("not an evening out")
    if not e.sure and nameless(e.title):
        return no("no name")
    if source["kind"] in ("bar", "restaurant") and re.search(r"\bvs?\b.*\b(pwhl|w?nba|nfl|nhl|mlb|mls|ncaa\w?|epl|premier league|la liga)$|\bcollege (hoops|football|basketball)\b|^(monday|thursday|sunday)( night)? football$", e.title, re.I) and not SCREENS.search(e.title):
        return no("a game on the screens of a bar")
    if "games" in source and (GAME.search(e.title) or source["games"] > 2 and re.search(r"\bvs?\b", e.title)) and not SCREENS.search(e.title):
        return no("a game on the screens of a bar")
    if FOOTBALL.fullmatch(e.title):
        return no("a game on the screens of a bar")
    if any(w in told.lower() for w in SOLD):
        return no("smuggled in")  # small sites get broken into, and then sell pills and casinos between their concerts
    squeezed, door, inside = (re.sub(r"[\W_]", "", x.lower()) for x in (e.title, "".join(e.url.split("/")[2:3]), e.venue))
    if not e.sure and len(squeezed) > 8 and squeezed in door and len(inside) > 3 and inside not in door and not HERE.fullmatch(e.venue.strip()) and source["kind"] != "mics":
        e = replace(e, title=e.venue, venue=e.title)  # "Palladium Times Square" at "Belinda Carlisle"
    said = told_apart(e.title)
    if re.search(r"happy hours?", e.title, re.I):  # "Friday Happy Hour" is no more than that; "Drag Queen Happy Hour" is
        said = said - {"happy", "hour", "hours", "daily", "weekday", "weekdays", "weekend", "mon", "tue", "tues", "wed", "thu", "thur", "thurs", "fri", "sat", "sun", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
    if not e.sure and said <= told_apart(f"{city} {source['name'] if not source['many'] else ''} {e.venue if not source['many'] else ''}") and not (SAYS.search(e.title) or source.get("dated") and DOES.search(e.title)) or bare(e.title) in source["towns"]:
        return no("only says where")
    squeezed, house = (re.sub(r"[\W_]", "", x.lower()) for x in (e.title, f"{source['name']}{city}"))
    if not (e.sure or source["many"]) and len(squeezed) > 4 and not (SAYS.fullmatch(e.title.strip()) or source.get("dated") and DOES.search(e.title)) and (squeezed in house or said & told_apart(source["name"]) and squeezed in re.sub(r"[\W_]", "", "".join(e.url.lower().split("/")[2:3]))):
        return no("only says where")  # "Vibrato Grill Jazz" at vibratogrilljazz.com
    if (spot := HOUSE.fullmatch(e.title.strip())) and (bare(spot["town"]) in source["towns"] or bare(spot["town"]) == bare(city)):
        return no("only says where")  # "Valley Presbyterian Church, Green Valley"
    if source["kind"] in ("bar", "brewery", "winery") and TRUCK.fullmatch(e.title):
        return no("something to eat")  # "Tacos By The Bay" stands in front of the brewery tonight
    if re.match(r"\W*(\d{1,2}:\d\d\W*)?(only )?\$\s?\d", e.title):
        return no("something to eat")  # "$4.50 Slice + Soda", "8:30 - $165 - 7-course"
    if re.search(r"\b\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b", e.title):
        return no("a telephone number")
    if re.search(r"\bsold[ -]?out\b", e.title, re.I):
        return no("sold out")
    if re.match(r"\W*(full|wait ?list( only)?)\s*[:|\u2013-]", e.title, re.I):
        return no("sold out")
    if misdated(e.title, first + timedelta(days=day), source["kind"] == "cinema"):
        return no("a title for another day")
    if (e.start.hour, e.start.minute) in ((0, 0), (23, 59)) and not re.search("midnight", e.title, re.I):
        return no("no hour")  # midnight is what calendars write when nobody gave one
    if e.start.minute == 1:
        e = replace(e, start=e.start - timedelta(minutes=1))  # 9:01, so that the calendar does not sort it before what ends at nine
    if e.start.minute % 5 and e.start.minute != 59:
        return no("no hour")  # "7:13": the length of a video, the hour a page was written, a song on the radio
    if FAR.search(told) or FAR.search(e.venue) or NOWHERE.search(e.venue) or bare(e.venue) == "online":
        return no("nowhere to go")
    if MADE_FOR.search(e.title) or source["kind"] == "library" and FAMILY.search(e.title) and "grown" not in whom(e.who) or THEIRS.search(re.sub(r"^https?://[^/]*", "", e.url)):
        return no("for children")
    if re.search(r"\b(children|teens|youth|toddlers|preschool|family programs?|storytime)\b", e.kinds, re.I) and not GROWN.search(e.kinds):
        return no("for children")
    if others := for_others(e.who):
        return no(others)
    if not e.url.startswith("http"):
        return no("no page of its own")
    if source["many"] and not (e.venue or e.beside) and (both := AT.fullmatch(e.title)):
        e = replace(e, title=both["what"], venue=both["where"])
    if source["many"] and not (e.venue or e.beside):
        return no("no place")  # a city says "trivia every Tuesday", but not where
    lat, lon, town = *((e.lat, e.lon) if e.lat and e.lon else (source["lat"], source["lon"])), e.town
    if source["kind"] == "state" and not town:  # "Mission Trails, San Diego, CA"
        town = next((x for x in re.split(r"[,|]", f"{e.venue},{e.beside}")[1:] if bare(x) in source["towns"] or bare(x) == bare(city)), "")
    if not (e.lat and e.lon) and source["many"] and source["towns"] and bare(town or city) != bare(city):
        lat, lon = source["towns"].get(bare(town), (0, 0))  # a town the map does not show around here is out of reach
    if source["kind"] in ("electronic", "state") and not town and not (e.lat and e.lon):
        return no("no town")
    if town and not (e.lat and e.lon) and not source["many"] and bare(town) not in source["towns"] and bare(town) not in bare(f"{city} {source['name']}") and out_of_reach(town, place):
        return no("too far away")  # some go from town to town: painters, brewers with a second house, an orchestra
    if bare(e.venue) in AWAY - {bare(city)} or bare(e.town) in AWAY - {bare(city)} and not (e.lat and e.lon) and bare(e.town) not in source["towns"]:
        return no("too far away")  # a gallery's other houses, a singer's other towns
    if (gone := FAR_OFF.search(e.title)) and elsewhere(gone):
        return no("too far away")  # "On the Verge, Dec 26, 2026, Haifa, Israel"
    if (gone := FAR_OFF.search("@ " + re.sub(r"\s+[ECMP][SD]?T$", "", e.venue))) and elsewhere(gone):
        return no("too far away")  # "Boca Raton, FL EST"
    if (gone := re.search(r"[@|\u2013-]\s+([A-Z][\w .'\u2019-]{2,24})$", e.title)) and bare(gone[1]) in AWAY - {bare(city)} and bare(gone[1]) not in source["towns"]:
        return no("too far away")  # "80's Night @ Beaumont", at a bar that has houses in five towns
    if (gone := LINKED.match(e.url)) and bare(gone["town"]) in AWAY - {bare(city)} and bare(gone["town"]) not in source["towns"]:
        return no("too far away")  # "/brussels/whats-on/...", on the page of a hotel in Los Angeles
    if (gone := LISTED.search(e.url)) and bare(gone["town"]) not in source["towns"] and bare(city) not in bare(gone["town"]):
        return no("too far away")
    if re.search(r"\bNYC\b", e.venue) and city != "New York":
        return no("too far away")
    if not source["many"] and told_apart(source["name"]) & told_apart(e.venue):  # "Mic Drop Comedy Plano", on the page of the one in San Diego
        last = [bare(" ".join(e.venue.split()[-n:])) for n in (1, 2, 3)]
        if any(x in TOWNS | AWAY for x in last) and not any(x in source["towns"] or x == bare(city) or x in bare(source["name"]) for x in last) and bare(e.venue) != bare(source["name"]):
            return no("too far away")
    miles = apart(place[4], place[5], lat, lon)
    if miles > EDGE.get(key, REACH.get(key, 16) / 1.609 * 1.35 + 3):
        return no("too far away")
    if lat > NORTH.get(key, 90):
        return no("in the next place's list")
    if e.touched and e.again and e.touched < f"{first.year - 2}-{first.month:02d}":
        return no("nobody has touched it in two years")
    if e.again and not source["many"] and re.search(r"\bfest(a|ival)?\b", source["name"], re.I):
        return no("the week of a festival")
    if (old := re.search(r"^(20\d\d)(?= [a-z])|\b(?:eve|nye|years?|party|celebration|festival|fest|season|christmas|carnival|gala|edition) (20\d\d)$|(?:^|\d)(?:st|nd|rd|th),? (20\d\d)\b", e.title, re.I)) and int(old[1] or old[2] or old[3]) < e.start.year - (e.start.month == 1):
        return no("of a year gone by")
    if (e.start.month, e.start.day) in ((12, 31), (1, 1)) and re.search(rf"\b(ring(ing)?|fire|kick|start|bring(ing)?|toast(ing)?|welcom(e|ing)|hello|cheers|countdown|hop|step|dance|into|closing|goodbye|celebrating)\W+([\w']+\W+){{0,3}}{e.start.year - (e.start.month == 1)}\b", e.title, re.I) and not re.search(r"\b(goodbye|good bye|bye|farewell|last|closing|end of|out)\b", e.title, re.I):
        return no("of a year gone by")  # "Fire up 2026", on the last evening of 2026
    if re.search(r"(?<!since )(?<!class of )(?<!est )(?<!est\. )(?<!from )\b20(1\d|2\d)\b(?!\s*(-|\u2013|to|&)\s*\d)", e.title) and max(int(y) for y in re.findall(r"\b20\d\d\b", e.title)) < e.start.year - (e.start.month < 7) and source["kind"] not in ("cinema", "books", "museum"):
        return no("of a year gone by")
    if h >= 17 and re.search(r"\b(brunch|lunchtime|lunch(es)? (special|menu|buffet|break|concert|jam|music|series|hour)|breakfast(?! (club|at tiffany))|midday)|^lunch\b", e.title, re.I) and not re.search(r"\b(night|dinner|evening|late|after|nye|eve)\b", e.title, re.I):
        return no("a meal of the day at night")  # ten in the morning, read as ten at night
    if h >= 21 and re.search(r"\b(farmers|certified|flea)\W? ?(farmers\W? ?)?market\b|\bcertified farmers\b|\bswap meet\b", e.title, re.I):
        return no("a market of the day at night")
    holiday = (e.start.month, e.start.day) in ((12, 24), (12, 25), (12, 31), (1, 1))
    if e.again and (1, 3) < (e.start.month, e.start.day) < (11, 1) and re.search(r"christmas|holiday|santa\b|ugly sweater|new year|\bnye\b", told, re.I):
        return no("a holiday long over")
    if holiday and e.again and not re.search(r"christmas|holiday|new year|eve\b|nochebuena", told, re.I):
        return no("a repeating night on a holiday")
    if (e.start.month, e.start.day) in ((12, 25), (1, 1)) and (source["kind"] == "library" or SHUT.search(e.venue)) and not re.search(r"christmas|holiday|new year|lights", told, re.I):
        return no("closed on a holiday")

    long = (e.end - e.start).total_seconds() / 3600 if e.end and e.end > e.start else 0
    walk_in = re.search(r"\b(market|lights|lantern|festival|fair|skating|ice rink|exhibit\w*|open studios?|art walk|happy hour|jam|carnival)\b", told, re.I)
    weekend = e.start.weekday() >= 5
    if h < (14 if weekend or holiday else 16.5):
        closes = h + long
        drop_in = (walk_in or e.sure or OPEN_LATE.search(f"{source['kind']} {told}")) and 3 <= long <= 14 and closes <= 23.99
        if closes < 19 or not (drop_in or closes <= 28.5 and goes_on(e, source, long)):
            return no("over before the evening")
        until = clock(e.end) + (" AM" if closes >= 24 else "")
        start, h, end = (f"Open to {until}", 17.0, closes - 0.75) if drop_in or h < 14 else (f"{clock(e.start)} to {until}", h, closes - 0.75)
    else:
        start, end = clock(e.start), h + 0.75
        if h > 25.5:
            return no("deep in the night")
        if long > 10 and source["kind"] != "electronic" and not (h < 16.5 and long <= 16 and goes_on(e, source, long)) and not till_noon(e, source, h, long):
            return no("not an hour")
        if walk_in and long >= 2.5 and h + long < 27.5:
            start, end = f"{start} to {clock(e.end)}", h + long - 0.75
        elif h < 16.5 and 19 <= h + long <= 28.5 and goes_on(e, source, long):  # somebody may still come at seven
            start, end = f"{start} to {clock(e.end)}{' AM' if h + long > 24 else ''}", h + long - 0.75

    where = e.venue or source["many"] and e.beside or source["name"]
    if not (source["many"] or e.sure) and e.venue:
        if HERE.fullmatch(e.venue.strip()) or not re.search(r"[a-z]{2}", e.venue, re.I) or bare(e.venue) in ("nyc", "la", "sf", "dc", "philly", "vegas", bare(city)) or bare(e.venue) in source["towns"]:
            where = source["name"]
        elif not given and ROOM.search(e.venue) and source["kind"] not in ("community", "dance", "words", "books") and not told_apart(e.venue) & told_apart(source["name"]):
            initials = re.match(r"([A-Z]{2,3}) (?=((?:[A-Z]\w* ?){2,3})$)", e.venue)  # "OR Original Room"
            inside = e.venue[initials.end():] if initials and initials[1] == "".join(w[0] for w in initials[2].split()) else e.venue
            inside = re.sub(r"\s+-\s+no cover!?$", "", inside.split(",")[0], flags=re.I)
            if re.search(r"\w \w*librar(y|ies)$", inside, re.I) and not re.search(r"librar", source["name"], re.I):
                where = inside  # a festival that is a guest there
            elif len(inside) + len(source["name"]) < 47 and not re.fullmatch(r"(the )?(main |big )?(stage|room|floor|space)", inside, re.I) and not re.search(r"\bfloor\b.*\d", inside, re.I):
                where = f"{inside}, {source['name']}"  # nobody finds "Level 3" without its museum
            else:
                where = source["name"]
    name, venue = title(re.sub(r"[\u2190-\u2bff\ufe0f\u200b-\u200d\U0001f000-\U0001faff]+", " ", e.title).strip(), e.venue or where, city), room(where, city)
    shorter = title(name, venue, city)  # what was cut off may have hidden another end: "at Rialto Theatre 8pm doors"
    for house in dict.fromkeys((once(venue, city), source["name"] if source["name"] in venue else venue)):  # "at Sesamo", when the place is "SESAMO - Italian Restaurant Hell's Kitchen"
        shorter = title(shorter, house, city) if house != venue else shorter
    if " " in shorter and not name.lower().startswith(f"{shorter.lower()}-"):
        name = shorter
    if source["kind"] in ("games", "books") and MAGIC.fullmatch(name):
        name = f"Magic: {name}"  # a way to play Magic: The Gathering, which nobody else would guess
    if not (last := called(key, e.url, name, venue, right)):  # its lines were often written for names that are tidied already
        return no("left out by hand")
    if last != (name, venue):
        name, venue = title(*last, city), room(last[1], city)
    if len(name) < 3 or not venue or re.search(r"[^\x00-\u024f\u2010-\u2026]", name) or not e.sure and nameless(name):
        return no("no name or no place")
    if not e.sure and told_apart(name) - {"art", "arts", "events"} <= told_apart(venue) and not (SAYS.search(name) or source.get("dated") and DOES.search(name)):
        return no("only says where")
    if re.match(r"^\d+ .*\b(st|ave|blvd|rd|dr|street|avenue|road|broadway|[a-z]{2} \d{5})\b", venue, re.I) and not source["many"] and not re.search(r"\b(news|calendar|guide|events?|magazine|weekly)\b", source["name"], re.I):
        venue = room(source["name"], city)

    low = f"{name} {e.title} {e.kinds}".lower()
    heard = BAND.sub(" ", low) if source["kind"] in ("music", "club", "electronic", "tickets") else low
    usual = USUAL.get(source["kind"], 40)
    if source["kind"] == "tickets":
        usual = next((v for p, v in TICKETS if re.search(p, e.kinds, re.I)), 60)
        v = usual if usual > 80 else noise(heard, usual)
    else:
        v = noise(heard, usual)
        if source["kind"] in ("library", "books", "museum", "gallery") and v > 60:
            v = 45
        if source["kind"] == "dance" and v > 70:
            v = 66  # a dance party in a ballroom, not in a club
    loud = max(3, min(99, round(v) + 6 * e.big + zlib.crc32((name + venue).encode()) % 9 - 4))

    flags = ("W" if e.again or WEEKLY.search(e.title) else "") + ("O" if outdoors(name, venue) and source["kind"] not in ("music", "theater", "club", "cinema") and "karaoke" not in low else "")
    cost = price(e.cost) or (f"${e.cost}" if re.fullmatch(r"\d{1,3}", e.cost) and e.cost != "0" else "")

    good = 50.0
    good += 9 if TOGETHER.search(low) else 0
    good += {"club": 2, "music": 4, "bar": 5, "brewery": 5, "books": 3, "games": 4, "dance": 5, "tickets": 2, "electronic": 1, "civic": 1, "university": -5, "library": -3, "comedy": 2, "words": 4, "mics": 3}.get(source["kind"], 0)
    good += 5 if 18 <= h <= 21 else 1 if 17 <= h < 23 else -5 if h < 16.5 else -2
    good -= min(14, miles * 0.55)
    good += 3 if cost == "Free" else 1 if cost else 0
    good += 7 if e.big else 0
    good -= 3 if "W" in flags else 0
    good -= 4 if NOBODY.fullmatch(name) else 0
    row = [day, loud, start, name, venue, cost, flags, re.sub(r"^(https?://[^/:]+):(80|443)(?=/|$)", r"\1", e.url), round(h, 2), round(end, 2)]
    return row, good, "screen" if film(key, row, e.title) else kind_of(low if source["kind"] != "electronic" else "electronic dj")  # pick.join() leaves films out, once it has seen who else tells of them
