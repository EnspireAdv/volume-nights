"""Decides what belongs in a night: something an adult could walk into this evening, near this city, with an hour and a place.

One event becomes one row, the way the app reads it: [night, loudness, hours, title, place, price, flags, link, starts, last moment worth going].
Beside each row stands how good a find it is, for nights that hold more than anyone could look through.
"""
import json
import re
import zlib
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

from words import MONTH, NO, NOWHERE, clock, noise, price, room, title

from places import PLACES

from .find import REACH, SOLD, apart, bare

# How loud a night usually is, by the kind of place that holds it.
USUAL = {"club": 88, "music": 66, "theater": 38, "arts": 30, "bar": 55, "brewery": 46, "winery": 30, "community": 26, "hall": 55, "library": 9, "cinema": 22, "museum": 16, "gallery": 14, "garden": 18, "games": 42,
         "dance": 60, "sport": 62, "books": 9, "market": 30, "cafe": 24, "restaurant": 34, "civic": 40, "university": 20, "comedy": 52, "electronic": 92, "words": 24, "state": 30, "mics": 48, "square": 42}
# How loud, by what Ticketmaster files it under.
TICKETS = [(r"metal|hard rock|punk", 92), (r"dance/electronic|electronic", 93), (r"hip-?hop|rap", 88), (r"latin|reggae", 80), (r"rock|pop|alternative", 80), (r"r&b|country", 72), (r"comedy", 52), (r"jazz", 56), (r"blues", 60), (r"folk", 48),
           (r"classical|opera|chamber", 34), (r"theatre|theater|magic|puppet|musical", 36), (r"ballet|dance", 38), (r"circus", 58), (r"basketball|hockey|football|soccer|wrestling|boxing|martial|motorsports|rodeo|lacrosse", 86), (r"music", 68), (r"sports", 66), (r"film", 22)]
