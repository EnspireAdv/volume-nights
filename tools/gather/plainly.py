"""Reads the events a page simply writes down, the way most bars, clubs and small theaters do: a day, an hour and a name.

Nothing is guessed. An event counts only when the page gives its day in a way that can be checked (with its year, or with the
right day of the week), an hour, and a name. A weekly night counts when the page says so in words: "Trivia every Tuesday at 7".
"""
import copy
import re
import urllib.parse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from functools import cache
from zoneinfo import ZoneInfo

import lxml.html

MONTH = {m: i // 2 + 1 for i, m in enumerate("jan january feb february mar march apr april may may jun june jul july aug august sep september oct october nov november dec december".split())} | {"sept": 9}
WEEK = {d: i // 3 for i, d in enumerate("mon monday mondays tue tuesday tuesdays wed wednesday wednesdays thu thursday thursdays fri friday fridays sat saturday saturdays sun sunday sundays".split())} | {"tues": 1, "weds": 2, "thur": 3, "thurs": 3}
_W = r"(?P<w>mon|tues?|weds?|thu(?:rs?)?|fri|sat(?=\b|u)|sun(?=\b|d))(?:day|nesday|rsday|urday| day(?![a-z])|nes day|rs day|ur day)?s?\b"
_M = r"(?P<m>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?"
_W2 = r"(?:[\s,.|(/\u00b7\u2022-]{1,4}" + _W.replace("P<w>", "P<w2>") + ")?"
DAYS = [re.compile(p, re.I) for p in (
    rf"(?:\b{_W}[\s,.|/@&:\u00b7\u2022\u2013\u2014-]*(?:the\s+)?)?\b{_M}\s*(?P<d>[0-3]?\d)(?:st|nd|rd|th)?\b(?!\s*(?::|am\b|pm\b)|/[0-3]?\d/\d\d)(?:\s*,?\s*(?P<y>(?:19[5-9]|20\d)\d)\b)?{_W2}",  # Friday, January 8th, 2027
    rf"(?:\b{_W}[\s,.|/:\u00b7\u2022\u2013\u2014-]*(?:the\s+)?)?\b(?P<d>[0-3]?\d)(?:st|nd|rd|th)?\s+(?:of\s+)?{_M}(?:\s*,?\s*(?P<y>(?:19[5-9]|20\d)\d)\b)?{_W2}",  # Fri 8 Jan 2027
    rf"(?:\b{_W}[\s,.|(:\u00b7\u2022\u2013\u2014-]*)?(?<![\d/$.-])(?P<m>[01]?\d)[/.](?P<d>[0-3]?\d)(?:[/.](?P<y>(?:20)?\d\d))?(?![\d/%.]|\s*(?:am|pm|off|price)\b){_W2}",  # Fri 1/8/27
    r"\b(?P<y>20\d\d)-(?P<m>\d\d)-(?P<d>\d\d)(?:T(?P<at>\d\d:\d\d))?",
)]
LATE = re.compile(r"(?<![\d$:/])(?<!\d\.)(?P<h>1[0-2]|0?[1-9])(?:[:.](?P<n>[0-5]\d))?\s*(?:pm)?\s*(?:-|\u2013|\u2014|to|until|till?)\s*(?P<end>midnight|close|closing|late)\b", re.I)
HOUR = re.compile(r"(?<![\d$:])(?<!\d\.)(?P<h>1[0-2]|0?[1-9])(?:[:.]?(?P<n>[0-5]\d))?\s*(?P<half>[ap])\.?\s?m\b\.?|\b(?P<noon>noon|midnight)\b(?!['\u2019]|\s+(?!to\b|until\b|till?\b|on\b|and\b)[a-z])", re.I)
SPAN = re.compile(r"(?<![\d$:/])(?<!\d\.)(?P<h>1[0-2]|0?[1-9])(?:[:.]?(?P<n>[0-5]\d))?\s*m?\s*(?:-|\u2013|\u2014|to|until|till?)\s*(?P<h2>1[0-2]|0?[1-9])(?:[:.]?(?P<n2>[0-5]\d))?\s*(?P<half>[ap])\.?\s?m\b", re.I)
# An evening's hours, torn apart by the page: what the first piece ends with, and what the second begins with.
_FROM = re.compile(r"(?:\d:[0-5]\d|\d\s*[ap]\.?m\.?|^\d{1,2})\s*(?:-|\u2013|\u2014|to|until|till?)$", re.I)
_UNTIL = re.compile(r"\d{1,2}(?:[:.][0-5]\d)?\s*[ap]\.?\s?m\b", re.I)
_ALONE = re.compile(r"(?:\d:[0-5]\d|\d\s*[ap]\.?m\.?)$", re.I)
_DASHED = re.compile(r"(?:-|\u2013|\u2014|to|until|till?)\s*\d{1,2}(?:[:.][0-5]\d)?\s*[ap]\.?\s?m\b", re.I)
GENERIC = re.compile(r"""^(\S+@\S+\.\w+|\W*(add|save|export) to .*|e-?mail.*|happy holidays\b.*|we (apologi[sz]e|will|have|are)\b.*|.*\b(join us|(christmas|holiday|drink|food|bottle service|daily|weekly) specials?)|pizza|tacos?|burgers?|wings|more( info(rmation)?)?|info|details?|event details?|view( event| details| all| more)?|see (more|details|all).*|(buy|purchase|reserve) .*|get (tickets?|directions|your|info|more|in touch|started|a )\b.*|book (now|online|a|an|your|this|here|tickets?|direct|with|us|private)\b.*|tickets?|rsvp.*|learn more|read more|register.*|sign ?up.*|free( .{0,20})?|sold out|cancell?ed|postponed
|(up ?coming|past|all|our|special|live|private|weekly|monthly|featured|today'?s?|next|latest|recurring)?\s*(events?|shows?|calendar|concerts?|performances?|schedule|line-?up|happenings)( calendar| schedule)?|share|add to .*|google calendar.*|good to know|i ?cal.*|ics|export.*|home|menu|contact.*|about.*|follow.*|subscribe.*|when|where|date|time
|date (and|&) time|location|venue|doors?.*|show( ?times?)?|(event )?(starts?|begins?|ends?|time|date)|age.*|all ages|21\+?.*|18\+?.*|price|cost|\$.*|cover.*|no cover.*|admission.*|today|tonight|tomorrow|this (week|month|weekend)|on sale.*|directions|map|website|facebook|instagram|photos?|gallery|image|video|close|open|hours?|reservations?|order.*|parking.*|new|n/a|tba|tbd|and|or|the|at|with|(https?:|www\.).*|[\w.-]+\.(com|org|net|edu|gov)|next (date|event|show)|multiple dates|various (dates|times)|see (dates|times).*|(for )?(families|members|adults|everyone|kids|teens)|talks?|lectures?|workshops?( and activities)?|classes|community|music|theat(er|re)|film|comedy|nights?|evenings?|live|tour|description.*|.*\b(will (be )?close[sd]?|(is|are|be) closed)\b.*
|(welcome to|plan (a|your)|check( out)?|find (a|out|us|your|more|tickets?|classes|\w+ classes)|apply|click|runs? (until|through)|driving directions|twitter|tik ?tok|you ?tube|yelp|linkedin|threads|kitchen (closes|open)|order|newsletter|skip to|scroll|loading|cart|checkout|log ?in|sign in|account|gift|shop( now)?|add|\d+ (seats?|spots?|tickets?) (left|remaining)|catering|careers?|jobs?|hiring|we'?re hiring|donate|commemorative|page|last updated|posted|published|copyright|\u00a9)\b.*
|every|open in .*|beginners?|intermediate|advanced|((1st|2nd|3rd|4th|first|second|third|fourth|last)( (and|&) (1st|2nd|3rd|4th|first|second|third|fourth|last))? )?(mon|tues|wednes|thurs|fri|satur|sun)days?|happy hour\b.*|performers?|(apple|google|outlook)\b.*calendars?\b.*|.*\bin \d+ (days?|weeks?|hours?)|.*\b(resumes?|resuming)\b.*|performers?|artists?|accessibility|community events|(part|act|week|day|session) \d+|date:? time|dates?:.*\d.*|tix|events? (for|on|at)|view .*\b(menu|events?|details?|calendar)|what to (bring|wear|expect|know).*|\(?for (pre-?booked|table|reservations?|bookings?|more|info)\b.*|(all ?events?|eventbrite|facebook|tickets?|meetup( event)?) page|limited (ticket|seat)\w*.*|[ecmp][sd]t\b.*\butc.*|(show )?starts? .*|(show|see|read|view) (less|more)|accessibility.*|talk ?backs?|pay[- ]what[- ]you[- ]\w+.*|(open|closed) caption\w*.*|(asl|audio[- ]described|relaxed|sensory[- ]friendly)( \w+)? performances?|select seats?|dining|sales? (has |have )?(ended|closed)\b.*|stop by\b.*|when doors.*|(book|buy|get|reserve)\b.*\b(here|now|today)|see .*\b(menu|events?|calendar)|.*\b((final|last) (entry|admission)|closes at|will (start|begin|end|take place)|(runs?|open) until)\b.*|the (whole|entire|full) (evening|night|day|experience)|(show|series|event|concert|game|class|full|additional|performance|artist) (details?|info(rmation)?|page|description)|(.{2,40}\s)?presents?|(daily |late[- ]night |reverse |weekday |weekend )?happy hours?( specials?| menu)?|(in )?general|dinner|lunch|brunch|breakfast|(make|choose|select|pick|enter|request|submit|join|visit|call|email|text) (your|a|an|us|our|the)\b.*|(q\W+)?(what|when|where|who|how|why|do|does|can|is|are|will)\b.*\?|terms( (and|&|of (use|service|sale))\b.*)?|(in[- ]person|online|virtual(ly)?|hybrid)( (only|events?|class(es)?|programs?|tours?))?|\d+ ?(hrs?|hours?|min(ute)?s?)\b.*|you (may|might) also .*|\d+ events?|(full |monthly |weekly )?(events? )?calendar|something on .*|view .*\bpackages?|the ultimate .* experience|\d+ ([\w.]+ ){1,4}(st|ave|blvd|rd|dr|street|avenue|road|drive|boulevard|lane|ln|way|hwy|highway)\b[.,].*|.*\blast (orders?|call)\b.*|be sure to .*|.*\bbox office\b.*|\d+ (w(est)?|e(ast)?|n(orth)?|s(outh)?)\.? \d+(st|nd|rd|th)\b.*|all[- ]day happy hour|(membership|member) meetings?.*|food (vendor|truck)s?\b.*|cancell?ed\b.*|.*\bcancell?ed|no \b.*\b(classes|events?|shows?|music|trivia|karaoke|bingo|dancing|social)\b.*|(early|late) (close|closing|open)|.*\b(open (daily|to the public)|close[ds]? early|early close|logo)|auditions?\b.*|(board|next|general|monthly) (\w+ )?meetings?|questions|pinterest.*|write to us|.* hours|((business|opening|store|our|holiday|regular|winter|summer|visiting|office) )?hours.*|business|wine|beer|food|drinks?|bar|lounge|patio|facebook-?f|.*\bbartender\s*[-:\u2013].*
|(read|show) all|individual events\b.*|this is some text\b.*|\[\w+\]|next(: .*)?|previous|\W*(add to )?google maps?|announcements?|(go |back |return )?to (the )?top|official (web)?site|(other )?faqs?|\d{1,2} (mon|tue|wed|thu|fri|sat|sun)[a-z]*|address|time (&|and) (location|place)|dress( code)?|ticketed events?|discover( more)?|go ahead|know before you go|website inputs|upcoming dates?
|(see |view )?(our |the )?(refund |return |cancellation |ticket )?polic(y|ies)|((1st|2nd|3rd|first|second|third|early|late) )?seatings?\b.*|(listen|watch|stream) (on|now)\b.*|categories:?.*|(executive|business) lunch
|premium( (seating|seats?|tickets?|experiences?))?|(group|season|vip) (tickets?|sales|packages?)|suites?( rentals?)?|upgrades?|welcome|session|days?|(view |full )?(more )?details( (on|about|for) (this |the )?event| here)?|(view|see)( it)?( on)?( the)? map|see (the )?(links?|flyer|poster|website|description|above|below)\b.*|share (this|with|on)\b.*|(show|event|performance|class|available|select|all) dates|all our|ticket (prices?|options?|sales?|links?)|tickets? (are )?(available|on sale|here|now|start\w*)\b.*|full bar\b.*|on view|free event|registration( is)? open|members only|full (performance|event|show|class) listings?|vip .*reservations?|join this\b.*|due to\b.*|minutes?|.*\bis committed to\b.*|\d+ (shows?|dates?|performances?|times?) available|one hour prior\b.*|open\W* (at|until)\b.*|open\s*[-\u2013\u2014,].*\buntil\b.*|(when|where|location):.*|meet at\b.*|(mark|save) your calendars?.*|let us (introduce|help|host|know|take|show|make|cook|cater)\b.*|we (offer|host|open|reopen|accept|serve|invite)\b.*|we'?re (open|clos\w+|back|hiring|excited|thrilled|happy|proud|offering|hosting|celebrating)\b.*|there (are|is) (no|currently)\b.*|.*\bin observance\b.*|.*\d per person\b.*|every ?day:.*|before you (come|arrive|visit)\b.*|new to [\w ]+\?.*|here'?s what\b.*|([\w' ]+ )?(dinner|lunch|brunch|food|drinks?|bar) menu|visit @?\w+|sessions? on the calendar.*|.*\bwill meet\b.*|.*\bdon'?t wait\b.*|book until.*|.*\bcome (unwind|relax)\b.*|((weekly|every week)\W+)?(on )?(mon|tues|wednes|thurs|fri|satur|sun)days?( and (mon|tues|wednes|thurs|fri|satur|sun)days?)?( (weekly|every week))?|call for (applications|entries|artists|submissions|art)
|\d+ (\w+ ){1,4}(st|ave|blvd|rd|dr|street|avenue|road|drive|boulevard|lane|ln|way)|jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?|sep(tember)?|oct(ober)?|nov(ember)?|dec(ember)?|(jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?|sep(tember)?|oct(ober)?|nov(ember)?|dec(ember)?) 20\d\d|(mon|tues|wednes|thurs|fri|satur|sun)days?|find .* classes
|(merry |happy )?(christmas|new year)('?s)?( (eve|day))?|thanksgiving( day)?|hanukkah|kwanzaa|(martin luther king|mlk)( jr\.?)?( day)?|valentine'?s( day)?|presidents'? day|super bowl( sunday)?|labor day|memorial day|easter( sunday)?|(st\.?|saint) patrick'?s( day)?|mardi gras|fat tuesday|cinco de mayo|(national|international|world) (\w+['\u2019]?s? ){1,3}day|groundhog day|mother'?s day|father'?s day|halloween|juneteenth|(4th|fourth) of july|independence day|veterans day|(we('| a)re |we will be )?closed.*|.*\bclosed?)\W*$""".replace("\n", ""), re.I)
# The rest of a sentence, or of a machine's notes, is not a name.
PIECE = re.compile(r"\(\d+\) |[\"\u201c][^\"\u201d]{40,}|(through|during|while) |.*\b(from (to|until|till)|(between|from) and)\b|(and|or|to|from|with|by|of|will|is|are|was|that|which|until|then|for|at|in|on)\b|.*(\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b|\(America\b|https?:|\{|\}|</?\w)")
_STATE = r"(A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|P[AR]|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])\b"
TOWN = re.compile(rf"[\w .'&-]+(, {_STATE}(\W*\d{{5}})?|,? {_STATE}\W*\d{{5}})\W*|\d+ [^|]*, {_STATE}\W*(\d{{5}}(-\d{{4}})?)?\W*(USA?|United States)?\W*")
# Links that lead to a kind of event, or to a place, instead of to one event.
SHELF = re.compile(r"/(categor(y|ies)|tags?|types?|genres?|topics?|venues?|locations?|organizers?|author|artists?-list|festivals?-list)/|[?&](categor\w*|tags?|type|filter|genres?|styles?)=", re.I)
# What a weekly night has to be about before a sentence with a weekday in it counts as one.
WEEKLY = re.compile(r"""\b(?P<lead>(?:[\w'\u2019&-]+\s){0,3}?)(?P<core>trivia|quizzo|pub quiz|bingo|karaoke|open[ -]mic|open jam|jam session|(?:live|acoustic) (?:music|jazz|bands?|entertainment|piano|blues)|jazz (?:night|jam)|blues jam|comedy (?:night|show|open mic)|stand[ -]?up comedy|dj night|(?<!chips and )(?<!chips & )(?<!guac & )(?:salsa|bachata|tango|cumbia|merengue|kizomba)(?:\W+(?:and|&|n|y)\W+(?:salsa|bachata|tango|cumbia|merengue|kizomba))?(?=\W+(?:nights?|danc\w+|lessons?|class(?:es)?|social|party|mondays?|tuesdays?|wednesdays?|thursdays?|fridays?|saturdays?|sundays?)\b)|swing danc\w+|line danc\w+|two[- ]step\w*
|square danc\w+|dance (?:class|classes|lessons?|party|night)|run club|running club|bike night|(?:board )?game night|board games|chess(?: club| night)?|poker(?: night)?|drag (?:show|bingo|brunch|night)|paint (?:and|&|n) sip|poetry (?:night|slam|reading)|vinyl night|movie night|cornhole|dart league|pool (?:league|tournament)|book club
|craft night|singles night|industry night|euchre|mahjong|pinball (?:league|tournament)|music bingo|name that tune|storytelling|sing-?along|piano bar|jazz(?=\s+every\b)|concerts?(?=\s+(?:every|each|on)\b)|live djs?|art ?walk|gallery walk|open studios|first friday(?!s?\W+(?:of|in) (?:the|each|every)\b)|mic night|sip (?:and|&|n) (?:paint|shop)|speed (?:dating|friending)|burlesque (?:show|night)|cabaret night|variety show|open decks|latin night|goth night|emo night|(?:mon|tues|wednes|thurs|fri|satur|sun)day (?:jazz|blues|swing)|supper club|sound bath|wine tasting|beer tasting|tasting flight night)(?P<rest>(?:\s(?:night|nights|league|tournament|lessons?|class|classes|social|jam|club|show|party|dancing|dance)))?\b""".replace("\n", ""), re.I)
SOMETIMES = re.compile(r"\b(every other|bi-?weekly|twice (a|per) month|(select|certain|some)(?=\s+((mon|tues|wednes|thurs|fri|satur|sun)?days?|nights?|weeks?|dates?|evenings?)\b)|sometimes|once a month|fifth|5th|alternat\w+)", re.I)
# "Every first Friday", "1st & 3rd Wednesday of the month"
ORDINAL = re.compile(r"\b(1st|2nd|3rd|4th|first|second|third|fourth|last)\b(?=\W+(?:(?:and|1st|2nd|3rd|4th|first|second|third|fourth|last)\W+)*(?:mon|tue|wed|thu|fri|sat|sun))", re.I)
SKIP = {"script", "style", "noscript", "nav", "form", "select", "option", "svg", "iframe", "template", "button", "footer", "head"}
BLOCK = {"p", "div", "li", "ul", "ol", "section", "article", "td", "th", "tr", "table", "tbody", "h1", "h2", "h3", "h4", "h5", "h6", "header", "main", "aside", "figure", "figcaption", "blockquote", "dl", "dt", "dd", "hr", "br", "a", "time", "address", "pre"}


def squeeze(text):
    return re.sub(r"\s+", " ", re.sub(r"[\u200b-\u200f\u2060\ufeff\u00ad]", "", (text or "").replace("\xa0", " "))).strip()


def lines(el, whose=None):
    """The text of an element, a line for every block in it. whose: takes for every line the element it begins in."""
    out, begun = [""], [el]

    def add(text, x):
        if not out[-1].strip():
            begun[-1] = x
        if out[-1][-1:].isalnum() and text[:1].isalnum() and (out[-1][-1:].isdigit() or text[:1].isdigit()):
            out[-1] += " "  # <b>December 26, 2026</b>8:00 PM
        out[-1] += text

    def cut():
        out.append("")
        begun.append(el)

    def walk(x):
        if not isinstance(x.tag, str):
            return
        if x.tag in SKIP:
            return
        if x.tag in BLOCK and out[-1].strip():
            cut()
        gap = " " if x.tag == "span" else ""  # often drawn apart, though written without a space
        if x.tag == "time" and re.search(r"\bevent-time\S*-end\b", x.get("class") or ""):
            out[-1] += "\u2013 "  # Squarespace leaves out what stands between the hours of an evening
        if x.tag in ("em", "small", "i", "b", "strong") and out[-1][-1:].islower() and (x.text or "")[:1].isupper():
            cut()  # <a>Ellis Paul &amp; Friends<em>Beatles Singalong Night!</em></a>
        if x.tag in ("sup", "sub"):
            out[-1] += x.text or ""  # 26<sup>th</sup>
        else:
            add(gap + (x.text or ""), x)
        for y in x:
            walk(y)
            if y.tag in ("em", "i", "b", "strong") and re.search(r"[a-z]{2}$", out[-1]) and (y.tail or "")[:1].isupper():
                out[-1] += " "  # <b>Wed</b>Reg Run Trivia
            add(y.tail or "", x)
        out[-1] += gap
        if x.tag in BLOCK and out[-1].strip():
            cut()

    walk(el)
    said = []
    for s, x in zip(map(squeeze, out), begun):
        if not s:
            continue
        if said and (_FROM.search(said[-1]) and _UNTIL.match(s) or _ALONE.search(said[-1]) and (_DASHED.match(s) or s in ("-", "\u2013", "\u2014", "to"))):
            said[-1] += " " + s  # "6:00 -" and "10:00pm", or "5PM", "\u2013" and "10PM", each in a box of its own
        else:
            said.append(s)
            if whose is not None:
                whose.append(x)
    return said


_SO_ON = r"\s*(?P<by>(?:(?:,|&|\+|-|\u2013|\u2014|to\b|and\b|through\b|thru\b|until\b|till?\b)\s*){1,3})"
_AND_ON = re.compile(rf"{_SO_ON}(?:{_W}[\s,.]*)?(?:{_M}\s*)?(?P<d>[0-3]?\d)(?:st|nd|rd|th)?(?!\d|\s*(?::|/|am\b|pm\b))(?:\s+(?:of\s+)?{_M.replace('P<m>', 'P<m2>')})?(?P<y>\s*,?\s*(?:19[5-9]|20\d)\d\b)?", re.I)
_AND_TO = re.compile(rf"{_SO_ON}(?:{_W}[\s,.]*)?(?P<m>[01]?\d)[/.](?P<d>[0-3]?\d)(?:[/.](?P<y>(?:20)?\d\d))?(?![\d/.])", re.I)


def year_behind(m, month):
    """The year at the end of a range or a list, which goes for all its days: "January 8 - February 13, 2016", "Jan 12th, March 9th, and June 8th 2018".
    And whether the day is one evening of several: the first day of weeks on end may be a show on the wall, with its opening on another day."""
    at, last, more, one = m.end(), month, _AND_TO if m["m"].isdigit() else _AND_ON, None
    for _ in range(8):
        if not (day := more.match(m.string, at)):
            return None, True
        if said := day["m"] or day.groupdict().get("m2"):
            last = int(said) if said.isdigit() else MONTH[said.lower().rstrip(".")]
        if one is None:
            one = not re.search(r"[-\u2013\u2014]|to|th|til", day["by"], re.I) or 0 <= (last - month) % 12 * 30 + int(day["d"]) - int(m["d"]) < 5
        if day["y"]:
            return int(day["y"].strip(" ,\t\n\u00a0")) % 100 + (1900 if re.search(r"19\d\d", day["y"]) else 2000) - (last < month), one  # "December 30 to January 2, 2027" begins the year before
        at = day.end()
    return None, True


def day_of(m, first):
    """A written day as a date, and what speaks for it: 1 when its year or its weekday proves it, 0 when nothing does, -1 when the weekday is wrong."""
    g = m.groupdict()
    month = MONTH.get(g["m"].lower().rstrip("."), 0) if not g["m"].isdigit() else int(g["m"])
    d, y, w = int(g["d"]), g.get("y"), g.get("w")
    if not 1 <= month <= 12 or not 1 <= d <= 31:
        return None, 0
    w = w or g.get("w2")
    w = next((i for i, n in enumerate(("mon", "tue", "wed", "thu", "fri", "sat", "sun")) if w and w.lower().startswith(n)), None)
    y = int(y) % 100 + (1900 if y.startswith("19") and len(y) == 4 else 2000) if y else None
    one = True
    if not y or y < 2000:  # a year further on in the line, or a film's: "Friday, January 8 1994"
        if not y:
            y, one = year_behind(m, month)
        try:
            y = y if not y or w is None or date(y, month, d).weekday() == w else None
        except ValueError:
            y = None
    for year in [y] if y else (first.year, first.year + 1, first.year - 1):
        try:
            on = date(year, month, d)
        except ValueError:
            continue
        if not y and not -40 < (on - first).days < 325:
            continue
        return on, (1 if w == on.weekday() else -1) if w is not None else int(bool(y) and one)
    return None, 0


_DOOR = re.compile(r"\bdoors?\b(?:\s*open(?:s|ing)?\b)?", re.I)
_SHOW = r"(?:show(?:time)?s?|starts?|music|concert|performance|bands?|begins?|curtain)"
_BARE = re.compile(rf"(?<![\d:$.])(?P<h>1[0-2]|[1-9])(?::(?P<n>[0-5]\d))?(?=\s*{_SHOW}\b)|\b(?!shows?\s+\d\d?\b(?!:))(?:doors?|{_SHOW})\b\W*(?:open|at|@|is)?\W*\b(?P<h2>1[0-2]|[1-9])(?::(?P<n2>[0-5]\d))?(?![\d:.,/%+]|\s*(?:[ap]\.?\s?m\b|-|\u2013))", re.I)  # but not "Show 1", "Show 2"


_TILL = re.compile(r"\s*(-|\u2013|\u2014|to|until|till?)\s*", re.I)  # what stands between the two ends of a time


def hours_of(text):
    """When it starts and when it ends, as minutes after midnight. Doors and the kitchen are not the start when the show has its own hour."""
    show = re.search(r"\b(?:show(?:time)?s?|starts?|music|performance|begins?)\b[^\d]{0,16}(?=\d)", text, re.I)
    found = []
    for m in SPAN.finditer(text):
        h, h2, pm = int(m["h"]) % 12, int(m["h2"]) % 12, m["half"].lower() == "p"
        end = h2 * 60 + int(m["n2"] or 0) + 720 * pm
        start = h * 60 + int(m["n"] or 0) + 720 * pm
        if start >= end:  # 11 to 2am, 10 to 1pm
            start = start - 720 if pm else start + 720
        found.append((m.start(), start, end if end > start else end + 1440, m.end()))
    for m in LATE.finditer(text):
        if not any(a <= m.start() < b for a, _, _, b in found):
            start = int(m["h"]) % 12 * 60 + int(m["n"] or 0) + 720
            found.append((m.start(), start, 1440 if m["end"].lower() == "midnight" else None, m.end()))
    for m in HOUR.finditer(text):
        if any(a <= m.start() < b for a, _, _, b in found):
            continue
        at = (720 if m["noon"].lower() == "noon" else 1440) if m["noon"] else int(m["h"]) % 12 * 60 + int(m["n"] or 0) + 720 * (m["half"].lower() == "p")
        found.append((m.start(), at, None, m.end()))
    if _DOOR.search(text) and re.search(rf"\b{_SHOW}\b", text, re.I):  # "7pm doors / 7:30 start", "DOORS 7:00 | SHOW 8:00": both mean the evening
        for m in _BARE.finditer(text):
            k = "h" if m["h"] else "h2"
            if not any(a <= m.start(k) < b for a, _, _, b in found):
                found.append((m.start(k), int(m[k]) % 12 * 60 + int(m["n" if k == "h" else "n2"] or 0) + 720, None, m.end()))
    found = [f for f in found if not re.search(r"\b(until|till?|before|by|through|thru|ends?( at)?|closes?( at)?|no\b[^\d.]{0,24} after)\s*$", text[max(0, f[0] - 32):f[0]], re.I) or f[2]]
    if not found:
        return None, None
    found.sort()
    doors = set()  # the hour before the word ("7:00 PM doors | 8:00 PM show") or behind it ("Doors: 7 PM"); between two hours it means the earlier one
    for m in _DOOR.finditer(text):
        near = [f for f in found if f[3] <= m.start() and not re.search(r"\w|\$", text[f[3]:m.start()]) and m.start() - f[3] < 4][-1:]
        near += [f for f in found if f[0] >= m.end() and f[0] - m.end() < 15 and not re.search(r"\d", text[m.end():f[0]])][:1]
        if near:
            doors.add(min(near, key=lambda f: f[1]))
    if show:
        later = [f for f in found if f[0] >= show.end() - 1]
        found = [f for f in later if f not in doors] or later or [f for f in found if f not in doors] or found
    else:
        early = []
        for f in found:  # "Happy hour 5pm to 7pm" ends at seven, and the "Main Bar 7:30pm to 10pm" has no trivia at ten
            if f in doors or re.search(r"\b(food|kitchen|bar|happy hour)\b[^\d]{0,14}$", text[:f[0]], re.I) or early and early[-1] not in doors and _TILL.fullmatch(text[early[-1][3]:f[0]]):
                early.append(f)
        found = [f for f in found if f not in early] or early
    _, start, end, stop = found[0]
    if end is None and len(found) > 1 and _TILL.fullmatch(text[stop:found[1][0]]):
        end = found[1][1] if found[1][1] > start else found[1][1] + 1440
    return start, end


# "January 8 - 31, 2027", and below it "Fri & Sat at 8pm, Sundays at 2pm": the way small theaters write down a play.
_SPREAD = re.compile(rf"\b{_M}\s*(?P<d>[0-3]?\d)(?:st|nd|rd|th)?(?:\s*,?\s*20\d\d)?\s*(?:-|\u2013|\u2014|to|thru|through|until)\s*(?:{_M.replace('P<m>', 'P<m2>')}\s*)?(?P<d2>[0-3]?\d)(?:st|nd|rd|th)?\s*,?\s*(?P<y>20\d\d)\b", re.I)
_DAY = r"(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?s?\b"
_ONLY = re.compile(rf"(?:\W|at\b|from\b|and\b|to\b|thru\b|through\b|every\b|each\b|on\b|nights?\b|evenings?\b|{_DAY})*", re.I)


def undated(text):
    """What is left of a line without its days and hours."""
    for p in (_SPREAD, *DAYS, SPAN, LATE, HOUR):
        text = p.sub(" ", text)
    if _ONLY.fullmatch(text):
        return ""  # nothing but days of the week
    text = re.sub(rf"^\W*{_DAY}\s*[-\u2013\u2014:|,@/]+\s*|\s*[-\u2013\u2014:|,@/(]+\s*{_DAY}\W*$", " ", text, flags=re.I)
    text = re.sub(r"[\s~,|:;\u2013\u2014-]+\)", ")", re.sub(r"\([\s~,|:;@&\u2013\u2014-]*\)", " ", text))
    text = re.sub(rf"\s+(repeating|recurring)\W*$|\s(?:{_DAY}[\s.,&@/|]*(?:and\s+|at\s+)*){{2,}}$", "", text, flags=re.I)
    text = re.sub(r"\b(at|from|@)\s+(?=(with|at|and|for|by|w/)\s)", "", text, flags=re.I)
    return squeeze(re.sub(r"^[\s,.|@:&/~\u00b7\u2013\u2014\u2022*-]+|([\s,.|@:&/~\u00b7\u2013\u2014\u2022*-]|\b(at|from|on|@)\s*$)+$", "", squeeze(text)))


def telling(text):
    """The words of a name, or of an address, that say something."""
    return {w for w in re.findall(r"[a-z0-9]{3,}", re.sub(r"['\u2019]", "", text.lower())) if w not in ("the", "and", "with", "for", "from", "event", "events", "show", "shows", "www", "com", "html", "php", "calendar")}


def leads(x):
    """Where an element leads: its own link, the one around it, or the first one inside it."""
    a = x if x.tag == "a" else next(x.iterancestors("a"), None)
    a = a if a is not None else next(x.iter("a"), None)
    return (a.get("href") or "") if a is not None else ""


def crew(text):
    """A long line of people, "Tom Van Horn (Last Comic Standing), Meghan Hanley (Dry Bar Comedy), ...": the first three, without what each is known for."""
    who = [squeeze(p) for p in re.sub(r"\([^()]*\)", "", text).split(",")]
    named = [p for p in who if p[:1].isupper() and re.fullmatch(r"[\w.'\u2019-]+(?: [\w.'\u2019-]+){1,3}", p)]
    return f"{', '.join(who[:3])} and more" if len(named) > 3 and named[:3] == who[:3] else text


def fit(text):
    """A line as the name of an event, without its day and hour, or "" when it is none."""
    text = crew(text) if len(text) > 140 and text.count(",") > 2 else text
    text = re.sub(r"^(.{4,70}?)(?:[\s:|\u2013\u2014-]+\1)+$", r"\1", undated(text))  # said twice, once for the picture
    return text if 3 <= len(text) <= 140 and re.search(r"[a-z]{2}", text, re.I) and not (")" in text and "(" not in text) and not GENERIC.match(text.replace("\u2019", "'").strip(" ()[]*+<>\u203a\u2039\u00bb\u00ab\u2190\u2192\u2197")) and not PIECE.match(text) and not TOWN.fullmatch(text) else ""


_CALLED = "contains(translate(@class,'TNHS','tnhs'),'title') or contains(@class,'name') or contains(@class,'headline') or contains(@class,'summary') or contains(@itemprop,'name')"
TITLED = f".//*[({_CALLED}) and not(contains(translate(@class,'SUBTILE-','subtile'),'subtitle')) and not(.//*[{_CALLED}])]"  # the innermost of what is called a title


def name_of(block, but=""):
    """The name of an event: its heading, or what is called its title, or its link, or its first line that says something. But is what it cannot be: its place."""
    tries = [block] if block.tag in ("h1", "h2", "h3", "h4", "h5", "h6") else []
    for how in (".//h1|.//h2|.//h3|.//h4|.//h5|.//h6", TITLED, ".//a", ".//strong|.//b"):
        tries += block.xpath(how)
    tries = [*tries[:40], block] if block.tag == "a" else tries[:40]
    names, seen, but = [], set(), telling(but)
    other = lambda name: not but or bool(telling(name) - but)
    for x in tries:
        if isinstance(x.tag, str) and x not in seen and not any(a.tag in SKIP for a in x.iterancestors()):
            seen.add(x)
            said, link = lines(x), leads(x)
            goes = telling(urllib.parse.unquote(link))
            if not SHELF.search(link):
                # a link often holds the place and the name in lines of their own: the one its address repeats is the name
                best = max(((len(telling(n) & goes), len(telling(n) & goes) / len(telling(n)), -len(n), n) for n in [fit(" ".join(said)), *(map(fit, said) if 1 < len(said) < 6 else ())] if n and telling(n) and other(n)), default=None)
                if best and best[1] >= 0.5:
                    return best[3], x
                name = fit(" ".join(said))
                if name and other(name):
                    names.append((name, x))
    if names:
        return names[0]
    for text in lines(block):
        name = fit(text)
        if name and other(name):
            return name, None
    return "", None


# Words that stand where the name of a place should, but are something else.
NOPLACE = re.compile(r"\b(under \d+|all ages|guardian|scripts?|(scripts?)?widget|partners?|sponsors?|select|change|search|maps?|directions?|views?|click|tickets?|buy|venues?|locations?|address|parking|tba|info|phone|share|filter|multiple|various)\b|^(arizona|california|texas|florida|nevada|new york|illinois|colorado|oregon|washington|georgia|tennessee|united states|usa?|ca|az|tx|fl)$", re.I)


def venue_of(block, name=""):
    """Where it is, on pages that speak of many places."""
    for x in block.xpath(".//*[contains(@class,'venue') or contains(@class,'location') or contains(@class,'place') or contains(@itemprop,'location')]"):
        said = lines(x)
        text = undated(squeeze(" ".join(said) if len(said) < 2 or len(said[0]) < 4 else said[0]))
        if 3 <= len(text) <= 90 and text.lower() != name.lower() and re.match(r"[A-Z\d\u201c\"'(]", text) and not GENERIC.match(text) and not NOPLACE.search(text):
            return text
    for text in lines(block):  # a line of its own that says "at Spanish Ballroom"
        if (at := re.fullmatch(r"(?:(?:at|@) )+((?:The )?[A-Z][\w'\u2019.&-]+(?: [\w'\u2019.&-]+){0,5})", text)) and not GENERIC.match(at[1]) and not NOPLACE.search(at[1]) and not hours_of(at[1])[0]:
            return at[1]
    return ""


STREET = re.compile(r"\b\d{1,6}\s+(?:[NSEW]\.?\s+)?[\w.'\u2019-]+(?:\s[\w.'\u2019-]+){0,4}?\s+(?:st|street|ave|avenue|blvd|boulevard|rd|road|dr|drive|ln|lane|way|pl|place|ct|court|pkwy|parkway|hwy|highway|sq|square|ter|terrace|cir|circle|plaza|broadway|alley|row|pike|mile|trail|promenade|loop|crossing|causeway)\b\.?", re.I)
ADDRESS = re.compile(rf"\b\d{{1,6}} [A-Z\d][^|,]{{2,50}}, [^|,]{{3,40}}, {_STATE}")


def place_in(said, name=""):
    """Where one event is, from the lines of its own page: what follows "Location:", or stands before an address, or the address itself."""
    def good(text):
        text = squeeze(re.sub(r"^\W*(location|venue|where|place|address|at)\W+|[\s,;:|@\u00b7\u2022\u2013\u2014-]+$", "", text, flags=re.I))
        return text if 3 <= len(text) <= 70 and len(text.split()) <= 9 and re.match(r"[A-Z\d\u201c\"'(]", text) and text.lower() != name.lower() and not re.search(r"[.!?]\s|\d:\d\d|[ap]m\b", text) and not GENERIC.match(text) and not NOPLACE.search(text) and not TOWN.fullmatch(text) and undated(text) == text else ""

    for n, line in enumerate(said):
        label = re.match(r"\W*(location|venue|where|place)\W*(?P<rest>.*)", line, re.I)
        if label and re.match(r"\W*(location|venue|where|place)\s*(:|\W*$)", line, re.I):
            for text in (label["rest"], *said[n + 1:n + 2]):
                street = STREET.search(text) or ADDRESS.search(text)
                found = good(text[:street.start()]) or (street[0] if not text[:street.start()].strip(" ,:-") else "") if street else good(text)
                if found:
                    return found
        street = STREET.search(line) or ADDRESS.search(line) if len(line) < 120 else None
        if street:
            return good(line[:street.start()]) or (good(said[n - 1]) if n and not line[:street.start()].strip(" ,:-") else "") or street[0]
    return ""


def link_of(block, named, at):
    """The page of one event: where its name leads, or the most telling link beside it."""
    root = urllib.parse.urlsplit(at).netloc.removeprefix("www.")
    tries = []
    if named is not None:
        tries += [x for x in (named, *named.iterancestors("a"), *named.iter("a")) if x.tag == "a"]
    tries += [block, *block.iterancestors("a")] if block.tag == "a" else [*block.iterancestors("a")]
    links = [x for x in block.iter("a") if x.get("href")]
    tries += sorted(links, key=lambda x: -bool(re.search(r"event|show|calendar|tickets?|info|detail", x.get("href") + squeeze(x.text_content()), re.I)))
    for x in tries:
        href = (x.get("href") or "").strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")) or re.search(r"calendar\.google|google\.\w+/calendar|outlook|\.ics|facebook\.com/sharer|twitter\.com/(share|intent)|maps\.|goo\.gl/maps|\.(jpe?g|png|pdf)$|[?&](format=ical|(outlook-)?ical=1)\b", href, re.I):
            continue
        try:
            link = urllib.parse.urljoin(at, href)
        except ValueError:
            continue
        host = urllib.parse.urlsplit(link).netloc.removeprefix("www.")
        if link.startswith("http") and (host.split(".")[-2:] == root.split(".")[-2:] or re.search(r"tickets?|event|show", link, re.I)):
            return link
    return at


_ODD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x84\x86-\x9f\ufdd0-\ufdef\ufffe\uffff]")  # characters that no tree takes, though a page may hold them


def grown(text):
    """A page as a tree, without what nobody reads on it."""
    try:
        tree = lxml.html.fromstring(text.encode("utf-8", "replace"), parser=lxml.html.HTMLParser(encoding="utf-8"))
    except (ValueError, lxml.etree.ParserError):
        return None
    for x in list(tree.iter(*SKIP)):
        if x.tag == "form" and len(x.text_content()) > 2500 or x.tag == "nav" and x.find(".//main") is not None:
            x.drop_tag()  # some systems wrap the whole page in one form, and a menu that nobody closed swallows the rest of it
        elif x.tag != "button" and x.getparent() is not None:
            x.drop_tree()
    for x in tree.iter("br"):
        x.tail = " " + _ODD.sub("", x.tail or "")  # or "December 26, 2026<br>8:00 PM to 11:00 PM" would run together, and begin at eleven
    return tree


_EVERY = re.compile(rf"\bevery {_W}|\b(mon|tues|wednes|thurs|fri|satur|sun)day(s| nights)\b", re.I)


_read = {}
aged = {}  # pages that tell of nights every week and name no month of the last year, with the latest one they name: somebody should see whether that still holds


def understood(text, at, first, last, zone=None):
    """What a page tells, with an hour and without one: (written, promised). Several readers ask for the same page, so it is read once."""
    key = at, hash(text), first, last, zone
    if key in _read:
        return _read[key]
    tree, loose, out, links = grown(text), [], [], defaultdict(set)
    if tree is not None:
        out = list(dated(tree, at, first, last, loose, zone))
        for e in out:
            links[e[0].lower()].add(e[3])
        # a name that stands above many different events is a heading, not a name
        out = [e for e in out if len(links[e[0].lower()]) < 3 or any(telling(e[0]) & telling(k) for k in links[e[0].lower()])]
        # and "Every Sunday" or "Tuesday Nights with Kirk" beside a Friday's date belongs to something else
        out = [e for e in out if not (m := _EVERY.search(e[0])) or (days := weekdays(e[0])[0]) and e[1].weekday() in days]
        # nor does "2nd Saturdays: Drag Show" belong to the fourth one
        out = [e for e in out if not ORDINAL.search(e[0]) or not (days := weekdays(e[0])[0]) or any(on.date() == e[1].date() for d in days for on in turns(d, e[0], first, last))]
        # nor "TUESDAYS \u00b7 7 PM", when the Thursday stands somewhere else on the page
        out = [e for e in out if not elsewhen(e[6], e[1])]
        # nor is "january-13-february-25-2023" a page about this winter
        fresh = lambda link, on: not (years := [int(y) for y in re.findall(r"(?<!\d)(20[12]\d)(?!\d)", link)]) or max(years) >= on.year - 1
        out, loose = [e for e in out if fresh(e[3], e[1])], [e for e in loose if fresh(e[2], e[1])]
        if not bygone(text, first):
            weeks = list(weekly(tree, at, first, last))
            out += weeks
            if weeks and "" < (latest := newest(tree)) < f"{first - timedelta(365):%Y-%m}":
                aged[at] = latest
        out += played(tree, at, first, last, weighed(tree)[0])
    if len(_read) > 1000:
        _read.clear()
    _read[key] = out, loose
    return out, loose


_CHANGED = re.compile(r"<meta[^>]*(?:modified_time|updated_time)[^>]*content=.(20\d\d)", re.I)
_DATED = re.compile(r"\b(?:jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)[a-z]*\.? \d{1,2}(?:st|nd|rd|th)?,? (20[012]\d)\b", re.I)


def bygone(text, first):
    """Whether nobody has looked after a page for years: last changed more than two years ago, or full of days of long ago and none since.
    What it says of every Tuesday was true then."""
    changed, days = [int(y) for y in _CHANGED.findall(text)], [int(y) for y in _DATED.findall(text)]
    return bool(changed) and max(changed) < first.year - 2 or len(days) > 2 and max(days) < first.year - 1


_MONTHS = re.compile(rf"\b{_M}(?:\s*[0-3]?\d(?:st|nd|rd|th)?\b)?,?\s*(?P<y>20[012]\d)\b|(?<![\d/])(?P<n>[01]?\d)/[0-3]?\d/(?:20)?(?P<y2>[012]\d)(?![\d/])", re.I)


def newest(tree):
    """The latest month that a page names together with its year, as "2024-06", or "" where it names none."""
    named = ((f"20{m['y'][-2:]}", MONTH[m["m"].lower().rstrip(".")]) if m["m"] else (f"20{m['y2']}", int(m["n"])) for line in lines(tree) for m in _MONTHS.finditer(line))
    return max((f"{year}-{month:02d}" for year, month in named if 0 < month < 13), default="")


def written(text, at, first, last, zone=None):
    """Everything a page writes down: [(name, start, end, link, price, whether it repeats, the lines it stands in, the venue, what else its link names)]."""
    return understood(text, at, first, last, zone)[0]


def promised(text, at, first, last, zone=None):
    """Events that a page names with a day and a page of their own, but without an hour: [(name, day, link, venue, price)]."""
    return understood(text, at, first, last, zone)[1]


LABEL = re.compile(r"\b(doors?|show ?times?|shows?|starts?|begins?|times?|when|curtain|hours|performance)\b[^\d]{0,24}", re.I)


_AFAR = r"(?:virtual|online|webinar|zoom)(?: (?:event|program|class|workshop|session|meeting|talk|lecture|only|webinar))?(?:\s*[-,(\u2013\u2014]?\s*(?:(?:via|on|over|through) )?zoom(?: webinar| meeting)?\)?)?"
_AFAR_AT = re.compile(rf"\W*(?:venue|where|location|place|event type|type of event|format)\s*[:|]?\s+{_AFAR}\W*", re.I)
_AFAR_ALONE = re.compile(rf"\W*{_AFAR}\W*", re.I)
_AFAR_SAID = re.compile(r"""\bthis (?:\d+-minute )?webinar\b|\bthis (?:is|will be) (?:an? )?(?:free |live |interactive )*(?:virtual|online)(?:,? (?:free|live|interactive))* (?:event|program|class|workshop|session|meeting|talk|lecture|course|webinar)\b|\b(?:event|program|class|workshop|session|meeting|talk|lecture|course|club)(?:e?s)? (?:(?:is|are|will be|takes?|will take) )(?:now |place |held |hosted |offered |conducted |taught |entirely |fully |completely |monthly |weekly |(?:two|three|four) times )*(?:virtual(?:ly)?|online|(?:via|on|over) zoom)\b(?! (?:(?:and|or) (?:in|on|at)|registration|at)\b)|\bhas no physical location\b|\ball of our classes are virtual\b""", re.I)
_BOTH_WAYS = re.compile(r"\bin[- ]?person\b|\bhybrid\b|\bon[- ]?site\b|\blive[- ]?stream|\bsimulcast\b|\b(?:or|and) (?:online|virtual(?:ly)?|(?:via|on) zoom)\b|\b(?:online|virtual(?:ly)?|zoom) (?:or|and|&) (?:in|on|at)\b", re.I)


def afar(said, days, first):
    """The words by which an event's own page says that it takes place on a screen only: there is no evening to go to. Menus and filters say "Virtual", too."""
    on = [{day_of(m, first)[0] for p in DAYS for m in p.finditer(line)} - {None} if len(line) < 400 else set() for line in said]
    near, many = set(), len(set().union(*on)) > 8
    for n in (n for n, d in enumerate(on) if d & days):  # on a page of many days only as far as the next one begins
        for way, far in ((1, 30), (-1, 12)):
            for k in range(n, n + way * far, way):
                if not 0 <= k < len(said) or many and on[k] and not on[k] & days:
                    break
                near.add(k)
    if any(_BOTH_WAYS.search(said[n]) for n in near):
        return ""
    for n in sorted(near):
        line = said[n]
        if len(line) < 90 and (_AFAR_AT.fullmatch(line) or _AFAR_ALONE.fullmatch(line) and (
                "zoom" in line.lower() or n and re.fullmatch(r"\W*(venue|where|location|place|event type|type of event|format)\W*", said[n - 1], re.I))):
            return line
        if m := _AFAR_SAID.search(line):
            return line[max(0, m.start() - 40):m.end() + 40]
    return ""


_POSTED = re.compile(r'article:published_time"\s+content="(20\d\d-[01]\d-[0-3]\d)')
_TOUCHED = re.compile(r'(?:article:modified_time|og:updated_time)"\s+content="(20\d\d-[01]\d-[0-3]\d)')


_PLACE = re.compile(r"\W*(?:location|venue|where|place)\W*", re.I)


def _goes_past(box):
    """How many days lie between the first and the last day in the head of a Squarespace event."""
    on = [date.fromisoformat(x.get("datetime")) for x in box.iter("time") if "event-date" in (x.get("class") or "").split() and re.fullmatch(r"20\d\d-[01]\d-[0-3]\d", x.get("datetime") or "")]
    return (on[-1] - on[0]).days if on else 0


def alone(text, days, first):
    """An event's own page as a tree, without its boxes about other events, which would only confuse."""
    tree = grown(text)
    if tree is None:
        return None
    for x in tree.xpath("//*[contains(@class, 'event-datetime-divider')]"):  # Squarespace: behind its dash stands when the evening ends
        box, after = x.getparent(), list(x.itersiblings())
        if box is None:
            continue
        if any("event-date" in (y.get("class") or "").split() for y in after):  # "Friday, January 1, 2027 2:00 AM"
            if _goes_past(box) > 1:
                x.text = "until"  # the last of several evenings, or the end of a festival
                continue
            for y in after:
                box.remove(y)
        elif "24hr" in (box.get("class") or "") and box.getparent() is not None:
            box.getparent().remove(box)  # the same hours once more
        else:
            both = " ".join(y.text_content() for y in x.itersiblings(preceding=True)), " ".join(y.text_content() for y in after)
            for y in list(box):
                box.remove(y)
            box.text = squeeze(" \u2013 ".join(both))
    for x in tree.xpath("//li[contains(@class, 'eventitem-meta-date')][.//*[contains(@class, 'event-time-localized-end')]][not(.//*[contains(@class, 'event-time-localized-start')])]"):
        if _goes_past(x.getparent()) > 1:
            x.text = "until " + (x.text or "")
        else:
            x.drop_tree()  # the day on which it ends, on a line of its own
    for x in list(tree.iter()):
        if isinstance(x.tag, str) and x.tag in ("aside", "section", "div", "ul") and re.search(r"related|upcoming|more-events|other-events|sidebar|recommend|similar|you-may", (x.get("class") or "") + (x.get("id") or ""), re.I) and x.getparent() is not None and len(x.text_content()) < len(tree.text_content()) * 0.7:
            if not any(day_of(m, first)[0] in days for m in DAYS[0].finditer(squeeze(x.text_content())[:4000])):
                x.drop_tree()
    return tree


def buttons(tree):
    """The lines of a page on which every hour that is a link or a button stands for itself: "7:00 PM / 9:15 PM" are two shows, "7:00 PM 9:15 PM" is one with its end.
    SeatEngine says without words that a show is sold out: its button can't be pressed."""
    for x in list(tree.iter("a", "button", "span")):
        sort = (x.get("class") or "").split()
        if "inactive" in sort and "event-btn-inline" in sort:
            x.tail = " (Sold Out) / " + (x.tail or "")
        elif x.tag != "span" and HOUR.fullmatch(squeeze(x.text_content())):
            x.tail = " / " + (x.tail or "")
    return lines(tree)


def behind(text, at, days, first, tree=None):
    """The hours that an event's own page gives for some days: ({day: (start, end)}, venue, price)."""
    tree = alone(text, days, first) if tree is None else tree
    if tree is None:
        return {}, "", ""
    said, hours, said_on, told, gone = lines(tree), {}, {}, defaultdict(set), defaultdict(set)
    for n, line in enumerate(said):
        if len(line) < 400:
            for p in DAYS:
                for m in p.finditer(line):
                    on, proof = day_of(m, first)
                    if on in days and proof >= 0:
                        said_on.setdefault(n, []).append(on)
                        told[on].add(9 if re.search(rf"\b{on.year}\b|/{on.year % 100}\b", line) else proof)
                    elif on and proof >= 0 and on < first - timedelta(200):
                        gone[on.month, on.day].add(on)
    past = set()
    for on in days:  # "January 8 - February 13, 2016" on the same page as "Opening: January 8, 6 PM", or a post that was written days before it, years ago
        if before := gone.get((on.month, on.day)):
            if 9 not in told[on] and not (1 in told[on] and all(x.weekday() != on.weekday() for x in before)):
                past.add(on)
        elif not told[on] - {0} and (at_ := _POSTED.search(text)) and (then := date.fromisoformat(at_[1])) < first - timedelta(400):
            if 0 <= (on.replace(year=then.year + ((on.month, on.day) < (then.month, then.day)), day=min(on.day, 28)) - then).days < 100 and not any(x[1] > str(then + timedelta(60)) for x in _TOUCHED.finditer(text)):
                past.add(on)
    if past:
        days = days - past
        said_on = {n: left for n, on in said_on.items() if (left := [d for d in on if d in days])}
    if not days:
        return {}, "", ""
    for n, on in said_on.items():
        for near in (said[n], " | ".join(said[n:n + 2]), " | ".join(said[n:n + 4]), " | ".join(said[max(0, n - 2):n + 1])):
            start, end = hours_of(near)
            if start is not None and start % 1440:
                for d in on:
                    hours.setdefault(d, (start, end))
                break
    if not hours and len(days) < 4:
        for n, line in enumerate(said):
            near = line if re.search(r"\d", line) else " ".join(said[n:n + 2])
            if len(near) < 120 and LABEL.match(near) and not re.search(r"box office|\bopen\b|closed|parking|gallery hours", near, re.I):
                start, end = hours_of(near)
                if start is not None and start % 1440:
                    hours = {d: (start, end) for d in days}
                    break
    venue = venue_of(tree, "")
    # what stands above the event's own day belongs to the site
    below = [said[max(0, n - 2):n + 40] for n in [*sorted(said_on)[:4], *([] if said_on else [0])]]
    if not venue:
        venue = next((v for v in map(place_in, below) if v), "")
    elif said.count(venue) > 1 and (named := next((v for part in below for n, line in enumerate(part) if _PLACE.fullmatch(line) and (v := place_in(part[n:n + 2])) and not STREET.match(v)), "")):
        venue = named  # the first name on the page belonged to the first of the other evenings below this one
    elif STREET.match(venue):  # an address alone, while the name stands under "Location"
        venue = next((v for part in below for n, line in enumerate(part) if _PLACE.fullmatch(line) and (v := place_in(part[n:n + 2])) and "/" not in v and not STREET.match(v)), venue)
    return hours, venue, cost_in(" | ".join(said[:400]))


# Whom an evening is for, where its own page says so: a list under "Age Group", a sentence ("This show is for kids between 6 and 14."), a line of its own ("For Young Pianists Ages 9-18").
_CHILD = r"(?:kids?|child(?:ren)?|(?:pre-?)?teen(?:ager)?s?|tweens?|youths?|youngsters|toddlers?|pre-?school(?:er)?s?|famil(?:y|ies)|school[- ]aged?|juniors?|girls|boys|students?|elementary|middle|high|school(?:ers)?|babies|infants?)"
_AGE = r"(?:\d{1,2}(?:\.5|st|nd|rd|th)?|pre-?k|k)"
_AGED = rf"(?:ages?|aged|grades?|gr\.?|between(?: the ages of)?)\W{{0,3}}{_AGE} ?(?:-|\u2013|\u2014|to|through|thru|and|&) ?{_AGE}\b"
_AUDIENCE = re.compile(r"\W*(?:age (?:groups?|range|level|recommendation)s?|ages?|audiences?|(?:target|intended|suggested|recommended) (?:audience|ages?)|grades?|grade levels?|who(?: is (?:this|it) for| should attend)?|for whom|open to)\s*(?:[:|\u2013\u2014-]\s*(?P<rest>\w.{0,80})?)?\W*", re.I)
_LABELS = re.compile(rf"\W*(?:(?:for|ages?|aged|grades?|gr|{_CHILD}|(?:young |older |new |emerging )?adults?|seniors?|early|late|lower|upper|years?|yrs?|months?|mos|old|and|&|to|or|up|older|under|over|only|{_AGE})\b\W*)+", re.I)
_EVERYBODY = re.compile(r"\W*(?:the )?(?:(?:older |new )?adults?|seniors?|general(?: public)?|public|members?|everyone|everybody|anyone|intergenerational|all ages|(?:18|21)\+|(?:18|21) (?:and|&) (?:over|up|older))(?!\w)", re.I)
_MEANT = re.compile(rf"\b(?:is|are)\b[^.!?|$]{{0,60}}?\b(?:for|to|towards?) (?:the )?(?:{_CHILD}\b[^.!?|$]{{0,25}}?)?{_AGED}|\bmust be under (?:the age of )?1\d\b", re.I)
_MEANT_ALONE = re.compile(rf"\W*(?:(?:best|designed|geared|intended|made|meant|recommended|suitable|appropriate|open|created|perfect)\b[^.!?|$]{{0,20}}?)?\b(?:for|to|towards?)\b[^.!?|$]{{0,50}}?{_AGED}(?: ?(?:years?|yrs?)(?:[- ]old)?)?\W*", re.I)
_PRICED = re.compile(r"\$|\b(?:tickets?|pric(?:e|es|ed|ing)|admission|discount\w*|free|fees?|rates?|seats?|costs?|camps?|menus?|meals?|rentals?|lessons|part(?:y|ies)|birthdays?|not|valid)\b|n't\b", re.I)
_UPWARD = re.compile(r"\d ?(?:years? ?)?(?:\+|(?:and|&|or) (?:up|over|older|above))", re.I)
_CHILDREN = re.compile(rf"\b(?:{_CHILD}|young adults?|ages?|aged|grades?|under)\b", re.I)


def meant(tree, days, first):
    """For whom an evening is, in the words of its own page around its day: the labels, joined by " | ", or nothing. What a child's ticket costs is none."""
    said = lines(tree) if tree is not None else []
    if not any(map(_CHILDREN.search, said)):
        return ""
    named = {n: {on for p in DAYS for on, proof in (day_of(m, first) for m in p.finditer(line)) if on and proof >= 0} for n, line in enumerate(said) if len(line) < 400}
    at, near = [n for n, on in named.items() if on & days] or [0], set()
    for n in [n for n in at if n < at[0] + 40][:3]:
        end = n + 1
        while end < min(len(said), n + 26) and (not named.get(end) or named[end] & days or end - max(k for k in range(n, end) if named.get(k) or k == n) < 9):
            end += 1  # where another evening begins, its own words begin; a show's further dates stand close together
        near.update(range(max(0, n - 6), end))
    near = [said[k] for k in sorted(near)]
    sure, hints, n = [], [], 0
    while n < len(near):
        line, n = near[n], n + 1
        if (head := _AUDIENCE.fullmatch(line)) and (head["rest"] or n < len(near)):
            found, strange = [head["rest"]] if head["rest"] else [], 0
            while not head["rest"] and n < len(near) and strange < 2 and len(near[n]) < 60:
                if re.search(r"\w", near[n]):
                    known = _LABELS.fullmatch(near[n]) or _EVERYBODY.match(near[n]) or re.search(r"\(\D{0,8}\d\d?\D", near[n])
                    strange = 0 if known else strange + 1
                    found += [near[n]] if known else []
                n += 1
            sure += [m[0] if (m := _EVERYBODY.match(x)) and not _LABELS.fullmatch(x) else x for x in found if _EVERYBODY.match(x) or _LABELS.fullmatch(x) or re.search(r"\(\D{0,8}\d\d?\D", x)]
            if found:
                continue
        if len(line) < 60 and re.search(r"\d", line) and _CHILDREN.search(line) and _LABELS.fullmatch(line) and not _UPWARD.search(line):
            hints += [line] if not any(_PRICED.search(x) for x in near[max(0, n - 2):n + 1]) else []
        elif len(line) < 60 and (m := _EVERYBODY.match(line)):
            hints.append(m[0])
        elif len(line) < 90 and _MEANT_ALONE.fullmatch(line) and not _PRICED.search(line):
            sure.append(line)
        else:
            for m in _MEANT.finditer(line):
                if not _PRICED.search(re.split(r"[.!?|]", line[:m.start()])[-1] + m[0]):
                    sure.append(m[0])
    return " | ".join(dict.fromkeys(re.sub(r"\bbetween(?: the ages of)? (\d+) and (\d+)", r"ages \1-\2", x.replace("|", " "), flags=re.I).strip() for x in sure or hints))


def weighed(tree):
    """({element: how many letters stand in it}, those with a digit in them), so that the big ones need not be read again and again."""
    every, digit = list(tree.iter()), set()
    much = dict.fromkeys(every, 0)
    for x in reversed(every):
        if isinstance(x.tag, str) and x.text:
            much[x] += len("".join(x.text.split()))
            if _DIGIT.search(x.text):
                digit.add(x)
        up = x.getparent()
        if up in much:
            much[up] += much[x] + (len("".join(x.tail.split())) if x.tail else 0)
            if x in digit or x.tail and _DIGIT.search(x.tail):
                digit.add(up)
    return much, digit


_DIGIT = re.compile(r"\d")
_HEAD = re.compile(rf"\W*(?P<y>20\d\d)?\W*{_M}\W*(?P<y2>20\d\d)?\W*", re.I)
_COLUMN = re.compile(rf"\W*(sun|mon)(day)?s?\W*", re.I)


def grid(tree, first, weight=None):
    """The days of months that are drawn as tables: {the element with the number of the day: its date}. The name of the month, how many days it has,
    and the weekday of its first day have to agree with each other."""
    runs, run, heads, monday, out = [], [], [], None, {}
    much, _ = weight or weighed(tree)
    for x in much:
        if not 0 < much[x] <= 30 or not isinstance(x.tag, str) or len(x) > 3:
            continue
        said = squeeze(x.text_content())
        if len(said) > 30 or not said or any(isinstance(y.tag, str) and squeeze(y.text_content()) == said for y in x):
            continue
        head = _HEAD.fullmatch(said)
        if head:
            heads.append((MONTH[head["m"].lower().rstrip(".")], int(head["y"] or head["y2"] or 0)))
            monday = None
        elif _COLUMN.fullmatch(said) and monday is None:
            monday = said.lower().lstrip().startswith("m")
        number = re.fullmatch(r"0?([1-9]|[12]\d|3[01])(st|nd|rd|th)?", said)
        if not number:
            continue
        n, kind = int(number[1]), (x.tag, (x.get("class") or "").split(" ")[0])
        if n == 1 and (not 7 < len(run) < 28 or kind == run[0][1]):
            run = [(x, kind)]
            runs.append(run)
            out[x] = heads[:-7:-1], bool(monday)
        elif run and n == len(run) + 1 and kind == run[0][1]:
            run.append((x, kind))
    days = {}
    for run in runs:
        if len(run) < 28:
            continue
        said, monday = out[run[0][0]]
        # where the first day stands in its week: how many boxes are before it in the row, or in the whole month when there are no rows
        cell = run[0][0]
        while cell.getparent() is not None and not any(y is run[1][0] or y is run[7][0] for y in cell.getparent().iter()):
            cell = cell.getparent()
        row = [y for y in cell.itersiblings(preceding=True) if isinstance(y.tag, str)] if cell.getparent() is not None else []
        before = sum(int(y.get("colspan") or 1) if (y.get("colspan") or "1").isdigit() else 1 for y in row)
        for month, year in said:
            for y in [year] if year else (first.year, first.year + 1):
                begins = date(y, month, 1)
                length = ((begins + timedelta(32)).replace(day=1) - begins).days
                fits = before < 7 and (before + (0 if monday else 6)) % 7 == begins.weekday()
                if length == len(run) and (fits or year and not before):
                    days = {**days, **{x: begins + timedelta(n) for n, (x, _) in enumerate(run)}}
                    break
            else:
                continue
            break
    return days


_STAMP = re.compile(r"(?P<y>20\d\d)([-/]?)(?P<m>\d\d)\2(?P<d>\d\d)")


_ABOVE = re.compile(rf"\W*(?P<lead>events (?:for|in) )?{_M}\W*(?P<y>20\d\d)?\W*", re.I)
def evening(on, zone):
    """What the clock says here, in minutes, when a day begins in Greenwich."""
    there = datetime(on.year, on.month, on.day, tzinfo=timezone.utc).astimezone(ZoneInfo(zone) if isinstance(zone, str) else zone)
    return there.hour * 60 + there.minute


_NTH = re.compile(r"\W*(?P<d>[0-3]?\d)(?:st|nd|rd|th)(?:\W*(?:-|&|and|to)?\W*[0-3]?\d(?:st|nd|rd|th))*\W*", re.I)


_FULL = re.compile(rf"\b{_M}\s*(?P<d>[0-3]?\d)(?:st|nd|rd|th)?,?\s+(?P<y>20[012]\d)\b", re.I)


def marks(tree, first, boxes={}, weight=None, zone=None):
    """The smallest elements that hold a day: {element: (day, what speaks for it)}. Boxes are the days of a month drawn as a table."""
    found = {x: (on, 1) for x, on in boxes.items()}
    much, digit = weight or weighed(tree)
    for x in much:
        if not isinstance(x.tag, str) or x in found:
            continue
        stamp = x.get("datetime") or (x.get("content") if x.get("itemprop") == "startDate" else None)
        said = DAYS[3].match(stamp.strip()) if stamp else None
        if not said and x.tag in ("td", "div", "li", "section", "article"):  # a box for one day often says which one in a note to its scripts
            said = next((m for k, v in x.items() if re.match(r"data-.*(date|day|cell)", k) and (m := _STAMP.fullmatch(v.strip()))), None)
        if said:
            on, proof = day_of(said, first)
            if on and (greenwich := re.search(r"T(\d\d):(\d\d)(:[\d.]+)?(Z|[+-]00:?00)$", (stamp or "").strip())):  # there it is tomorrow already when evening comes here: what people read beside it counts
                read = squeeze(" ".join(x.itertext())) if much[x] < 260 else ""
                shown = next((day_of(m, on - timedelta(1))[0] for p in DAYS if (m := p.search(read))), None)
                if shown and abs((shown - on).days) < 2:
                    on = shown
                elif not shown and greenwich[1] < "09" and hours_of(read)[:1] != (int(greenwich[1]) * 60 + int(greenwich[2]),) and (
                        greenwich[1] + greenwich[2] != "0000" or zone and HOUR.fullmatch(read) and hours_of(read)[0] in (evening(on, zone), 960)):  # there nobody gave an hour, unless people read "6:00 pm" beside it: midnight in Greenwich is six in Chicago, and four where many of those who build pages sit
                    on -= timedelta(1)
            if on:
                found[x] = (on, 1)
                continue
        if much[x] > 260 or x not in digit:
            continue
        whole = squeeze(" ".join(x.itertext()))
        if not 3 <= len(whole) <= 260:
            continue
        for p in DAYS:
            m = p.search(whole)
            if m:
                on, proof = day_of(m, first)
                if on and not proof:  # the weekday often stands beside it, in an element of its own
                    for up in list(x.iterancestors())[:3]:
                        wider = squeeze(" ".join(up.itertext()))
                        if len(wider) > 60:
                            break
                        again = p.search(wider)
                        also, more = day_of(again, first) if again else (None, 0)
                        if also and more:
                            on, proof = also, more
                            break
                if on:
                    found[x] = (on, proof)
                break
    head = None  # "January 2027", and somewhere below it "15th"
    for x in much:
        if not isinstance(x.tag, str) or not 3 <= much[x] <= 40 or x in found:
            continue
        said = squeeze(" ".join(x.itertext()))
        if (m := _ABOVE.fullmatch(said)) and (m["y"] or m["lead"]):
            head = MONTH[m["m"].lower().rstrip(".")], int(m["y"] or 0)
        elif head and x in digit and (m := _NTH.fullmatch(said)):
            month, year = head
            for y in [year] if year else (first.year, first.year + 1):
                try:
                    on = date(y, month, int(m["d"]))
                except ValueError:
                    continue
                if year or -40 < (on - first).days < 325:
                    found[x] = (on, 1)
                    break
    # "Jan 9" on a page that also speaks of "Friday, January 9, 2026" is an evening of last year; and "Friday, January 8" on one that speaks of "January 8 - February 13, 2016"
    # is one of 2016, although 2027 has the same weekdays
    full = []
    for m in _FULL.finditer(tree.text_content()):
        try:
            full.append(date(int(m["y"]), MONTH[m["m"].lower()], int(m["d"])))
        except ValueError:
            pass
    told = lambda x, on: x in boxes or re.search(rf"\b{on.year}\b|/{on.year % 100}\b", " ".join([*(v for k, v in x.items() if k in ("datetime", "content") or k.startswith("data-")), squeeze(" ".join(x.itertext()))]))
    gone = defaultdict(set)
    for on in [*full, *(on for on, _ in found.values())]:
        if on < first - timedelta(300):
            gone[on.month, on.day].add(on.year)
    if gone:
        here = {x: on for x, (on, proof) in found.items() if on >= first - timedelta(40)}
        if len(gone) > max(2, 5 * len({on for on in here.values() if first <= on < first + timedelta(46)})) and not any(on >= first - timedelta(300) for on in full) and not any(told(x, on) for x, on in here.items()):
            # a page that tells of years gone by: what stands between two old dates is as old as they are, what stands above them all may be what comes next
            line = [x for x in tree.iter() if x in found]
            old = [n for n, x in enumerate(line) if x not in here]
            gone = defaultdict(lambda ys=set().union(*gone.values()): ys)
            here = {x: here[x] for n, x in enumerate(line) if x in here and old and old[0] < n < old[-1]}
        else:
            here = {x: on for x, on in here.items() if (on.month, on.day) in gone}
        fits = lambda on: any(on.replace(year=y).weekday() == on.weekday() for y in gone[on.month, on.day] if (on.month, on.day) != (2, 29))
        sure = {(on.month, on.day) for on in full if on >= first - timedelta(40)} | {(on.month, on.day) for x, on in here.items() if found[x][1] == 1 and (told(x, on) or not fits(on))}
        for x, on in here.items():
            if (on.month, on.day) not in sure and (not found[x][1] or fits(on)):
                del found[x]
    for x in [x for x in found if x.tag == "time" and x.get("datetime")]:  # "<time datetime=...><span>Jan 7</span> 7:30 PM</time>" is one piece
        inside = [y for y in x.iterdescendants() if y in found]
        if all(found[y][0] == found[x][0] for y in inside):
            for y in inside:
                del found[y]
    # only the innermost of nested ones
    outer = {a for x in found for a in x.iterancestors()}
    return {x: v for x, v in found.items() if x not in outer}


_TO = re.compile(r"\W*(to|thru|through|until)?\W*", re.I)


_CLOCK = re.compile(r"T([01]\d|2[0-3]):([0-5]\d)(:[\d.]+)?(?!.*(Z|[+-]00:?00)$)")


def stamped(x, y=None):
    """The hours in the notes of one or two <time>, when people read the same ones: "2:00 - 7:00pm" leaves out that the first is in the afternoon too."""
    out = []
    for t in (x, y):
        m = _CLOCK.search((t.get("datetime") or "").strip()) if t is not None and t.tag == "time" else None
        h, n = (int(m[1]), m[2]) if m else (None, None)
        out.append(h * 60 + int(n) if m and re.search(rf"\b{h % 12 or 12}(:{n})?(?!\d)" if n == "00" else rf"\b{h % 12 or 12}:{n}\b", t.text_content()) else None)
    start, end = out
    if start is not None and end is not None and (end - start) % 1440 > 720:
        return None, None  # "10:00 - 2:00pm", noted down as ten in the evening
    return start, end if start is None or end is None or end > start else end + 1440


_SHOWS = re.compile(r"\W*((upcoming |all |performance |show )?(performances?|dates?|times?|show ?times?|schedule|shows)(\W+(and|&) (times?|tickets?))?|(select|choose|pick) .*|when|calendar)\W*", re.I)
_HOUSE = re.compile(r"\b(hours?|open(ing)?|clos(ed|ing)|locations?|contact|visit(ing)?|information|about|holidays?)\b", re.I)
HEADS = ".//h1|.//h2|.//h3|.//h4|.//h5|.//h6"


def shared(x, block, under, much, sign):
    """The show whose evenings stand one by one in a list, with nothing beside each but its hour: (its card, its name, the element with the name)."""
    if any(fit(s) and not _SHOWS.fullmatch(s) for s in lines(block)):
        return None
    up = block.getparent()
    while up is not None and up.tag not in ("body", "html", "main") and much[up] <= 1800 and all(sign(y) == sign(x) for y in under[up]):
        for how in (HEADS, TITLED) if len(under[up]) > 1 else ():
            named = [(name, h, said) for h in up.xpath(how) if not under.get(h) and (said := " ".join(lines(h))) and not _SHOWS.fullmatch(said) and ((name := fit(said)) or _HOUSE.search(said))]
            if any(name for name, *_ in named):
                order = {y: n for n, y in enumerate(up.iter())}
                above = [k for k in named if order[k[1]] < order[x]]
                if len({name or said for name, _, said in named}) > 1:  # several shows below each other: the name above belongs to the evenings that follow it
                    named = above[-1:] if min(order[h] for _, h, _ in named) < min(order[y] for y in under[up]) else []
                return (up, *named[0][:2]) if named and named[0][0] and not _HOUSE.search(named[0][2]) else None
        up = up.getparent()
    return None


def dated(tree, at, first, last, loose=None, zone=None):
    """Events that stand beside their day, one block each, or in a list below it. Those without an hour go into loose."""
    weight = weighed(tree)
    boxes = grid(tree, first, weight)
    days = marks(tree, first, boxes, weight, zone)
    if not days:
        return
    if sum(proof for _, proof in days.values()) < 1:
        return  # the days on this page cannot be checked, or belong to another year
    ends = {}
    for x in [x for x in days if x.tag == "time"]:  # "Dec 30, 6pm - 8pm" in two of them: the second one is only the end
        y, between = x.getnext(), x.tail or ""
        if y is not None and y.tag == "span" and not re.search(r"\w", y.text_content()):  # Squarespace draws the dash
            y, between = y.getnext(), between + (y.tail or "")
        if x in days and y is not None and y in days and y.tag == "time" and re.fullmatch(r"\W*(to|until)?\W*", between) and days[y][0] >= days[x][0]:
            if days[y][0] > days[x][0] and not between.strip() and (hours_of(squeeze(y.text_content()))[0] or 0) >= 420:
                continue  # "Jan 7 7:30 PM", "Jan 8 7:30 PM": another evening of the same show, not the end of the first
            del days[y]
            ends[x] = y
    until = {}  # "Tue Jan 5" and "Sun Jan 10" beside each other: the first and the last day of a run
    for x in [x for x in days if loose is not None and x not in boxes]:
        y, between = x.getnext(), x.tail or ""
        if y is not None and y not in days and isinstance(y.tag, str) and not len(y) and _TO.fullmatch(y.text or ""):
            y, between = y.getnext(), f"{between}{y.text or ''}{y.tail or ''}"
        if x in days and y is not None and y in days and y.tag == x.tag and re.search(r"[-\u2013\u2014t]", between) and _TO.fullmatch(between) and days[x][0] < days[y][0] <= days[x][0] + timedelta(60):
            until[x] = days.pop(y)[0]
    sign = lambda x: (x.tag, x.get("class") or "")
    under = defaultdict(list)
    for x in days:
        for a in x.iterancestors():
            under[a].append(x)
    # "Every week", "Every month": whatever holds such a heading tells of more than one evening
    yearly = {a for x in weight[0] if isinstance(x.tag, str) and 8 < weight[0][x] < 30 and _YEARLY.fullmatch(squeeze(x.text_content())) for a in x.iterancestors()}
    seen, order, together = set(), list(days), []
    for n, x in enumerate(order):
        on, proof = days[x]
        if not first <= max(on, min(first, until.get(x, on))) <= last or proof < 0:
            continue
        block, before, above = x, len(seen), None
        crowded = lambda up: up.tag in ("body", "html", "main") or up in yearly or any(days[y][0] != on or sign(y) == sign(x) for y in under[up] if y is not x)
        while (up := block.getparent()) is not None and not crowded(up):
            if weight[0][up] > 1800 or len(squeeze(up.text_content())) > 1800:
                above = heading(up, block, crowded, weight[0])
                break
            block = up
        if x.tag != "time" or stamped(x)[0] is None:
            if any(y is not x and stamped(y, ends.get(y))[0] is not None for y in under[block]):
                continue  # the number of the day, above events that note their own hours
        parts = [block]
        if re.search(r"\bsold[ -]?out\b", squeeze(block.text_content()), re.I):
            continue
        name, named = above or name_of(block)
        if (not name or hours_of(" | ".join(lines(block)))[0] is None) and x not in boxes:
            # the day is a heading: what follows it, until the next day, belongs to it
            parts, y = [], block.getnext()
            while y is not None and not under.get(y) and y not in days and len(parts) < 40 and not regular(y, on):
                parts.append(y)
                y = y.getnext()
            if name and parts:
                parts = [block, *parts]
        told = " ".join(lines(x))
        clock = hours_of(told) if len(told) < 60 and not re.search(r"\b(doors?|open|from)\b", told, re.I) else (None, None)
        clock = stamped(x, ends.get(x)) if clock[0] is None else clock
        if clock[0] is not None and clock[1] is None and x in ends and (end := hours_of(squeeze(ends[x].text_content()))[0]) is not None:
            clock = clock[0], end if end > clock[0] else end + 1440
        for name, start, end, link, price, text, venue, beside in entries(parts, at, above, clock) if x not in until else ():
            key = (name.lower(), on, start)
            if key not in seen and start % 1440:  # midnight is what calendars write when nobody gave an hour
                seen.add(key)
                a = datetime(on.year, on.month, on.day) + timedelta(minutes=start)
                yield name, a, datetime(on.year, on.month, on.day) + timedelta(minutes=end) if end else None, link, price, False, text, venue, beside
        if len(seen) == before and x not in until and x not in boxes:
            start, end = clock if clock[0] is not None else hours_of(" | ".join(lines(block)))
            card = shared(x, block, under, weight[0], sign) if start is not None and start % 1440 and not (end and start < 1020 and end - start >= 300) else None  # "10 AM to 6 PM" is when a house is open
            if card:
                together.append((card, block, on, start, end))
        if loose is not None and len(seen) == before:
            name, named = above or name_of(block)
            link = link_of(block, named, at)
            path = re.sub(r"[\W_]", "", urllib.parse.unquote(link.split("?")[0]).lower())
            in_path = lambda s: len(k := re.sub(r"[\W_]", "", s.lower())) > 4 and k in path
            if name and not in_path(name):  # "Contemporary Jazz" is what it is filed under, its address ends in /chris-standring
                name = next((s for s in map(fit, lines(block)) if s and in_path(s) and not _HEAD.fullmatch(s) and not _NTH.fullmatch(s)), name)
            if name and link.split("#")[0].rstrip("/") != at.split("#")[0].rstrip("/") and not SHELF.search(link):
                nights = [int(d) for d in re.findall(r"\d+", told)] if _NTH.fullmatch(told) else [on.day]  # "7th-8th", "22nd & 23rd"
                nights = range(nights[0], nights[-1] + 1) if len(nights) == 2 and "-" in told and nights[0] < nights[1] else nights
                nights = [on + timedelta(d - on.day) for d in nights if on.day <= d < 29 or d == on.day] if x not in until else [max(on, first) + timedelta(n) for n in range((min(until[x], last) - max(on, first)).days + 1)]
                loose += [(name, d, link, venue_of(block, name), cost_in(" | ".join(lines(block)))) for d in nights]
    for (card, name, named), block, on, start, end in together:
        if (name.lower(), on, start) not in seen:
            seen.add((name.lower(), on, start))
            midnight, told = datetime(on.year, on.month, on.day), " | ".join(lines(block))
            yield name, midnight + timedelta(minutes=start), midnight + timedelta(minutes=end) if end else None, link_of(card, named, at), cost_in(told) or cost_in(" | ".join(lines(card))), False, told, venue_of(card, name), ""


_COST = r"\$\s?\d{1,3}(?:,\d{3})?(?:\.\d\d)?(?:\s*(?:-|\u2013|to|/)\s*\$?\s?\d{1,3}(?:\.\d\d)?(?![\d%]))?"
_IN = r"(?:cover|tickets?|tix|admission|entry|entrance|adv(?:ance)?|pre-?sale|(?:at the )?door|day of(?: show)?|dos|general|ga|per (?:person|ticket|couple)|pp|each|suggested|donation|students?|adults?|members?)\b"
COST = re.compile(rf"\b(?:{_IN[:-2]}|cost|price|fee)s?\b[^$|\d]{{0,20}}(?P<a>{_COST})|(?P<b>{_COST})\+?[\s/(-]{{0,3}}{_IN}|(?:^|\| )(?P<c>{_COST})\+?(?= \||$)|(?P<free>\bno cover\b|\bfree (?:admission|entry|event|show|live music|concert)\b|(?:^|(?<=\| ))free(?= \||$))", re.I)


def cost_in(text):
    """What it costs to come in, where a text says so. The price of a beer is not meant."""
    cost = COST.search(text)
    if cost and cost["free"] and re.search(r"\$[\s|]*[1-9]", text):
        return ""  # "$ 34 | FREE ENTRY": one of the two is only a label that a script hides
    return "" if not cost else "Free" if cost["free"] else squeeze(cost["a"] or cost["b"] or cost["c"])


def broken(x):
    """The lines of a paragraph as elements of their own, when they tell of an event each: "7pm Trivia<br>9pm Karaoke"."""
    if x.find("br") is None:
        return []
    rows = [lxml.html.Element("p")]
    rows[0].text = _ODD.sub("", x.text or "")
    for y in x:
        if y.tag == "br":
            rows.append(lxml.html.Element("p"))
            rows[-1].text = _ODD.sub("", y.tail or "")
        else:
            rows[-1].append(copy.deepcopy(y))
    rows = [r for r in rows if squeeze(r.text_content())]
    told = [r for r in rows if hours_of(" | ".join(lines(r)))[0] is not None and name_of(r)[0]]
    return told if len(told) > max(1, len(rows) * 0.6) else []


def portions(x):
    """The parts of an element that each tell of one event with an hour of its own."""
    timed = lambda y: hours_of(" | ".join(lines(y)))[0] is not None
    if not timed(x):
        return []
    kids = [y for y in x if isinstance(y.tag, str) and y.tag not in SKIP and timed(y)]
    if len(kids) > 1 and all(name_of(y)[0] for y in kids):
        return [p for y in kids for p in portions(y)]
    if len(kids) == 1 and x.tag != "a":  # only a wrapper, when the name stands inside with the hour
        named = name_of(x)[1]
        if named is not None and any(y is named for y in kids[0].iter()):
            return portions(kids[0])
    return broken(x) or [x]


_YEARLY = re.compile(r"\W*(every (week|month)|(weekly|monthly|recurring|regular) (events?|nights?|schedule|happenings))\W*", re.I)


def regular(x, on):
    """Whether an element below a day begins with what goes on all year: "Every week", or other days of the week than this one."""
    said = lines(x) if isinstance(x.tag, str) else []
    days = weekdays(said[0])[0] if said and len(said[0]) < 200 and re.search(r"days\b", said[0], re.I) else set()
    return bool(said) and (len(said[0]) < 30 and bool(re.search(r"\b(every (week|month)|weekly|monthly|recurring)\b", said[0], re.I)) or bool(days) and on.weekday() not in days)


def heading(up, block, crowded, much):
    """The name above an event that is told at length: the last heading before the part with the day, as long as nothing around them speaks of another day."""
    if any(fit(" ".join(lines(h))) for h in block.xpath(".//h1|.//h2|.//h3|.//h4")):
        return None
    for _ in range(5):
        if up is None or crowded(up) or much[up] > 9000:
            return None
        last = None
        for y in up.iter():
            if y is block:
                break
            if y.tag in ("h1", "h2", "h3", "h4") and (name := fit(" ".join(lines(y)))):
                last = name, y
        if last:
            return last
        up = up.getparent()
    return None


_THERE = re.compile(r"(?:.*[\s(])?\d{1,2}(?::[0-5]\d)?\s*[aApP]\.?[mM]\.?\s*(?:/|@|\bat\b)\s*(?P<place>(?:[Tt]he )?[A-Z\d][^/@|]{2,69})")


def after_hour(text, name):
    """The place that a line names after the hour: "7pm / Spectrum Center"."""
    m = _THERE.fullmatch(text)
    place = squeeze(m["place"]) if m else ""
    return place if place and len(place.split()) < 10 and place.lower() != name.lower() and undated(place) == place and not GENERIC.match(place) and not NOPLACE.search(place) and not re.match(r"\d+\W*$|\d+\+|\$", place) else ""


_TICKET = re.compile(r"\W*(?:(?:buy|get|book|tickets?|show(?:time|ing)?s?|screening|at|for|early|late|matinee|oc|cc|open|captions?|captioned|subtitled|dubbed|35 ?mm|70 ?mm|3d|imax|pm|am)\b\W*)*", re.I)


def apart(parts):
    """The hours that stand each in a link of its own, the way cinemas sell every showing and clubs an early and a late show: [(start, None)], in their order."""
    out, seen = [], set()
    for a in (a for x in parts for a in x.iter("a")):
        said = squeeze(a.text_content())
        m = HOUR.search(said) if 3 < len(said) < 40 else None
        if m and len(HOUR.findall(said)) == 1 and _TICKET.fullmatch(said[:m.start()] + " " + said[m.end():]) and (start := hours_of(m[0])[0]) is not None:
            link = (a.get("href") or "").strip()
            if not link or link.startswith(("#", "javascript")) or link in seen:
                return []
            seen.add(link)
            out.append((start + 1440 if out and start < 300 and out[-1][0] >= 1080 else start, None))  # "9:50 PM", "12:15 AM": still the same night
    return out if len({start for start, _ in out}) > 1 else []


def entries(parts, at, above=None, clock=(None, None)):
    """The events inside some neighboring elements that share one day. Above is the name of what they tell, when it stands outside of them, and clock the hours that stand beside the day."""
    whole = [x for x in parts if isinstance(x.tag, str)]
    text = [s for x in whole for s in lines(x)]
    if not text:
        return
    timed = [p for x in whole for p in portions(x)]
    # several events under one day: every part with an hour and a name of its own
    if not above and len(timed) > 1 and all(name_of(x)[0] for x in timed):
        for x in timed:
            yield from entries([x], at)
        return
    joined = " | ".join(text)
    start, end = clock if clock[0] is not None else hours_of(joined)
    name = named = None
    venue = next((v for v in map(venue_of, whole) if v), "")
    for x in whole:
        name, named = above or name_of(x, venue)
        if name:
            break
    if not name or start is None:
        return
    venue = venue or next((v for v in (after_hour(s, name) for s in text) if v), "")
    price = cost_in(joined)
    link = next((k for k in (link_of(x, named if above or any(named is y for y in x.iter()) else None, at) for x in whole) if k != at), at)
    beside = next((s for s in map(fit, lines(named)) if s and s != name and s not in name), "") if named is not None and not venue else ""
    for start, end in (apart(whole) if clock[0] is None else []) or [(start, end)]:
        yield name, start, end, link, price, joined, venue, beside


def weekdays(text):
    """The days of the week a line speaks of, "Thu-Sat" and "Fri & Sat" included, and whether it says that they come back."""
    days, n = set(), {}
    for m in re.finditer(rf"\b{_W}", text, re.I):
        n[m.start()] = (next(i for i, k in enumerate(("mon", "tue", "wed", "thu", "fri", "sat", "sun")) if m["w"].lower().startswith(k)), m.end(), m[0].lower().endswith("days"))
    spots = sorted(n)
    for a, b in zip(spots, spots[1:]):
        if re.fullmatch(r"\s*(-|\u2013|\u2014|to|thru|through)\s*", text[n[a][1]:b], re.I):
            days |= {(n[a][0] + k) % 7 for k in range((n[b][0] - n[a][0]) % 7 + 1)}
    if re.search(r"\b(nightly|every (night|day|evening)|7 (nights|days) a week)\b", text, re.I):
        return set(range(7)), True
    days |= {v[0] for v in n.values()}
    again = len(days) > 1 or any(v[2] for v in n.values()) or bool(re.search(rf"\b(every|each|weekly)\b|{_W}\s+nights?\b|{_W}\s*[:|\u2013-]|[:|\u2013-]\s*{_W}\s*($|[@|]|\d)".replace("P<w>", ":"), text, re.I))
    return days, again


# Words that stand before a weekly night without being part of its name.
BESIDE = re.compile(r"(TVs?|upcoming|next|new|miss|catch|nightly|tonight|see|more|great|grill|bar|pub|food|specials?|menu|home|events?|come|join|open|free|happy|hour|[ap]m|music|every|each|and|with|for|the|our|a|at|on|of|we|have|hosts?|hosted|featuring|enjoy|play|weekly|kitchen|patio|night|"
                    + "|".join(WEEK) + r")", re.I)


def called(what):
    """A weekly night's name without the sentence it stands in: "Geeks Who Drink Trivia" stays, "TVs and 7pm KARAOKE" is karaoke."""
    before, lead = [], what["lead"].split()
    while lead:
        w = lead.pop()
        if w.lower() in ("of", "the") and lead and re.fullmatch(r"[A-Z][a-z'\u2019]+", lead[-1]) and before:  # "Out of Bounds Trivia"
            before.insert(0, w)
            continue
        if w.lower() == "new" and before and re.fullmatch(r"talents?|faces|voices|material|music|jokes|comics|comedians|orleans|york|wave|moon|jack|year\W?s?", before[0], re.I):  # "New Talent Open Mic"
            before.insert(0, w)
            break
        if not re.fullmatch(r"[A-Z][A-Za-z'\u2019&-]*", w) or w.endswith("-") or BESIDE.fullmatch(w):
            break
        before.insert(0, w)
    while before and before[0].lower() in ("of", "the"):
        before.pop(0)
    return squeeze(" ".join([*before, what["core"] + (what["rest"] or "")]))


# When a house is open says nothing about when something is on in it.
OPEN = re.compile(r"\b((we'?re|we are|is|are) open|open (daily|every|until|7|seven|mon|tue|wed|thu|fri|sat|sun)\w*|hours|kitchen|happy hour|brunch|breakfast|delivery|pick-?up|reservations?)\b", re.I)
_OPENS = re.compile(r"\b(opens?|opening|open (daily|every|until)|closed?|hours|kitchen|happy hour|brunch|lunch|dinner|specials?)\W*(?:(?:from|at|on|is|are|:)\W*)*$", re.I)


_FIRST = re.compile(r"\bfirst (two|three|four|[234])\b(?=\W+(?:mon|tue|wed|thu|fri|sat|sun))", re.I)


_LONG = re.compile(r"\b(?:holiday|long[- ]weekend) (?:weekend )?sundays?\b|\bsundays? (?:before|of|on) (?:a |all |every |each )?(?:monday )?(?:holidays?|long weekends?)\b", re.I)  # "Holiday Sundays: no work on Monday?"


def monday_off(on):
    """Whether most people are off on this Monday: a holiday that is always on a Monday, or one that falls on it or on the Sunday before."""
    nth = (on.day + 6) // 7
    if (on.month, nth) in ((1, 3), (2, 3), (9, 1), (10, 2)) or on.month == 5 and on.day > 24:
        return True
    return any((d.month, d.day) in ((1, 1), (6, 19), (7, 4), (11, 11), (12, 25)) for d in (on, on - timedelta(1)))


def turns(day, said, first, last):
    """The midnights before every such weekday in these weeks, or only before those that a "1st and 3rd" in the words allows."""
    weeks = {int(m[0][0]) if m[0][0].isdigit() else ("first", "second", "third", "fourth", "last").index(m[0].lower()) + 1 for m in ORDINAL.finditer(said)}
    if m := _FIRST.search(said):  # "the first 3 Saturdays of every month"
        weeks |= {*range(1, 1 + ({"two": 2, "three": 3, "four": 4}.get(m[1].lower()) or int(m[1])))}
    on, long_only = first + timedelta((day - first.weekday()) % 7), day == 6 and _LONG.search(said)
    while on <= last:
        if (not weeks or (on.day + 6) // 7 in weeks or 5 in weeks and (on + timedelta(7)).month != on.month) and not (long_only and not monday_off(on + timedelta(1))):
            yield datetime(on.year, on.month, on.day)
        on += timedelta(7)


_ANY = _W.replace("?P<w>", "?:")
_DAY_NAMED = r"(?:(?:mon|tues|wednes|thurs|fri|satur|sun)days?|mon|tues?|weds?|thu(?:rs?)?|fri|sat)"
_OF_THE_WEEK = re.compile(rf"\b(?:every|each|on)\s+{_DAY_NAMED}\b|\b(?:mon|tues|wednes|thurs|fri|satur|sun)days\b|\b{_DAY_NAMED}\b[\s,.@:\u00b7\u2022\u2013\u2014-]*(?:(?:doors?|at|from|starts?|nights?|evenings?)\W+)*\d{{1,2}}(?::\d\d)?\s*[ap]\.?m\b", re.I)


_DAYS_OF = re.compile(r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\W{0,3}\d{1,2}\b", re.I)  # "December: 4-6, 10-23, 26-31"

_INTO = re.compile(rf"(?:\b(?:to|till?|until|ends?)|[-\u2013\u2014])\s*(?:1[0-2]|[1-9])(?::\d\d)?\s*a\.?m\.?,?\s+{_DAY_NAMED}\b", re.I)


def elsewhen(told, on):
    """Whether an entry's own lines say on which days of the week it is, and this one isn't among them. Lines with a date of their own are taken at their word."""
    parts, said = told.split(" | "), set()
    if any(_DAYS_OF.search(x) or any(p.search(x) for p in DAYS) for x in parts):
        return False
    for x in parts:
        days, _ = weekdays(x)
        if days and not OPEN.search(x):
            if _INTO.search(x):  # "10 PM to 2 AM Mon" is Sunday's night
                days = days | {(d - 1) % 7 for d in days}
            if on.weekday() in days:
                return False
            if not undated(x) or _OF_THE_WEEK.search(x) and hours_of(x)[0] == on.hour * 60 + on.minute:
                said |= days
    return bool(said)


_SET = re.compile(rf"\b{_ANY}(?:\s*(?:,?\s*(?:and|or|to|thru|through)\b|[-\u2013\u2014,&+/])\s*{_ANY})*|\b(?:nightly|daily|every (?:single )?(?:night|day|evening)|(?:7|seven) (?:nights|days)(?: a week)?)\b", re.I)
_AND = re.compile(r"[\s,&+/|\u2013\u2014-]*(?:\b(?:and|or|plus|to|till?|until|n)\b)?[\s,&+/|\u2013\u2014-]*", re.I)
_PM = re.compile(r"(?:\bat|@)\s*(?P<h>1[01]|[5-9])(?::(?P<n>[0-5]\d))?\b(?![:.]?\d|\s*(?:[ap]\.?m|%|st|nd|rd|th)\b)", re.I)  # "Trivia is on Monday at 7:30"
_NTHS = re.compile(r"\b(?:every|each|(?:the )?(?:1st|2nd|3rd|4th|first|second|third|fourth|last)|(?:(?:of|in) )?(?:the|each|every|per)? ?months?)\b", re.I)  # "1st & 3rd Sundays of the month"
_THIS = re.compile(rf"\b(?:this|next|tonight|tomorrow)\b(?:\W+{_ANY})?", re.I)
_FARE = re.compile(r"\$\s?\d|\bspecials? (?:start|begin|run)|\b(specials?|cocktails?|beers?|pints?|wings|margaritas?|shots?|buckets?|pitchers?|food|drinks?|tacos?|burgers?|wines?|pizzas?)\b(?!.*\b(starts?|begins?|show|cover|tickets?)\b)", re.I)  # until when the wings are cheap
_EACH = re.compile(rf"\W*(?:(?:join us|come|held|happens|happening|starts|when|days?|on)\W+){{0,2}}(?:every|each|{_ANY}(?<=s)\b)(?!\s+(?:night|day|evening)\b)", re.I)  # "Join us every Tuesday in the taproom"
_MANY = re.compile(r"\b(live|acoustic|karaoke|dj|djs|piano|jazz|blues|band|bands|music|entertainment)\b", re.I)  # what a house may well have on most nights


_ON = re.compile(r"[^\u00b7\u2022|;,]*\b(?:on|every|each)\s+(?:the\s+)?(?:(?:1st|2nd|3rd|4th|first|second|third|fourth|last)\s+)?", re.I)


def pieces(line):
    """A line that tells of several nights, "Tuesday trivia 7pm - Thursday karaoke 10pm", cut into one piece for each."""
    spots = [(m.start(), m.end(), "day") for m in _SET.finditer(line)]
    for m in WEEKLY.finditer(line):
        if spots and spots[-1][2] == "what" and not line[spots[-1][1]:m.start("core")].strip():
            spots[-1] = spots[-1][0], m.end(), "what"  # "First Friday Art Walk"
        else:
            spots.append((m.start("core"), m.end(), "what"))
    spots += [(m.start(), m.end(), "hour") for p in (SPAN, LATE, HOUR) for m in p.finditer(line)]
    joined = []
    for spot in sorted(spots):
        if joined and joined[-1][2] == spot[2] and (spot[0] < joined[-1][1] or _AND.fullmatch(line[joined[-1][1]:spot[0]])):
            joined[-1] = joined[-1][0], max(joined[-1][1], spot[1]), spot[2]
        else:
            joined.append(spot)
    days, whats = ([x for x in joined if x[2] == kind] for kind in ("day", "what"))
    if not whats:
        return []
    if len(days) < 2 and len(whats) < 2:
        return [line]
    lead = joined[0][2]
    if lead == "day" and len(days) > 1:
        between = [[w for w in whats if a[1] <= w[0] and (b is None or w[1] <= b[0])] for a, b in zip(days, [*days[1:], None])]
        cuts = [days[0], *(past[-1] if past and not own and (len(past) > 1 or _ON.fullmatch(line[past[-1][1]:d[0]])) else d for d, past, own in zip(days[1:], between, between[1:]))]  # "Saturday karaoke 9pm, drag bingo every Thursday"
    elif lead == "hour" and len(whats) > 1 and len(days) > 1:
        cuts = [x for x in joined if x[2] == "hour"]
    elif len(whats) > 1:
        cuts = whats
    else:
        return [line]  # one night, and several times when it is on
    ends = [max((x[1] for x in joined if x[1] <= c[0]), default=0) for c in cuts]  # a name begins right after what was told before it
    starts = [c[0] if c[2] != "what" else e + len(re.match(r"[\s,.;:!|&\u00b7\u2022\u2013\u2014-]*(?:and\s+)?", line[e:c[0]])[0]) for c, e in zip(cuts, ends)]
    starts[0] = 0
    out = [line[a:b] for a, b in zip(starts, [*starts[1:], len(line)])]
    if len(days) == 1 and cuts is whats and (days[0][1] <= whats[0][0] or days[0][0] >= whats[-1][1]):  # "Thursday: trivia 7pm, karaoke 9pm"
        nth = [m.start() for m in ORDINAL.finditer(line[:days[0][1]])]  # "the third Wednesday of the month for trivia and bingo"
        own = line[min(nth, default=days[0][0]):days[0][1]]
        out = [x if own in x else f"{own}: {x}" for x in out]
    return out


_PMS = re.compile(r"\b(?:(?:mon|tues|wednes|thurs|fri|satur|sun)days|(?:every|each) (?:mon|tues|wednes|thurs|fri|satur|sun)day|(?:mon|tues|wednes|thurs|fri|satur|sun)day (?:nights?|evenings?))\b[,:\s]*(?:from )?(?P<h>[5-8])(?::(?P<n>[0-5]\d))?\s*(?:-|\u2013|\u2014|to|until|till)\s*(?P<h2>1[0-2]|[6-9])(?::(?P<n2>[0-5]\d))?\b(?![:.]?\d|\s*(?:[ap]\.?m|%|st|nd|rd|th|year|years|yrs?|mi|miles?)\b|\s*[-/]\s*\d)", re.I)  # "Trivia, Wednesdays 6-9"
_BAR_OPENS = re.compile(r"\b(?:bar|kitchen|taproom|food|store|shop|caf[e\u00e9]|restaurant|house|we)(?:'s| is| are)?(?: opens?)?\s*$", re.I)  # "The bar opens at 5"
_HAPPY = re.compile(r"\bhappy hours?\b\W*(?:(?:from|until|till?|is|daily|all day|every day)\W*)*\d[\d:.]*\s*(?:[ap]\.?m\b\.?)?(?:\s*(?:-|\u2013|\u2014|to|until|till?)\s*(?:\d[\d:.]*\s*(?:[ap]\.?m\b\.?)?|close|midnight))?", re.I)

_DOORS = re.compile(r"\b\d{1,2}(?::[0-5]\d)?\s*[ap]\.?m\b\.?\W*doors?\b(?!\s*[:@\d])(?=.*\d\s*[ap]\.?m\b)", re.I)  # "6:30pm doors - 7:30pm showtime"


def hour_in(said):
    """When something begins and ends, also where it only says "at 7:30": nobody holds a quiz in the morning."""
    said = _DOORS.sub(" ", _HAPPY.sub(" ", said))
    start, end = hours_of(said)
    if start is None and (m := _PMS.search(said)):
        start, end = (int(m[h]) * 60 + int(m[n] or 0) + 720 for h, n in (("h", "n"), ("h2", "n2")))
        end = end if start < end else None
    elif start is None and (m := next((m for m in _PM.finditer(said) if not _BAR_OPENS.search(said[:m.start()])), None)):
        start = int(m["h"]) * 60 + int(m["n"] or 0) + 720
    return start, end


_OFF = re.compile(r"\b(postponed|cancell?ed|on (?:hold|hiatus|(?:a )?break)|suspended|discontinued|no longer|channel \d+)\b", re.I)
_MON = _M.replace("?P<m>", "?:")
_SEASON = re.compile(rf"\b(?P<a>{_MON})\W*(?:-|\u2013|\u2014|\b(?:to|thru|through|until)\b)\W*(?P<b>{_MON})(?!\W*\d)|\b(?P<how>through|thru|until|till|in|during)\s+(?:the end of |early |mid-?|late )?(?P<c>{_MON})(?!\W*\d)", re.I)


def in_season(said, first, last):
    """Whether what is said about a weekly night, "through August", "April to October", lets it be on in these weeks."""
    now = {(first.month + k - 1) % 12 + 1 for k in range((last.year - first.year) * 12 + last.month - first.month + 1)}
    if _OFF.search(said) or re.search(r"\b(monthly|(every|each) month)\b", said, re.I) and not (ORDINAL.search(said) or _FIRST.search(said)) or re.search(r"\bsummer\b", said, re.I) and not now & {6, 7, 8, 9}:
        return False
    for m in _SEASON.finditer(said):
        a, b, c = (MONTH[m[k].lower().rstrip(".")] if m[k] else 0 for k in "abc")
        if a and not now & {(a + k - 1) % 12 + 1 for k in range((b - a) % 12 + 1)} or c and (c not in now if m["how"].lower() in ("in", "during") else (c - first.month) % 12 > 5):
            return False
    return True


def weekly(tree, at, first, last):
    """Nights that come back every week, where the page says so in words and gives an hour.

    Best is a line that names the night, its day and its hour. Where one of them is missing, the lines around it are asked, but only as long
    as they can mean nothing else: the hours a house is open, another day and another night end the search."""
    said, inside, whole, whose = [], [], [], []
    for line, x in zip(lines(tree, whose), whose):
        for part in [line] if len(line) < 100 else re.split(r"(?<=[.!?;])(?<![ap]\.m\.)\s+", line, flags=re.I):
            if part:
                said.append(part)
                inside.append(x)
                whole.append(part == line)
    size = range(len(said))
    what = [list(WEEKLY.finditer(x)) for x in said]
    sets = [list(_SET.finditer(x)) for x in said]
    days = [weekdays(x)[0] if s else set() for x, s in zip(said, sets)]
    hours = [hour_in(x) for x in said]
    dated = [any(p.search(x) for p in DAYS[:3]) for x in said]
    beside = lambda k, js: all(j in size and len(said[j]) < 16 for j in js) and any(p.fullmatch(" ".join(said[j] for j in js)) for p in DAYS[:3])
    dated = [dated[k] or bool(days[k]) and any(beside(k, js) for js in ((k + 1,), (k + 1, k + 2), (k - 1,), (k - 2, k - 1))) for k in size]  # "Fri", "Jan" and "1" below each other
    only = [bool(days[k]) and not dated[k] and len(said[k]) < 60 and not undated(_NTHS.sub(" ", said[k])) for k in size]  # nothing but days, and perhaps an hour
    tells = [bool(days[k]) and not dated[k] and len(said[k]) <= 220 and (only[k] or bool(what[k]) or bool(_EACH.match(said[k]) or ORDINAL.match(said[k])) or hours[k][0] is not None and len(said[k]) < 60 and not OPEN.search(said[k])) for k in size]
    bare = [only[k] and hours[k][0] is None for k in size]
    only = [only[k] and not (bare[k] and any(all(j in size and bare[j] for j in three) for three in ((k - 2, k - 1), (k - 1, k + 1), (k + 1, k + 2)))) for k in size]  # "Mon", "Tue", "Wed" on top of a calendar
    kind = lambda m: {"trivia"} if re.search(r"trivia|quiz", m["core"], re.I) else telling(m["core"]) or {m["core"].lower()}
    same = lambda k, m: not what[k] or any(kind(x) & kind(m) for x in what[k])
    # opening hours: lines below each other that also say when it ends, and no night named between them
    until = [only[k] and (hours[k][1] is not None or bool(LATE.search(said[k]))) for k in size]
    table = [until[k] and any(j in size and until[j] and days[j] != days[k] and not any(what[i] for i in range(min(j, k), max(j, k) + 1)) for j in (k - 2, k - 1, k + 1, k + 2)) for k in size]
    clear = lambda k, m: k in size and len(said[k]) <= 220 and not dated[k] and not table[k] and not OPEN.search(said[k]) and not SOMETIMES.search(said[k]) and same(k, m)

    def above(n, m):
        passed = None  # "Taco Tuesday" below "Tuesday" is still Tuesday
        for k in range(n - 1, max(-1, n - 7), -1):
            if days[k] and (only[k] or what[k]):
                return k if clear(k, m) and len(sets[k]) == 1 and passed in (None, days[k]) else None
            if days[k] and (len(days[k]) > 1 or passed not in (None, days[k])):
                return None
            passed = days[k] or passed
        return None

    def below(n, m):
        for k in range(n + 1, n + 4):
            if not clear(k, m):
                return None
            if days[k]:
                return k if len(sets[k]) == 1 and tells[k] else None
        return None

    is_day = [only[k] and not table[k] for k in size]
    is_night = [bool(what[k]) and len(said[k]) <= 120 for k in size]
    is_hour = [len(said[k]) <= 120 and (hours[k][0] is not None or bool(re.search(r"\bclosed\b", said[k], re.I))) for k in size]
    is_name = lambda k: k in size and not (is_day[k] or is_night[k] or is_hour[k]) and len(said[k]) <= 60 and bool(fit(said[k]))  # perhaps a night that WEEKLY does not know

    is_title = lambda k: is_name(k) and len(said[k].split()) <= 7 and not re.search(r"[.!?,;:]", said[k])

    def around(n):
        """The first and the last line of the list that this line belongs to: no more than two lines in a row say nothing of days, nights or hours."""
        ends = []
        for step in (-1, 1):
            end, k = n, n + step
            while k in size and abs(k - end) < 4:
                end = k if is_day[k] or is_night[k] or is_hour[k] else end
                k += step
            ends.append(end)
        return ends

    def costs(top, bottom):
        """How much in a list stays without its other half if every day stands before what is on, and how much if it stands behind it."""
        spots = [k for k in range(top, bottom + 1) if is_day[k]]
        if not spots:
            return 0, 0
        half = lambda part, name: 0 if any(is_night[k] for k in part) else 0.25 if is_name(name) else 0.5 if any(is_hour[k] for k in part) else 1
        first, then = sum(is_night[top:spots[0]]), sum(is_night[spots[-1] + 1:bottom + 1])
        for k, before, after in zip(spots, [top - 1, *spots], [*spots[1:], bottom + 1]):
            up, down = range(before + 1, k), range(k + 1, after)
            own, next_hour = hours[k][0] is not None, k + 1 in size and is_hour[k + 1]
            first += half(down, k + 1 + next_hour) + (0 if own or any(is_hour[j] for j in down) else 0.5)
            then += half(up, k - 1) + (0 if own or any(is_hour[j] for j in up) or next_hour and not is_night[k + 1] else 0.5)
        return first, then

    @cache
    def of_the_page():
        """The same for all lists of the page together."""
        first = then = n = 0
        while n in size:
            if is_day[n] or is_night[n] or is_hour[n]:
                n, bottom = around(n)
                a, b = costs(n, bottom)
                first, then, n = first + a, then + b, bottom
            n += 1
        return first, then

    @cache
    def way(k):
        """From the page down to the element a line begins in."""
        return [inside[k], *inside[k].iterancestors()][::-1]

    def shared(j, k):
        """How deep in the page the smallest box lies that holds both lines."""
        return next((i for i, (x, y) in enumerate(zip(way(j), way(k))) if x is not y), min(len(way(j)), len(way(k))))

    @cache
    def rank(k):
        """Whether a line is a heading."""
        return any(x.tag in ("h1", "h2", "h3", "h4", "h5", "h6") for x in way(k)[-5:])

    def taken(k, n, m):
        """Whether the day in line k belongs to another night than the one in line n."""
        if not same(k, m):
            return True
        for j in range(min(n, k - 3), max(n, k + 3) + 1):
            if j not in size or j in (k, n):
                continue
            closer, between = shared(j, k) > shared(n, k), min(n, k) < j < max(n, k)
            if closer and is_night[j] and not same(j, m) or is_title(j) and (closer and (between or abs(j - k) == 1 < abs(n - k)) or between and n < k and rank(j) and not rank(n)):
                return True
        return False

    def day_line(n, m, start, part):
        """The line above or below a night that names its day. None if nobody could tell which of them does."""
        up = next((k for k in range(n - 1, max(-1, n - 7), -1) if tells[k]), None)
        down = next((k for k in range(n + 1, n + 5) if k in size and tells[k]), None)
        up, down = (None if k is None or taken(k, n, m) else k for k in (up, down))
        if up is None or down is None:
            k = above(n, m) if up is not None else below(n, m) if down is not None else None
            return None if k is None or taken(k, n, m) else k
        first, then = shared(n, down), shared(n, up)  # every night in a box of its own
        depth, (top, bottom) = min(first, then), around(n)
        while top < up and shared(top, n) < depth:
            top += 1
        while bottom > down and shared(bottom, n) < depth:
            bottom -= 1
        if first == then and down - n == 1 < n - up and start is None and hours[down][0] is not None and len(part) <= 40:
            first, then = 1, 0  # "Live Music", and right below it "Fridays 7pm"
        for x, y in ((first, then), costs(top, bottom), of_the_page()):
            if x != y:
                a, b = above(n, m), below(n, m)
                if days[up] == days[down]:
                    return next((k for k in ((a, b) if x < y else (b, a)) if k is not None), None)
                return a if x < y else b
        return None

    def of_another(k, n, m):
        """Whether the hour in line k stands in one box with the heading of something else."""
        return not rank(n) and any((is_title(j) or is_night[j] and not same(j, m)) and rank(j) and shared(j, k) > shared(n, k) for j in range(n + 1, k))

    def named(k, on):
        """A line as the name of a night that WEEKLY does not know, or "" if it is none."""
        name = fit(said[k])
        if k and re.search(r"\b(on|at|in|of|with|the|and|for|by|from|&)$", said[k - 1], re.I) and (k + 1 not in size or shared(k - 1, k) > shared(k, k + 1)):
            name = fit(f"{said[k - 1]} {said[k]}")  # a heading on two lines
        if len(name) > 60 or len(name.split()) > 8 or re.search(r"[.!?]\s|[,:.\u2192]$|^(see|view|meet|join) |^(our |the )?menus?$", name, re.I) or ": " in name and not rank(k) or not re.match(r"[A-Z\d\"'\u201c]", name) or OPEN.search(name) or weekdays(name)[0] and not weekdays(name)[0] & on:
            return ""
        return name

    def hour_near(n, m, on, before):
        """The hour of a night whose day is known: in the lines below, as long as they don't speak of another day, or else between it and its day."""
        for k in range(n + 1, n + 4):
            if not clear(k, m) or days[k] - on:
                break
            if before is not None and bare[k] or sets[k] and not days[k]:
                break  # the next night of the same day, or "Daily 5PM - 7PM"
            if hours[k][0] is not None and (what[k] or only[k] or not _FARE.search(said[k])):
                return None if of_another(k, n, m) else k
        if before is not None:
            return next((k for k in range(n - 1, before, -1) if clear(k, m) and hours[k][0] is not None and not undated(said[k])), None)
        for k in range(n - 1, max(-1, n - 4), -1):
            if not clear(k, m) or days[k] != on:
                return None
            if hours[k][0] is not None:
                return k  # "EVERY TUESDAY 6:30-8:30 PM", and below it "Live music every Tuesday"
        return None

    used = set()  # days that belong to a night of the kinds that WEEKLY knows
    found = []  # how sure, the night, its days, start and end, the lines that say so
    for n in size:
        if not what[n] or len(said[n]) > 320:
            continue
        cut = pieces(said[n])
        listed = len(sets[n]) > 1 or any(_YEARLY.fullmatch(x) for x in said[max(0, n - 6):n])
        for part in cut:
            part = re.sub(r"\([^)]*\b(sometimes|some|select|certain|occasional\w*)\b[^)]*\)", " ", part, flags=re.I)  # "Tue-Fri (sometimes Saturdays)"
            if SOMETIMES.search(part) or any(p.search(part) for p in DAYS[:3]):
                continue
            groups, names = list(_SET.finditer(part)), []
            for m in WEEKLY.finditer(part):
                if names and not part[names[-1][0].end():m.start("core")].strip():
                    names[-1][1] += " " + m["core"] + (m["rest"] or "")  # "J Street Trivia Bingo Night"
                else:
                    names.append([m, called(m)])
            for m, name in names:
                if len(groups) > 1:  # "Karaoke Thursdays 9pm, Saturdays 10pm"
                    for g, following in zip(groups, [*groups[1:], None]):
                        own = part[g.start():following.start() if following else len(part)]
                        start, end = hour_in(own)
                        if start is not None and not _OPENS.search(part[:g.start()]) and not OPEN.search(own):
                            found.append((0, 0, m, name, weekdays(g[0])[0], start, end, own))
                    continue
                beside = part[max(part.rfind(c, 0, m.start("core")) for c in "\u00b7\u2022|;") + 1:min(k if (k := part.find(c, m.end())) >= 0 else len(part) for c in "\u00b7\u2022|;")]
                start, end = hour_in(beside)
                start, end = (start, end) if start is not None else hour_in(part)
                on, again = weekdays(part)
                if on and start is not None:
                    if (again or listed or ORDINAL.search(part) or re.search(rf"\b(?:is|are) (?:on|every) {_ANY}|{_ANY}\s+(?:night\s+)?(?:[\w'&-]+\s+)?{re.escape(m['core'])}", part, re.I)) and not _THIS.search(part) and not (_OPENS.search(part[:groups[0].start()]) if groups else False):
                        found.append((0, 0, m, name, on, start, end, part))
                    continue
                if part is not cut[-1] or len(on) > 2 and not _MANY.search(m["core"]):
                    continue
                if on:
                    k = hour_near(n, m, on, None)
                    if k is not None and not _THIS.search(part):
                        found.append((1, 0, m, name, on, *hours[k], f"{part} | {said[k]}"))
                    continue
                day = day_line(n, m, start, part)
                used.add(day)
                if day is None or len(days[day]) > 2 and not _MANY.search(m["core"]) or _THIS.search(said[day]):
                    continue
                if len(said[n]) > 60 and not said[n].lower().startswith(name.lower()) and 0 < day < n and rank(day - 1) and not rank(n) and (head := named(day - 1, days[day])):
                    name = head
                far = bool(len(said[n]) > 60 or re.search(r"[.!?,](\s|$)", said[n])), -shared(n, day)  # a name rather than a sentence, and the closest one
                if start is not None:
                    found.append((2, far, m, name, days[day], start, end, f"{said[day]} | {part}"))
                    continue
                k = day if hours[day][0] is not None else hour_near(max(n, day), m, days[day], day if day < n else None)
                if k is not None:
                    found.append((3, far, m, name, days[day], *hours[k], f"{part} | {said[day]} | {said[k]}"))
    seen = set()
    for sure, _, m, name, on, start, end, near in sorted(found, key=lambda f: (f[0], f[1] or (False, 0))):
        name = name[:1].upper() + name[1:]
        if start < 840 or not in_season(near, first, last) or sure > 2 and len(on) > 1 and any(f[0] < 3 and kind(f[2]) & kind(m) for f in found):
            continue  # the page says it better elsewhere
        for day in sorted(on):
            key = "live" if re.match("live|acoustic", m["core"], re.I) else name.lower(), day
            if key in seen or any(k[1] == day and k[0] != "live" and telling(k[0]) & kind(m) for k in seen):
                continue
            seen.add(key)
            for a in turns(day, near, first, last):
                yield name, a + timedelta(minutes=start), a + timedelta(minutes=end) if end else None, at, "", True, near, "", ""
    # "The Sunday Company Show", and right below it "Sundays @ 7:30pm": opening hours always say when they end, a show only when it begins
    own = []  # name, days, start, end, the line
    for n in size:
        line = said[n]
        if n in used or dated[n] or len(line) > 60 or not (re.search(r"days\b|\bevery\b", line, re.I) or ORDINAL.search(line)) or not _TIMES.fullmatch(_NTHS.sub(" ", line)):
            continue
        (start, end), (on, _) = hours_of(line), weekdays(line)
        if start is None or end and (end - start > 300 or table[n]) or start < 960 or len(HOUR.findall(line)) > 1 or not in_season(line, first, last):
            continue
        up, down = (k in size and whole[k] and named(k, on) for k in (n - 1, n + 1))
        inner = shared(n + 1, n) - shared(n - 1, n) if 0 < n < len(said) - 1 else 0
        if inner > 0 and not (up and rank(n - 1) and down):  # the box begins with the day, and what is on stands below it
            up = ""
        name = up or inner > 0 and rank(n + 1) and down
        if not name or end and not (rank(n + 1) if name == down else rank(n - 1)):
            continue
        own.append((name, on, start, end, line))
    school = len({name for name, _, _, end, _ in own if end}) > 6  # so many hours that end are classes
    for name, on, start, end, line in own:
        for day in on:
            if (name.lower(), day) not in seen and not WEEKLY.search(name) and not (end and school):
                seen.add((name.lower(), day))
                for a in turns(day, line, first, last):
                    yield name, a + timedelta(minutes=start), a + timedelta(minutes=end) if end else None, at, "", True, f"{name} | {line}", "", ""


_TIMES = re.compile(rf"(?:\W|\d|(?:and|to|at|from|thru|through|every|each|on|nights?|evenings?|matinees?|performances?|shows?|curtain|only|[ap]\.?m|{_DAY})(?![a-z]))*", re.I)


def played(tree, at, first, last, much):
    """Plays that run for some weeks on some days of the week. The run has to give its year, and beside it has to stand nothing but days and hours."""
    if not _SPREAD.search(squeeze(" ".join(tree.itertext()))):
        return
    spread = [x for x in much if isinstance(x.tag, str) and 8 < much[x] <= 200 and _SPREAD.search(squeeze(" ".join(x.itertext())))]
    outer = {a for x in spread for a in x.iterancestors()}
    for x in spread:
        if x in outer:
            continue
        m = _SPREAD.search(squeeze(" ".join(x.itertext())))
        month, month2 = (MONTH[k.lower().rstrip(".")] if k else None for k in (m["m"], m["m2"]))
        month2 = month2 or month
        try:
            begins, ends = date(int(m["y"]) - (month > month2), month, int(m["d"])), date(int(m["y"]), month2, int(m["d2"]))
        except ValueError:
            continue
        if not begins <= ends or ends < first or begins > last or (ends - begins).days > 120:
            continue
        for block in [x, *x.iterancestors()][:9]:
            if much.get(block, 9999) > 1800:
                break
            text = lines(block)
            here = [(n, s) for n, line in enumerate(text) if (s := _SPREAD.search(line))]
            if len({s[0] for _, s in here}) != 1:
                break  # several plays beside each other
            n, s = here[0]
            if re.search(r"\b(closed|hours|exhibit\w*|on view)\b", text[n], re.I):
                break
            rows, k = [text[n][s.end():]], n + 1
            while k < min(len(text), n + 5) and _TIMES.fullmatch(text[k]):
                rows.append(text[k])
                k += 1
            plays = [(weekdays(part)[0], *hours_of(part)) for row in rows if _TIMES.fullmatch(row) for part in re.split(rf"(?<=m)\W*(?:[,;|&/]|and\b)?\W*(?={_DAY})", row, flags=re.I)]
            plays = [p for p in plays if p[0] and p[1] is not None]
            name, named = name_of(block) if plays else ("", None)
            if not name:
                continue
            link, price, told = link_of(block, named, at), cost_in(" | ".join(text)), " | ".join([text[n], *rows[1:]])
            for days, start, end in plays:
                for d in range((min(ends, last) - max(begins, first)).days + 1):
                    on = max(begins, first) + timedelta(d)
                    if on.weekday() in days and (on.month, on.day) not in ((12, 24), (12, 25), (12, 31), (1, 1)):  # few play on a holiday, and those say so
                        midnight = datetime(on.year, on.month, on.day)
                        yield name, midnight + timedelta(minutes=start), midnight + timedelta(minutes=end) if end else None, link, price, False, told, "", ""
            break


def tally(found):
    """How much of a page was understood, for the report."""
    return Counter("weekly" if f[5] else "dated" for f in found)
