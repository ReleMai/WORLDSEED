"""Session-local Foley. The mixer has no references to simulation or rendering."""
from math import hypot, isfinite
import os
from pathlib import Path
import time

from .weather_sound import BEDS, WeatherBus, levels


ROOT = Path(__file__).resolve().parents[1] / "assets" / "sound"
LOOPS = (*BEDS, "stream")
WORK = {
    "Craft": "hammer", "ComponentCraft": "hammer", "Build": "hammer",
    "AdvanceBlueprint": "hammer", "RepairCrossing": "hammer", "CookMeal": "pack",
    "ExcavateShaft": "pick", "StartProcessing": "chop", "ProcessCarcass": "chop",
    "CollectWater": "water1", "Fishing": "water2", "Harvest": "gather",
    "Till": "grit1", "QuickSalvage": "box", "StartSalvage": "box",
}


def foot_surface(terrain, indoors=False):
    if indoors:
        return "wood"
    if any(t in terrain for t in ("water","river","marsh","swamp","ocean","lake")):
        return "water"
    if any(t in terrain for t in ("rock","scree","stone","gravel","sand","cave")):
        return "grit"
    if any(t in terrain for t in ("grass","forest","meadow","leaf","brush","tundra")):
        return "grass"
    return "earth"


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
    if any(t in name for t in ("ore","rock","stone","coal","flint")) or z < 0:
        return "pick"
    return "gather"


class LocalSound:
    def __init__(self, pg):
        self.pg = pg
        try:
            gain = float(os.environ.get("WORLDSEED_VOLUME", "0.55"))
        except ValueError:
            gain = .55
        self.gain = max(0., min(1., gain)) if isfinite(gain) else .55
        self.enabled = bool(self.gain and pg.mixer.get_init())
        self.sounds = {}
        self.loops = {}
        self.weather = WeatherBus()
        self.thunder_at = 0.
        self.last = {}
        self.step = 0
        self.world = None
        self.prev = None
        self.next_ambient = 0.

    def play(self, name, volume=.45, *, dx=0, dy=0, interval=.25, loop=False):
        if not self.enabled or not name:
            return
        now = time.monotonic()
        if not loop and now - self.last.get(name, -100.) < interval:
            return
        gain = self.gain * volume / (1. + .11*(dx*dx+dy*dy))
        try:
            if name in BEDS:
                if gain >= .002 and name not in self.sounds:
                    self.sounds[name] = self.pg.mixer.Sound(str(ROOT / (name+".wav")))
                self.weather.update(self.pg, name, self.sounds.get(name), now, gain)
                return
            channel = self.loops.get(name)
            if gain < .002:
                if channel:
                    channel.fadeout(320)
                    del self.loops[name]
                return
            if not channel or not channel.get_busy():
                channel = self.pg.mixer.find_channel()
                if channel is None:
                    return
                if name not in self.sounds:
                    self.sounds[name] = self.pg.mixer.Sound(str(ROOT / (name+".wav")))
                channel.play(self.sounds[name], -1 if loop else 0, fade_ms=300 if loop else 0)
                if loop:
                    self.loops[name] = channel
            pan = max(-.8, min(.8, dx/8))
            channel.set_volume(gain * min(1., 1.-pan), gain * min(1., 1.+pan))
            self.last[name] = now
        except (OSError, self.pg.error):
            # Losing the device cannot interrupt a committed action.
            self.enabled = False

    def chest(self, opening):
        # One shared gate for the two halves of a lid motion.
        last=max(self.last.get(name,-100.) for name in ('chest_open','chest_close'))
        if time.monotonic()-last >= .58:
            self.play('chest_open' if opening else 'chest_close', .38)

    def quiet(self):
        for name in LOOPS:
            self.play(name, 0., loop=True)
        self.next_ambient = 0.

    def observe(self, snapshot, sim, vitals, inventory):
        if not self.enabled:
            return
        now = time.monotonic()
        if self.world != id(sim):
            self.quiet()
            self.world, self.prev = id(sim), None
        state = sim.state
        recent = state.player_diet_history[-1] if state.player_diet_history else None
        combat = state.player_combat_log[-1] if state.player_combat_log else None
        foot = snapshot.viewer
        # Pack revision only on commands. Walking with a crowded pack does not
        # rescan the carried catalogue on each interpolated graphical frame.
        previous = self.prev
        items = (previous[-1] if previous and previous[-2] == sim.turn
                 else tuple(inventory.items.items()))
        self.prev = foot, snapshot.interior, vitals.hp, vitals.thirst, recent, combat, sim.turn, items
        if previous:
            old, inside, hp, thirst, meal, fight, _, pack = previous
            if hp > vitals.hp:
                self.play("hit", .7)
            elif fight is not combat and combat:
                self.play("clash", .56)
            if recent is not meal and recent:
                self.play("eat")
            elif vitals.thirst < thirst:
                self.play("drink", .46)
            elif items != pack:
                self.play("pack", .23, interval=.7)
            if inside != snapshot.interior:
                self.play("door", .4)
            elif old.cell != foot.cell and hypot(old.x-foot.x,old.y-foot.y) <= 2 and now-self.last.get("step",-1) >= .19:
                terrain = dict(snapshot.terrain).get(foot.cell,"") if foot.cell in snapshot.current_cells else ""
                self.step = 1 - self.step
                self.last["step"] = now
                self.play(foot_surface(terrain, snapshot.interior)+str(1+self.step), .29, interval=.15)
        if now < self.next_ambient and previous and previous[1] == snapshot.interior:
            return
        self.next_ambient = now+.45
        weather = dict(snapshot.weather)
        # Room snapshots deliberately omit outdoor shader inputs. Sample only
        # on the ambient cadence, including houses without a street cutaway.
        if (snapshot.interior and foot.z == 0
                and hasattr(getattr(sim, "environment", None), "visual_conditions")):
            weather, _ = sim.environment.visual_conditions(snapshot.minute, sim.player_pos)
        suffix, gain = ("_inside", .46) if snapshot.interior else ("", 1.)
        if previous and previous[1] != snapshot.interior:
            self.quiet()
            self.next_ambient = now + .45
        for name, volume in levels(weather).items():
            self.play(name + suffix, gain*volume, loop=True)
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
            self.play("stream", .25, dx=water[1]-foot.x, dy=water[2]-foot.y, loop=True)
        else:
            self.play("stream", 0, loop=True)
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
                    self.play(cue, .32, dx=dx, dy=dy, interval=2.5)
            elif any(tag in actor.content_id for tag in ("bird","grouse","gull","turkey")):
                self.play("birds", .23, dx=dx, dy=dy, interval=18)