# Not an evening out: errands, meetings, classes for credit, things for children.
DULL = re.compile(r"""\b((improv|sketch|stand-?up|acting|writing|comedy|clown\w*) \d01|story ?times?|baby|preschool|pre-k|tweens?|ages? \d\b|ages? 1[0-2]\b|homework|tutor(s|ing)?|citizenship|passports?|r[eé]sum[eé]s?|job (help|search|seekers?)|tech help|computer (basics|class|help|lab)|(basic|intro\w*) (to )?(computers?|excel|word)
|board (meeting|of)|sacrament meeting|(student|sunday|saturday|vigil|holy|christmas( eve| day)?|midnight|daily|spanish|latin|\d\s*[ap]m) mass|\d+ ?wks\b|administrative hearings?|intake|music theory|(city|county|town|student|faculty) (council|senate)|council meeting|commission|committee|public hearing|task force|work session|office hours?|info(rmation)? session|(dissertation|thesis|phd|doctoral|masters?|final) defense|colloquium|deadline|last day (to|of|for)
|registration (opens|closes|deadline|begins|ends)|add/drop|classes (begin|end|resume)|(semester|term|quarter) (begins|ends|starts)|spring break|winter break|(staff|faculty|employee|membership|members?|union|department|annual|business) meeting|(staff|faculty|professional) development|new hires?|onboarding|community meeting|review board|goal group|parents'? night out|coaches lessons
|donation drive|vaccin\w*|flu shots?|(flu|health|legal|tax|law|dental) clinics?|health (fair|screening)|medicare|food (pantry|distribution|bank)|legal aid|notary|warming (center|shelter)|test prep|(sat|act|ged|gre) (prep|class)|legos?|minecraft|pok[eé]mon league|((day|summer|winter|kids'?|art|sports)|&|and) camps?|class(es)? (&|and) camps?|summer reading
|closures?|holiday hours|office closed|will close|(be|is|are) closed|closed (for|on|at)|no events?|private|reserved|rental|hold for|placeholder|test event|untitled|gift (certificates?|cards?)|season tickets?|subscriptions?|voucher|will call|vip tickets?|bookmobile|meet (and|&) greet|early entry|fast ?lane|lounge access|table (reservations?|service)|bottle service|\d[- ]day pass(es)?|locker
|auditions?|auxiliary|\d+[- ]weeks? (series|course|program|workshops?|class\w*)|new session|session (starts|begins)|enroll\w*|orientation|bible study|prayer (meeting|group|service|circle)|aa meeting|al-?anon|narcotics anonymous|worship|sunday school|sermon|rosary|(choir|team|band|cast|orchestra|chorus) rehearsals?|stated meeting|lodge meeting|genealogy|(holy|catholic|latin|midnight|sunday|christmas) mass|vespers|(all night|eucharistic|perpetual) adoration|novena|eucharist|shabbat|torah|church service|communion|stations of the cross|caregivers?|dementia|alzheimer'?s|cancer|parkinson'?s|bereavement|12[- ]step|relapse|(support|recovery|grief|process|discussion) group|(dinner|meal|lunch) service|congregate meals?|soup kitchen|crisis|grief and loss|addiction|hiv|sti (screening|testing)s?|treatment|level (\d|i+|iv|v)|sobriety|weight watchers)\b""".replace("\n", ""), re.I)
YOUNG = re.compile(r"\b(kid|child|teen|youth|toddler|infant|preschool|tween|famil|baby|elementary|middle school|high school|grade)", re.I)
GROWN = re.compile(r"\b(adult|all ages|everyone|public|community|general|anyone|senior|21|18)", re.I)
OURS = re.compile(r"\b(student|faculty|staff|employee|undergrad|graduate|alumni|current)", re.I)
FAR = re.compile(r"\b(online|virtual|zoom|webinar|livestream|web ?ex|teams meeting|youtube|facebook live)\b", re.I)
OUT = re.compile(r"\b(lights|zoo|garden|hike|parade|fireworks|drive[- ]thru|ice rink|skating|stargazing|walk|bike ride|run club|night market|farmers'? market|outdoors?)\b", re.I)
WEEKLY = re.compile(r"\b(weekly|every (mon|tues|wednes|thurs|fri|satur|sun)day|(mon|tues|wednes|thurs|fri|satur|sun)days|(monday|tuesday|wednesday|thursday) nights?)\b", re.I)
# A room of a house, and words that stand where the name of a house should.
ROOM = re.compile(r"\b(rooms?|stage|screen|galler(y|ies)|pavilion|plaza|lounge|patio|tap ?room|upstairs|downstairs|rooftop|terrace|lobby|studio|auditorium|floor|level|foyer|courtyard|classroom|library|cellar|basement|mezzanine|education center|back ?yard|(living|front|back) room|parlor|loft|garage)\b", re.I)
HERE = re.compile(r"in[- ]?(store|person)|place|venue|location|main|here|on ?site|(our|the) (store|shop|bar|club|venue|gallery|theat(er|re)|brewery|taproom|museum)", re.I)
CALLED = [[x.strip() for x in line.split(" | ")] for line in (Path(__file__).parent / "called.txt").read_text().splitlines() if line.count(" | ") == 3 and not line.startswith("#")]
FAR_OFF = re.compile(r"(?:[(,@|\u2013-]|\b(?:in|at)\b|\d{4})\s*(?P<town>[A-Z][\w .'\u2019-]{2,24}), (A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|P[AR]|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY]"
                     r"|Israel|Italy|France|Germany|Spain|Canada|England|UK|Japan|China|Korea|Australia|Mexico|Ireland|Scotland|Portugal|Austria|Switzerland|Netherlands|Belgium|Sweden|Norway|Denmark|Finland|Poland|Greece|Turkey|Brazil|Argentina)\b\.?\)?\s*$")
