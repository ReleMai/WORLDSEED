"""The same hiring notice at the entrance and in a foreman's conversation."""
from worldseed.sim.commands import PlayerJobCommand
from worldseed.systems import workplace_hiring as hiring, player_employment as jobs
from worldseed.systems.household_economy import DAILY_WAGE
from .quest_board import choose_quest, submit
from .session import RouteState
from .widgets import select_menu


def browse(ctx, term, nav, uid, speaker=None):
    sim = ctx.sim
    depth = nav.depth
    page = nav.push(RouteState("workplace-board", "Workplace job board"))
    try:
        while True:
            board = hiring.board_for(sim, uid)
            if not board or (not speaker and uid not in hiring.nearby_sites(sim)):
                return "Stand within two tiles of the visible workplace entrance to read the board."
            lead = board.foreman
            if speaker and lead is not speaker:
                return "The foreman has changed. Check the job board."
            known = bool(lead and lead.uid in sim.state.introduced_npcs and lead.uid in sim.state.discovered_npcs)
            label = lead.name if known else "Introduce yourself to the foreman" if lead else "No foreman on staff"
            page.title = f"{board.title} · Job board"
            rows = []
            if known:
                rows.append(("orders", "Review paid supply jobs · Deliver to " + label))
            held = sim.state.player_employment.get("site")
            if held == uid:
                rows.append(("position", "My permanent job"))
            elif known and not held:
                rows.append(("position", f"Permanent steward post · {jobs.base_rate(lead)}c/hour"))
            if board.openings:
                for row in board.openings:
                    process = sim.registry.settlement_processes[row.process_id]
                    rate = DAILY_WAGE.get(row.occupation, 6)
                    rows.append(("crew", f"Local hire · {row.occupation.title()} · {process.name} · {rate}c base/day"))
            else:
                rows.append(("crew", "No open production shifts today"))
            rows.append(("back", "Back"))
            choice = select_menu(term, page.title, rows, state=page,
                                 subtitle=f"Foreman · {label} · {len(board.staff)} on staff")
            if choice in (None, "back"):
                return
            if choice == "position":
                result = position(ctx, term, nav, uid)
                if result:
                    return result
                continue
            if choice == "crew":
                from worldseed import app
                nav.push(RouteState("crew", "Local hiring"))
                app._stack_view(term, nav, "Residents fill openings before daily production. "
                                "A foreman can also recruit a new worker in conversation for the next roster. "
                                "Pay depends on completed hours and available town funds. "
                                "After meeting the foreman, take supply jobs or sign on as a permanent steward.")
            if choice == "orders" and known:
                command = choose_quest(ctx, term, nav, lead.uid, at_board=not speaker)
                if command:
                    submit(ctx, term, command)
                    return sim.log[-1].message if sim.log else ""
    finally:
        while nav.depth > depth:
            nav.back()


def position(ctx, term, nav, uid):
    sim = ctx.sim
    job = sim.state.player_employment
    held = job.get("site") == uid
    local = jobs.on_site(sim, uid)
    board = hiring.board_for(sim, uid) if local or not held else None
    if held:
        title = job["title"]
        town = sim.state.settlements.get(job["town"])
        if town and town.uid in sim.state.discovered_settlements:
            title += " · " + town.name
        total = job["total"]
        grade = jobs.steward_grade(total)
        rate = job["base"] + grade
        subtitle = f"{jobs.GRADES[grade]} steward · {rate}c/h · {total}h paid · {job['earned']}c earned"
        lead_uid = ""
        if board:
            shift = jobs.quote(sim, board)
            rows = ([("info", jobs.REFUSALS[shift.reason])] if shift.reason else
                    [("work", f"Work 1 hour · {jobs.TASKS[shift.duty]} · {rate}c")])
        else:
            rows = [("info", "Report at the board or inside on the ground floor.")]
    else:
        lead = board.foreman if board else None
        if (not lead or lead.uid not in sim.state.introduced_npcs
                or lead.uid not in sim.state.discovered_npcs or job.get("site")):
            return "Ask your foreman about current openings."
        title = board.title
        lead_uid = lead.uid
        rate = jobs.base_rate(lead)
        subtitle = f"Permanent steward · Town pays {rate}c per completed hour"
        funded = sim.state.settlements[lead.settlement_id].wealth >= rate
        rows = ([("accept", "Accept permanent work")] if funded else
                [("info", "Hiring paused until the town can cover wages.")])
    rows.extend([("hours", f"Start 08:00–16:00 · {jobs.today(job, sim.clock.minute)}/6 hours today"),
                 ("raises", "+1c/h after 12 hours and again after 36"),
                 ("terms", "Duties and funds checked again on completion.")])
    if held:
        rows.append(("resign", "Resign from this post…"))
    rows.append(("back", "Back"))
    page = nav.push(RouteState("player-job", title))
    try:
        while True:
            action = select_menu(term, title, rows, state=page, subtitle=subtitle)
            if action in (None, "back"):
                return
            if action not in ("work", "accept", "resign"):
                continue
            if action == "resign":
                confirm = nav.push(RouteState("leave-job", "Leave this job?"))
                try:
                    if select_menu(term, confirm.title, [("stay", "Keep my post"), ("leave", "Resign")],
                                   state=confirm, subtitle="You lose seniority and raises.") != "leave":
                        continue
                finally:
                    nav.back()
            sim.execute(PlayerJobCommand(sim.player_id, action, uid, lead_uid, rate))
            return sim.log[-1].message if sim.log else ""
    finally:
        nav.back()
