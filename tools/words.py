"""How listings are put into words: shorter titles and venues, what is left out, and how loud a night is likely to be.

Nothing is invented here: titles and venues are only shortened, and the loudness is an estimate from the kind of event and of room.
"""
import html
import re

NO = re.compile(r"""\b((bottle|dinner|lunch) service|lego|online|virtual|webinar|zoom|livestream|kids?|children'?s?|toddlers?|playgroup|story ?time|babies|family (event|day|fun|films?|movies?)|teens?|youth|senior center
|bible|worship|prayer|sermon|sunday school|discipleship|support group|friends of bill|\(aa\)|extended day|(animal|tiger|panda|bear|lion|elephant|giraffe|penguin|dolphin|walrus|orangutan|cheetah|shark|otter|sloth)s? (chat|feeding|encounter|talk)s?|wild encounter|group therapy for|therapy group|recovery|alcoholics|narcotics|aa meeting|grief|al-anon
|pitch|fundraising program|seminar|certification|cpr|training|bootcamp|job fair|career fair|blood drive|open house|orientation|tax|real estate|investor
|parking|shuttle|2[- ]for[- ]1|giveaway|vip (package|upgrade)|upgrade|add[- ]on|premium seating|club access|suite rental|gift card|season pass|deposit
|town ?hall|nlh|nl hold ?'?em|plo|no[- ]limit|cash game|lowest rate|cancell?ed|postponed|sold out|private event|closed|tryouts?|practice|rehearsal|class pack|staff meeting|wheelchair|strip club|male revue|acupuncture|playdate|speed dating for)\b""".replace("\n", ""), re.I)
# A listing without a real place cannot be walked into.
NOWHERE = re.compile(r"exact location|sign in to (download|view|see)|location (is|will|tb)|\b(tba|tbd|undisclosed|to be announced|register to)\b|^off-?site$|^(gowanus/park slope|olympia / south beach)$", re.I)
NEAR = "RESCHEDULED|NEW DATE|LAST CHANCE|JUST ADDED|TONIGHT|21\\+|18\\+|HOT(?=[!:])"
SMALL = {"and", "the", "of", "with", "for", "&", "a", "an", "in", "at", "to", "on", "by", "from", "w/", "feat", "ft", "featuring", "presents", "+", "-", "x", "or", "vs", "vs."}
KEEP = {"DJ", "DJS", "NYE", "NYC", "LGBTQ", "LGBTQ+", "R&B", "BYOB", "USA", "TV", "DC", "LA", "SF", "UFC", "NFL", "NBA", "NHL", "WWE", "MMA", "EDM", "II", "III", "IV", "BBQ", "MC", "OKC", "AI", "UK", "US", "ABBA", "AC/DC", "NOLA", "BPM", "ATL", "HQ", "IPA", "TBA", "VR", "3D", "2K", "BB", "BTS", "OZ"}


# "An Evening with David Ramirez" may be cut short, but not to "An Evening".
ALONE = re.compile(r"((an?|the|one|in|live|special|artist|author|very|holiday|intimate) )*(evening|night|afternoon|hour|conversation|person|launch event|concert|party|talk|event|dinner|tribute|session)", re.I)
VAGUE = re.compile(r"(\W|\b(mon|tues|wednes|thurs|fri|satur|sun)days?\b|\b(night|live|the|at|in|on|show|every)\b)*", re.I)
# "Book Launch: Homelands by Esther Kim" may lose its first words, but not the others.
KIND = re.compile(r"(\b(an?|the|our|in[- ]?person|live|free|special|double|new|official|annual|weekly|monthly|artist'?s?|author'?s?|book|album|record|film|movie|poetry|music|gallery|exhibition|cabaret|guest|opening|closing|launch|release"
                  r"|open|public|staged|panel|gallery|holiday|winter|and|&)\b\W*)*\b(launch(es)?|events?|music|talks?|signings?|readings?|receptions?|screenings?|workshops?|class(es)?|lectures?|conversations?|discussions?|in[- ]?person"
                  r"|room|sessions?|release|performances?|exhibitions?|concerts?|tours?|part(y|ies))( series)?( #?\d+)?", re.I)
