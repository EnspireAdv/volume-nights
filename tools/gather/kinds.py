"""Which kind of evening something is, for the nights that hold more than a screen (areas.py): what its title says first, then what goes on in that house every
night, then what the reading program took it for. Sorting anew what was read needs no new reading, so this file is not among the rules (nights.py)."""
import re

# The kinds as the app shows them: the name, how it stands in a small circle where that is shorter, and how many of them may be up when a big night opens, where that
# is not as many as of the others. What is none of these has the number -1.
KINDS = [
    ["Live music", ""], ["Jazz", ""], ["DJs", ""], ["Comedy", ""], ["Film", ""],
    ["Dance", ""], ["Sport", ""], ["Stage", ""], ["Food and drink", "Food"], ["Outdoors and ice", "Outdoors"],
    ["Karaoke", ""], ["Talks", ""], ["Quiz and games", "Quiz", 10], ["Art", ""], ["Crafts", ""],
]
NUMBER = {name: n for n, (name, *_) in enumerate(KINDS)}

# What a title says for sure, the first that fits.
TITLE = [(kind, re.compile(says, re.I)) for kind, says in (
    ("Quiz and games", r"\btrivia|\bquiz|\bquizzo|jeopardy|geeks who drink|\bbingo|name that tune|\bsingo\b|pub poll|bar league"),
    ("Comedy", r"\bcomedy|stand[- ]?up\b(?! paddle)|\bimprov\b|comedian|\broast battle|laugh(s|ing)?\b|joke"),
    ("Karaoke", r"karaoke|kj\b|sing[- ]?along|open[- ]?mic\b|open mike"),
    ("Dance", r"\bsalsa\b(?!.*(chips|making|cooking))|bachata|\bswing (danc|night|class|social|lesson|out)|swing dance|lindy|west coast swing|contra ?danc|line danc|square danc|\btango|two[- ]?step|ballroom (danc|social|class|party)|milonga|kizomba|\bzouk|hustle (class|social)|(country|folk|scottish|english|irish|social|barn|zydeco|cajun|blues|polka|partner|couples|ceilidh) danc|(danc(e|ing) (class|lesson|social|night with|instruction))|balboa danc|cumbia (class|night)"),
    ("Crafts", r"paint(ing)?\b(?!ed lady)|\bsip (and|&) (paint|sew|stitch)|pottery|ceramic|\bclay\b|\bcraft(s|ing|ernoon|y)?\b(?! (beer|cocktail|brew|distill))|\bknit|crochet|\bsew(ing)?\b|quilt|embroider|needle|\bfiber arts?|macram|candle[- ]?(mak|pour)|soap mak|terrarium|wreath|make (and|&|n|&amp;) take|\bdiy\b|wood ?(work|burn|turn|shop)|stained glass|glass ?(blow|fus)|jewelry|print ?making|screen ?print|\bweav|collage|origami|scrapbook|coloring|sketch|figure draw|life draw|drawing (class|club|night|session)|watercolor|maker ?space|3d print|welding|blacksmith|bookbind|journal(ing)? (club|workshop)|calligraph|floral (design|arrang)|bouquet|vision board|art (class|night|party|workshop|studio)|open studio"),
    ("Quiz and games", r"\bchess\b|mahjong|mah[- ]jongg?|\bpoker\b|board ?game|game night|games? (night|day|club)|\bd&d\b|d ?& ?d\b|dungeons|pinball|tabletop|\btcg\b|magic:? the gathering|\bmtg\b|commander night|warhammer|\bcribbage|\beuchre|\bdominoes|scrabble|\bbridge (club|game|group)|\buno\b|smash bros|video ?game|\bbunco|cornhole|\bdarts?\b|\bpool (league|tournament)|billiards|free play|pokemon|pokémon|yu-gi-oh|lorcana|puzzle|escape room|mario kart|arcade"),
    ("Stage", r"burlesque|\bdrag\b(?! race sunday viewing)|\bmagic(ian|al)?\b(?! (kingdom|city|hour happy))|cabaret|nutcracker|\bmusical\b|\bballet\b|\bopera\b|circus|cirque|storytell|the moth|puppet|\bplay reading|broadway|a christmas carol|rockettes|variety show|poetry slam|slam poetry|vaudeville|mentalist|hypnoti"),
    ("Film", r"screening|\bmovies?\b|\bfilms?\b|cinema\b|35 ?mm|70 ?mm|open caption|matinee movie|anime (club|night)|documentary"),
    ("Sport", r"\bvs\.?\b|\bat .* (bulls|knicks)\b|basketball|\bhockey|football (game|sunday)|\bbowl game|run(ning)? club|group run|\b(\d+ ?k|5k|10k) (run|race)|pub run|social run|fun run|\bwwe\b|\baew\b|wrestling|boxing (match|night)|\bmma\b|\byoga|pilates|zumba|pickleball|volleyball|\btennis|badminton|ping ?pong|table tennis|\bbowling|\bskate night|roller (skat|derby)|open skate|\bcycling|bike ride|\bhike|rock ?climb|climbing|tai chi|\bfitness|barre\b|workout|\bmarathon|\bufc\b|archery|axe throw|golf|\bsoccer|kickball|meditation"),
    ("Outdoors and ice", r"\bice (rink|skat)|\brink\b|skating|lantern|\blights?\b(?! out)|zoo ?lights|holiday (lights|village|market)|illuminat|enchant|igloo|stargaz|astronomy|telescope|star party|\bgarden (glow|lights)|drive[- ]thru|winter(fest| wonderland| village)|tree lighting|snow (tub|day)|sledding"),
    ("Food and drink", r"\bdinner\b|tasting|\bsupper|happy hour|\bbrunch|mixology|cooking (class|demo)|\bcooking\b|wine (night|wednesday|dinner|down|club|flight|\d)|beer (dinner|release|fest)|cocktail|\bpizza\b|taco tuesday|\btacos?\b|\bwings?\b|\bbbq\b|steak night|burger night|oyster|crab (feast|night)|\bfeast\b|sushi|\bpairing|whiske?y|bourbon|prix fixe|food truck|farmers'? market|chef'?s table|potluck|\btea (party|time|service)|\bbake|baking|cookie|chocolate"),
    ("Talks", r"book (club|group|discussion|launch|talk|signing)|author|\blecture|\btalks?\b|\breading\b|poetry|writers?|writing|discussion|conversation|language (exchange|table|practice)|spanish (club|class)|french (club|class)|\besl\b|english (class|conversation)|genealog|history (of|talk|night)|philosoph|science (on tap|cafe|pub)|workshop|seminar|webinar|panel|symposium|meet ?up|networking|support group|bible|toastmasters|class\b|lesson|tutorial|computer help|tech help|job (help|search)|resume"),
    ("Jazz", r"\bjazz\b|\bbebop|big band\b|\bquartet|\bquintet|\bsextet|\bnonet"),
    ("DJs", r"\bdjs?\b|dance party|\brave\b|\bdisco\b|reggaeton|dancehall|silent disco|after hours|afterparty|nightclub|\btechno|house music|drum (&|and|n) bass|dubstep|\bedm\b|emo nite|emo night|\d0s (night|party)|(80|90|2000|00)'?s (night|party|dance)|taylor swift night|club night|ladies night|latin night|goth night|perreo|baile|amapiano|afrobeat|vinyl night"),
    ("Art", r"exhibit|\bgallery\b|art (walk|opening|show|fair)|\binstallation|sculpture|\btours?\b|museum|artists? reception|first friday|curator|immersive"),
    ("Live music", r"live (music|entertainment|band|bands|jazz|blues|at)|\bbands?\b|concert|open jam|\bjam\b|\bmusic\b|\bpiano\b|acoustic|\bblues\b|singer|orchestra|symphon|\bchoir|chorale|chorus|philharmonic|\bguitar|bluegrass|\btrio\b|\bduo\b|tribute|\btour\b|\bunplugged|honky[- ]?tonk|songwriter|\bfeat\.?\b|\bw/ |album release|record release|\bsolo\b|mariachi|messiah|carols?\b|recital"),
)]
# What a house is called.
NAMED = [(kind, re.compile(says, re.I)) for kind, says in (
    ("Dance", r"new columbia swing|swing dance|ballroom danc|dance (studio|center|academy|company)|salsa (studio|school|academy)|tango (school|society|club)"),
    ("Jazz", r"\bjazz\b|birdland|blue note|smalls|mezzrow|django|ornithology|dizzy's|cellar dog|village vanguard|baked potato|sam first|yoshi'?s|green mill|andy's|dakota|dazzle|snug harbor jazz"),
    ("Comedy", r"comedy|\bimprov\b|laugh|funny bone|punch ?line|helium|zanies|the stand$|grisly pear|comedy cellar|macdougal street|second city|\bio theater|\bpit\b|tiny cupboard|groundlings|wiseguys|skankfest|cap city"),
    ("Crafts", r"painting with a twist|pinot'?s palette|board (&|and) brush|ar workshop|muse paintbar|makerspace|yaymaker|brush crazy"),
    ("Film", r"cinema\b|cinemas\b|film (forum|center|society|house)|filmhouse|drive-in|nitehawk|metrograph|movie"),
    ("Quiz and games", r"\bgames\b|game (cafe|store|room)|arcade|board game|hobbies|comics"),
)]
# What goes on in a house every night, by what its calendar or the open map calls it.
HOUSE = {word: kind for kind, words in {
    "Comedy": "comedy comedy_club",
    "Film": "cinema movie_theater",
    "Live music": "music music_venue concert_hall piano_bar church christian_place_of_worship",
    "Jazz": "jazz_and_blues_venue",
    "Dance": "dance dance_studio dance_school",
    "DJs": "club dance_club nightlife_venue gay_bar lounge",
    "Stage": "theater theatre_venue theatrical_production performing_arts_venue auditorium",
    "Art": "museum gallery art_gallery art_museum history_museum contemporary_art_museum science_museum",
    "Sport": "sport sport_or_fitness_facility basketball_court basketball_stadium stadium_arena arena gym skating_rink",
    "Outdoors and ice": "ice_skating_rink garden botanical_garden zoo aquarium",
    "Quiz and games": "games",
    "Talks": "books bookstore words library community",
    "Crafts": "making",
    "Food and drink": "winery cooking_school table",
}.items() for word in words.split()}
# What the reading program took a listing for (kind_of in sift.py).
GUESSED = {word: kind for kind, words in {
    "Quiz and games": "trivia games",
    "Karaoke": "karaoke",
    "Comedy": "comedy",
    "DJs": "club",
    "Dance": "dance",
    "Film": "film",
    "Stage": "stage",
    "Art": "art",
    "Sport": "sport",
    "Food and drink": "table",
    "Crafts": "making",
    "Talks": "words",
    "Outdoors and ice": "seasonal",
    "Live music": "music classical",
}.items() for word in words.split()}
STEPS = re.compile(r"danc|ballroom|salsa|bachata|swing|tango|contra|studio|ballet|latin", re.I)  # a house for dancing, and not one with a dance floor
SOFT = {"Talks", "Art", "Film", "Live music", "Food and drink", "Jazz", "Outdoors and ice", "DJs"}  # what almost any title can hint at


