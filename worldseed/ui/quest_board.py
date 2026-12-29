"""A market noticeboard, personal requests and the player's quest log."""
from worldseed.entities.components import Inventory
from worldseed.sim.commands import CommissionCommand
from worldseed.systems.artifacts import available_inventory_quantity
from worldseed.systems.commission_offers import board_location, issuer
from worldseed.systems.commissions import jobs, offers
from worldseed.ui.session import RouteState
from worldseed.ui.widgets import select_menu, view_text


def _name(sim, item):
    entry = sim.registry.items.get(item)
    return entry.name if entry else item.split(":")[-1].replace("_", " ")


def _time(sim, row):
    remaining = max(0, row.deadline - sim.clock.minute)
    return f"{remaining // 60}h {remaining % 60:02d}m"


def _summary(sim, row):
    return f"{row.kind.title()} {row.quantity} × {_name(sim, row.item)}"


def _payment(row):
    rewards = [f"{row.copper}c"]
    if row.npc:
        rewards.append("+3 trust")
    elif row.faction:
        rewards.append("+2 faction reputation")
    if row.lesson:
        rewards.append("Lesson in " + row.lesson.split(":")[-1].replace("_", " "))
    return " · ".join(rewards)


def _instructions(sim, row, accepted):
    text = [row.issuer, row.reason, _summary(sim, row), _payment(row), ""]
    if accepted:
        inv = sim.entities.get(sim.player_id, Inventory)
        have = available_inventory_quantity(sim.state, inv, row.item)
        text.append(f"Work recorded {row.progress}/{row.quantity} · In your pack {have}/{row.quantity}")
    if row.kind == "gather":
        text.append("Harvest or mine the requested material with the Gather action.")
    else:
        recipe = sim.registry.recipes.get(row.recipe)
        if recipe and sim.crafting.recipe_is_discovered(recipe.id):
            text.append(f"Use Craft → {recipe.name}. Each batch makes {recipe.outputs[row.item]}.")
        elif recipe and accepted:
            samples = [_name(sim, item) for item in sim.crafting.discovery_examples(recipe)]
            text.append("Try these samples in Discovery and learn the recipe first. "
                        + " · ".join(samples) + ". Then craft a regular batch.")
        else:
            text.append("You still need to discover this recipe. Accept to get a lead on materials.")
        if recipe and recipe.station in sim.registry.structures:
            text.append("Work at a " + sim.registry.structures[recipe.station].name + ".")
    text += ["", "Only work done after acceptance counts. Purchases, old stock and experimental "
             "prototypes do not count. Bring the full quantity in your pack for payment."]
    if row.npc:
        text.append(f"Speak to {row.issuer} again and open Personal quests to deliver.")
    else:
        text.append(f"Return to the market board in {row.issuer} to deliver.")
    text.append(f"Time limit · {_time(sim, row)}. The issuer sets the money aside on acceptance. "
                "Withdraw before expiry to return it. Missing the deadline costs one point of standing.")
    return text


def journal_rows(sim):
    records = jobs(sim)
    if not records:
        return []
    lines = ["", "QUESTS", "Right-click yourself → Interact → Town board & quests to review or withdraw."]
    for row in records:
        if row.status == "active":
            lines += [""] + _instructions(sim, row, True)
        else:
            disposition = f"Paid {row.copper}c" if row.status == "delivered" else "Funds returned"
            lines.append(f"{row.status.title()} · {row.issuer} · {_summary(sim, row)} · {disposition}")
    for uid, score in sorted(sim.state.player_faction_reputation.items()):
        if uid in sim.state.discovered_factions and uid in sim.state.factions:
            lines.append(f"Reputation · {sim.state.factions[uid].name} {score:+d}")
    return lines


