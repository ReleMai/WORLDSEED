"""Bounded dictionaries built from local concept IDs and language-specific stems."""
from functools import lru_cache
import json
import re
from worldseed.config import DATA_DIR
from worldseed.core.rng import hash_u64

# A lexical family shares a stem, including for forms outside the teaching index.
FAMILY = {
    "my":("i","of"), "your":("you","of"), "his":("he","of"), "her":("she","of"),
    "our":("we","of"), "their":("they","of"), "people":("person","many"),
    "tools":("tool","many"), "goods":("good","many"), "heard":("hear","past"),
    "teacher":("teach","maker"), "baker":("bake","maker"), "miller":("mill","maker"),
    "sailor":("sail","maker"), "hunter":("hunt","maker"), "trader":("trade","maker"),
    "farmer":("farm","maker"), "healer":("heal","maker"), "potter":("pot","maker"),
    "yesterday":("day","past"), "today":("day","now"),
}
PAST = {
    "bought":"buy", "sold":"sell", "brought":"bring", "found":"find", "gave":"give",
    "took":"take", "told":"tell", "wrote":"write", "had":"have", "ate":"eat",
    "drank":"drink", "came":"come", "went":"go", "spoke":"speak", "made":"make",
    "knew":"know", "taught":"teach", "lost":"lose", "saw":"see", "met":"meet",
}

# Only reorder phrases whose roles are unambiguous. Unrecognised clauses,
# named characters, punctuation and page boundaries retain their positions.
CLAUSE = re.compile(
    r"\b(?P<S>i|you|we|they|he|she|it|(?:a|the|my|our) [a-z]+) "
    r"(?P<V>(?:ask|call|know|need|meet|teach|help|give|offer|find|take|read|carry|"
    r"buy|trade|see|want|learn|remember|write|open|leave|bring|keep|trust|have|make|"
    r"follow|seek|draw|hold|use|hear|sell|pay|share|speak|build|cook|eat|drink|"
    r"love|think|understand|forget|protect|close)s?|brought|found|saw|made|heard|"
    r"took|told|wrote|gave|had|has|bought) "
    r"(?P<O>(?:(?:a|an|the|your|my|his|her|our|their|this|that) )?"
    r"(?:[a-z]+ )?(?!(?:of|at|in|on|to|and|or|for|by|a|the|but)\b)[a-z]+)"
    r"(?=$|[.,:;!?“”‘’\n]| (?:and|or|but|at|by|from|for|to|with|before|after|when|in|on)\b)",
    re.I)


def arrange(name,text):
    order = profiles()[name]["order"]
    if order=="SVO":
        return text
    def reorder(match):
        return " ".join(match[role] for role in order)
    return CLAUSE.sub(reorder,text)


@lru_cache(maxsize=1)
def profiles():
    rows=json.loads((DATA_DIR/"language_profiles.json").read_text(encoding="utf-8-sig"))
    for row in rows.values():
        for field in ("initial","vowels","final"):
            row[field]=tuple(value if value!="-" else "" for value in row[field].split())
    return rows


@lru_cache(maxsize=1)
def lessons():
    data=json.loads((DATA_DIR/"language_concepts.json").read_text(encoding="utf-8-sig"))
    return data["lessons"]


def _form(profile, name, identifier, index):
    """Pick legal syllables. A short closed stem contrasts with an open form."""
    seed=hash_u64(b"language.syllables.v2",name,identifier,index)
    def take(key):
        nonlocal seed
        choices=profile[key]
        seed,position=divmod(seed,len(choices))
        return choices[position]
    end=take("final")
    length=2+(not end and seed%4==0)
    return "".join(take("initial")+take("vowels") for _ in range(length))+end


@lru_cache(maxsize=10)
def lexicon(name):
    """A complete one-to-one index, independent of speaker or lookup order."""
    sources={key:number for group in lessons().values() for key,number in group.items()}
    profile=profiles()[name]
    result=dict(profile["anchors"])
    result["wax"]=re.sub("[aeiou]",lambda m:m[0]*2,result["honey"],count=1)
    taken=set(result.values())
    if len(taken)!=len(result) or taken.intersection(sources):
        raise ValueError("Ambiguous language anchors for "+name)
    # Use Concepticon IDs for matched concepts. Bespoke world vocabulary is
    # seeded by its canonical English key rather than the position in a list.
    for key in sorted(sources,key=lambda k:(k in FAMILY,k)):
        if key in result:
            continue
        value=""
        if key in FAMILY:
            stem,affix=FAMILY[key]
            value=result[stem]+profile["endings"][affix]
        index=0
        while not value or value in taken or value in sources:
            value=_form(profile,name,sources[key] or key,index)
            index+=1
        result[key]=value
        taken.add(value)
    return result


@lru_cache(maxsize=10)
def _used(name):
    table=lexicon(name)
    return frozenset(table)|frozenset(table.values())


@lru_cache(maxsize=8192)
def inflect(name,key):
    """Additional dialogue and item text shares the same dictionary and phonology."""
    words=lexicon(name)
    profile=profiles()[name]
    past = PAST.get(key)
    if past in words:
        made=words[past]+profile["endings"]["past"]
        if made!=key and made not in _used(name):
            return made
    for ending,affix in (("'s","of"),("ing","now"),("ed","past"),("s","many")):
        if not key.endswith(ending):
            continue
        stem=key[:-len(ending)]
        for candidate in (stem,stem+"e"):
            if candidate in words:
                made=words[candidate]+profile["endings"][affix]
                if made!=key and made not in _used(name):
                    return made
    # Keep extensions distinct from the registered words and their translations.
    i=0
    while True:
        made=_form(profile,name,key,i)
        if made!=key and made not in _used(name):
            return made
        i+=1