SHUT = re.compile(r"\b(library|city hall|recreation|community (center|room)|senior center|museum)\b", re.I)  # they stay dark on Christmas Day and on New Year's Day, whatever the calendar repeats
HOUSE = re.compile(r".*\b(church|cathedral|synagogue|temple|chapel|hall|theat(er|re)|cent(er|re)|auditorium|library|school|h\.s\.|museum|park|club|bar|cafe|brewery|arena|stadium|pavilion|lounge|tavern|saloon|winery|vineyards?)[^,]*, (?P<town>[^,]+)(, [A-Z]{2})?", re.I)
# What calendars write when nobody gave a name.
NAMELESS = re.compile(r"\W*((buy|get) )?(tickets?|rsvp|event details?|register( now)?|(more )?info(rmation)?|details|event|untitled( event)?|t\.?b\.?[ad]\.?|to be announced|test|new event|sold out|event (title|name)|\d+ events?|(full |monthly )?(events? )?calendar|(special event|holiday|regular|normal|extended) hours|terms (and|&) conditions|terms of (use|service)|privacy policy)\W*", re.I)
# Lines that stand beside events and tell about the house, the door, the kitchen or the page.
HOLLOW = re.compile(rf"""\W*(@[\w.]+|here|book|reserve( (now|here))?|opening|experiences?|early show|late show|matin[e\u00e9]e|next show|other info(rmation)?|festive season|office 365|loyalty cards?|what is|later|(the )?(back ?yard|(living|main|front|back) room|upstairs|downstairs|rooftop|patio|terrace|main (stage|floor|space))( (at|in) .*)?|(?-i:[Tt]hrough( [a-z]\w*)+)|.*\b(restaurant|bar|kitchen|doors?|patio|venue|museum|lounge|club|house)( is| re-?)? ?(opens?|closes?)\b.*|enter( (site|here))?|this (class|event|workshop|series)\b.*|this show (is|starts|begins|runs)\b.*|this year\b.*|(we('| a)re )?open( (today|tonight|now|late|daily|every ?day))?|(see |view )?(the |our )?(full )?(class |show )?schedules?
|(spring|summer|fall|autumn|winter|{MONTH})( 20\d\d)? (class |show )?schedule|(monthly|weekly|nightly|daily)?( on)? ?(every|each) ((first|second|third|fourth|last|1st|2nd|3rd|4th|other) )?(mon|tues|wednes|thurs|fri|satur|sun)days?( night)?|{MONTH} \d{{1,2}}(st|nd|rd|th)?\b\W.*\d.*|(the )?(first|last|second|third|1st|2nd|3rd|early|late)? ?seatings?\b.*|\d+ ([\w-]+ )?(seats?|spots?|courses?)|\(gmt.*|\([^()]*\)
|(enjoy(?! (the silence|jazz\b|us\b))|featuring|walk-?ins?|call now|sit up front|coming soon|starting at|served|includes?)\b.*|our .*\bmenu\b.*|vip (table )?(reservations?|packages?|tables?)|(\d+|two|three|four|five|six|seven|eight|nine|ten|twelve|multi)[- ]course( (dinner|menu|meal|tasting))?|(?!without)[\w'\u2019 &-]+ reservations|table (service|reservations?)|bottle service\b.*|passed (appetizers|apps|hors)\b.*|merch( ?andise)?( (shop|store|table))?|what'?s (happening|on|new|up|going on|cooking)( (at|in|this) .*)?|(no|yes)\. .*|(learn more|hosted by)\b.*|(tickets?|pay|price|cost|admission|entry|suggested)\b.*\$\d.*|free (admission|entry)\b.*|.*\b(box office|seating (info|chart|map)|limited menu|taproom (is )?open|no class(es)?|sign[- ]?ups?)\b.*|([\w'&-]+ ){{0,3}}(events?|calendar|schedule) 20\d\d|[\d\s,.&/\u2013-]{{8,}}|.*\bview (photos?|gallery)|.*\b(ribs?|wings?|tacos?|burgers?|oysters?|lobster|steaks?|crab|fish|pasta|pizza|beer|wine|drinks?|food|lunch|dinner|brunch|margaritas?|martinis?|cocktails?|bottle|happy hour) specials?|(a|an|the ultimate|the perfect) (\w+ )?(dining|culinary|buffet) experience\b.*|.*\b(happy hours? every ?day|every ?day happy hours?|late[- ]night menu|join us|(begins?|starts?|ends?|opens?|closes?)( promptly)? (at|on) ((1[0-2]|[1-9])\b(?!\d)|join|noon|midnight|(mon|tues|wednes|thurs|fri|satur|sun)day|{MONTH})|first[- ]come)\b.*
|this (show|week)|packages?|this week (&|and\b|at\b|on\b).*|do\d{{3}}|days?|session|welcome|on view|(more|full) details\b.*|share this\b.*|registration( is)? open|free event|members only|\d+ (shows?|dates?|performances?|times?) available|(when|where|location):.*|let us (introduce|help|host|know|take|show|make|cook|cater)\b.*|there (are|is) (no|currently)\b.*|.*\b(in observance|\d+ per person|will meet|featured in|don'?t wait|(have|has) all (the )?tvs|come (unwind|relax))\b.*|we('| a)?re (closing|reopening)\b.*|we (offer|reopen|accept)\b.*|(service )?industry( (&|and) patrons?)? night|[\d:]+ is the\b.*|every ?day:.*|.*\bhours open|.*, so (don'?t|come|get)\b.*|(weekly )?(on )?((mon|tues|wednes|thurs|fri|satur|sun)days?( and )?)+( every week| weekly)?|call for (applications|entries|artists|submissions|art)
|individual events\b.*|this is some text\b.*|\[\w+\]|(ticketed|special) events?|featured (performers?|artists?|acts?)|official (web)?site|(other )?faqs?|next: .*|([\d:]+ )*table for \d+\b.*|next|view|previous|\W*google maps?|announcements?|(go |back |return )?to (the )?top|(read|see|view|show) (all\b.*|more(?! about)\b.*)|address|(listen|watch|stream) (on|now)\b.*|(weekly|monthly|daily), .*|((see|view|read) )?(the |our )?(refund |return |cancellation |ticket )?polic(y|ies)|\d{{1,2}} (mon|tue|wed|thu|fri|sat|sun)[a-z]*|see (&|and) do|discover( more)?|go ahead|know before you go|dress( code)?|website inputs|eventbrite
|time( (&|and) (location|place)|: to)?|upcoming (dates?|events?|shows?)|(executive|business|express|power) lunch|(lunch|dinner|brunch): .*|(lunch|dinner|brunch) reservations|(current )?(movie|film) schedule\b.*|ticket sales\b.*|creating memorable\b.*
|no (take-?out|outside (food|drinks?)|refunds?|cover|pets|smoking|reservations?)\b.*|no (public )?((class(es)?|jam|meetings?|trivia|karaoke|tours?|open mic)\b.*|(shows?|music)( (today|tonight|this|on)\b.*)?)|whether you\b.*|(?-i:[A-Z][\w.'-]+( [A-Z][\w.'-]+){{0,2}}, [A-Z]{{2}})|teams? \d+|(.* )?(power ?ball|mega ?millions)|.*\bclos(es|ing) (early|at)\b.*|beer garden events?
|(beginners?|intermediates?|advanced|adults?|juniors?|seniors?|open level)(( (&|and) |[ /])(beginners?|intermediates?|advanced|adults?|juniors?|seniors?|levels?))*( class(es)?)?|(reverse|late[- ]night|all[- ]day|extended) happy hour
|((view|see|download) )?((our|the|food|drinks?|full|pdf) )*menus?|({MONTH})[\W\d]*([ap]m)?[\W\d]*|20[23]\d|[\W\d]*\d[/:]\d\d[\W\d]*([ap]m)?|((mon|tues?|wed(nes)?|thu(rs)?|fri|sat(ur)?|sun)(day)?s?\b[\W\d]*((to|and|thru|at)\b[\W\d]*)?)+|general admission\b.*|(format|date): .*|open( to)?|.*\bwill be (open|closed)\b.*|no (free )?tasting\b.*|nothing( from)?|(building|business) hours( -.*)?|hours\b.*|tickets?\W*( for|rsvp|(and )?details|\(.*\))|(\d+ taprooms )?closing( @.*)?|(venue|parking|ticket|event) info(rmation)?|(not|no longer) available|copy (url|link)|((google|instagram|facebook|fb|its hours|web|home|events?) )?page
|for (assistance|questions|information|reservations)\b.*|reservations (are|is|may|can)\b.*|cost: .*|all (skill )?levels( are)? welcome|(\d|two|three)[- ]course ([\w']+ )?menu|(food|kitchen)\b[\W\d]*(bar\b[\W\d]*)?|(regular|full|limited) menu\b.*|(.* )?(reservations?|rsvp|tickets?) required|deadline\b.*|open call( for\b.*)?|class dates?\b.*|featured|arriv(ing|als?)|your (party|event)( (here|at\b.*))?
|(breakfast|brunch|lunch|dinner)( ?(&|and|,|/) ?(breakfast|brunch|lunch|dinner))+|[ecmp][sd]?t\b[\W\d]*((and|[ecmp][sd]?t)\b)?|.+ details|hello|(explore|discover|hear|learn|read) our (story|history)\b.*|request (a |an )?(preview|quote|tour|info\w*)|opens|show(ing|time)s?|on stage( in\b.*)?|now playing
|[\d\u00bc-\u00be ]+ to [\d\u00bc-\u00be ]+|(\w+\W+)?open (til|till|until)\b.*|give the gift\b.*|(.* )?seatings?( reserve)?|(the )?next ([\w']+ )?(class|session|course) (starts|begins)\b.*|.*\bpre-?orders?\b.*|.*[\w.]+@[\w-]+\.(com|net|org)\b.*|half off\b.*|education|programs?|united states|open\b.*\b(regular|normal|holiday) hours.*
|((christmas|new year'?s?)( (day|eve))?|gallery|studio|museum|tasting room|kitchen) hours\b.*|(christmas|new year'?s?)( (day|eve))?\W+(we('| a)re )?open\b.*|(we('| a)re )?open\b.*\b(christmas|new year'?s?|thanksgiving)( (day|eve))?|.*\b\d{{2,5}} ([NSEW]\.? )?[\w.]+ ([\w.]+ )?(st|ave|blvd|rd|dr|street|avenue|road|drive|boulevard|hwy|highway|pkwy|parkway)\b\.?( [NS][EW]\b)?(,.*)?)\W*""".replace("\n", ""), re.I)
# Two teams on the screens of a bar are no evening of its own, unless the bar makes one of them.
TEAM = r"(bills|dolphins|patriots|jets|ravens|bengals|browns|steelers|texans|colts|jaguars|titans|broncos|chiefs|raiders|chargers|cowboys|giants|eagles|commanders|bears|lions|packers|vikings|falcons|panthers|saints|buccaneers|bucs|cardinals|rams|49ers|niners|seahawks|celtics|nets|knicks|76ers|sixers|raptors|bulls|cavaliers|cavs|pistons|pacers|bucks|hawks|hornets|heat|magic|wizards|nuggets|timberwolves|wolves|thunder|blazers|jazz|warriors|clippers|lakers|suns|kings|mavericks|mavs|rockets|grizzlies|pelicans|spurs|bruins|sabres|red wings|canadiens|senators|lightning|maple leafs|hurricanes|blue jackets|devils|islanders|rangers|flyers|penguins|capitals|blackhawks|avalanche|stars|wild|predators|blues|ducks|flames|oilers|sharks|kraken|canucks|golden knights|mammoth)"
GAME = re.compile(rf"\b(?!(jazz|blues|magic|stars|wild|kings) (at|@|vs?\.?) (the )?(jazz|blues|magic|stars|wild|kings)\b){TEAM} (vs?\.?|at|@) ([\w.]+ ){{0,2}}{TEAM}\b", re.I)
SCREENS = re.compile(r"\b(ufc|wwe|boxing|fight|watch|viewing|party|trivia|battle|dj|djs|tribute|night|trip|bus|wrestl\w*|roller|derby)\b", re.I)
# "Thursday Jazz Nights" and "Karaoke Saturdays" say themselves on which day they are; a name such as "Black Sunday" does not.
DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
ACTS = r"(open|jam|live|music|jazz|blues|karaoke|trivia|quiz\w*|bingo|comedy|poker|games?|wine|tacos?|salsa|bachata|tango|swing|acoustic|djs?|happy|social|residency|football|dinner|dance|craft|movie)"
OF_A_DAY = re.compile(rf"^(the |weekly |every )?(?P<before>{'|'.join(DAYS)})s?( nights?| evenings?| afternoons?)? {ACTS}\b|\b({ACTS}|first|second|third|fourth|last|[1-5](st|nd|rd|th)) (?P<after>{'|'.join(DAYS)})s?\b", re.I)
# What a holiday is called, and from when to when it may be called that.
FEASTS = [(re.compile(p, re.I), a, b) for p, a, b in (
    (r"new year'?s eve|\bnye\b|(?<!lunar )(?<!chinese )(?<!old )\bnew year'?s? (fireworks|party|bash|ball|gala|countdown|toast)\b", (12, 29), (1, 3)), (r"christmas eve\b", (12, 23), (12, 25)), (r"christmas (day|dinner|brunch|buffet|morning)\b", (11, 20), (12, 27)),
    (r"\b(hallowe'?en|friendsgiving|thanksgiving)\b", (9, 1), (12, 1)), (r"\b(gal|val)entine'?s\b", (1, 25), (2, 20)), (r"\bst\.? (patrick|paddy)", (2, 25), (3, 25)))]
