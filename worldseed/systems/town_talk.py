"""Short exchanges grounded in local stocks, jobs and civic records."""

from dataclasses import dataclass

CIVIC = frozenset(("treasurer","mayor","quartermaster","general","scout","warden","guard"))
DIRECTIONS = frozenset(("north","northeast","east","southeast","south","southwest","west","northwest"))


@dataclass(frozen=True)
class Exchange:
    question: str
    reply: str
    topic: str = ""
    private: bool = False
    follow_up: tuple[str, str] = ()


def bearing(dx, dy):
    ns = ("north" if dy < 0 else "south") if abs(dy)*2 > abs(dx) else ""
    ew = ("west" if dx < 0 else "east") if abs(dx)*2 > abs(dy) else ""
    return ns+ew


def _reports(state, town, outlaws):
    record = getattr(state, "frontier", {}).get(town.uid, {})
    camp = record.get("camp")
    if camp and not record.get("cleared"):
        direction = bearing(camp[0]-town.x, camp[1]-town.y)
        if direction:
            kind = "Our" if outlaws else "The bandit"
            yield Exchange("Which way from town?",
                           f"{kind} camp lies {direction} of the town center.", "raiders", True)
    captives = record.get("captives", {}).values()
    for site in ("stockade", "prison"):
        count = sum(row["site"] == site for row in captives)
        if count:
            yield Exchange("How many are still held?",
                           f"The {site} holds {count} prisoner{'s' if count != 1 else ''}.",
                           "prison", True)
    if outlaws:
        return
    if town.food_stress > 0:
        yield Exchange("Any word from stores?", "Food is short. We need supplies.", "council", True)
    if town.homeless:
        people = "one person" if town.homeless == 1 else f"{town.homeless} people"
        yield Exchange("How many still need beds?",
                       f"We still need shelter for {people}.", "council", True)
    if town.quarantine_level:
        yield Exchange("Has the order been lifted?",
                       "The quarantine is still in force.", "council", True)


def _ordinary(sim, speaker, town, roll):
    # Quote actual unmet targets without producing, reserving or promising a job.
    targets = sim.economy.targets
    items = sim.registry.items
    short = sorted(k for k in targets if k in items and targets[k] > town.stocks.get(k, 0))
    job = sim.registry.settlement_processes.get(speaker.assigned_process_id)
    if job and job.inputs:
        inputs = sorted(k for k in job.inputs if k in items)
        if inputs:
            item = inputs[roll % len(inputs)]
            name = items[item].name.lower()
            need = job.inputs[item]
            stock = town.stocks.get(item, 0)
            if stock < need:
                yield Exchange("What's holding up the work?", f"We need {name} for {job.name.lower()}.",
                               "jobs", follow_up=("How much is missing?",
                               f"Another {need-stock} for one batch. Ask the next wagon."))
            else:
                yield Exchange(f"Do you have enough {name}?", f"Yes. We need {need} for a batch. The town has {stock}.", "jobs")
    if short:
        item = short[roll % len(short)]
        gap = targets[item] - town.stocks.get(item, 0)
        yield Exchange("What’s running low?", f"We’re short of {items[item].name.lower()} by {gap}. Check the board for orders.", "jobs",
                       follow_up=("Who takes on extra hands?", "Ask the foreman at the worksite."))
    stocked = sorted(k for k, n in town.stocks.items() if n > 0 and k in items and k != "core:copper_coin")
    if stocked:
        item = stocked[roll % len(stocked)]
        name, price = items[item].name.lower(), town.prices.get(item)
        if price:
            yield Exchange(f"How much for {name}?", f"{price} copper each. We have {town.stocks[item]} left.", "market")
        yield Exchange("Any stock left?", f"They still have {town.stocks[item]} units of {name} at market.", "market",
                       follow_up=("Should I buy now?" if price else "Where should I ask?",
                                  f"Compare the stalls. The market lists {price} copper." if price else
                                  "Try the square before the carts leave."))
    direction = bearing(town.x-speaker.x, town.y-speaker.y)
    if direction:
        yield Exchange("Which way to the square?", f"Head {direction} for the town center.", "roads",
                       follow_up=("And if I need work?", "Look for a board near a workshop entrance."))


