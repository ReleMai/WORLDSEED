"""The same hiring notice at the entrance and in a foreman's conversation."""
from worldseed.systems import workplace_hiring as hiring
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
            if choice == "crew":
                from worldseed import app
                nav.push(RouteState("crew", "Local hiring"))
                app._stack_view(term, nav, "Residents fill openings before daily production. "
                                "A foreman can also recruit a new worker in conversation for the next roster. "
                                "Pay depends on completed hours and available town funds. "
                                "Adventurers can take supply jobs here after meeting the foreman.")
            if choice == "orders" and known:
                command = choose_quest(ctx, term, nav, lead.uid, at_board=not speaker)
                if command:
                    submit(ctx, term, command)
                    return sim.log[-1].message if sim.log else ""
    finally:
        while nav.depth > depth:
            nav.back()
