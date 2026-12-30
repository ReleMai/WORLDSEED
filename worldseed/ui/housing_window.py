"""Read-only, pageable property notebook shared by indoors and the street."""

from worldseed.ui.field_style import face, tile, CREAM, GOLD, DEEP, RULE
from worldseed.ui.session import RouteState
from worldseed.ui.town_windows import label
from worldseed.ui.widgets import select_menu, view_text

TABS = (("owner", "Owner"), ("work", "Work"), ("belongings", "Belongings"))
HINTS = {
    "owner": "Ask a resident about their home to learn who lives here.",
    "work": "Ask about a resident’s trade or inspect a workbench up close.",
    "belongings": "Open or inspect storage up close. Notes show what you saw then.",
}


def _storage_rows(sim, observations):
    rows = []
    for store in sorted(observations.values(), key=lambda s: (-s["minute"], s["name"])):
        stamp = int(store["minute"])
        when = f"Day {stamp//1440+1}   {stamp//60%24:02}:{stamp%60:02}"
        rows.append((store["name"], f"Floor {store['floor']}   ·   {when}", ""))
        if store["locked"]:
            rows.append(("Lock", "Contents concealed", ""))
        elif not store["items"]:
            rows.append(("Contents", "Empty", ""))
        for iid, amount in sorted(store["items"].items()):
            item = sim.registry.items.get(iid)
            rows.append(("Stored", f"{amount} × {item.name if item else 'Unfamiliar item'}", iid))
    return rows or [("Storage", "Unknown", ""), ("Last inventory", "Unknown", "")]


def report(sim, uid, site=None, plan=None):
    """Only recorded claims and visible exterior features may reach this view."""
    state = sim.state
    intel = state.casing_intel.get(uid)
    notes = intel.household_notes if intel else {}
    observations = intel.storage_notes if intel else {}
    mine = bool(getattr(site, "owner_uid", "") == "player" or getattr(plan, "owner_uid", "") == "player")
    if uid in state.properties:
        mine = state.properties[uid].owner_uid == "player"
    form = getattr(site, "function", "") or getattr(plan, "function", "") or "Building"
    title = notes.get("entry") or getattr(plan, "name", "") or form.replace("_", " ").title()
    known = set(state.discovered_npcs)
    owner = None
    if intel and intel.owner_known and intel.owner_uid in known:
        owner = state.npcs.get(intel.owner_uid)
    resident = state.npcs.get(notes["resident"]) if notes.get("resident") in known else None
    owner_name = "You" if mine else owner.name if owner else notes.get("ownership", "Unknown")
    resident_name = "You" if mine else resident.name if resident else "Unknown"
    prop = state.properties.get(uid)
    rented = getattr(prop, "leased_until", 0) > state.clock_minute
    if mine and getattr(prop, "occupants", ()):
        resident_name = resident.name if resident else "Tenant"
    elif mine and prop and getattr(prop, "kind", "home") != "home":
        resident_name = "Workplace"
    elif rented:
        resident_name = "You (tenant)"
    portrait = None
    if owner or resident:
        from worldseed.presentation.portraits import npc_portrait
        portrait = npc_portrait(sim, owner or resident)
    def row(key, fact):
        return key, fact or "Unknown", ""
    owner_rows = [
        row("Owner", owner_name), row("Resident", resident_name),
        row("People housed", notes.get("residents")), row("Capacity", notes.get("capacity")),
        row("Property value", notes.get("value")), row("Rent", notes.get("rent")),
        row("Floor and walls", notes.get("finish")),
    ]
    if mine and prop:
        owner_rows.append(row("Rent to collect", f"{getattr(prop, 'rent_balance', 0)}c"))
    elif rented:
        hours = (prop.leased_until - state.clock_minute + 59)//60
        owner_rows.append(row("Lease remaining", f"{hours//24} days {hours%24} hours"))
    work_rows = [
        row("Building use", notes.get("use")), row("Resident’s trade", notes.get("occupation")),
        row("Workplace", notes.get("work")), row("Equipment", notes.get("tool")),
    ]
    stations = sorted(v for k, v in notes.items() if k.startswith("station:"))
    work_rows.extend(row("Workstation", name) for name in stations or ["Unknown"])
    if mine and intel and intel.owner_uid == "player" and notes.get("occupation") and state.player_origin == "workshop":
        from worldseed.systems.civic_leagues import LEAGUES
        town = state.settlements.get(intel.settlement_id)
        if town and town.uid in state.discovered_settlements:
            faction = state.factions.get(town.faction_id)
            if faction and faction.uid in state.discovered_factions:
                score = state.player_faction_reputation.get(faction.uid, 0)
                work_rows.append(row("Faction standing", f"{faction.name}  {score:+d}"))
            # Read only known contacts on explicit inspection. The leagues
            # have no separate roster or reputation ledger.
            contacts = [n for key in state.introduced_npcs if key in known
                        and (n := state.npcs.get(key)) and n.settlement_id == town.uid and n.alive]
            for guild, occupations in LEAGUES.values():
                trust = [n.relationships.get("player", {}).get("trust", 0)
                         for n in contacts if n.occupation in occupations]
                if trust:
                    average = round(sum(trust) / len(trust))
                    work_rows.append(row("Guild trust", f"{guild}  {average:+d}"))
    cond = getattr(site, "condition", None)
    entrance = notes.get("entrance", "")
    point = getattr(site, "entrance", None)
    if point and f"{point[0]},{point[1]},0" in getattr(sim, "visible_tiles_set", ()):
        entrance = f"{point[0]}, {point[1]}"
    return dict(title=title, portrait=portrait, address=entrance or "Unknown",
                condition=f"{cond}%" if cond is not None else "Unknown",
                tabs={"owner": owner_rows, "work": work_rows,
                      "belongings": _storage_rows(sim, observations)})