AGES = re.compile(r"^\(?(18|19|21)\s?\+\)?[\s:|\u2013-]+(?=\S+ \S)|(?<=[\w)!?'\u2019])[\s,|:(\u2013\u2014-]+((all )?ages? )?(18|19|21)\s?(\+|(&|and) (up|over)\b)(\s(only|event|show))?[)\s]*$", re.I)  # "Emo Nite | 18+": nobody here is younger
MONTH = r"(jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?|sept?(ember)?|oct(ober)?|nov(ember)?|dec(ember)?)\b\.?"


def squash(text):
    text = html.unescape(html.unescape(text or ""))
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200b-\u200f\u2060\u00ae\u2122\u00a9~*_<>\"\u201c\u201d]", " ", text)
    return re.sub(r"\s+", " ", text.replace("\u2019", "'").replace("\u2018", "'")).strip(" -\u2013\u2014|:.,!\u2022\u00b7")


def calm(text):
    """SHOUTED TITLES become ordinary ones."""
    letters = [c for c in text if c.isalpha()]
    if len(letters) < 6 or sum(c.isupper() for c in letters) < 0.7 * len(letters):
        return text
    out = []
    for w in re.sub(r"\bw/(?=\w)", "w/ ", text).split(" "):
        bare = re.sub(r"[^\w&/+]", "", w).upper()
        small = w[:1].upper() + w[1:].lower()
        out.append("w/" if w.lower() == "w/" else w[:-1] + "s" if re.fullmatch(r"\W*\d\d+S", w) else w.upper() if bare in KEEP else re.sub(r"(?<=[:(])[a-z]", lambda m: m[0].upper(), small))
    return " ".join(out)


