"""Printed language, fluency gates and vocabulary in physical books."""
import re

from worldseed.core.rng import hash_u64
from . import language as lang

BREAK = "\n[[leaf]]\n"
TARGET = re.compile(r"\{([a-z]+)\}")


def edition(state, seed, uid, culture, *, primer=False):
    """New printings only. The language travels with the physical copy."""
    roll = hash_u64(seed, "reading.edition.v3", uid)
    local = lang.for_culture(state, culture)
    if roll % 5 == 0:
        return lang.CODES[(roll // 5) % len(lang.CODES)]
    if primer:
        return local if local != lang.TRADE else lang.CODES[(roll // 5) % len(lang.CODES)]
    return lang.TRADE if roll % 5 in (1, 2) else local


def code_for(book, row, state=None):
    primer = row and row.get("language")
    if book.language_id == lang.TRADE and not primer:
        return lang.TRADE
    if state is not None:
        return lang.book_code(state, book)
    return book.culture_id if primer and book.language_id == lang.TRADE else book.language_id or book.culture_id or lang.TRADE


def _base_requirement(book, row):
    if row and row.get("language"):
        return row["minimum"]
    if book.knowledge.startswith("tech:"):
        return 75
    if book.knowledge.startswith("knowledge:"):
        return 65
    return 50


def requirement(book, row, state=None):
    from .study_perks import genre
    from .talents import power
    discount = power(state,"translation","access_"+genre(book,row))
    return max(0,_base_requirement(book,row)-2*discount)


def locked(state, book, row):
    return lang.level(state, code_for(book,row,state)) < requirement(book,row,state)


def difficulty(row):
    rank = row["challenge"]
    return "First words" if rank<20 else "Everyday" if rank<35 else "Advanced"


def script(state, code, text):
    """A reader below the threshold sees the original, even for a familiar work.

    Encode numerals too. Otherwise a list of ingredients gives away a formula.
    Split at page breaks so layout instructions never become printed words.
    """
    def ink(m):
        raw = m[0]
        token = lang.word(state,code,raw.lower().replace("’","'"))
        return token.capitalize() if raw[0].isupper() else token
    def page(raw):
        raw = lang.phrase_order(code,raw)
        return lang.figures(state,code,lang.TOKEN.sub(ink,raw),locked=True)
    return BREAK.join(page(raw) for raw in text.split(BREAK))


def exercise(state, book, row):
    """Put the same marked roots in the opening, a dialogue and a topical wordbook."""
    code = code_for(book,row,state)
    barred = locked(state,book,row)
    targets = {}

    def prose(raw):
        return script(state,code,raw) if barred else raw

    def token(meaning):
        printed = lang.word(state,code,meaning)
        targets.setdefault(printed,meaning)
        return printed

    keys = dict.fromkeys(TARGET.findall(row["exercise"]))
    first = "   ·   ".join(token(key) for key in keys)
    # Encode only the surrounding prose. A lesson root must retain its exact
    # spelling across the headpiece, the example and the vocabulary pages.
    def example(raw):
        # Keep the sentence readable. The exercise word is still clickable
        # beside its meaning, in the same spelling used by the teacher.
        return "".join(f"{piece} ({token(piece)})" if i%2 and not barred else
                       token(piece) if i%2 else prose(piece)
                       for i,piece in enumerate(TARGET.split(raw)))
    leaves = [first + "\n\n" + prose(row["text"]), example(row["exercise"])]
    for index,chapter in enumerate(row["practice"]):
        leaf=example(chapter)
        if not index:
            leaf=prose(row["afterword"])+"\n\n"+leaf
        leaves.append(leaf)
    return BREAK.join(leaves), targets


def glosses(state, book, row, body):
    """Vocabulary a reader can practise in the unlocked original edition."""
    if locked(state,book,row):
        return {}
    if row and row.get("language"):
        return exercise(state,book,row)[1]
    dictionary = set(lang.meanings())
    return {m[0]:m[0].lower() for m in lang.TOKEN.finditer(body) if m[0].lower() in dictionary}


def learn_terms(sim, code, meanings):
    """Copy all new glosses. A complete edition teaches one graded lesson."""
    from . import skills
    state = sim.state
    known = state.player_vocabulary.get(code, ())
    fresh = dict.fromkeys(meaning for meaning in meanings if meaning not in known)
    words = list(fresh)[:max(0, lang.MAX_WORDS - len(known))]
    if not words:
        return 0
    state.player_vocabulary.setdefault(code, []).extend(words)
    before = lang.level(state, code)
    if before < 100:
        # Ten full primers cover roughly a thousand words. A single beginner
        # book shouldn't unlock every advanced edition or flood the skill log.
        points = (len(words) + 9) // 10
        from .talents import power
        bonus = power(state,"translation","few" if len(words)<10 else "some" if len(words)<50 else "many")
        state.player_languages[code] = min(100, before + points + bonus + round(points * skills.language_bonus(sim)/100))
        skills.practice(sim, "linguistics", effort=3)
        skills.practice(sim, "translation")
    return len(words) if before < 100 else 0


def attempt(sim, book, row, meaning):
    state, code = sim.state, code_for(book,row,sim.state)
    if code == lang.TRADE:
        return False, "There is no language lesson here."
    if locked(state,book,row):
        return False, "You need more fluency to practise this lesson."
    from . import reading
    terms = glosses(state,book,row,reading.passage(sim,book))
    if meaning not in terms.values():
        return False, "That word is not in this lesson."
    _,message = lang.check(sim,code,meaning,(row or {}).get("challenge",35),"book")
    return True, message
