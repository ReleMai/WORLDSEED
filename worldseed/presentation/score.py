"""Local music rotation. A channel retains only the playing cue and its fading tail."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'assets' / 'music'
POOLS = dict(road=5, room=3, church=3, inn=2, fish=2, cave=3, fight=4, harbor=1)
CALLS = {'core:ash_hound':'hound', 'core:briar_wight':'wight',
         'core:lantern_widow':'widow', 'core:rime_tusk':'beast'}


def context(snapshot, sim, angling):
    if getattr(sim, 'combat_active', lambda: False)():
        return 'fight'
    if snapshot.interior:
        job = getattr(getattr(snapshot,'interior_scene',None),'function','')
        if job in ('temple','shrine','church','chapel','cathedral'):
            return 'church'
        return 'inn' if job == 'inn' else 'room'
    if snapshot.viewer.z < 0:
        return 'cave'
    return 'fish' if angling else 'road'


class Score:
    def __init__(self):
        self.track = self.channel = None
        self.group = ''
        self.index = {}
        self.fishing_until = 0.
        self.retry = 0.
        self.paused = False
        self.volume = 1.
        self.stem = ''

    def level(self, bus):
        if self.channel and self.channel.get_sound() is self.track:
            self.channel.set_volume(bus.gain*self.volume*(.49 if self.group in ('harbor','fight') else .32))

    def control(self, bus, token, now):
        if not self.group:
            return
        if token == 'pause':
            self.paused = not self.paused
            if self.channel and self.channel.get_sound() is self.track:
                (self.channel.pause if self.paused else self.channel.unpause)()
            return
        group = self.group
        self.index[group] = self.index[group] + (-2 if token == 'prev' else 0)
        self.paused = False
        self.group = ''
        self.update(bus,group,now)


    def update(self, bus, group, now):
        if not bus.enabled or self.paused or now < self.retry:
            return
        pg = bus.pg
        try:
            current = self.channel and self.channel.get_sound() is self.track
            if current and self.group == group:
                return
            index = self.index.get(group, 0) % POOLS[group] + 1
            stem = group if group == 'harbor' else group + str(index)
            channel = pg.mixer.find_channel()
            if channel is None:
                return
            track = pg.mixer.Sound(str(ROOT / (stem + '.ogg')))
            if current:
                self.channel.fadeout(640)
            channel.set_volume(bus.gain * self.volume * (.49 if group in ('harbor','fight') else .32))
            channel.play(track, fade_ms=650)
            self.track, self.channel, self.group = track, channel, group
            self.index[group] = index
            self.stem = stem
        except (pg.error, OSError):
            self.retry = now + 15


def voice(npc, line):
    return ('hearth_' if getattr(npc,'sex','') == 'female' else 'oath_') + line


def sounds_of_battle(bus, sim, snapshot, now):
    from worldseed.systems.beast_alarm import alert, STRIKE, FLEE
    for actor in snapshot.actors:
        if not actor.authorized_visible or actor.foot.cell not in snapshot.current_cells:
            continue
        dx, dy = actor.foot.x - snapshot.viewer.x, actor.foot.y - snapshot.viewer.y
        if actor.uid.startswith('npc:'):
            npc = sim.state.npcs.get(actor.uid[4:])
            memory = alert(npc, snapshot.minute)
            if memory and memory['response'] == STRIKE and memory.get('turn') == sim.turn:
                if bus.last.get('defense_turn') != sim.turn:
                    bus.play('steel', .85, dx=dx, dy=dy)
                    bus.last['defense_turn'] = sim.turn
            if memory and now - bus.last.get('cry',-100.) > 5 and memory['minute']==snapshot.minute:
                cue = {FLEE: 'help', STRIKE: 'hold'}.get(memory['response'], 'alarm')
                bus.play(voice(npc,cue),.94,dx=dx,dy=dy)
                bus.last['cry'] = now
        elif actor.content_id in CALLS or getattr(actor,'hostile',False):
            bus.play(CALLS.get(actor.content_id,'beast'),.84,dx=dx,dy=dy,interval=8)
