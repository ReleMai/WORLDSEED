"""Compare a selected rank with the learned rank using the authored effect.

Keep the original conditions, caps, unlocks and attribute notes. The comparison
is the technique's contribution, before situation-specific caps and stacking.
"""
import re

from worldseed.systems import talents

NUMBERS={"one":1,"two":2,"three":3,"four":4,"five":5,"six":6,"half":.5,"quarter":.25}
_AMOUNT=re.compile(r"\b(\d+|"+'|'.join(NUMBERS)+r")\b(%)?",re.I)
_SCALE=re.compile(r"\bper (?:(two|three|four|five|six) )?rank(s)?\b",re.I)


def contribution(template,rank):
    if "{rank}" in template or "Each rank replaces" in template:
        return str(rank)
    if "8 force plus rank" in template:
        return f"{8+rank if rank else 0} force"
    if "at ranks " in template:
        steps=re.findall(r"\d+",template.split("at ranks ",1)[1])
        return str(sum(int(n)<=rank for n in steps))
    scale=_SCALE.search(template)
    if scale:
        amounts=_AMOUNT.findall(template[:scale.start()])
        if amounts:
            n,suffix=amounts[-1]
            rate=int(n) if n.isdigit() else NUMBERS[n.lower()]
            interval=NUMBERS.get(scale[1],1)
            count=(rank+interval-1)//interval
            return f"{rate*count:g}{suffix}"
    return ""


def effect(state,node):
    rank=talents.power(state,node.skill,node.tag)
    if rank>=node.rank:
        return node.effect
    group,slot=divmod(node.index%talents.STARS,5)
    template=talents.branches(node.skill)[group][1][slot][1]
    before=contribution(template,rank)
    after=contribution(template,node.rank)
    if not after:
        return node.effect
    comparison=before+" → "+after
    if before==after:
        comparison="No increase this rank"
    return comparison+"  ·  "+node.effect
