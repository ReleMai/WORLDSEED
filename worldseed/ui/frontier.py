"""A nearby party can open the same conversation shell as a deliberate greeting."""
from worldseed.sim.commands import FrontierCommand
from worldseed.systems.frontier_actions import challenge
from worldseed.systems.outlaws import active, COIN
from worldseed.entities.components import Inventory
from .session import NavigationStack, RouteState


def pending_challenge(ctx,term):
    from worldseed import app
    sim=ctx.sim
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
