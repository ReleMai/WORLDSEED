"""A nearby party can open the same conversation shell as a deliberate greeting."""
from worldseed.sim.commands import FrontierCommand
from worldseed.systems.frontier_actions import challenge
from worldseed.systems.outlaws import active, COIN
from worldseed.entities.components import Inventory
from .session import NavigationStack, RouteState


def pending_challenge(ctx,term):
    from worldseed import app
    sim=ctx.sim
    from worldseed.systems import justice
    for sid,row in getattr(sim.state,"watch",{}).items():
        uid=row.get("speaker")
        actor=sim.state.npcs.get(uid)
        if not actor or not actor.alive or sim.state.combat_recovery.get(uid,0)>sim.clock.minute:
            continue
        item=row.get("item")
        fine=justice.debt(sim,actor)
        if row.get("inspection"):
            opening="Why are you creeping around the cells? Turn out your pockets, please."
            rows=[("search","Show what I’m carrying"),("run","Refuse and flee"),("fight","Attack")]
        elif item:
            from worldseed.systems.stolen_goods import count
            quantity=count(sim.state,item,owner=row["owner"])
            name=sim.registry.items[item].name if item in sim.registry.items else "property"
            if quantity>1:
                name=f"{quantity} × {name}"
            opening="You’ve got stolen goods. Hand them over now or I’ll call the watch."
            rows=[("return",f"Return {name}"),("fight","Attack"),("run","Run away")]
        else:
            if fine:
                source = ("I saw your likeness on the board." if row.get("readers",{}).get(uid,0)>sim.clock.minute
                          else "The watch has a warrant for you.")
                opening=f"{source} Pay {fine} copper or surrender."
            elif justice.worn(sim.state):
                opening="That looks like stolen property. Explain yourself."
            elif sim.state.frontier.get(sid,{}).get("member"):
                opening="Those are outlaw colors. Give me a reason to let you through."
            else:
                opening="The watch has questions about trouble here. Stop a moment."
            rows=([("pay",f"Clear warrant · {fine} copper")] if fine else [])
            rows += [("lie","You have the wrong person"),("submit","Surrender"),
                     ("fight","Draw your weapon"),("run","Try to escape")]
        nav=NavigationStack(RouteState("watch","Missing property" if item else "Town watch"))
        data=dict(speaker=actor.name if uid in sim.introduced_npc_ids() else "Stranger",
                  portrait=app._npc_portrait(sim,actor),role=actor.occupation.title(),
                  bond="",topic="parley",opening=opening,question="",
                  copper=sim.entities.get(ctx.player_id,Inventory).count(COIN),
                  danger=True,transcript_page=0,root=True,accused=True)
        with app._conversation_clock_hold(term):
            action=app._stack_menu(term,nav,rows,subtitle=opening,presentation="conversation",presentation_data=data)
        if action=="UI_ACTION:portrait_zoom":
            term._show_portrait_popup()
            return ""
        return sim.execute(FrontierCommand(ctx.player_id,"watch:"+sid,action or "run")).chat_reply
    for d in active(sim):
        uid=d["parley"]
        if not uid or not (rows:=challenge(sim,d)):
            continue
        actor=sim.state.npcs[uid]
        watch=not uid.startswith("bandit:")
        speaker="Town watch" if watch else d["name"]
        opening=("Hold there. We know those colors. State your business."
                 if watch else "This is our road. Fifteen copper buys you a safe crossing.")
        nav=NavigationStack(RouteState("parley",speaker))
        info=dict(speaker=speaker,portrait=app._npc_portrait(sim,actor),
                  role=actor.occupation.title(),bond="",topic="parley",opening=opening,question="",
                  copper=sim.entities.get(ctx.player_id,Inventory).count(COIN),
                  danger=True,transcript_page=0,root=True)
        with app._conversation_clock_hold(term):
            action=app._stack_menu(term,nav,rows,subtitle=opening,presentation="conversation",
                                   presentation_data=info)
        return sim.execute(FrontierCommand(ctx.player_id,uid,action or "withdraw")).chat_reply
