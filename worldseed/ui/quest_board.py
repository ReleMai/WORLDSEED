"""A market noticeboard, personal requests and the player's quest log."""
from worldseed.sim.commands import CommissionCommand, ExamineSignCommand
from worldseed.systems.commission_offers import board_location, issuer
from worldseed.systems.commissions import jobs, offers, progress
from worldseed.ui.session import RouteState
from worldseed.ui.widgets import select_menu, view_text


def _name(sim, item):
    entry = sim.registry.items.get(item)
    return entry.name if entry else item.split(":")[-1].replace("_", " ")


def _time(sim, row):
    remaining = max(0, row.deadline - sim.clock.minute)
    return f"{remaining // 60}h {remaining % 60:02d}m"


def _summary(sim, row):
    return f"Supply {row.quantity} × {_name(sim, row.item)}"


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
    text.append(f"In your pack {progress(sim, row)}/{row.quantity} · Existing supplies and purchases count.")
    if row.kind == "gather":
        text.append("You can also harvest or mine it with Gather.")
    else:
        recipe = sim.registry.recipes.get(row.recipe)
        if recipe and sim.crafting.recipe_is_discovered(recipe.id):
            text.append(f"Use Craft → {recipe.name}. Each batch makes {recipe.outputs[row.item]}.")
        elif recipe and accepted:
            samples = [_name(sim, item) for item in sim.crafting.discovery_examples(recipe)]
            text.append("Try these samples in Discovery and learn the recipe first. "
                        + " · ".join(samples) + ". Then craft a regular batch.")
        else:
            text.append("To make it yourself, accept for a lead on materials.")
        if recipe and recipe.station in sim.registry.structures:
            text.append("Work at a " + sim.registry.structures[recipe.station].name + ".")
    text.append("")
    if row.npc:
        text.append(f"Speak to {row.issuer} again and open Personal quests to deliver.")
    else:
        text.append(f"Deliver to the drop-off box at the market board in {row.issuer}.")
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
    culture = sim.state.cultures.get(town.culture_id)
    if culture and culture.values:
        messages["letter:lore"] = ("Local lore", culture.name,
            "What we value here · " + ", ".join(culture.values), town.name)
    return messages


def _papers(sim, entries, town):
    from worldseed.systems import language, language_signs
    work = {}
    for uid, (job, taken) in entries.items():
        stamp = f"{job.copper}c   ·   {_time(sim,job)}"
        if taken:
            stamp = f"Pack {progress(sim, job)}/{job.quantity}   ·   {stamp}"
        work[uid] = ("Contract" if taken else "Work wanted", _summary(sim, job), job.reason, stamp)
    visiting = {}
    if town and town.culture_id in sim.state.cultures:
        for code in language_signs.editions(sim.state, town, "board"):
            heading, words = language_signs.board_note(sim.state, code)
            visiting["sign:" + code] = (language.name(sim.state, code), heading,
                language.translate(sim.state, code, words), f"{language.level(sim.state, code)}% understood")
    # Space the visiting notes across all pages even in a town with no jobs.
    from .notice_paper import interleave
    return interleave(work, _public_messages(sim), visiting)


def submit(ctx, term, command):
    """Cue the transition once, even when the same notice was clicked twice."""
    orders = ctx.sim.state.player_commissions
    before = getattr(orders.get(command.uid), "status", None)
    ctx.sim.execute(command)
    after = getattr(orders.get(command.uid), "status", None)
    cue = {(None, "active"): "tear", ("active", "delivered"): "payout"}.get((before, after))
    sound = getattr(term, "_local_sound", None)
    if cue and sound:
        sound.play(cue, .62, interval=.25)


def _at_box(sim, job):
    town = issuer(sim, "")
    return not job.npc and town and job.town == town.uid


def _order_page(sim, term, route, npc_uid, graphical):
    """Render a paper or packing slip. Actual transfer still validates issuer and pack."""
    from .notice_paper import read_sheet
    job, accepted = route.payload["entry"]
    if route.route_id == "quest-withdraw":
        note = "Your goods stay with you. Payment returns to the issuer."
        options = [("keep", "Keep quest"), ("withdraw", "Confirm withdrawal")]
    elif route.route_id == "packing-slip":
        if not _at_box(sim, job) or job.status != "active":
            return None
        count = progress(sim, job)
        note = (f"{job.issuer}\n{_summary(sim,job)}\n{count} carried   /   {job.quantity} needed\n"
                f"Leave {job.quantity} here. You keep {count-job.quantity}." if count >= job.quantity
                else f"{_summary(sim,job)}\nIn your pack {count}/{job.quantity}. Bring the full amount.")
        options = [("deliver", f"Deliver for {job.copper} copper")] if count >= job.quantity else []
    else:
        note = "\n".join(_instructions(sim, job, accepted))
        options = []
        if not accepted:
            options.append(("accept", "Tear off & claim" if graphical else "Accept quest"))
        else:
            recipient = issuer(sim, npc_uid)
            if recipient and recipient.uid == (job.npc or job.town):
                if job.npc and progress(sim, job) >= job.quantity:
                    options.append(("deliver", f"Hand over goods for {job.copper}c"))
                elif not job.npc:
                    options.append(("box", "Drop-off box"))
            options.append(("withdraw-review", "Withdraw"))
        if not graphical:
            options.insert(0, ("terms", "Read instructions and rewards"))
            note = f"{job.issuer} · {_time(sim, job)} · {_payment(job)}"
    options.append(("back", "Back"))
    if graphical:
        return read_sheet(term, route, note, options, item=job.item)
    return select_menu(term, route.title, options, state=route, subtitle=note)