# Towns that are never around the corner, unless they are the one that is asked for.
AWAY = {bare(p[1]) for p in PLACES} | {bare(x) for x in "Berlin,London,Paris,Madrid,Barcelona,Rome,Milan,Vienna,Munich,Hamburg,Amsterdam,Brussels,Copenhagen,Stockholm,Oslo,Dublin,Edinburgh,Glasgow,Manchester,Tokyo,Osaka,Seoul,Hong Kong,Singapore,Sydney,Melbourne,Toronto,Montreal,Vancouver,Mexico City,Brooklyn,Orlando,Tampa,St. Louis,Kansas City,Minneapolis,Milwaukee,Cleveland,Cincinnati,Pittsburgh,Buffalo,New Orleans,Salt Lake City,Sacramento,Albuquerque,Boise,Honolulu,Raleigh,Richmond,Providence,Hartford,Omaha,Des Moines,Madison,Birmingham,Anchorage,Scottsdale,Aspen,Palm Beach,West Palm Beach,Santa Fe,Palm Springs,Fort Lauderdale,East Hampton,Southampton,Beaumont,Corpus Christi,Bossier City,Shreveport,Lubbock,Amarillo,Waco,Killeen,College Station,Laredo,McAllen,Tulsa,Baton Rouge,Mobile,Tallahassee,Chattanooga,Knoxville,Lexington,Dayton,Toledo,Grand Rapids".split(",")}
# "Chess Nights at Mission Cantina", from a calendar of many places that names none.
AT = re.compile(r"(?P<what>.{4,}?) (?:at|@) (?P<where>(?:[Tt]he )?[A-Z][\w'\u2019&.-]*(?: [\w'\u2019&.-]+){0,4})")
# Every town around every city, to know the branch in Plano from the one down the road.
TOWNS = {town for f in (Path(__file__).parent / "places").glob("*-towns.json") for town in json.loads(f.read_text())}
# Nights that are about being with other people come first: they are what this app is for.
TOGETHER = re.compile(r"\b(trivia|quiz|bingo|karaoke|open mic|jam session|board games?|game night|chess|mahjong|run club|social|meet-?up|mixer|book club|silent book|salsa|bachata|swing|contra|square dance|line danc\w+|tango|two[- ]step|lessons?|workshop|craft\w*|knit\w*|stitch\w*|paint\w*|pottery|cooking|tasting"
                      r"|language exchange|conversation|supper club|potluck|storytelling|story slam|poetry slam|sing-?along|community|dance party|speed friending|singles|walk|ride|hike)\b", re.I)