def kind(row, guess, house):
    """The number of its kind. guess is what the reading program took it for, house what the map or its calendar calls the place."""
    title, place = row[3], row[4]
    name = next((k for k, says in NAMED if says.search(place)), None)
    said = next((k for k, says in TITLE if says.search(title)), None)
    home = name or HOUSE.get(house)
    if home == "Dance" and not STEPS.search(place) and said is None:
        home = "Live music"
    return NUMBER.get(_settled(row, guess, said, home, name), -1)


def _settled(row, guess, said, home, name):
    if name == "Crafts":
        return name
    if said and said not in SOFT:
        return "Jazz" if said == "Live music" and home == "Jazz" else said
    if home in ("Comedy", "Film", "Dance") and guess in ("other", "comedy", "film", "dance", "art", "stage", "words", "music", "making", "club"):
        if said in (None, "Talks", "Live music", "Art", "Outdoors and ice", "Jazz") or said in ("Food and drink", "DJs") and home == "Comedy":
            return home
    if home == "Jazz" and said in (None, "Live music", "DJs", "Talks", "Food and drink") and guess in ("other", "music", "classical"):
        return home
    if not said and guess in GUESSED and guess not in ("art", "words", "music"):
        return GUESSED[guess]
    if said:
        return said
    if home and home not in ("Comedy", "Film", "Dance", "Karaoke") and guess in ("other", "art", "words"):
        return "Art" if home in ("Talks", "Outdoors and ice") and guess == "art" else home
    if guess in GUESSED:
        return GUESSED[guess]
    return "Live music" if row[1] >= 50 and row[8] >= 18 else None
