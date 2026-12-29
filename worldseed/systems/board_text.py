"""The inscription sampled at the start of a timed reading is the one studied."""
from dataclasses import dataclass
import re
from . import language, language_signs, commission_offers
from .commission_offers import issuer
from .state import pos_key

PRINTED = re.compile(language.TOKEN.pattern + r"|[0-9]")


def _name(sim, item):
    entry = sim.registry.items.get(item)
    return entry.name if entry else item.split(":")[-1].replace("_", " ")


def _time(sim, row):
    remaining = max(0, row.deadline - sim.clock.minute)
    return f"{remaining // 60}h {remaining % 60:02d}m"


def _summary(sim, row):
    return f"Supply {row.quantity} × {_name(sim, row.item)}"


def _payment(row, *, full=False):
    rewards = [f"{row.copper} copper" if full else f"{row.copper}c"]
    if row.npc:
        rewards.append("+3 trust")
    elif row.faction:
        rewards.append("+2 faction reputation")
    if row.lesson:
        rewards.append("Lesson in " + row.lesson.split(":")[-1].replace("_", " "))
    return " · ".join(rewards)


def _public_messages(sim):
    """Only an accessible board can supply new notices. No invented jobs or rumors."""
    from worldseed.core.rng import hash_u64
    town = issuer(sim, "")
    if town is None:
        return {}
    day = sim.clock.minute // 1440
    voices = (
        ("At the bakehouse", "Leave a heel for the next traveler. A short loaf goes further shared.", "A floury thumbprint"),
        ("To the night watch", "Please oil the gate before your next round. The whole street hears that hinge.", "A light sleeper"),
        ("Lost and found", "Has anyone seen a blue wool cap? Leave word here if it turns up.", "Written in charcoal"),
        ("A small courtesy", "Please take your boots off before you cross a freshly scrubbed floor.", "The housekeepers"),
        ("By the well", "A full bucket for a neighbor weighs just as much as your own.", "Local saying"),
        ("A request", "Mind your cart wheels at the crossroads. Some of us still have toes.", "Signed with a boot print"),
    )
    offset = hash_u64(sim.seed,"board-voices",town.uid,day) % len(voices)
    messages = {}
    for i in range(3):
        heading, body, signed = voices[(offset+i)%len(voices)]
        messages[f"letter:{i}"] = ("Town talk",heading,body,signed)
    from worldseed.systems.household_economy import FOODS
    goods = sorted((sim.player_trade_price(town.uid,iid,True),_name(sim,iid))
                   for iid in FOODS if town.stocks.get(iid,0)>0 and iid in sim.registry.items)
    prices = ", ".join(f"{item} {price} copper" for price,item in goods[:4])
    messages["letter:market"] = ("Price list",town.name,prices or "No staples in stock.", "Market · One unit each")
    culture = sim.state.cultures.get(town.culture_id)
    if culture and culture.values:
        messages["letter:lore"] = ("Local lore", culture.name,
            "What we value here · " + ", ".join(culture.values), town.name)
    return messages


@dataclass(frozen=True)
class Paper:
    uid: str
    code: str
    fields: tuple[str, str, str, str]
    visiting: bool = False

    def visible(self, state):
        parts = tuple(language.translate(state,self.code,t) for t in self.fields)
        if self.visiting:
            return (language.name(state,self.code),parts[1],parts[2],
                    f"{language.level(state,self.code)}% understood")
        return parts

    def keys(self):
        for match in PRINTED.finditer(" ".join(self.fields)):
            word = match.group().lower()
            yield language.DIGITS[int(word)] if word.isdigit() else word.replace("’","").replace("'","")

    @property
    def minutes(self):
        return max(1,(sum(1 for _ in self.keys())+9)//10)

    def study(self, sim):
        words = misses = 0
        figures = []
        for key in self.keys():
            if language.knows(sim.state,self.code,key) or self.code == language.TRADE:
                continue
            learned, _ = language.check(sim,self.code,key,12,"sign")
            if not learned:
                misses += 1
            elif key in language.DIGITS:
                n = language.DIGITS.index(key)
                figures.append(f"{language.numeral(self.code,n)} = {n}")
            else:
                words += 1
        result = f"Read in {self.minutes} min · {words} new words · {misses} missed"
        return " · ".join([result]+figures)


def notes(sim, town):
    state = sim.state
    code = language.for_town(state,town)
    local = {uid: Paper(uid,code,fields) for uid,fields in _public_messages(sim).items()}
    visitors = {}
    if town.culture_id in state.cultures:
        for edition in language_signs.editions(state,town,"board"):
            uid = "sign:"+edition
            title, body = language_signs.board_note(state,edition)
            visitors[uid] = Paper(uid,edition,("",title,body,""),True)
    return local, visitors


def order(sim, job):
    code = language.for_town(sim.state,sim.state.settlements[job.town])
    payment = _payment(job,full=True)
    hours = (job.deadline-job.accepted)//60
    return Paper(job.uid,code,("Work wanted",_summary(sim,job),
        job.reason+" Bring the goods to the drop-off box.", f"{payment} · {hours} hours"))


def can_claim(sim, job):
    if job.npc:
        return True  # Personal requests pass the conversation gate at the issuer.
    state = sim.state
    code = language.for_town(state,state.settlements[job.town])
    digits = str(job.quantity)
    words = language.TOKEN.findall(_name(sim,job.item))
    return (language.figures(state,code,digits)==digits and
            all(language.translate(state,code,w)==w for w in words))


def in_reach(sim, cmd):
    place = commission_offers.board_location(sim)
    if not place or place[2]>2:
        return None
    town, pos, _ = place
    if ((cmd.x,cmd.y,cmd.z)!=(pos.x,pos.y,pos.z) or
            pos_key(cmd.x,cmd.y,cmd.z) not in sim.visible_tiles_set or
            sim.settlement_physicalization.board_at(pos)!=town.uid):
        return None
    return town


def resolve(sim, cmd):
    """Only the command handler can supply text, never a caller or saved UI payload."""
    town = in_reach(sim,cmd)
    if town is None or not isinstance(cmd.paper_uid,str):
        return None
    if cmd.paper_uid.startswith(("sign:","letter:")):
        local, visitors = notes(sim,town)
        page = local.get(cmd.paper_uid) or visitors.get(cmd.paper_uid)
    else:
        page = next((order(sim,job) for job in commission_offers.offers(sim)
                     if job.uid==cmd.paper_uid),None)
    return page if page and page.code==cmd.language_id else None