# In the names of bands and of their tours these words say nothing about how loud it gets.
BAND = re.compile(r"\b(tours?|lights?|zoo|gardens?|lanterns?|markets?|runs?|walks?|hikes?|rides?|gallery|museum|quartet)\b")
KIND = [("trivia", r"trivia|quiz|bingo"), ("karaoke", r"karaoke|sing-?along"), ("games", r"games?\b|chess|mahjong|poker|pinball|arcade|d&d|dungeons"), ("dance", r"salsa|bachata|swing|contra|line danc|tango|two[- ]step|square dance|ballroom|dance (class|lesson|social)"),
        ("making", r"workshop|class|craft|knit|stitch|paint|pottery|draw|cooking|candle|wreath|sew"), ("words", r"book|author|reading|poetry|writ|lecture|talk|discussion|conversation|storytelling|story slam"), ("club", r"\bdjs?\b|dance party|rave|night ?club|techno|house music|electronic|afterparty"),
        ("comedy", r"comedy|comedian|stand-?up|improv"), ("film", r"film|movie|cinema|screening"), ("sport", r" vs\.? |sports|basketball|hockey|wrestling|boxing|roller derby|run club|yoga|climb"), ("stage", r"theatre|theater|musical|play\b|ballet|opera|drag|burlesque|cabaret|circus|magic"),
        ("table", r"dinner|supper|tasting|wine|beer|whiskey|cocktail|brunch|food|pairing"), ("classical", r"symphony|orchestra|quartet|choir|chorus|recital|classical|chamber"), ("music", r"music|concert|band|live|jazz|blues|open mic|jam|singer|songwriter|acoustic|rock|folk|country|hip-?hop"), ("art", r"art|gallery|museum|exhibit"), ("seasonal", r"lights|skating|festival|market|parade|fair")]