def title(text, venue, city, top=46):
    t = re.sub(r"\s+(?=[,;])", "", re.sub(r"\({2,}\s*([^()]+?)\s*\){2,}", r"\1", squash(text).replace("\\'", "'")))  # (((folkYEAH!)))
    t = re.sub(r"\b(?:[^\W\d_] ){3,}[^\W\d_]\b", lambda m: m[0].replace(" ", ""), t)  # "The S o u t h of F r a n c e"
    told = re.fullmatch(rf"{re.escape(squash(venue))}\s?(?::|\s[|\u2013-])\s+(\S.{{4,}})", t, re.I) if len(venue) > 3 else None
    t = told[1] if told and not VAGUE.fullmatch(told[1]) else t  # "The Chapel: Chuck Prophet" at The Chapel
    t = AGES.sub("", t)
    t = re.sub(r"^(mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+\d{1,2}(st|nd|rd|th)?\s+(?=[a-z\d]{3})|(?<=\w{3})\s+(poster|flyer|flier|[-\u2013|(\s]*\$\d+\)?)$", "", t, flags=re.I)
    t = re.sub(r"^(w/|feat\.|ft\.)\s*(?=\w)|(?<=\w)[\s,(|-]+\d{1,2}(:\d\d)?\s*[ap]\.?m?\.?\s*[-\u2013]\s*\d{1,2}(:\d\d)?\s*[ap]\.?m?\.?\)?$", "", t, flags=re.I)  # "w/ Megan Bernstein 7p-10p"
    t = re.sub(r"(?<=[\w)])[\s,|\u2013-]+\d{1,2}/\d{1,2}(/(20)?\d\d)?$|,? advance tickets.*$|(\s*:|\s+[\u2013-])\s*(on|at|in|with|and|of|the|for|by)$|\s+(has |have )?moved to\b.*$", "", t, flags=re.I)  # "Jack Nichols 1/16"
    t = re.sub(rf"^(0?[1-9]|1[0-2])/([12]\d|3[01]|0?[1-9])(/\d{{2,4}})?\s*[.:|\u2013-]\s*((s[\u00e1a]bado|domingo|viernes|jueves|mi[\u00e9e]rcoles|martes|lunes)\s*[:\u2013-]\s*)?(?=\D{{4}})|(?<=[\w!?).]{{2}})([\s(,|:\u2013\u2014-]+(mon|tues?|wed(nes)?|thu(rs)?|fri|sat(ur)?|sun)(day)?,?)?(\s*[(,|\u2013-]+\s*|\s+){MONTH} (\d{{1,2}}(st|nd|rd|th)?(,? 20\d\d)?|20\d\d)\)?$|^\d{{1,2}}\.\d{{1,2}}\.(20)?\d\d\s+(?=\w{{3}})", "", t, flags=re.I)  # "12/25. D\u00eda de Navidad"
    t = re.sub(rf"^\d{{1,2}} (mon|tue|wed|thu|fri|sat|sun)[a-z]* {MONTH}\s+(?=\w{{3}})|^{MONTH}\s+\d{{1,2}}(st|nd|rd|th)?\s*[:|\u2013\u2014-]\s*(?=[^\W\d]{{3}})", "", t, flags=re.I)  # "26 sat Dec Living Room"
    t = re.sub(r"^(#?special event:?|save the date( for)?( our)?:?|(learn|read) more about|go ?to page|link to|(exhibit(ion)?s? )?(now )?on view:?)\s+(?=\w{3})|(?<=\w{3})[\s,:|\u2013-]+(doors?( open)? (at\b|\d).*|\(?no cover( charge)?\)?|(first|last|second|early|late) seating|(?<=[|\u2013-] )(book|buy|get|reserve|rsvp)( now| here| tickets?| a table)?)$", "", t, flags=re.I)  # "Erik Martini Doors at & Show"
    t = re.sub(r"^special (event|engagement)\W+(?=\w{3})|(?<=\w{3})[\s:(\u2013-]+special (event|engagement)s?\)?$|(?<=\w{4})\s+(copy|next up)$", "", t, flags=re.I)  # "Tony Woods Special Event"
    t = re.sub(r"\bcertified (?=farmers\W? ?market)", "", t, flags=re.I)
    t, label = re.subn(r"^(view )?(more )?details (about|for)\s+(?=\w)", "", t, flags=re.I)
    t = re.sub(r"\s+on$", "", t) if label else t  # what a button says to those who cannot see it: "View more details about Sam Baker on"
    t = re.sub(rf"^(mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+{MONTH}\s+\d{{1,2}}(st|nd|rd|th)?(,? 20\d\d)?\s*[:|\u2013-]\s*(?=\w{{3}})|^view\s+(?!(from|of|to|in|on)\b)(?=\w{{3}})|^(mo|tu|we|th|fr|sa|su),\s*[\u2013-]\s*(?=\w{{3}})", "", t, flags=re.I)  # "Friday January 1: Chicago's Best Comedy Show"
    t = re.sub(r"(?<=\w{2})[\s,@|\u2013-]+(at\s+)?\d{2,5} ([NSEW]\.? )?[\w.]+ ([\w.]+ )?(st|ave|blvd|rd|dr|street|avenue|road|drive|boulevard|pkwy|parkway)\b\.?( [NS][EW]\b)?(,.*)?$"
               r"|\s*\(\d{1,2}(:\d\d?)?\s*[\u2013-]\s*\d{1,2}(:\d\d?)?[\])\s]*$|\s+\d{1,2}:?\d\d\s?[ap]m?$|(\s+(at|@))?\s+\d{1,2}\s?[ap]\.?m\.?$|(?<!\bthe)(?<!\bof)(?<!\bopen)(?<!\bclosed)\s+doors$|[\s?]+(book|buy|reserve|register|rsvp) now$", "", t, flags=re.I)  # "Kur Kur 740 Water St SW, Washington, DC"
    t = re.sub(r"^\d{1,2}(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(?=\w{3})|(\s*[\u00b7\u2022|\[(]\s*)+(to)?$|(?<=[a-z])(?-i:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day$", "", t, flags=re.I)  # "26decsat Ideas", "Jump Ensemble ["
    t = re.sub(r"^\d{1,2}(:\d\d\s?([ap]\.?m?\.?\b)?|\s?[ap]\.?m?\.?\b)\s*/?\s*[|:\u2013-]\s+(?=\S{3})", "", t, flags=re.I)  # "11:59 - New Year's Eve"
    t = re.sub(r"(?<=the new year with us)\b.+$|(?<=\w{3})\s+[\u2022\u00b7|]\s+([\w'&]+ ){0,3}(floor|rooftop|stage|room|patio|lounge|upstairs|downstairs)$", "", t, flags=re.I)
    t = re.sub(rf"^(mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+{MONTH}\s+\d{{1,2}}(st|nd|rd|th)?\s+(?=(?-i:[A-Z])\w{{2}})|[\s\u2013-]*\(\d+\s?h(rs?|ours?)?(\s?\d+\s?m(ins?)?)?\)$", "", t, flags=re.I)  # "Monday December 28th Philip Frobos", "Doo-Wah Riders - (2h 30m)"
    t = re.sub(r"^copy of\s+(?=\w{3})|(?<=\w{3})\s+(\(copy\)|facebook (page|event))$|[\s(\u2013-]*\bl[o0]w tickets?( alert)?\b[)\s:!]*", "", t, flags=re.I)
    t = re.sub(r"^(0?[1-9]|1[0-2])/([12]\d|3[01]|0?[1-9])(?<!9/11)(/\d{2,4})?\s+(?=(\d{1,2}(:\d\d)?\s*[ap]m\s+)?(?-i:[A-Z][a-z]{2})(?!ce\b))", "", t, flags=re.I)  # "1/20 Wine Dinner"
    t = re.sub(r"^(\(\d{1,2}/\d{1,2}(/\d{2,4})?\)\s*)?@?\s*\d{1,2}(:\d\d)?\s*[ap]\.?m\.?\s+(?=\w{3})|^00:00\s+", "", t, flags=re.I)  # "7:30PM Comedy Show"
    t = re.sub(r"^(pre-?registration:?|(we are |we're )?open\s*[\u2013-]|(live )?(band|event)s?:|rotating(?= \w+ \w)|book(?= new year)|(mon|tue|wed|thu|fri|sat|sun)[a-z]*\s?[\u2013-]\s?(mon|tue|wed|thu|fri|sat|sun)[a-z]*(?= \w+ \w))\s+(?=\w{2})"
               r"|(?<=[\w!])(\s*[.,!\u2013-]+\s*doors|[\s.,!\u2013-]+(brought to you by\b.*|\u00b7\s*\d+ for \$.*))$|(?<=ass|nce|rty|ial|son) @ (studio|room|suite|hall) \w{1,2}$", "", t, flags=re.I)
    for _ in range(2):  # what stands behind a name to say when it is
        t = re.sub(r"(?<=[\w)!?'\u2019])[\s,|:(\u2013\u2014-]+\d{1,2}(:\d\d)?\s*([ap]\.?m\.?)?\s*(-|\u2013|to)\s*\d{1,2}(:\d\d)?\s*[ap]\.?m\.?\s*\)?$", "", t, flags=re.I)
        t = re.sub(r"(?<=\w)[\s,|:(\u2013\u2014-]+(at\s+)?\d{1,2}(:\d\d\s*([ap]\.?m\.?)?|\s*[ap]\.?m\.?)\s*\)?$|(?<=\w{3})\s*[,|:(\u2013\u2014-]+\s*(on\s+)?(mon|tues?|wed(nes)?|thu(rs)?|fri|sat(ur)?|sun)(day)?s?\)?$", "", t, flags=re.I)
        t = re.sub(rf"(?<=[\w)!?'\u2019])[\s,|:(\u2013\u2014-]+((mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s*)?((0?[1-9]|1[0-2])/([12]\d|3[01]|0?[1-9])(/(20)?\d\d)?|{MONTH}\s+\d{{1,2}}(st|nd|rd|th)?(,? 20\d\d)?)\)?[\s,]*$", "", t, flags=re.I)
        t = re.sub(r"(?<=[\w)!?'\u2019])(?<![Yy]ou)[\s:,-]+([Ff]rom|[Aa]t|[Tt]o|[Tt]ill?|TILL?|[Uu]ntil|on|for|with|and|or|by|@ ?the|@)\W*$", "", t)  # "Wild Out Wednesday From", when the hours are gone
        t = re.sub(r"[\s,|:(@\u2013\u2014-]+12\s?(midnight|noon)$", "", t, flags=re.I)  # "Jolly Jazzers @ -12midnight on"
    t = re.sub(r"^(w/|feat\.|ft\.)\s*(?=\w)", "", t, flags=re.I)
    if t.startswith("\u00a1") and "!" not in t:
        t += "!"  # squash() took its second half
    top += 12 * bool(re.search(r" vs\.? ", t))
    t = re.sub(r"[\s\u2013-]*\(\W*(to|at|from|and)?\W*\)$|^NYC \| ", "", t)  # "Karaoke Night - ( to)", when the hours stood inside
    t = re.sub(rf"\s*\(\s*{re.escape(city)}[^)]*\)", "", t, flags=re.I)
    t = re.sub(rf"\s*{re.escape(city)}'s #1.*$", "", t, flags=re.I)
    t = re.sub(rf"^(({NEAR})\b[:!\s-]*)+(?=.{{6}})", "", t, flags=re.I)
    if len(t) > 26:
        t = re.sub(r"\s+(?=[,;])", "", re.sub(r"\s*[\[(][^\])]*[\])]?", " ", t)).strip() or t
    t = re.sub(r"(?<=\w\w[\w)])\s*[\[(][^\])]*$", "", t)  # "Gandahar (As part of Ani"
    rest = re.sub(rf"[\s,@|\u2013-]*\b(at|@|in|live at|live from)?\s*{re.escape(squash(venue))}.*$", "", t, flags=re.I)
    if rest != t and rest.lower().endswith(" of"):  # "The Best of [The Secret Group] Comedy Showcase"
        rest = t
    while rest != t and " " in rest and (rest.split(" ")[-1].lower() in SMALL | {"en"} or re.search(r"(?<!night) live$", rest, re.I) and re.match(r"\s+(at|from|in) the\b", t[len(rest):], re.I)) and not re.search(r"\b(drop|walk|dine|sit|sing|check|sleep)[ -]in$", rest, re.I):  # "Women Artists in the [David Geffen Galleries]"
        rest = rest.rsplit(" ", 1)[0]
    if not VAGUE.fullmatch(rest):
        t = rest if len(rest) > 5 and " " in rest or len(rest) > 7 or len(rest) > 2 and re.match(r"\s*[|@\u2013-]\s", t[len(rest):]) else t
    if len(t) > top:
        t = re.sub(r"^.{3,50}?\bpresents?\b:?\s+(?=.{8})", "", t, flags=re.I)
    t = re.sub(r"\s+(tickets|(ft|feat|featuring|w/)\.?|[-|] ages 1?[82][+1]?\+?)$", "", t, flags=re.I)
    for mark in (" | ", " \u2022 ", " \u00b7 ", " \u2014 ", " \u2013 ", " - ", " // ", " / ", ": "):
        if mark in t and len(t) > (26 if mark != ": " else top):
            left, right = t.split(mark, 1)
            if VAGUE.fullmatch(left) or KIND.fullmatch(left) or re.search(r"\bpresents?$", left, re.I):  # "KCRW presents - Trivia Night"
                t = right if len(t) > top and len(right) > 5 else t
            elif len(left) >= (5 if mark == " | " else 9):
                t = left
    away = rf"(?<!\bof)[\s,|-]+(in |at )?({re.escape(city)}|{re.escape(city)} [A-Z]{{2}})(,? [A-Z]{{2}})?(\s*20\d\d)?$"
    t = re.sub(away, "", t, flags=re.I) or t
    t = calm(re.sub(r"\s+", " ", re.sub(r"(?<=\w)(?<! the) details$", "", t, flags=re.I) if t.count(" ") > 2 else t)).strip(" -\u2013\u2014|:.,&\u00b7")
    t = re.sub(r"^[a-z][a-z ]+(?= vs\.? [A-Z])", lambda m: m[0].title(), t)  # "trail blazers vs. Boston Celtics"
    if len(t) > top:
        t = re.split(r"(?<=\w{4})[,.!] (?=(?:A|An|Join|Come|Enjoy|We|Our|With|Featuring) [a-z\d])", t)[0]  # "Free Improv Class, A 90-minute taste of our ..."
    if len(t) > top:
        cut = t[: top + 1].rsplit(" ", 1)[0].split(" ")
        for i, w in enumerate(cut):
            if i > 1 and w.lower() in ("featuring", "feat.", "ft.", "with", "w/", "presented", "hosted") and not ALONE.fullmatch(" ".join(cut[:i])):
                cut = cut[:i]
                break
        after = t[len(" ".join(cut)):].split()
        if len(cut) > 4 and after and re.match(r"[A-Z\d]", after[0]) and re.fullmatch(r"at|@|in|with|by|from|starring|hosted|the", cut[-2], re.I):
            cut = cut[:-1]  # "Salsa Saturdays at Las [Fuentes Restaurant]"
        while len(cut) > 1 and cut[-1].lower().strip(",.") in SMALL | {"starring", "hosted", "@"}:
            cut.pop()
        if t.count(", ") > 1 and any(w.endswith(",") for w in cut[1:]):  # of a list of names only whole ones
            while not cut[-1].endswith(","):
                cut.pop()
        t = re.sub(away, "", " ".join(cut), flags=re.I)
        t = re.sub(rf"\s+(in|at|of) {re.escape(city.split()[0])}$", "", t, flags=re.I)
    return t.strip(" -\u2013\u2014|:.,&@/\u00b7")