def exchange(sim, first, second, roll):
    if "innkeeper" in (first.occupation,second.occupation):
        patron = first if second.occupation=="innkeeper" else second
        asks = (("Another round, please?", "Bring your cup up to the bar. I’ll pour it here."),
                ("Where do I ask for a room?", "Right here. I keep the keys under the counter."),
                ("Anything for an empty stomach?", "Come see what’s left on the counter."),
                ("How late can I stay?", "The rooms are yours until ten in the morning."))
        question,reply = asks[roll%len(asks)]
        return Exchange(question,reply) if patron is first else Exchange(reply,question)
    outlaws = first.uid.startswith("bandit:") and second.uid.startswith("bandit:")
    district = second.backstory.get("district", second.settlement_id)
    town = sim.state.settlements.get(district)
    if town and town.population > 0:
        officers = first.occupation in CIVIC and second.occupation in CIVIC
        if (officers or outlaws) and first.backstory.get("district", first.settlement_id) == town.uid:
            reports = list(_reports(sim.state, town, outlaws))
            if officers and reports and all(row.topic == "council" for row in reports):
                reports.append(Exchange("Can the town cover another expense?",
                                        f"We have {town.wealth} copper in reserve.", "council", True))
            if reports:
                return reports[roll % len(reports)]
            if officers:
                return Exchange("How much is left?", f"The town has {town.wealth} copper in reserve.", "council", True)
        if not outlaws:
            news = list(_ordinary(sim, second, town, roll >> 8))
            if news:
                return news[(roll >> 4) % len(news)]
    if second.pain >= 20 or second.hp < 80:
        return Exchange("Are you hurt?", "Yes. Can you help me find a healer?")
    if second.thirst >= 45:
        return Exchange("What can I bring you?", "Clean water, please. I’m thirsty.")
    if second.hunger >= 45:
        return Exchange("Have you eaten?", "I could do with some bread. Have you any to spare?")
    if second.rest >= 55:
        return Exchange("Can you keep going?", "I need a place to sleep before I go much further.")
    if second.occupation == "guard":
        return Exchange("Who collects unpaid fines?", "I can take payment. Ask another guard if I’m away.")
    if second.occupation == "farmer":
        return Exchange("Can I pick a crop from your field?", "Ask for a harvest job before you touch the crops.")
    if second.occupation == "merchant":
        return Exchange("May I see your stock?", "Ask me what’s for sale. I’ll give you a price for each item.")
    role = second.occupation.replace("_"," ")
    if role in ("", "unemployed"):
        return Exchange("Where are you looking for work?", "I check for notices at the workshop doors.")
    return Exchange("What trade do you practise?", f"I work as {'an' if role[0] in 'aeiou' else 'a'} {role}.")


def hawker(sim, npc, rotation):
    """Only on-duty sellers can pitch goods the player could actually buy."""
    if npc.occupation != "merchant" or not npc.workplace_id:
        return ""
    town = sim.state.settlements.get(npc.settlement_id)
    if not town or town.property_owners.get(npc.workplace_id) != npc.uid:
        return ""
    site = sim.settlement_physicalization.structure_by_id(npc.workplace_id)
    if not site or site.destroyed or site.function != "market":
        return ""
    actor = sim.state.interior_actors.get(npc.uid)
    if actor:
        plan = sim.state.interiors.get(actor.space_id)
        if not plan or plan.building_id != site.uid or plan.floor_index:
            return ""
    elif site.building_form != "street_stall" or (npc.x, npc.y) not in site.footprint:
        return ""
    from .merchant_counters import WARES
    from .personal_trade import offers
    lots = [lot for lot in offers(sim, npc, "buy") if lot.item in WARES]
    if not lots:
        return ""
    lot = lots[rotation % len(lots)]
    name = sim.registry.items[lot.item].name
    return (f"{name} for sale! Come take a look!",
            f"Step right up! {name} at my counter!",
            f"Looking for {name.lower()}? Right here!",
            f"{name}! I have {lot.quantity} left!")[rotation % 4]
