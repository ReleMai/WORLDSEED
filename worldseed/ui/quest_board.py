"""A market noticeboard, personal requests and the player's quest log."""
from worldseed.sim.commands import CommissionCommand, ExamineSignCommand
from worldseed.systems import board_text, language
from worldseed.systems.board_text import _name, _time, _summary, _payment
from worldseed.systems.commission_offers import board_location, issuer
from worldseed.systems.commissions import jobs, offers, progress
from worldseed.ui.session import RouteState
from worldseed.ui.widgets import select_menu, view_text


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


def _papers(sim, entries, town):
    work = {}
    for uid, (job, taken) in entries.items():
        if not taken:
            work[uid] = board_text.order(sim,job).visible(sim.state)
        else:
            stamp = f"Pack {progress(sim,job)}/{job.quantity}   ·   {job.copper}c   ·   {_time(sim,job)}"
            work[uid] = ("Contract", _summary(sim,job), job.reason, stamp)
    local, visitors = board_text.notes(sim,town)
    from .notice_paper import interleave
    return interleave(work, {k:v.visible(sim.state) for k,v in local.items()},
                      {k:v.visible(sim.state) for k,v in visitors.items()})


def _inspect(ctx, term, route, graphical):
    """Only Read commits a timed command. Flipping and backing out are free."""
    from .notice_paper import read_sheet
    sim = ctx.sim
    page = route.payload["paper"]
    tag, route.title, body, stamp = page.visible(sim.state)
    parts = [tag,body,stamp]
    options = []
    icon = ""
    if "entry" in route.payload:
        job = route.payload["entry"][0]
        if board_text.can_claim(sim,job):
            icon = job.item
            options.append(("accept","Tear off & claim" if graphical else "Accept quest"))
        else:
            parts.append("Understand the item and quantity to claim this order.")
    if not page.visiting:
        parts.append(f"{language.name(sim.state,page.code)} · {language.level(sim.state,page.code)}%")
    if route.payload.get("feedback"):
        parts.append(route.payload["feedback"])
    if not page.visiting or any(not language.knows(sim.state,page.code,k) for k in page.keys()):
        options.append(("read",f"Read · {page.minutes} min"))
    options.append(("back","Back"))
    text = "\n\n".join(parts)
    if graphical:
        choice = read_sheet(term,route,text,options,item=icon)
    else:
        choice = select_menu(term,route.title,[("text","View paper")]+options,state=route,
                             subtitle=" · ".join(parts[-2:]))
    if choice == "read":
        place = board_location(sim)
        if not place:
            return None
        pos = place[1]
        cmd = ExamineSignCommand(ctx.player_id,pos.x,pos.y,pos.z,page.code,page.uid)
        route.payload["feedback"] = sim.execute(cmd).reading_notice
        route.scroll = route.selected = 0
    return choice, text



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


def choose_quest(ctx, term, nav, npc_uid="", *, at_board=False):
    from .notice_paper import read_sheet
    sim = ctx.sim
    graphical = not npc_uid and hasattr(term, "_floating_feature_shell")
    depth = nav.depth
    nav.push(RouteState("quests", "Personal quests" if npc_uid else "Town board & quests"))
    try:
        while nav.depth > depth:
            route = nav.current
            if "paper" in route.payload:
                inspected = _inspect(ctx,term,route,graphical)
                if not inspected or inspected[0] in (None,"back"):
                    nav.back()
                elif inspected[0]=="text":
                    detail = nav.push(RouteState("paper-text",route.title))
                    view_text(term,inspected[1],title=detail.title,state=detail)
                    nav.back()
                elif inspected[0]=="accept":
                    return CommissionCommand(ctx.player_id,"accept",route.payload["paper"].uid,"")
                continue
            if route.route_id == "quests":
                active = [j for j in jobs(sim) if j.status == "active" and (not npc_uid or j.npc == npc_uid)]
                requests = offers(sim, npc_uid, at_board=at_board)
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
                            "items": {key: j.item for key,(j,taken) in entries.items()
                                      if taken or board_text.can_claim(sim,j)}})
                    if choice in ("UI_ACTION:box", "box"):
                        nav.push(RouteState("deposits", "Drop-off box"))
                        continue
                    if choice in messages and choice not in entries:
                        local, visitors = board_text.notes(sim,town)
                        paper = local.get(choice) or visitors[choice]
                        nav.push(RouteState("letter",messages[choice][1],payload={"paper":paper}))
                        continue
                    if choice in entries and not entries[choice][1]:
                        paper = board_text.order(sim,entries[choice][0])
                        if paper.code!=language.TRADE:
                            nav.push(RouteState("quest",messages[choice][1],
                                               payload={"paper":paper,"entry":entries[choice]}))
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
