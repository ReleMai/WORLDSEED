"""Speech, recognition and one check per deliberate attempt to learn a word."""
import re
from functools import lru_cache

from worldseed.core.rng import hash_u64

TRADE = "core:trade_tongue"
FLUENT = 75
TOKEN = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)*")
# Different sound inventories for related words within one culture. The seed
# includes the saved lexicon so travel and reloading never change a word.
SOUNDS = (
    ("k t h l r v n d sk th br kh", "a i o ei au u", "n r th s k l"),
    ("m v s l sh y n z h f r j", "a e i ia u ae", "m l n sh s v"),
    ("d b g k zh r t dr gr s p v", "o a u e oi aa", "g r z k t d"),
    ("ch t p s l w m k r n y ts", "ai i a e o ua", "n ng t l k m"),
)


def name(state, code):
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


def word(state, code, meaning):
    meaning = meaning.lower()
    culture = state.cultures.get(code)
    if not culture:
        return meaning
    if meaning in culture.lexicon:
        return culture.lexicon[meaning]
    # The honey seller's wax and honey contrast by vowel length. Keep the
    # pair in the ordinary spoken vocabulary, not just on the printed page.
    if meaning == "wax":
        return re.sub(r"[aeiou]", lambda m: m[0]*2, word(state,code,"honey"), count=1)
    return _root(code, culture.lexicon.get("home",culture.name), meaning)


def translate(state, code, text):
    """Understand learnt words everywhere, then common speech, then whole sentences."""
    pct = level(state, code)
    if pct >= FLUENT or code not in state.cultures:
        return text
    learned = state.player_vocabulary.get(code, ())
    def render(match):
        english = match.group()
        key = english.lower().replace("’", "'")
        rank = hash_u64(b"language.recognition.v1", code, key) % FLUENT
        if key in learned or rank < pct:
            return english
        native = word(state, code, key)
        return native.capitalize() if english[0].isupper() else native
    return TOKEN.sub(render, text)


def native(state, npc):
    code = getattr(npc, "culture_id", "")
    speaks = getattr(npc,"language_fluency",{})
    if code in state.cultures and speaks.get(code,100)>=FLUENT:
        return code
    town = state.settlements.get(getattr(npc, "settlement_id", ""))
    if town and town.culture_id in state.cultures and speaks.get(town.culture_id,100)>=FLUENT:
        return town.culture_id
    return next((key for key in sorted(speaks) if key in state.cultures and speaks[key]>=FLUENT), TRADE)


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
    available = {lang for lang,n in languages.items() if lang in state.cultures and n>=FLUENT}
    return max(available | {code}, key=lambda k: (level(state,k),k==code,k))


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
    if meaning in state.player_vocabulary.get(code, ()) or before >= 100:
        return True, f"{heard} = {meaning} · already known"
    odds = chance(sim, code, difficulty)
    roll = hash_u64(sim.seed, "language.check.v1", code, source, meaning, state.language_attempts) % 100
    state.language_attempts += 1
    state.player_languages.setdefault(code, 0)
    if roll >= odds:
        return False, f"{heard} · missed ({odds}%) · try again"
    words = state.player_vocabulary.setdefault(code, [])
    if len(words)<256:
        words.append(meaning)
    points = 4 if source == "sign" else 6 if source == "gesture" else 8
    new = min(100, before + points + round(points*language_bonus(sim)/100))
    state.player_languages[code] = new
    practice(sim, "linguistics", effort=3 if source == "book" else 1)
    practice(sim, "translation")
    message = f"{heard} = {meaning} · +{new-before}%"
    if before < FLUENT <= new:
        message += " · speech unlocked"
    return True, message