def _location(sim, npc_uid, has_offers):
    if npc_uid:
        return ("Choose a request to review the terms." if has_offers else
                "No new requests. Needs, coin and trust affect what people ask.")
    place = board_location(sim)
    if not place:
        return "Visit a town and approach its outdoor market to find new notices."
    town, pos, distance = place
    if distance > 2:
        return f"{town.name} · Market board at ({pos.x}, {pos.y}) · Step within two tiles."
    if not has_offers:
        return f"{town.name} · No new work. Check again when market needs change."
    return f"{town.name} · Market shortages · Select a notice for terms."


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
    prices = ", ".join(f"{item} {price}c" for price,item in goods[:4])
    messages["letter:market"] = ("Price list",town.name,prices or "No staples in stock.", "Market · One unit each")
    return messages


def choose_quest(ctx, term, nav, npc_uid=""):
    """Return only an explicit user command. Esc restores the enclosing route."""
    sim = ctx.sim
    depth = nav.depth
    nav.push(RouteState("quests", "Personal quests" if npc_uid else "Town board & quests"))
    while nav.depth > depth:
        route = nav.current
        board = route.route_id == "quests" and not npc_uid and hasattr(term,"_floating_feature_shell")
        if route.route_id == "letter":
            category,heading,body,signed = route.payload["message"]
            view_text(term, "\n\n".join((category.upper(), body, signed)), title=heading, state=route)
            nav.back()
            continue
        if route.route_id == "quests":
            requests = offers(sim, npc_uid)
            active = [j for j in jobs(sim) if j.status == "active" and (not npc_uid or j.npc == npc_uid)]
            entries = {j.uid: (j, True) for j in active}
            entries.update({j.uid: (j, False) for j in requests})
            rows = [(j.uid, f"Active · {j.issuer} · {_summary(sim, j)} · {j.progress}/{j.quantity}")
                    for j in active]
            rows += [(j.uid, f"New · {_summary(sim, j)} · {j.copper}c") for j in requests]
            note = _location(sim, npc_uid, bool(requests))
            if board:
                messages = {key: ("Contract" if taken else "Work wanted",_summary(sim,job),
                                   job.reason,f"{job.copper}c   ·   {_time(sim,job)}")
                            for key,(job,taken) in entries.items()}
                letters = _public_messages(sim)
                messages.update(letters)
                rows.extend((key, letter[1]) for key,letter in letters.items())
                board = bool(rows)
        else:
            job, accepted = route.payload["entry"]
            if route.route_id == "quest-withdraw":
                note = "Your goods stay with you. Payment returns to the issuer."
                rows = [("keep", "Keep quest"), ("withdraw", "Confirm withdrawal")]
            else:
                note = f"{job.issuer} · {_time(sim, job)} · {_payment(job)}"
                rows = [("terms", "Read instructions and rewards")]
                if not accepted:
                    rows.append(("accept", "Accept quest"))
                else:
                    recipient = issuer(sim, npc_uid)
                    if job.progress == job.quantity and recipient and recipient.uid == (job.npc or job.town):
                        rows.append(("deliver", f"Hand over goods for {job.copper}c"))
                    rows.append(("withdraw-review", "Withdraw from quest"))
        if board:
            choice = select_menu(term,route.title,rows,state=route,subtitle=note,
                                 presentation="notice_board",presentation_data={
                                     "messages": messages,
                                     "items": {key: j.item for key,(j,_) in entries.items()}})
            if choice in letters:
                nav.push(RouteState("letter", letters[choice][1],payload={"message": letters[choice]}))
                continue
        else:
            choice = select_menu(term, route.title, rows + [("back", "Back")], state=route, subtitle=note)
        if choice is None or choice in ("back", "keep"):
            nav.back()
        elif route.route_id == "quests":
            if choice in entries:
                job, accepted = entries[choice]
                nav.push(RouteState("quest", _summary(sim, job), payload={"entry": (job, accepted)}))
        elif choice == "terms":
            detail = nav.push(RouteState("quest-terms", "Instructions & rewards"))
            view_text(term, "\n".join(_instructions(sim, job, accepted)), title=detail.title, state=detail)
            nav.back()
        elif choice == "withdraw-review":
            nav.push(RouteState("quest-withdraw", "Withdraw from quest?", payload=route.payload))
        elif choice in dict(rows):
            while nav.depth > depth:
                nav.back()
            return CommissionCommand(ctx.player_id, choice, job.uid, job.npc)
    return None
