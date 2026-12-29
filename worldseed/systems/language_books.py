"""Vocabulary exercises in physical books. Titles, study attempts and word recall are separate."""
import re
from . import language as lang


def code_for(book, row):
    return book.culture_id if row and row.get("language") else book.language_id or book.culture_id or lang.TRADE


def requirement(book, row):
    if row and row.get("language"):
        return row["minimum"]
    if book.knowledge.startswith("tech:"):
        return 75
    if book.knowledge.startswith("knowledge:"):
        return 65
    return 50


def difficulty(row):
    rank = row["challenge"]
    return "First words" if rank<20 else "Everyday" if rank<35 else "Advanced"


def exercise(state, book, row):
    code = book.culture_id
    if code not in state.cultures:
        return row["text"], {}
    targets = {}
    def term(m):
        meaning = m[1]
        token = lang.word(state, code, meaning)
        targets[token] = meaning
        return token
    example = re.sub(r"\{([a-z]+)\}", term, row["exercise"])
    return row["text"] + "\n[[leaf]]\n" + example, targets


def attempt(sim, book, row, meaning):
    state, code = sim.state, book.culture_id
    if not row or not row.get("language") or code not in state.cultures:
        return False, "There is no language lesson here."
    if meaning not in exercise(state,book,row)[1].values():
        return False, "That word is not in this lesson."
    if lang.level(state,code)<requirement(book,row):
        return False, "You need more fluency to practise this lesson."
    _,message = lang.check(sim,code,meaning,row["challenge"],"book")
    return True, message