def show(term, sim, nav, uid, *, site=None, plan=None):
    data = report(sim, uid, site, plan)
    route = nav.push(RouteState("housing", data["title"]))
    active = "owner"
    pages = {k:0 for k,_ in TABS}
    graphical = callable(getattr(term, "present_feature_menu", None))
    try:
        while True:
            data.update(active=active, page=pages[active])
            choice = select_menu(term, route.title, list(TABS), state=route, presentation="housing",
                                 presentation_data=data, subtitle="Housing records")
            if choice is None:
                return
            if choice in ("UI_ACTION:older", "UI_ACTION:newer"):
                pages[active] = max(0, min(data.get("pages",1)-1, pages[active]+(1 if choice.endswith("older") else -1)))
            if choice in dict(TABS):
                active = choice
                if not graphical:
                    detail = nav.push(RouteState("housing."+active, dict(TABS)[active]))
                    body = ["Entrance   "+data["address"], "Condition   "+data["condition"], ""]
                    body += [key+"   "+value for key,value,_ in data["tabs"][active]]
                    view_text(term, "\n".join(body+["", HINTS[active]]), title=detail.title, state=detail)
                    nav.back()
    finally:
        nav.back()


def _crest(t, r):
    """A timber house on a small shield for unidentified households."""
    pg, dst = t.pg, t.screen
    x,y = r.center
    pg.draw.circle(dst, DEEP, (x,y), 33)
    pg.draw.circle(dst, RULE, (x,y), 32, 1)
    pg.draw.polygon(dst, (182,123,77), [(x-16,y+13),(x-16,y-3),(x,y-16),(x+16,y-3),(x+16,y+13)])
    pg.draw.rect(dst, (83,46,27), (x-4,y-1,8,14))
    for offset in (-13,8):
        pg.draw.rect(dst, GOLD, (x+offset,y+1,5,6))
    pg.draw.lines(dst, GOLD,False, [(x-21,y-2),(x,y-20),(x+21,y-2)],4)
    pg.draw.line(dst,GOLD,(x-19,y+14),(x+19,y+14),2)


def draw(t, rows, selected, data):
    pg, dst = t.pg, t.screen
    x,y,w,h,cx,cy,cw = t._floating_feature_shell("housing", "Housing", "Property notes", show_heading=False)
    muted = (170,198,187)
    active = data["active"]
    if h >= 360:
        bar = pg.Rect(cx,cy,cw,86)
        tile(t, bar, raised=True)
        emblem = pg.Rect(cx+8,cy+7,72,72)
        if data["portrait"]:
            t._draw_npc_portrait(data["portrait"], emblem)
        else:
            _crest(t, emblem)
        label(t, data["title"], pg.Rect(cx+96,cy+9,cw-108,32), CREAM, size=23, display=True)
        info = f"Entrance   {data['address']}      •      Condition   {data['condition']}"
        label(t, info, pg.Rect(cx+96,cy+44,cw-106,28), muted, size=16)
        cy += 96
    for i, tab in enumerate(rows):
        r = pg.Rect(cx + cw*i//3, cy, cw//3-3, 36)
        tile(t, r, selected=active==tab.key, hover=i==selected or r.collidepoint(t._last_mouse))
        t._ui_target(r, f"UI_SELECT:{i}")
        label(t, tab.label, r, GOLD if active==tab.key else CREAM, bold=True, center=True, size=16)
    cy += 45
    limit = y+h-90
    count = max(1, (limit-cy)//39)
    left = max(72, min(239, cw//3))
    lines = []
    for key, value, icon in data["tabs"][active]:
        keys = t._wrap_pixel_text(key, face(t,15), max(32,left-19))
        vals = t._wrap_pixel_text(value, face(t,16), max(32,cw-left-65))
        for k in range(max(len(keys), len(vals))):
            lines.append((keys[k] if k<len(keys) else "", vals[k] if k<len(vals) else "", icon if k==0 else ""))
    data["pages"] = max(1, (len(lines)+count-1)//count)
    page = min(data["page"], data["pages"]-1)
    for i,(key,value,icon) in enumerate(lines[page*count:(page+1)*count]):
        rect = pg.Rect(cx,cy+i*39,cw,37)
        pg.draw.rect(dst, (23,47,49) if i%2==0 else DEEP, rect, border_radius=4)
        label(t, key, pg.Rect(cx+12,rect.y,left-16,rect.h), muted if icon else GOLD)
        if icon:
            t._draw_item_icon(icon,pg.Rect(cx+left,rect.y+1,34,34))
        label(t, value, pg.Rect(cx+left+(40 if icon else 3),rect.y,cw-left-49,rect.h),
              (128,156,151) if value=="Unknown" else CREAM, size=16)
    if data["pages"] > 1:
        t._button((cx,y+h-79,100,29), "Previous", "UI_ACTION:newer",enabled=page>0)
        t._button((cx+cw-100,y+h-79,100,29), "Next", "UI_ACTION:older",enabled=page+1<data["pages"])
        label(t, f"Page {page+1} / {data['pages']}",pg.Rect(cx+105,y+h-79,cw-210,29),GOLD,center=True)
    t._draw_floating_footer(x,y,w,h,HINTS[active])
    if not getattr(getattr(t,"_live_panels",None),"refreshing",False):
        pg.display.flip()
        t.clock.tick(120)