def once(place, city, label=""):
    """A place as the lists had it up to January 2027, when they cut every name after 32 letters, sometimes with a label in front. Phones, corrections and spots.txt may still know it by that one."""
    return room(place, city, 32 - len(label)) if len(place) > 32 - len(label) else place


LABEL = re.compile(r"^((the )?[Vv]enue|VENUE|[Ll]ocation|LOCATION|[Ww]here|WHERE|[Pp]lace|[Hh]eld at|[Hh]osted at|[Ii]n[- ][Pp]erson)( [Nn]ame)?\s*:\s*(?=\S{3})|^At\s+(?=(the )?[A-Z][\w'.]+ [A-Z])")  # "Venue: Highland Capital", "In-Person: The Frick Collection", "At Mingei International Museum"
LEGAL = re.compile(r",? (LLC|Llc|L\.L\.C\.?|PLLC|LLP)$|, (Inc|INC|Ltd)\.?$|(?<=\S{3}) (Inc|INC)\.?$")  # "Grey House Studio, LLC". A gallery is really called "Modernism Inc", so without a comma it takes two words in front


# What stands behind a name that is too long for one line: praise, a street, a floor, the town once more.
BEHIND = [re.compile(r"\s*(\s[-\u2013\u2014|]|:)\s+(an?|your|where|best|the best|home of|now|serving|restaurant|no cover|cocktails?)\b.*$|\s*::.*$|\s*\([^()]*,[^()]*\)$", re.I),  # "Dad's Place - A Chicago Gathering Spot"
          re.compile(r"(?<=\w{3}),\s+(?!and |the |of |at |in |on )[a-z]{4,}.*$"),  # "VERS, cocktails, snacks and events"
          re.compile(r",\s*(\d+(st|nd|rd|th) (floor|flr?|FL)\b|\d{2,5} [NSEW\d]|\d{2,5} [A-Z]\w+, |[A-Z][\w ]+ (St|Street|Ave|Avenue|Broadway) at\b|NYC$).*$"),  # "Elsie Rooftop, 1412 Broadway, NYC"
          re.compile(r"^In Store - (?=\S{4})")]
