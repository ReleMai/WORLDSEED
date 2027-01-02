"""Session-local Foley. The mixer has no references to simulation or rendering."""
from math import hypot, isfinite, sin
import os
from pathlib import Path
import time

from .score import Score, context, sounds_of_battle
from .weather_sound import BEDS, WeatherBus, levels


ROOT = Path(__file__).resolve().parents[1] / "assets" / "sound"
WORK = {
    "Craft": "hammer", "ComponentCraft": "hammer", "Build": "hammer",
    "AdvanceBlueprint": "hammer", "RepairCrossing": "hammer", "CookMeal": "pack",
    "ExcavateShaft": "pick", "StartProcessing": "chop", "ProcessCarcass": "chop",
    "CollectWater": "water1", "Fishing": "water2",
    "Till": "grit1", "QuickSalvage": "box", "StartSalvage": "box",
}


def foot_surface(terrain, indoors=False):
    if indoors:
        return "wood"
    if any(t in terrain for t in ("snow","glacier","ice_sheet")):
        return "snow"
    if any(t in terrain for t in ("mud","marsh","swamp","wetland","bog")):
        return "mud"
    if "gravel" in terrain or "shingle" in terrain:
        return "grit"
    if any(t in terrain for t in ("sand","beach","dune","desert")):
        return "sand"
    if any(t in terrain for t in ("water","river","ocean","lake","stream")):
        return "water"
    if any(t in terrain for t in ("rock","scree","stone","cave")):
        return "grit"
    if any(t in terrain for t in ("grass","forest","meadow","leaf","brush","tundra")):
        return "grass"
    return "earth"


def paving(sim,snapshot,terrain):
    if not snapshot.interior and snapshot.viewer.cell in snapshot.current_cells:
        physical = getattr(sim,'settlement_physicalization',None)
        cell = physical.cell_at(sim.player_pos) if physical else None
        if cell and cell.road_ids:
            return {"core:footpath_piece":"grass","core:dirt_lane_piece":"earth",
                    "core:cobble_road_piece":"cobble","core:bridge_approach_piece":"approach",
                    "core:cart_road_piece":"cart","core:gravel_road_piece":"grit",
                    "core:stone_road_piece":"stone",
                    "core:plank_road_piece":"wood","core:dock_walk_piece":"dock"}.get(cell.ground_piece_id,"earth")
    return foot_surface(terrain,snapshot.interior)


def work_cue(command, snapshot):
    kind = type(command).__name__.removesuffix("Command")
    if kind != "Gather" or not snapshot:
        return WORK.get(kind)
    x, y, z = snapshot.viewer.cell
    cell = x + command.dx, y + command.dy, z
    resource = dict(snapshot.resources).get(cell) if cell in snapshot.current_cells else None
    name = resource.feature_id if resource else ""
    if any(t in name for t in ("tree","pine","oak","birch","cedar","willow")):
        return "chop"
    if "boulder" in name or "ore_vein" in name or z < 0:
        return "pick"
    return None