def choose_quest(ctx, term, nav, npc_uid=""):
    from .notice_paper import read_sheet
    sim = ctx.sim
    graphical = not npc_uid and hasattr(term, "_floating_feature_shell")
    depth = nav.depth
    nav.push(RouteState("quests", "Personal quests" if npc_uid else "Town board & quests"))
    try:
        while nav.depth > depth:
            route = nav.current
            if route.route_id == "letter":
                if graphical:
                    read_sheet(term, route, route.payload["body"], [("back", "Back")])
                else:
                    view_text(term, route.payload["body"], title=route.title, state=route)
                nav.back()
                continue
            if route.route_id == "quests":
                active = [j for j in jobs(sim) if j.status == "active" and (not npc_uid or j.npc == npc_uid)]
                requests = offers(sim, npc_uid)
                entries = {j.uid: (j, True) for j in active}
                entries.update({j.uid: (j, False) for j in requests})
                town = None if npc_uid else issuer(sim, "")
                note = _location(sim, npc_uid, bool(requests))
                if town:
                    messages = _papers(sim, entries, town)
                    rows = [(key, f"{tag} · {title} · {stamp}") for key,(tag,title,_,stamp) in messages.items()]
                    deposits = [j for j in active if not j.npc and j.town == town.uid]
                    ready = sum(progress(sim, j) >= j.quantity for j in deposits)
                    if not graphical:
                        rows.append(("box", f"Drop-off box · {ready} ready"))
                    choice = select_menu(term, route.title, rows, state=route, subtitle=note,
                        presentation="notice_board" if graphical else "", presentation_data={
                            "messages": messages, "town": town.name, "ready": ready,
                            "items": {key: j.item for key,(j,_) in entries.items()}})
                    if choice in ("UI_ACTION:box", "box"):
                        nav.push(RouteState("deposits", "Drop-off box"))
                        continue
                    if choice in messages and choice not in entries:
                        tag, title, body, signed = messages[choice]
                        text = "\n\n".join((tag.upper(), body, signed))
                        if choice.startswith("sign:"):
                            place = board_location(sim)
                            if not place or place[0].uid != town.uid:
                                continue
                            pos = place[1]
                            text = sim.execute(ExamineSignCommand(ctx.player_id, pos.x, pos.y,
                                pos.z, choice.removeprefix("sign:"))).reading_notice
                        nav.push(RouteState("letter", title, payload={"body": text}))
                        continue
                else:
                    rows = [(j.uid, f"Active · {j.issuer} · {_summary(sim, j)} · {progress(sim,j)}/{j.quantity}")
                            for j in active]
                    rows += [(j.uid, f"New · {_summary(sim,j)} · {j.copper}c") for j in requests]
                    choice = select_menu(term, route.title, rows+[("back", "Back")], state=route, subtitle=note)
                if choice in entries:
                    nav.push(RouteState("quest", _summary(sim, entries[choice][0]), payload={"entry": entries[choice]}))
                elif choice in (None, "back"):
                    nav.back()
                continue
            if route.route_id == "deposits":
                eligible = {j.uid: j for j in jobs(sim) if j.status == "active" and _at_box(sim,j)}
                options = [(k, f"{_name(sim,j.item)} {progress(sim,j)}/{j.quantity}") for k,j in eligible.items()]
                note = "Choose an order to pack." if options else "No local orders yet. Claim a paper on this board."
                options.append(("back", "Back"))
                if graphical:
                    choice = read_sheet(term, route, note, options)
                else:
                    choice = select_menu(term, route.title, options, state=route, subtitle=note)
                if choice in eligible:
                    nav.push(RouteState("packing-slip", "Packing slip", payload={"entry": (eligible[choice], True)}))
                else:
                    nav.back()
                continue
            job, accepted = route.payload["entry"]
            choice = _order_page(sim, term, route, npc_uid, graphical)
            if choice in (None, "back", "keep"):
                nav.back()
            elif choice == "box":
                nav.push(RouteState("packing-slip", "Packing slip", payload=route.payload.copy()))
            elif choice == "terms":
                detail = nav.push(RouteState("quest-terms", "Instructions & rewards"))
                view_text(term, "\n".join(_instructions(sim, job, accepted)), title=detail.title, state=detail)
                nav.back()
            elif choice == "withdraw-review":
                nav.push(RouteState("quest-withdraw", "Withdraw from quest?", payload=route.payload.copy()))
            elif choice in ("accept", "deliver", "withdraw"):
                return CommissionCommand(ctx.player_id, choice, job.uid, job.npc)
    finally:
        while nav.depth > depth:
            nav.back()
