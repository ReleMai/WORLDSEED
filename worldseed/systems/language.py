"""Speech, recognition and one check per deliberate attempt to learn a word."""
import re
from functools import lru_cache

from worldseed.core.rng import hash_u64
from . import language_lexicon as lex

TRADE = "core:trade_tongue"
FLUENT = 75
TOKEN = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*")
NAMES = ("Avelin", "Brannic", "Kelori", "Dravik", "Eshari",
         "Fenric", "Ghalen", "Ismeri", "Korun", "Talaki")
CODES = tuple("core:language_"+n.lower() for n in NAMES)
MAX_WORDS = 4096
# Alphabetic notebook keys preserve the save format. The marks are supported by
# both of the game's fonts, unlike many Unicode numeral blocks.
DIGITS = tuple("numeral"+key for key in "zero one two three four five six seven eight nine".split())
MARKS = "◊∞¤‡†§¶¦±÷"


def gloss(key):
    return f"digit {DIGITS.index(key)}" if key in DIGITS else key


def numeral(code, index):
    if code == TRADE:
        return str(index)
    offset = CODES.index(code) if code in CODES else hash_u64(b"language.numerals.v1",code)
    return MARKS[(index*3+offset)%10]


def figures(state, code, text, *, locked=False):
    """Each digit is learnt independently, including leading zeroes."""
    def render(match):
        n = int(match[0])
        if not locked and (level(state,code) >= 100 or knows(state,code,DIGITS[n])):
            return match[0]
        return numeral(code,n)
    return re.sub("[0-9]", render, text)


@lru_cache(maxsize=1)
def categories():
    return {title:tuple(row) for title,row in lex.lessons().items()}


@lru_cache(maxsize=1)
def meanings():
    return tuple(w for row in categories().values() for w in row)


def for_culture(state, culture_id):
    """Never replace a language an existing player has already studied."""
    if culture_id in CODES:
        return culture_id
    culture = state.cultures.get(culture_id)
    if culture is None:
        return TRADE
    if not culture_id.startswith("culture:") or culture_id in state.player_languages:
        return culture_id
    value = hash_u64(b"language.region.v2",culture_id,culture.name)
    return CODES[value%len(CODES)]


def for_town(state, town):
    return for_culture(state,town.culture_id)