HOUSES = r"museum|librar|cent(er|re)\b|theat|school|church|club|hall\b|universit|college|institut|foundation|society|orchestra|opera|ballet|symphony|garden|zoo|hotel|brew|arena|stadium|conservatory|comedy|improv"


def bare(place):
    """The name without a label in front of it and without a company's legal ending."""
    place = LABEL.sub("", place)
    short = LEGAL.sub("", place)
    return short if "," in place or place.endswith(("LLC", "Llc")) or " " in short else place


def room(text, city, top=48):
    v = re.sub(r"^(sign|log) in to\b.*$|\((soft open|[^)]*21[^)]*)\)", "", re.sub(r"\S+@\S+\.\w+", " ", squash(text))).strip()
    v = re.sub(r"^(.{7,}?)\s+\1\b.*$", r"\1", bare(re.sub(r"^(AT|@|Live at)\s+(?=[A-Z])", "", v)))  # "AT The Funhouse", "El Coraz\u00f3n El Coraz\u00f3n Eastlake Ave"
    v = re.sub(r"\s*[-\u2013|,]\s*(1st|2nd|3rd|first|second|third|ground) floor$", "", v, flags=re.I) or v
    v = re.sub(rf"\s*[-,|(\u2013\u2014]\s*({re.escape(city)})(?! [^,]*({HOUSES})).*$", "", v, flags=re.I) or v  # but "Hamilton Building, Denver Art Museum"
    v = re.split(r" \| |\s*[\u00b7\u2022|,-]*\s*\bdoors\b\s*[:@\d]", v, flags=re.I)[0] or v  # "DC9 \u00b7 Doors: \u2022 Show"
    v = re.sub(rf"^(.{{4,}}?)[\s,]+{re.escape(city)}\s*,\s*[A-Z]{{2}}$|^(.{{4,}}?)\s+[-\u2013]\s+([A-Z][\w. ]+), [A-Z]{{2}}$", lambda m: m[1] or f"{m[2]}, {m[3]}", v)  # "Club Sur Seattle , WA", "The Light Horse - Alexandria, VA"
    v = re.sub(r"(?<=[\w'.!)]{3})[\s,\u00b7\u2013-]+\d{2,5} ([NSEW]\.? )?[\w'.]+( [\w'.]+){0,2} (st|ave|blvd|rd|dr|ln|pl|street|avenue|road|drive|boulevard|pkwy|parkway|way|lane|place|highway|hwy)\b.*$|(?<=\w{3}),\s*\d{2,5} [A-Z][a-z]+$", "", v, flags=re.I)  # "Cafe du Nord, 2174 Market St"
    if len(v) > 32:
        for end in BEHIND:
            v = short if len(short := end.sub("", v)) > 3 else v
    if len(v) > top:
        v = re.split(r"\s+[-|\u2013(]\s*|, ", v)[0]
    if len(v) > top:
        whole, town = v.split(" "), city.split(" ")
        cut = v[: top + 1].rsplit(" ", 1)[0].split(" ")
        for n in range(len(town) - 1, 0, -1):  # "Museum of Contemporary Art San"
            if len(cut) > n + 1 and cut[-n:] == town[:n] and whole[len(cut):][:len(town) - n] == town[n:]:
                cut = cut[:-n]
        while len(cut) > 1 and cut[-1].lower() in SMALL | {"de", "du", "des", "del", "en"}:
            cut.pop()
        if cut[-1] == "Performing" and whole[len(cut):][:1] == ["Arts"]:
            cut.append("Arts")
        v = " ".join(cut)
    v = re.sub(r"^(.{3,}), The$", r"The \1", v.strip(" -,|@"))
    return calm(v).strip(" -,|@").rstrip(" :;(&/")


