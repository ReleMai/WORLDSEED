"""The prison board discloses a target's likeness, never their live coordinates."""
from worldseed.sim.commands import FrontierCommand
from worldseed.systems import bounty_board, justice
from worldseed.presentation.portraits import npc_portrait
from .session import RouteState
from .widgets import select_menu, view_text


def browse(ctx,term,nav,sid):
    from worldseed import app
    sim=ctx.sim
    if not bounty_board.near(sim,sid):
        line = "Move within two tiles of the visible bounty board."
        view_text(term, line, title="Bounty board")
        return line
    d=sim.state.frontier.get(sid)
    depth=nav.depth
    root=nav.push(RouteState("warrants","Bounty board"))
    try:
        while nav.depth>depth:
            postings={npc.uid:(npc,status,fee) for npc,status,fee in bounty_board.notices(sim,d)} if d else {}
            rows=[(uid,f"{npc.name}  ·  {fee} copper") for uid,(npc,status,fee) in postings.items()]
            due=sum(sim.state.player_bounties.get(t,0) for t in justice.jurisdictions(sim.state,sid))
            if due:
                rows.insert(0,("player",f"Your warrant · {due} copper · {sim.state.player_name}"))
            if not rows:
                line = "The board has no outstanding warrants."
                view_text(term, line + "\n\nCheck the work board by the market for other jobs.",
                          title=root.title, state=root)
                return line
            route=nav.current
            uid=route.payload.get("uid") or rows[min(root.selected,len(rows)-1)][0]
            if uid=="player":
                name=sim.state.player_name
                role="Wanted here"
                from dataclasses import replace
                from worldseed.presentation.actor_poses import Pose
                from worldseed.presentation.character_models import player_look
                portrait=replace(player_look(sim.state),pose=Pose(),gear=(),uniform=None)
                terms=f"Your likeness is posted. Pay {due} copper to a guard, general or warden."
                button="Back to notices"
            else:
                npc,status,fee=postings[uid]
                portrait=npc_portrait(sim,npc)
                name=npc.name
                role=npc.occupation.title()+" · "+d["name"]
                terms={"":"Wanted for highway robbery. Accept to mark the last sighting. Bind them while unconscious or return after the kill.",
                       "open":"Look inside the marked circle. Knock them out to take them alive.",
                       "bound":"Escort your prisoner to this board and turn them over to the warden.",
                       "slain":"The death has been confirmed. Claim the reward here."}[status]
                button={"":"Accept warrant","open":"Back to notices","bound":"Hand over prisoner",
                        "slain":"Claim reward"}[status]
            if route is not root:
                rows=[("act",button),("back","Leave this notice")]
            data=dict(speaker=name,role=role,bond=f"{due if uid=='player' else fee} copper",
                      portrait=portrait,topic="warrants",opening=terms,question="",root=False,
                      transcript_page=route.scroll,danger=False,copper=0)
            choice=select_menu(term,route.title,rows,state=route,subtitle=terms,
                               presentation="conversation" if hasattr(term,"_floating_feature_shell") else "",
                               presentation_data=data)
            if choice=="UI_ACTION:portrait_zoom":
                term._show_portrait_popup()
            elif choice in ("UI_ACTION:transcript_previous","UI_ACTION:transcript_next"):
                route.scroll=max(0,route.scroll+(1 if choice.endswith("next") else -1))
            elif not choice or choice=="back":
                nav.back()
            elif route is root and choice in dict(rows):
                nav.push(RouteState("warrant","Wanted",payload={"uid":choice}))
            elif choice=="act":
                if uid=="player" or status=="open":
                    nav.back()
                    continue
                return sim.execute(FrontierCommand(ctx.player_id,"board:"+sid,uid)).chat_reply
        return app.UI_BACK
    finally:
        while nav.depth>depth:
            nav.back()