class LocalSound:
    def __init__(self, pg):
        self.pg = pg
        try:
            gain = float(os.environ.get("WORLDSEED_VOLUME", "0.55"))
        except ValueError:
            gain = .55
        self.gain = max(0., min(1., gain)) if isfinite(gain) else .55
        self.enabled = bool(self.gain and pg.mixer.get_init())
        if self.enabled:
            channels = pg.mixer.get_num_channels()
            # Eight environmental voices can overlap during a storm beside
            # a river. Leave room for impacts, movement and the level chime.
            if isinstance(channels, int) and channels < 18:
                pg.mixer.set_num_channels(18)
        self.sounds = {}
        self.score = Score()
        self.weather = WeatherBus()
        self.thunder_at = 0.
        self.last = {}
        self.step = 0
        self.previous_surface = ""
        self.last_incident = None
        self.experience = 0
        self.world = None
        self.prev = None
        self.next_ambient = 0.

    def play(self, name, volume=.45, *, dx=0, dy=0, interval=.25, fade_ms=0):
        if not self.enabled or not name:
            return
        now = time.monotonic()
        if name not in BEDS and now - self.last.get(name, -100.) < interval:
            return
        gain = self.gain * volume / (1. + .11*(dx*dx+dy*dy))
        pan = max(-.8, min(.8, dx/8))
        try:
            if gain >= .002 and name not in self.sounds:
                self.sounds[name] = self.pg.mixer.Sound(str(ROOT / (name+".wav")))
            if name in BEDS:
                self.weather.update(self.pg, name, self.sounds.get(name), now, gain, pan)
                return
            if gain < .002:
                return
            channel = self.pg.mixer.find_channel()
            if channel is None:
                return
            channel.set_volume(gain * min(1., 1.-pan), gain * min(1., 1.+pan))
            channel.play(self.sounds[name], fade_ms=fade_ms)
            self.last[name] = now
        except OSError:
            return
        except self.pg.error:
            # Losing the device cannot interrupt a committed action.
            self.enabled = False

    def chest(self, opening):
        # One shared gate for the two halves of a lid motion.
        last=max(self.last.get(name,-100.) for name in ('chest_open','chest_close'))
        if time.monotonic()-last >= .58:
            self.play('chest_open' if opening else 'chest_close', .38)

    def quiet(self):
        try:
            self.weather.quiet()
            for name in ("shower","crickets","copse"):
                if name in self.sounds:
                    self.sounds[name].fadeout(450)
            self.last.pop("outdoors",None)
        except self.pg.error:
            self.enabled = False
        self.next_ambient = 0.
        self.previous_surface = ""

    def footstep(self, now, surface, sneaking):
        gap = now - self.last.get("step", -100.)
        if gap < .19:
            return
        self.step += 1
        self.last["step"] = now
        # Blend heel and toe takes at the material boundary. Ease into
        # walking after a stop and keep stealth quieter than running.
        side = 1 if self.step % 2 else -1
        pressure = .80 + .15 * sin(self.step * 2.4) + .05 * sin(self.step * 1.73)
        gain = (.15 if sneaking else .31) * pressure
        if gap > .75:
            gain *= .69
        blend = self.previous_surface if gap < .75 else ""
        cross = bool(blend and blend != surface)
        self.play(surface + ("1" if side < 0 else "2"), gain * (.73 if cross else 1.),
                  dx=side * .48, interval=.15, fade_ms=9 if gap < .75 else 24)
        if cross:
            self.play(blend + ("2" if side < 0 else "1"), gain * .37, dx=-side * .3,
                      interval=.15, fade_ms=17)
        self.previous_surface = surface

    def observe(self, snapshot, sim, vitals, inventory):
        if not self.enabled:
            return
        now = time.monotonic()
        try:
            self.weather.tick(now)
        except self.pg.error:
            self.enabled = False
            return
        if self.world != id(sim):
            self.quiet()
            self.world, self.prev = id(sim), None
        state = sim.state
        # Two tails only. Reading an old report or loading a save must stay quiet.
        alarm = []
        for name,owner in (("theft_records","thief_uid"),("security_incidents","actor_uid")):
            rows = getattr(state,name,{})
            row = next(reversed(rows.values()),None)
            if row and row.witnessed and getattr(row,owner)=="player":
                alarm.append((row.minute,row.uid))
        incident = max(alarm,default=None)
        if (self.prev and incident and incident != self.last_incident and
                0 <= snapshot.minute-incident[0] <= 2):
            self.play("oath_alarm",.52,interval=1.)
        self.last_incident = incident
        recent = state.player_diet_history[-1] if state.player_diet_history else None
        combat = state.player_combat_log[-1] if state.player_combat_log else None
        foot = snapshot.viewer
        # Pack revision only on commands. Walking with a crowded pack does not
        # rescan the carried catalogue on each interpolated graphical frame.
        previous = self.prev
        experience = getattr(state, "player_experience", 0)
        if previous and experience > self.experience:
            from worldseed.systems.progression import level_notice
            if level_notice(self.experience, experience):
                self.play("level_up", .68, interval=.9)
        self.experience = experience
        items = (previous[-1] if previous and previous[-2] == sim.turn
                 else inventory.items.copy())
        self.prev = foot, snapshot.interior, vitals.hp, vitals.thirst, recent, combat, sim.turn, items
        if previous:
            old, inside, hp, thirst, meal, fight, _, pack = previous
            if hp > vitals.hp:
                self.play("wound", .68)
            elif fight is not combat and combat:
                self.play("clash", .43)
                self.play(("cut","brace","steel")[sim.turn%3], .56)
            if recent is not meal and recent:
                self.play("bite" if sim.turn%2 else "eat")
            elif vitals.thirst < thirst:
                self.play("drink", .46)
            # Adding loot already gives visual feedback. Keep the rustle for
            # removing or exchanging gear without playing it on every pickup.
            elif items is not pack and any(items.get(iid, 0) < count for iid, count in pack.items()):
                self.play("pack", .23, interval=.7)
            if inside != snapshot.interior:
                self.play("door", .4)
            elif old.cell != foot.cell and hypot(old.x-foot.x,old.y-foot.y) <= 2:
                terrain = dict(snapshot.terrain).get(foot.cell,"") if foot.cell in snapshot.current_cells else ""
                self.footstep(now, paving(sim,snapshot,terrain),
                              getattr(state, "player_hunting_stance", "") == "stalk")
        if now < self.next_ambient and previous and previous[1] == snapshot.interior:
            return
        self.next_ambient = now+.35
        weather = dict(snapshot.weather)
        # Room snapshots deliberately omit outdoor shader inputs. Sample only
        # on the ambient cadence, including houses without a street cutaway.
        if (snapshot.interior and foot.z == 0
                and hasattr(getattr(sim, "environment", None), "visual_conditions")):
            weather, _ = sim.environment.visual_conditions(snapshot.minute, sim.player_pos)
        if hasattr(snapshot, "minute"):
            group = context(snapshot, sim, now < self.score.fishing_until)
            self.score.update(self, group, now)
            room=getattr(snapshot,"interior_scene",None)
            if room:
                if group=="church":
                    self.play("whispers",.16,interval=16)
                elif room.function in ("smithy","carpenter","carpenter_lodge","workshop","bakery","mill"):
                    self.play("workshop",.18,interval=14)
                elif room.function in ("inn","market","guildhall","town_hall","barracks") and room.actors:
                    self.play("taproom",.15,interval=17)
                if room.actors and group!="church" and now-self.last.get("folk",now-10)>32:
                    self.play("laugh" if group=="inn" and snapshot.minute%3 else "cough",.17)
                    self.last["folk"]=now
                self.last.setdefault("folk",now)
            elif previous and previous[1]:
                for cue in ("whispers","taproom","workshop"):
                    if cue in self.sounds:
                        self.sounds[cue].fadeout(350)
            if not snapshot.interior:
                sounds_of_battle(self, sim, snapshot, now)
                wild = "shower" if weather.get("rain") else "crickets" if snapshot.minute%1440//60 not in range(6,19) else "copse"
                if group != "cave" and now - self.last.get("outdoors", -100.) > 23:
                    self.play(wild, .20, fade_ms=450)
                    self.last["outdoors"] = now
            if getattr(sim, "log", ()) and "A latch snaps shut" in sim.log[-1].message:
                if self.last.get("barred") != sim.turn:
                    self.play("latch", .38)
                    self.last["barred"] = sim.turn
        suffix, gain = ("_inside", .46) if snapshot.interior else ("", 1.)
        if previous and previous[1] != snapshot.interior:
            self.quiet()
            self.next_ambient = now + .35
        for name, volume in levels(weather).items():
            self.play(name + suffix, gain*volume)
        if weather.get("kind") == "storm" and now >= self.thunder_at:
            force = min(1., max(.2, weather.get("storm_intensity",60)/100))
            self.play("thunder"+suffix, gain*(.28 + force*.43), interval=29)
            # Start the shared indoor/outdoor cooldown only if a mixer channel was available.
            played = self.last.get("thunder"+suffix, -100.)
            if played >= now:
                self.thunder_at = played + 64 - 32*force + played % 19
        if snapshot.interior:
            return
        water = min(((hypot(x-foot.x,y-foot.y),x,y) for (x,y,z),tid in snapshot.terrain
                     if (x,y,z) in snapshot.current_cells and ("river" in tid or "stream" in tid)), default=None)
        if water:
            self.play("stream", .36, dx=water[1]-foot.x, dy=water[2]-foot.y)
        else:
            self.play("stream", 0)
        for actor in snapshot.actors:
            if not actor.authorized_visible or actor.foot.cell not in snapshot.current_cells:
                continue
            dx,dy = actor.foot.x-foot.x, actor.foot.y-foot.y
            if actor.uid.startswith("npc:"):
                npc = state.npcs.get(actor.uid[4:])
                task = npc.tasks[0] if npc and npc.tasks else {}
                if task.get("kind") == "activity":
                    cue = {"profession_process":"hammer", "mining_extract":"pick"}.get(task.get("on_complete"))
                    if task.get("on_complete") == "profession_resource" and task.get("action") == "fell_tree":
                        cue = "chop"
                    self.play(cue, .32, dx=dx, dy=dy, interval=3.6+1.1*sin(now/7.8),fade_ms=9)
            elif any(tag in actor.content_id for tag in ("bird","grouse","gull","turkey")):
                self.play("birds", .23, dx=dx, dy=dy, interval=29+9*sin(now/9.7),fade_ms=380)