def train_speaker(state,npc,town):
    """Bind the home language and any second tongue to the real speaker."""
    if not town.culture_id.startswith("culture:"):
        return
    local = for_town(state,town)
    if local==TRADE:
        return
    speaks = npc.language_fluency
    speaks.setdefault(local,100)
    if any(lang in speaks for lang in CODES if lang!=local):
        return
    # Families pass on a heritage language. Travelling trades and teachers
    # can also learn market languages separately from their household.
    origin = npc.family_uid or npc.uid
    region = hash_u64(b"language.family.v2",origin,town.culture_id)
    trade = hash_u64(b"language.profession.v2",npc.uid)
    other = [k for k in CODES if k!=local]
    if region%3==0:
        speaks.setdefault(other[(region//3)%len(other)],100)
    if (npc.backstory.get("formative_event")=="long caravan visit"
            or npc.backstory.get("upbringing")=="market household"
            or npc.occupation=="guard" and trade%2==0):
        speaks.setdefault(other[(trade//2)%len(other)],100)
    if npc.occupation in ("scholar","merchant","priest"):
        speaks.setdefault(other[trade%len(other)],90)
        speaks.setdefault(other[(trade+3)%len(other)],85)
    elif trade%4==0:
        speaks.setdefault(other[(trade//4)%len(other)],85)


def prepare_speakers(state):
    """Fill legacy actor records once at startup, never on a dialogue redraw."""
    for actor in state.npcs.values():
        town = state.settlements.get(actor.settlement_id)
        if town and actor.alive:
            train_speaker(state,actor,town)


def book_code(state,book):
    if book.language_id in CODES:
        return book.language_id
    if book.language_id in state.cultures:
        return for_culture(state,book.language_id)
    return for_culture(state,book.culture_id)


@lru_cache(maxsize=1)
def core_vocabulary():
    return frozenset((*meanings(), *DIGITS))


def vocabulary(state, code):
    """Mastery supplies the entire lexicon, including for existing saves."""
    entries = set(state.player_vocabulary.get(code, ()))
    if level(state, code) >= 100:
        entries.update(core_vocabulary())
    return sorted(entries)


def knows(state,code,meaning):
    key = meaning.lower()
    return (key in state.player_vocabulary.get(code, ())
            or level(state,code) >= 100 and key in core_vocabulary())


# Different sound inventories for related words within one culture. The seed
# includes the saved lexicon so travel and reloading never change a word.
SOUNDS = (
    ("k t h l r v n d sk th br kh", "a i o ei au u", "n r th s k l"),
    ("m v s l sh y n z h f r j", "a e i ia u ae", "m l n sh s v"),
    ("d b g k zh r t dr gr s p v", "o a u e oi aa", "g r z k t d"),
    ("ch t p s l w m k r n y ts", "ai i a e o ua", "n ng t l k m"),
)


def name(state, code):
    if code in CODES:
        return NAMES[CODES.index(code)]
    culture = state.cultures.get(code)
    return culture.name if culture else "Trade Tongue" if code == TRADE else "Local speech"


def level(state, code):
    return 100 if code == TRADE else state.player_languages.get(code, 0)


@lru_cache(maxsize=4096)
def _root(code, lexicon, meaning):
    dialect = hash_u64(b"language.dialect.v1", code, lexicon)
    starts, vowels, ends = [row.split() for row in SOUNDS[dialect % len(SOUNDS)]]
    seed = hash_u64(b"language.root.v1", code, lexicon, meaning)
    stem = starts[seed%12] + vowels[(seed//12)%6]
    if len(meaning)>3:
        stem += starts[(seed//72)%12] + vowels[(seed//864)%6]
    return stem + ends[(seed//10368)%6]


@lru_cache(maxsize=8)
def _legacy(code, roots, dialect):
    """Keep existing roots and allocate distinct readings for the longer lessons."""
    words = dict(roots)
    taken = set(words.values()) | set(meanings())
    for key in ("honey", *meanings()):
        if key in words:
            continue
        value = _root(code,dialect,key)
        if key=="wax":
            value = re.sub(r"[aeiou]", lambda m:m[0]*2,words["honey"],count=1)
        while value in taken:
            value += "a"
        words[key] = value
        taken.add(value)
    return words


def word(state, code, meaning):
    meaning = meaning.lower().replace("’","'")
    if meaning in DIGITS:
        return numeral(code,DIGITS.index(meaning))
    if code==TRADE:
        return meaning
    if code in CODES:
        title = name(state,code)
        return lex.lexicon(title).get(meaning) or lex.inflect(title,meaning)
    culture = state.cultures.get(code)
    dialect = culture.lexicon.get("home",culture.name) if culture else code
    roots = tuple(sorted(culture.lexicon.items())) if culture else ()
    value = _legacy(code,roots,dialect).get(meaning) or _root(code,dialect,meaning)
    return value if value!=meaning else value+"a"


def phrase_order(code, text):
    """Apply the language's word order before replacing the individual words."""
    if code not in CODES:
        return text
    return lex.arrange(NAMES[CODES.index(code)],text)


def translate(state, code, text):
    """Understand learnt words everywhere, then common speech, then whole sentences."""
    pct = level(state, code)
    if pct >= FLUENT:
        return figures(state,code,text)
    learned = state.player_vocabulary.get(code, ())
    if getattr(state,"player_talent_tree",{}).get("translation"):
        from .study_perks import TOPICS
        from .talents import power
        learned = set(learned)
        for key in TOPICS:
            if rank:=power(state,"translation",key):
                learned.update(categories()[key][:6*rank])
    def render(match):
        english = match.group()
        key = english.lower().replace("’", "'")
        if key in learned or key.replace("'","") in learned:
            return english
        native = word(state, code, key)
        return native.capitalize() if english[0].isupper() else native
    # Once every word is understood, present a natural translation even
    # before the listener is fluent in the rest of this language.
    if learned and all(key.lower().replace("’","").replace("'","") in learned
                       for key in TOKEN.findall(text)):
        return figures(state,code,text)
    return figures(state,code,TOKEN.sub(render, phrase_order(code,text)))


def native(state, npc):
    code = getattr(npc, "culture_id", "")
    speaks = getattr(npc,"language_fluency",{})
    town = state.settlements.get(getattr(npc, "settlement_id", ""))
    local = for_culture(state,code or getattr(town,"culture_id",""))
    heritage = next((key for key in CODES if key!=local and speaks.get(key,0)==100),None)
    if heritage:
        return heritage
    if local!=TRADE and speaks.get(local,100)>=FLUENT:
        return local
    return next((key for key in sorted(speaks) if (key in state.cultures or key in CODES)
                 and speaks[key]>=FLUENT), TRADE)


def teaching_codes(state,npc):
    """Do not show a region's old ID and its current language as two skills."""
    known = {for_culture(state,key) for key,n in getattr(npc,"language_fluency",{}).items()
             if n>=FLUENT}
    known.add(native(state,npc))
    return tuple(sorted(known-{TRADE},key=lambda key:name(state,key)))


def spoken(state, npc):
    """Prefer a shared language. Bilingual traders can also teach their mother tongue."""
    code = native(state, npc)
    if code == TRADE or level(state, code) >= FLUENT:
        return code
    languages = getattr(npc,"language_fluency",{})
    # Older towns were founded before guilds recorded bilingualism.
    bridge = 90 if npc.occupation in ("merchant", "scholar") else 0
    if languages.get(TRADE, bridge) >= FLUENT:
        return TRADE
    return max((code,*teaching_codes(state,npc)),key=lambda k:level(state,k))


def requirement(topic):
    if topic.startswith("locate:"):
        return 40
    if topic in ("conversation","bond","well","gift","rapport:listen","rapport:space","rapport:apology",
                 "rapport:thirsty","rapport:hungry","rapport:tired","rapport:pain","rapport:company"):
        return 25
    if topic in ("trade","buy","sell","work","jobs","market_stall","inn_food","inn_room","tavern",
                 "place", "market", "conditions", "plants", "market_news", "harvest_job"):
        return 40
    return FLUENT


def barrier(state, npc, topic="information"):
    """Return an actionable refusal before answers or knowledge are produced."""
    code = spoken(state,npc)
    have, need = level(state,code), requirement(topic)
    if have >= need:
        return ""
    return f"You need {need}% {name(state,code)} to understand the answer. You know {have}%."


def recite(state,code,meaning):
    """Quote the term as the object of a short subject/verb/object lesson."""
    native_term = word(state,code,meaning)
    parts = {"S":word(state,code,"you"),"V":word(state,code,"say"),"O":"‘"+native_term+"’"}
    order = lex.profiles()[name(state,code)]["order"] if code in CODES else "SVO"
    return " ".join(parts[k] for k in order)+"."


def chance(sim, code, difficulty):
    from .skills import language_bonus
    aptitude = language_bonus(sim)
    return max(12, min(96, 60 + sim.state.player_literacy//5 + level(sim.state,code)//3
                       + aptitude//2 - difficulty))


def check(sim, code, meaning, difficulty, source):
    """Sources supply validated targets only. No XP for retries or repeated glosses."""
    from .skills import language_bonus, practice
    state = sim.state
    heard = word(state, code, meaning)
    before = level(state, code)
    # A deliberate request may still copy a familiar word into personal notes.
    if meaning.lower() in state.player_vocabulary.get(code,()) or code==TRADE:
        return True, f"{heard} = {gloss(meaning)} · already known"
    if len(state.player_vocabulary.get(code,()))>=MAX_WORDS:
        return False, "Your word list is full."
    if before>=100:
        state.player_vocabulary.setdefault(code,[]).append(meaning)
        return True, f"{heard} = {gloss(meaning)} · added to your notes"
    odds = chance(sim, code, difficulty)
    from .talents import power
    bonus = 2*power(state,"linguistics","short" if len(meaning)<=4 else "long")
    if before==0:
        bonus += 3*power(state,"linguistics","first")
    if source in ("gesture","lesson"):
        bonus += 2*power(state,"linguistics",source)
    elif source=="sign":
        bonus += 3*power(state,"translation","sign")
    odds = min(100, odds+bonus)
    roll = hash_u64(sim.seed, "language.check.v1", code, source, meaning, state.language_attempts) % 100
    state.language_attempts += 1
    state.player_languages.setdefault(code, 0)
    if roll >= odds:
        return False, f"{heard} · missed ({odds}%) · try again"
    words = state.player_vocabulary.setdefault(code, [])
    words.append(meaning)
    points = 1 if code in CODES else 4 if source == "sign" else 6 if source == "gesture" else 8
    stage = "start" if before<15 else "road" if before<30 else "fireside" if before<50 else "city" if before<75 else "court"
    extra = power(state,"linguistics",stage)
    if source=="sign":
        extra += power(state,"translation","notice")
    new = min(100, before + points + extra + round(points*language_bonus(sim)/100))
    state.player_languages[code] = new
    practice(sim, "linguistics", effort=3 if source == "book" else 1)
    practice(sim, "translation")
    message = f"{heard} = {gloss(meaning)} · +{new-before}%"
    if before < FLUENT <= new:
        message += " · speech unlocked"
    return True, message