def kind_of(text):
    return next((k for k, p in KIND if re.search(p, text, re.I)), "other")


def told_apart(text):
    return set(re.findall(r"[^\W_]+", re.sub(r"['\u2019]", "", text.lower()))) - {"the", "a", "an", "at", "in", "of", "and", "on", "location", "event", "events", "live", "from", "ca"}


def misdated(text, night, films=False):
    """Whether a title names a weekday or a holiday that this night is not."""
    named = set(re.findall("|".join(DAYS), text.lower()))
    if len(named) == 1 and (said := OF_A_DAY.search(text)) and (said["before"] or said["after"]).lower() != DAYS[night.weekday()]:
        return True
    today = night.month, night.day
    return not films and any(p.search(text) and not (a <= today <= b if a <= b else today >= a or today <= b) for p, a, b in FEASTS)


def sift(e, place, source, first, nights, why):
    """One event as (row, how good a find, what kind), or None. source: name, kind, lat, lon, whether many places share it, and the towns around."""
    key, city = place[0], place[1]
    told = f"{e.title} {e.kinds}"
    day, h = (e.start.date() - first).days, e.start.hour + e.start.minute / 60
    if h < 4:
        h, day = h + 24, day - 1

    def no(reason):
        why[reason] += 1

    if not 0 <= day < nights:
        return no("another night")
    for site, says, name, where in CALLED:
        if site in e.url and re.fullmatch(says, e.title):
            e = replace(e, title=e.title if name == "=" else name, venue=where)
    if len(e.title) < 3 or NO.search(e.title) or DULL.search(e.title) or DULL.search(re.sub(r"[-_+]|%20", " ", e.url.split("?")[0].rstrip("/").rsplit("/", 1)[-1])):  # its address often says more than a name cut short
        return no("not an evening out")
    if NAMELESS.fullmatch(e.title.strip()) or HOLLOW.fullmatch(e.title.strip()):
        return no("no name")
    if source["kind"] in ("bar", "restaurant") and re.search(r"\bvs?\b.*\b(pwhl|w?nba|nfl|nhl|mlb|mls|ncaa\w?|epl|premier league|la liga)$|\bcollege (hoops|football|basketball)\b|^(monday|thursday|sunday)( night)? football$", e.title, re.I) and not SCREENS.search(e.title):
        return no("a game on the screens of a bar")
    if "games" in source and (GAME.search(e.title) or source["games"] > 2 and re.search(r"\bvs?\b", e.title)) and not SCREENS.search(e.title):
        return no("a game on the screens of a bar")
    if any(w in told.lower() for w in SOLD):
        return no("smuggled in")  # small sites get broken into, and then sell pills and casinos between their concerts
    squeezed, door, inside = (re.sub(r"[\W_]", "", x.lower()) for x in (e.title, "".join(e.url.split("/")[2:3]), e.venue))
    if len(squeezed) > 8 and squeezed in door and len(inside) > 3 and inside not in door and not HERE.fullmatch(e.venue.strip()) and source["kind"] != "mics":
        e = replace(e, title=e.venue, venue=e.title)  # "Palladium Times Square" at "Belinda Carlisle"
    said = told_apart(e.title)
    if re.search(r"happy hours?", e.title, re.I):  # "Friday Happy Hour" is no more than that; "Drag Queen Happy Hour" is
        said = said - {"happy", "hour", "hours", "daily", "weekday", "weekend", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
    if said <= told_apart(f"{city} {source['name'] if not source['many'] else ''} {e.venue if not source['many'] else ''}") or bare(e.title) in source["towns"]:
        return no("only says where")
    squeezed, house = (re.sub(r"[\W_]", "", x.lower()) for x in (e.title, f"{source['name']}{city}"))
    if not source["many"] and len(squeezed) > 4 and (squeezed in house or said & told_apart(source["name"]) and squeezed in re.sub(r"[\W_]", "", "".join(e.url.lower().split("/")[2:3]))):
        return no("only says where")  # "Vibrato Grill Jazz" at vibratogrilljazz.com
    if (spot := HOUSE.fullmatch(e.title.strip())) and (bare(spot["town"]) in source["towns"] or bare(spot["town"]) == bare(city)):
        return no("only says where")  # "Valley Presbyterian Church, Green Valley"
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
    if FAR.search(told) or FAR.search(e.venue) or NOWHERE.search(e.venue):
        return no("nowhere to go")
    if YOUNG.search(e.who) and not GROWN.search(e.who) or re.search(r"\b(children|teens|youth|toddlers|preschool|family programs?|storytime)\b", e.kinds, re.I) and not GROWN.search(e.kinds):
        return no("for children")
    if e.who and OURS.search(e.who) and not GROWN.search(e.who):
        return no("for members of the house")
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
    if bare(e.venue) in AWAY - {bare(city)} or bare(e.town) in AWAY - {bare(city)} and not (e.lat and e.lon) and bare(e.town) not in source["towns"]:
        return no("too far away")  # a gallery's other houses, a singer's other towns
    if (gone := FAR_OFF.search(e.title)) and bare(gone["town"]) not in source["towns"] and bare(city) not in bare(gone["town"]):
        return no("too far away")  # "On the Verge, Dec 26, 2026, Haifa, Israel"
    if (gone := FAR_OFF.search("@ " + re.sub(r"\s+[ECMP][SD]?T$", "", e.venue))) and bare(gone["town"]) not in source["towns"] and bare(city) not in bare(gone["town"]):
        return no("too far away")  # "Boca Raton, FL EST"
    if (gone := re.search(r"[@|\u2013-]\s+([A-Z][\w .'\u2019-]{2,24})$", e.title)) and bare(gone[1]) in AWAY - {bare(city)} and bare(gone[1]) not in source["towns"]:
        return no("too far away")  # "80's Night @ Beaumont", at a bar that has houses in five towns
    if re.search(r"\bNYC\b", e.venue) and city != "New York":
        return no("too far away")
    if not source["many"] and told_apart(source["name"]) & told_apart(e.venue):  # "Mic Drop Comedy Plano", on the page of the one in San Diego
        last = [bare(" ".join(e.venue.split()[-n:])) for n in (1, 2, 3)]
        if any(x in TOWNS | AWAY for x in last) and not any(x in source["towns"] or x == bare(city) for x in last) and bare(e.venue) != bare(source["name"]):
            return no("too far away")
    miles = apart(place[4], place[5], lat, lon)
    if miles > REACH.get(key, 16) / 1.609 * 1.35 + 3:
        return no("too far away")
    if e.touched and e.again and e.touched < f"{first.year - 2}-{first.month:02d}":
        return no("nobody has touched it in two years")
    if e.again and not source["many"] and re.search(r"\bfest(a|ival)?\b", source["name"], re.I):
        return no("the week of a festival")
    if (old := re.search(r"^(20\d\d)(?= [a-z])|\b(?:eve|nye|years?|party|celebration|festival|fest|season|christmas|carnival|gala|edition) (20\d\d)$|(?:^|\d)(?:st|nd|rd|th),? (20\d\d)\b", e.title, re.I)) and int(old[1] or old[2] or old[3]) < e.start.year - (e.start.month == 1):
        return no("of a year gone by")
    if h >= 17 and re.search(r"\bbrunch\b", e.title, re.I) and not re.search(r"\b(night|dinner|evening|late|after|nye|eve)\b", e.title, re.I):
        return no("a brunch at night")  # ten in the morning, read as ten at night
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
        if not (walk_in and 3 <= long <= 14 and h + long >= 19):
            return no("over before the evening")
        opens, closes = 17, h + long
        start, h, end = f"Open to {clock(e.end)}", 17.0, closes - 0.75
        if not 17.5 <= closes <= 23.99:
            return no("over before the evening")
    else:
        start, end = clock(e.start), h + 0.75
        if h > 25.5:
            return no("deep in the night")
        if long > 10:
            return no("not an hour")
        if walk_in and long >= 2.5 and h + long < 27.5:
            start, end = f"{start} to {clock(e.end)}", h + long - 0.75

    where = e.venue or source["many"] and e.beside or source["name"]
    if not source["many"] and e.venue:
        if HERE.fullmatch(e.venue.strip()) or not re.search(r"[a-z]{2}", e.venue, re.I) or bare(e.venue) in ("nyc", "la", "sf", "dc", "philly", "vegas", bare(city)) or bare(e.venue) in source["towns"]:
            where = source["name"]
        elif ROOM.search(e.venue) and source["kind"] not in ("community", "dance", "words", "books") and not told_apart(e.venue) & told_apart(source["name"]):
            initials = re.match(r"([A-Z]{2,3}) (?=((?:[A-Z]\w* ?){2,3})$)", e.venue)  # "OR Original Room"
            inside = e.venue[initials.end():] if initials and initials[1] == "".join(w[0] for w in initials[2].split()) else e.venue
            inside = inside.split(",")[0]
            where = f"{inside}, {source['name']}" if len(inside) + len(source["name"]) < 31 and not re.fullmatch(r"(the )?(main |big )?(stage|room|floor|space)", inside, re.I) else source["name"]  # nobody finds "Level 3" without its museum
    name, venue = title(re.sub(r"[\u2190-\u2bff\ufe0f\u200b-\u200d\U0001f000-\U0001faff]+", " ", e.title).strip(), e.venue or where, city), room(where, city)
    if len(name) < 3 or not venue or re.search(r"[^\x00-\u024f\u2010-\u2026]", name) or NAMELESS.fullmatch(name) or HOLLOW.fullmatch(name):
        return no("no name or no place")
    if told_apart(name) <= told_apart(venue):
        return no("only says where")
    if re.match(r"^\d+ .*\b(st|ave|blvd|rd|dr|street|avenue|road)\b", venue, re.I) and not source["many"]:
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

    flags = ("W" if e.again or WEEKLY.search(e.title) else "") + ("O" if OUT.search(name) and source["kind"] not in ("music", "theater", "club", "cinema") and "karaoke" not in low else "")
    cost = price(e.cost) or (f"${e.cost}" if re.fullmatch(r"\d{1,3}", e.cost) and e.cost != "0" else "")

    good = 50.0
    good += 9 if TOGETHER.search(low) else 0
    good += {"club": 2, "music": 4, "bar": 5, "brewery": 5, "books": 3, "games": 4, "dance": 5, "tickets": 2, "electronic": 1, "civic": 1, "university": -5, "library": -3, "comedy": 2, "words": 4, "mics": 3}.get(source["kind"], 0)
    good += 5 if 18 <= h <= 21 else 1 if 17 <= h < 23 else -5 if h < 16.5 else -2
    good -= min(14, miles * 0.55)
    good += 3 if cost == "Free" else 1 if cost else 0
    good += 7 if e.big else 0
    good -= 3 if "W" in flags else 0
    return [day, loud, start, name, venue, cost, flags, re.sub(r"^(https?://[^/:]+):(80|443)(?=/|$)", r"\1", e.url), round(h, 2), round(end, 2)], good, kind_of(low if source["kind"] != "electronic" else "electronic dj")