def clock(d):
    h = (d.hour + 11) % 12 + 1
    return f"{h}:{d.minute:02d}"


def price(text, free=False):
    """What it costs, in the few words there is room for."""
    c = text or ""
    n = [float(x.replace(",", "")) for x in re.findall(r"\$\s?(\d[\d,]*(?:\.\d+)?)", c)]
    if free or re.match(r"\s*free\b", c, re.I) and not n:
        return "Free"
    n = [round(x) for x in n if x < 3000]
    if not n:
        return ""
    lo, hi = min(n), max(n)
    if hi == 0:
        return "" if re.match(r"\s*from\b", c, re.I) else "Free"
    if re.match(r"\s*from", c, re.I) and lo:
        return f"From ${lo}"
    return f"${lo}" if lo == hi else f"Free to ${hi}" if lo == 0 else f"${lo} to ${hi}"


QUIET = r"\b(chess|board games?|games? night|bridge club|book club|knit\w*|craft\w*|paint\w*|pottery|clay|mahjong|writ(e|ing)|drawing|candle|wreath|yoga|sound bath|kirtan|meditation|stargazing|gallery|museum|exhibit\w*)\b"
SOUNDS = [
    (QUIET, 12),
    (r"\b(dinner|supper|buffet|brunch|tuna|omakase|prix fixe|tasting|cooking|wine|whiskey|food tour|tour|class|workshop)\b", 28),
    (r"\b(dj|djs|dance party|rave|night ?club|afters|disco|reggaeton|perreo|techno|house music|edm|twerk|new year'?s eve party|nye party|nye bash|glow|foam)\b", 93),
    (r"\b(new year'?s eve|nye)\b", 80),
    (r"\b(burlesque|drag|punk|metal|emo|hardcore)\b", 82),
    (r"\b(symphony|orchestra|quartet|choir|chorus|choral|chamber|organ|candlelight|carols?|messiah|nutcracker|ballet|opera|recital|piano|acoustic|songwriters?)\b", 34),
    (r"\b(jazz|sextet|trio|swing|blues|soul|bluegrass|americana|big band)\b", 58),
    (r"\b(open mic|poetry|spoken word|storytelling)\b", 40),
    (r"\b(film|movie|cinema|screening|matinee|alamo drafthouse)\b|drafthouse$", 22),
    (r"\b(run club|run|hike|walk|ride)\b", 16),
    (r"\b(lights?|zoo|garden|lantern|skating|skate|market)\b", 20),
]


def noise(text, usual):
    """0 a quiet room, 100 the loudest dance floor: what the words say, or else what is usual for this kind of place."""
    return next((v for p, v in SOUNDS if re.search(p, text)), usual)
