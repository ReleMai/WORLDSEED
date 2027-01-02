"""Main-game OpenGL backend sharing the authoritative application and UI.

Only retained UI artwork is composed on a pygame Surface. World imagery is
captured from admitted live state and drawn by ModernGL; no software world
frame, second event pump, gameplay controller or save format exists here.
"""
from __future__ import annotations

from dataclasses import asdict, replace
import json
from math import ceil, sqrt
import os
from pathlib import Path
import time
from types import SimpleNamespace

from worldseed.entities.components import Vitals
from worldseed.profiling import measure_if_enabled
from worldseed.presentation.gl_atmosphere import GLAtmospherePass
from worldseed.presentation.gl_context import create_sdl_context
from worldseed.presentation.floor_cutaway import player_projection, room_cameras
from worldseed.presentation.gl_worldspace import GLWorldspaceRenderer, GPUBackendUnavailable
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.live_gpu_scene import capture_live_scene, player_foot
from worldseed.presentation.worldspace import WorldCamera, WorldFoot
from worldseed.ui.pygame_terminal import PygameTerminal
from . import display_settings


class _Display:
    def __init__(self, owner):self.owner=owner
    def __getattr__(self, name):return getattr(self.owner._native_pg.display,name)
    def flip(self):self.owner._composite(upload=True)
    def update(self, rectangles=None):
        if rectangles is not None and (isinstance(rectangles,self.owner._native_pg.Rect) or
                (isinstance(rectangles,(tuple,list)) and len(rectangles)==4 and all(isinstance(v,(int,float)) for v in rectangles))):
            rectangles=[rectangles]
        self.owner._composite(upload=True,rectangles=rectangles)
    def get_surface(self):return self.owner.screen
    def set_mode(self, *args, **kwargs):
        raise RuntimeError('GPU window ownership forbids a second display/context')


class _Events(display_settings.Events):
    def _accept(self,event):return self.owner._filter_event(event)


class _Pygame:
    def __init__(self, owner):self.owner=owner;self.display=_Display(owner);self.event=_Events(owner)
    def __getattr__(self,name):return getattr(self.owner._native_pg,name)


class GpuTerminal(PygameTerminal):
    """Complete main-game UI/commands with GPU world rendering in one window."""
    @staticmethod
    def available():
        import importlib.util
        return all(importlib.util.find_spec(name) is not None for name in ('pygame','moderngl','glcontext'))

    def __init__(self,width=1280,height=800):
        # The base initializes UI services only, never opens a window.
        super().__init__(width,height)
        self._native_pg=self.pg
        self.pg=_Pygame(self)
        self._gl=self._world_renderer=self._post=self._ui_gpu=None
        self._materials=None
        self._snapshot=None
        self._interior_fades={}
        self._room_entry=None
        self._room_exit=None
        self._world_commands=()
        self._precipitation_commands=()
        self._precipitation_dirty=True
        self._precipitation_report=None
        self._gpu_cover_frames=0
        self._action_resource_fade=None
        self._action_progress_fraction=1.
        self._last_world=None
        self._gpu_viewport=None
        self._world_report=None
        self._focused=True
        self._focus_resume=False
        self._started=time.monotonic()
        self._gpu_presentations=0
        self._gpu_world_frames=0
        self._gpu_last_idle=0
        self._scroll_ground=None
        self._exterior_frame_ms=10
        self._gpu_closed=False
        self._report_path=Path(os.environ.get('WORLDSEED_GPU_REPORT','logs/gpu-main-session.json'))
        self._smoke_frames=int(os.environ.get('WORLDSEED_GPU_SMOKE_FRAMES','0'))
        self._smoke_quit=False

    def enter(self):
        pg=self._native_pg
        from worldseed.presentation.gl_ui_surface import GPUUICompositor, make_ui_surface
        try:
            size=os.environ.get('WORLDSEED_GPU_SIZE')
            if size:self.width,self.height=(int(v) for v in size.lower().split('x'))
            if not 640<=self.width<=3840 or not 480<=self.height<=2160:
                raise ValueError('GPU startup size must be 640x480 through 3840x2160')
            pg.init()
            from worldseed.presentation.local_sound import LocalSound
            self._local_sound = LocalSound(pg)
            from worldseed.presentation.local_motion import LocalMotion
            self._local_motion = LocalMotion()
            pg.display.gl_set_attribute(pg.GL_CONTEXT_MAJOR_VERSION,3)
            pg.display.gl_set_attribute(pg.GL_CONTEXT_MINOR_VERSION,3)
            pg.display.gl_set_attribute(pg.GL_CONTEXT_PROFILE_MASK,pg.GL_CONTEXT_PROFILE_CORE)
            pg.display.gl_set_attribute(pg.GL_DOUBLEBUFFER,1)
            display_settings.open_window(self,pg,pg.OPENGL|pg.DOUBLEBUF,forced=bool(size))
            pg.display.set_caption('WORLDSEED')
            self._set_game_icon()
            self._gl=create_sdl_context(pg,diagnostics=self._report_path.with_suffix('.context.json'))
            self._world_renderer=GLWorldspaceRenderer(self._gl,self.width,self.height)
            self._post=GLAtmospherePass(self._gl,self.width,self.height)
            self._ui_gpu=GPUUICompositor(self._gl,self.width,self.height)
            self._post.output_size=self._ui_gpu.output_size=self._output_size
            self._materials=GpuMaterialSource(pg,visuals=self._visuals)
            self.screen=make_ui_surface(pg,(self.width,self.height))
            self.clock=pg.time.Clock()
            pg.event.set_allowed([pg.QUIT,pg.VIDEORESIZE,getattr(pg,'WINDOWRESIZED',pg.NOEVENT),
                getattr(pg,'WINDOWFOCUSLOST',pg.NOEVENT),getattr(pg,'WINDOWFOCUSGAINED',pg.NOEVENT),
                pg.MOUSEMOTION,pg.MOUSEWHEEL,pg.MOUSEBUTTONDOWN,pg.MOUSEBUTTONUP,pg.KEYDOWN,pg.KEYUP])
            pg.key.set_repeat()
            self._rebuild_fonts()
            from worldseed.ui.startup_options import load_options
            load_options(self)
            self._free_movement_last_ms=pg.time.get_ticks()
        except BaseException:
            self.restore()
            raise

    def _world_input_active(self):
        return (self._focused and self._input_mode in ('world','target')
                and getattr(self,'_gpu_help_window',None) is None)

    def _filter_event(self,event):
        pg=self._native_pg
        event=display_settings.logical_event(self,pg,event)
        if event.type==getattr(pg,'WINDOWFOCUSLOST',-1):
            self._log_drag = None
            if getattr(self, '_local_sound', None) and not self.display_options.get("background_audio"):
                self._local_sound.quiet()
                if pg.mixer.get_init():
                    pg.mixer.pause()
                    self._audio_held = True
            self._held_movement.clear();self._active_movement_key=None
            self._movement_next_repeat_ms=0
            # Duplicate SDL loss notifications must not overwrite the original
            # player pause state with the pause we just applied for focus.
            if self._focused:
                self._focused=False
                self._dismiss_hud_tooltip()
                driver=getattr(self._realtime_callback,'__self__',None)
                self._focus_resume=bool(driver is not None and not driver.paused)
                if self._focus_resume:driver.pause()
        elif event.type==getattr(pg,'WINDOWFOCUSGAINED',-2):
            pg.mouse.set_visible(True)
            if getattr(self,"_audio_held",False) and pg.mixer.get_init():
                pg.mixer.unpause()
                score=self._local_sound.score
                if score.paused and score.channel:
                    score.channel.pause()
                self._audio_held=False
            self._focused=True
            self._free_movement_last_ms=pg.time.get_ticks()
            driver=getattr(self._realtime_callback,'__self__',None)
            # Restore only the focus hold. An open modal still blocks pumps
            # through its independent scoped pause until the user closes it.
            if self._focus_resume and driver is not None:driver.resume()
            self._focus_resume=False
        elif not self._focused and event.type in (pg.KEYDOWN,pg.MOUSEBUTTONDOWN,pg.MOUSEWHEEL):
            return pg.event.Event(pg.NOEVENT)
        elif event.type==pg.KEYDOWN and event.key==pg.K_F12:
            self._capture()
            return pg.event.Event(pg.NOEVENT)
        elif event.type in (pg.KEYDOWN,pg.KEYUP) and event.key in (pg.K_LALT,pg.K_RALT):
            # Alt belongs to window management, even while moving.
            return pg.event.Event(pg.NOEVENT)
        from worldseed.ui.gpu_hud import handle_hud_event
        if handle_hud_event(self,event):
            if self._last_world is not None:
                self.present_game(*self._last_world)
            return pg.event.Event(pg.NOEVENT)
        return event

    def read_key(self):
        while True:
            token=super().read_key()
            self._context_cells=()
            self._context_container_hits=None
            if token.startswith(('UI_WORLD_MENU:','UI_BUILDING_MENU:')) and getattr(self,'_hover_context',None):
                from .scene_targets import world_layers, sprite_hits_at
                from .exterior_view import shell_at_pointer
                ctx=self._hover_context
                self._context_container_hits=frozenset(name.removeprefix('object:container:')
                    for _,name in sprite_hits_at(ctx.get('sprite_targets',()),self._last_mouse)
                    if name.startswith('object:container:'))
                cells=world_layers(self._snapshot,self._world_commands,ctx,self._last_mouse)
                building=shell_at_pointer(ctx,self._last_mouse)
                if building:
                    shell,part=building
                    token=f'UI_BUILDING_MENU:{part}:{shell.uid}'
                    self._context_cells=cells
                elif cells:
                    first,*others=cells
                    self._context_cells=tuple(others)
                    return f'UI_WORLD_MENU:{first[0]}:{first[1]}'
            if token.startswith(('UI_WORLD_MENU:','UI_WORLD:','UI_TARGET_HOVER:')):
                try:
                    _,x,y=token.split(':')
                    cell=(int(float(x)),int(float(y)),int(self._snapshot.camera.center.z))
                except (ValueError,AttributeError):continue
                if token.startswith('UI_WORLD_MENU:'):
                    from worldseed.presentation.gpu_buildings import resource_at_pointer
                    cell=resource_at_pointer(self._snapshot,self._world_commands,self._last_mouse,cell)
                if cell not in self._snapshot.current_cells:continue
                token=token.split(':',1)[0]+f':{cell[0]}:{cell[1]}'
            elif token.startswith('UI_BUILDING_MENU:'):
                _,part,uid=token.split(':',2)
                if self._snapshot is None or not any(row.shell.uid==uid and
                    (part!='door' or row.door is not None) for row in self._snapshot.buildings):continue
            elif token.startswith(('INTERIOR_CONTEXT:','INTERIOR_PLACE:')):
                _,x,y=token.split(':')
                scene=getattr(self._snapshot,'interior_scene',None)
                if scene is None or not any(a<=int(x)<c and b<=int(y)<d
                    for tile in scene.tiles for a,b,c,d in (tile.bounds,)):continue
            elif token.startswith('INTERIOR_OBJECT:'):
                _,kind,uid=token.split(':',2)
                scene=getattr(self._snapshot,'interior_scene',None)
                if scene is None:continue
                if kind in ('npc','body'):
                    if not any(row.uid==kind+':'+uid for row in scene.actors):continue
                elif kind == "gate":
                    if not any(row[0] == uid for row in getattr(scene, "cell_gates", ())):continue
                elif not any(row.uid==uid and row.kind==kind for row in scene.objects):continue
                context=self._interior_context
                if context is not None:
                    from .interior_view import pointer_object
                    hit=pointer_object(self,self._last_mouse)
                    if not hit or hit['uid']!=uid or hit['kind']!=kind:continue
            return token

    def _pump_realtime(self):
        if not self._focused and getattr(self,'display_options',{}).get("background_audio"):
            bus=getattr(self,"_local_sound",None)
            if bus and bus.score.group:
                bus.score.update(bus,bus.score.group,time.monotonic())
        return super()._pump_realtime() if self._focused else False

    def _pump_free_movement(self,now_ms=None):
        return super()._pump_free_movement(now_ms) if self._focused else False

    def _resize(self,w,h):
        from worldseed.presentation.gl_ui_surface import make_ui_surface
        size=display_settings.logical_size(self,w,h)
        self._post.output_size=self._ui_gpu.output_size=self._output_size
        if size==(self.width,self.height):return
        self._dismiss_hud_tooltip(update_display=False)
        self._hud_tooltips.clear()
        self.width,self.height=size
        self.screen=make_ui_surface(self._native_pg,size)
        self._world_renderer.resize(*size);self._post.resize(*size);self._ui_gpu.resize(*size)
        self._pointer_targets.clear();self._hover_context=None;self._interior_context=None
        self._floating_backdrop=None;self._menu_backdrop_cache.clear()
        self._snapshot=None;self._world_commands=()
        self._room_entry=None
        self._room_exit=None
        self._precipitation_commands=()
        self._precipitation_dirty=True
        self._precipitation_report=None
        self._held_movement.clear();self._active_movement_key=None
        self._free_movement_last_ms=self.pg.time.get_ticks()

    def present_loading(self, *args, **kwargs):
        # A death reload or a second playthrough must not composite an earlier
        # session underneath the painting or read its closed save on focus.
        self._snapshot = self._last_world = None
        self._world_commands = ()
        self._room_entry = self._room_exit = None
        super().present_loading(*args, **kwargs)

    def _world_seconds(self):
        # Preserve continuity when switching pace. UI transitions keep wall time.
        now = time.monotonic()-self._started
        driver = getattr(getattr(self,'_realtime_callback',None),'__self__',None)
        rate = getattr(driver,'multiplier',1)
        if getattr(driver,'paused',False) or not getattr(self,'_focused',True):
            rate = 0
        previous = getattr(self,'_world_phase',None)
        elapsed = now if previous is None else previous[1]+max(0,now-previous[0])*previous[2]
        self._world_phase = (now,elapsed,rate)
        return elapsed

    def _composite(self,*,upload=False,rectangles=None,animate=False):
        if self._gl is None or self._ui_gpu is None or self._smoke_quit:return
        elapsed=self._world_seconds()
        profiler=None
        if self._snapshot is not None:
            fx=self._snapshot.atmosphere(elapsed)
            rect=self._gpu_viewport
            tracks = getattr(getattr(getattr(self,'_local_motion',None),'gait',None),'rows',{})
            running = {uid for uid,step in tracks.items()
                       if step.action=='sprint' and 0 <= elapsed-step.at < .17}
            fx=replace(fx,camera_pixel_x=fx.camera_pixel_x-rect.x,
                camera_pixel_y=fx.camera_pixel_y-rect.y,
                lights=tuple(replace(light,x=light.x+rect.x,y=light.y+rect.y,
                                     sprinting=light.torch_id in running) for light in fx.lights))
            from worldseed.presentation.interior_memory_fade import fade_commands
            profiler=getattr(self._last_world[3],'profiler',None) if self._last_world is not None else None
            cover=dict(self._snapshot.weather).get('snow_depth',0)/60 if fx.outdoors else 0.
            wet=fx.outdoors and bool(fx.rain or fx.snow or fx.wetness or cover)
            wind=(fx.wind_x,fx.wind_y)
            covers=self._precipitation_commands
            cover_enabled=bool(wet and covers)
            if wet and (self._precipitation_dirty or any(row.sway_px for row in covers)):
                with measure_if_enabled(profiler,'gpu.precipitation_cover'):
                    if covers:
                        self._precipitation_report=self._world_renderer.draw(covers,
                            target=self._post.cover_target,frame_time_seconds=elapsed,
                            coverage_only=True,wind=wind,clear=(0.,0.,0.,0.))
                    else:
                        self._post.clear_cover()
                        self._precipitation_report=None
                self._precipitation_dirty=False
                self._gpu_cover_frames+=1
            commands=(fade_commands(self._world_commands,self._interior_fades,time.monotonic())
                if self._snapshot.interior and self._interior_fades else self._world_commands)
            if getattr(self, '_solar_motion', None):
                commands = self._solar_motion.frame(commands,elapsed)
            # Reuse all admission and geometry, replacing only animated materials.
            motion = getattr(self, '_local_motion', None)
            working = getattr(self, '_gesture', None) and self._action_progress_fraction < 1
            arrival=None
            if self._room_entry:
                if not (working or self._reduced_motion):
                    arrival=self._room_entry.frame(self._snapshot,rect,time.monotonic())
                    if arrival:
                        arrival,commands=arrival.pan_from_street(commands)
                if self._interior_context is not None:
                    self._interior_context['arrival']=arrival
                if arrival is None:
                    self._room_entry=None
            instant = None
            wall = time.monotonic()
            if motion and getattr(self, '_instant_gesture', None) and not (working or arrival):
                from worldseed.presentation.work_motion import instant_poses
                prefix = 'interior-actor:npc:' if self._snapshot.interior else 'actor:npc:'
                instant = instant_poses(self, motion.gait, motion.viewer_id, prefix, wall)
            if motion and (working or instant or (not self._reduced_motion and (animate or motion.settle))):
                pose = self._gesture_pose(self._snapshot.viewer_look.pose) if working else arrival.pose if arrival else None
                commands = motion.animate(commands,elapsed,pose,reduced=self._reduced_motion,
                                          instant=instant,wall=wall,
                                          station=getattr(self._gesture,'station','') if working else '')
            if arrival:
                commands=arrival.transform(commands)
            if self._snapshot.interior:
                ctx = getattr(self, "_interior_context", None)
                if (ctx and ctx.get("scene") is self._snapshot.interior_scene and motion
                        and not arrival and not working and not self._reduced_motion):
                    from .indoor_motion import gpu_steps
                    commands = gpu_steps(self, ctx, commands, elapsed)
                from worldseed.presentation.room_mist import veil_room
                commands=veil_room(commands,rect,arrival)
            elif getattr(self,'_room_exit',None):
                departure=self._room_exit
                if self._reduced_motion or working or not departure.active(rect,time.monotonic()):
                    self._room_exit=None
                else:
                    commands,fx=departure.transition(commands,self._snapshot,rect,time.monotonic(),fx)
            from worldseed.presentation.action_resource_fade import resource_fade_commands,merge_resource_fade
            fade_fraction = self._action_progress_fraction
            if not getattr(self, '_gesture', None) and not getattr(self, '_instant_gesture', None):
                self._action_resource_fade = None
            if instant and self._action_resource_fade and motion.viewer_id in instant:
                # Leave the item in sight until the hand reaches ground level.
                fade_fraction = (instant[motion.viewer_id].phase - 2) / 3
            ghosts=resource_fade_commands(self._action_resource_fade,self._snapshot,rect,
                fade_fraction,commands)
            if ghosts:
                from worldseed.presentation.gl_worldspace import MAX_COMMANDS
                ghosts=ghosts[:max(0, MAX_COMMANDS-len(commands))]
                commands=merge_resource_fade(commands,ghosts,self._action_resource_fade)

            window=None
            # Even clear weather needs the live/memory blend at the frontier.
            if fx.outdoors and self._snapshot.remembered_cells:
                from worldseed.presentation.gpu_ground import roof_cells
                from worldseed.presentation.sight_mask import weather_window
                mask=weather_window(self._snapshot.current_cells,self._snapshot.camera.scale,
                    roof_cells(self._snapshot.buildings,self._snapshot.objects))
                if mask is not None:
                    window=(self._world_renderer.weather_texture(mask),mask.bounds)
            with measure_if_enabled(profiler,'gpu.world_draw'):
                clear=(.063,.105,.122,0.) if self._snapshot.interior else (0.,0.,0.,0.)
                town=getattr(self._materials, 'cutaway_exterior', None)
                if town and isinstance(self._world_renderer, GLWorldspaceRenderer):
                    frame=town[1] if self._snapshot.floor_camera else None
                    commands,clear=self._world_renderer.cutaway(
                        commands,frame,self._post.scene_target,clear,fx.terrain_grade())
                    if frame is None:
                        self._materials.cutaway_exterior=None
                if fx.outdoors and self._scroll_ground is not None and not self._room_exit:
                    renderer = self._world_renderer
                    if renderer.scroll_ground is None:
                        from worldseed.presentation.scroll_ground import ScrollGround
                        renderer.scroll_ground = ScrollGround(renderer.ctx)
                    renderer.scroll_ground.draw(renderer, self._scroll_ground, self._post.scene_target,
                                                clear, fx.terrain_grade(), fx.surface_light(), fx.fog)
                    clear=None
                if (fx.outdoors and clear is not None and self._snapshot.remembered_cells
                        and not self._room_exit and isinstance(self._world_renderer, GLWorldspaceRenderer)):
                    commands,clear=self._world_renderer.remembered_ground(
                        commands,self._post.scene_target,clear,fx.terrain_grade(),fx.surface_light(),fx.fog)
                self._world_report=self._world_renderer.draw(commands,target=self._post.scene_target,
                    memory_grade=fx.terrain_grade(),ground_light=fx.surface_light(),
                    wetness=fx.wetness if fx.outdoors and not fx.snow else 0., wind=wind,
                    snow_depth=cover,
                    weather_window=window if wet else None, haze=fx.fog if fx.outdoors else 0.,
                    weather_cover=self._post.cover_color if cover_enabled else None,
                    frame_time_seconds=elapsed,clear=clear)
            with measure_if_enabled(profiler,'gpu.atmosphere'):
                extra = {}
                eyes = getattr(getattr(self,'_materials',None),'eye_pins',{})
                if (isinstance(self._post, GLAtmospherePass) and fx.outdoors and
                        (fx.lights or any(r.windows_lit or r.outlets for r in self._snapshot.buildings)
                         or (eyes and any(getattr(a.look,'species',None) for a in self._snapshot.actors)))):
                    extra['local_scene'] = (commands,self._world_renderer.bank,self._materials.flame_pins,eyes)
                self._post.present(fx,cover_enabled=cover_enabled,weather_window=window,**extra)
            self._gpu_world_frames+=1
        else:self._gl.screen.clear(0.,0.,0.,1.)
        if upload and animate and rectangles is None:
            self._ui_gpu.draw_hud(self.screen)
        elif upload:self._ui_gpu.draw(self.screen,rectangles)
        else:self._ui_gpu.present_cached()
        if getattr(self, '_pickups', None) and self._snapshot and self._world_input_active():
            from .pickup_notice import draw_gpu
            draw_gpu(self, self._last_world[0])
        from .field_inspection import draw as draw_inspection
        draw_inspection(self)
        with measure_if_enabled(profiler,'gpu.display_flip'):
            self._native_pg.display.flip()
        self._gpu_presentations+=1
        if self._smoke_frames and self._gpu_presentations>=self._smoke_frames and not self._smoke_quit:
            self._capture()
            self._native_pg.event.post(self._native_pg.event.Event(self._native_pg.QUIT))
            self._smoke_quit=True

    def _animate_idle_effects(self,now):
        if not self._focused:return
        if (getattr(self,'_room_entry',None) or getattr(self,'_room_exit',None)) and self._snapshot is not None and now-self._gpu_last_idle>=12:
            self._gpu_last_idle=now
            self._composite(animate=True)
            return
        if getattr(self,'_hud_tooltip_hover',None) and self._tick_hud_tooltip(now):
            self._gpu_last_idle=now
            return
        # Recompose from the resident scene between simulation snapshots.
        # Exterior weather used to be capped at 20 Hz even at maximum pace.
        interval = 50 if self._snapshot is None else getattr(self, "_exterior_frame_ms", 10)
        if self._snapshot is not None and now-self._gpu_last_idle>=interval:
            self._gpu_last_idle=now
            if (getattr(self,"_speech_ink",None) and self._world_input_active()
                    and not getattr(self,"_inspecting",False) and not getattr(self,"_drawing_target",False)
                    and not getattr(self,"_homestead_placement",None)):
                from .speech_bubbles import animate
                self._composite(upload=True,rectangles=animate(self),animate=True)
                return
            # Indoor scenes do not animate the outdoors' weather or canopy.
            # Avoid submitting identical interior sprite commands 20x/second.
            if self._snapshot.interior and not self._smoke_frames:
                pickups = getattr(self, '_pickups', None)
                if (getattr(self,'_inspecting',False) or self._native_pg.key.get_mods() & self._native_pg.KMOD_CTRL
                        or (pickups and pickups.redraw_at is not None and now >= pickups.redraw_at
                            and self._input_mode == 'world')):
                    self._composite()
                    return
                from worldseed.presentation.interior_memory_fade import fading
                motion = getattr(self, '_local_motion', None)
                if motion and motion.settle and not self._reduced_motion:
                    self._composite(animate=True)
                    return
                if self._interior_fades:
                    if fading(self._interior_fades,time.monotonic()):
                        self._composite()
                        return
                    # Paint one final fully remembered frame after the fade.
                    self._interior_fades={}
                    self._composite()
                return
            self._composite(animate=True)
        elif self._snapshot is None:
            self._animate_menu_effects(now)
            if self._smoke_frames and now-self._gpu_last_idle>=50:
                self._gpu_last_idle=now
                self._composite()

    def _animate_idle_water(self,now):return False

    def present_instant_action(self,sim,command):
        super().present_instant_action(sim,command)
        from worldseed.presentation.action_resource_fade import capture_resource_fade
        self._action_resource_fade = (capture_resource_fade(command,self._snapshot,
            self._world_commands,self._gpu_viewport) if self._instant_gesture else None)

    def _begin_action_progress(self,command,total):
        if self._snapshot and self._last_world:
            self._capture_work_targets(self._snapshot.viewer.cell,dict(self._snapshot.resources),self._last_world[0])
        else:
            self._work_targets = (None,{},None)
        super()._begin_action_progress(command,total)
        from worldseed.presentation.local_sound import work_cue
        if getattr(self, "_local_sound", None):
            tool_cue = {'chop':'chop','mine':'pick'}.get(self._gesture.action)
            if type(command).__name__ == "FishingCommand":
                self._local_sound.score.fishing_until = time.monotonic()+35.
                self._local_sound.score.update(self._local_sound,"fish",time.monotonic())
            self._local_sound.play(tool_cue or work_cue(command, self._snapshot))
        from worldseed.presentation.action_resource_fade import capture_resource_fade
        self._action_resource_fade=capture_resource_fade(command,self._snapshot,
            self._world_commands,self._gpu_viewport)

    def _end_action_progress(self):
        super()._end_action_progress()
        self._action_resource_fade=None

    def _panel_covers_actor(self, panel):
        if self._snapshot is None or self._gpu_viewport is None:
            return False
        x,y,height=player_projection(self._snapshot)
        size=round(height)
        body = self.pg.Rect(0,0,size,size)
        body.midbottom = round(x+self._gpu_viewport.x),round(y+self._gpu_viewport.y)
        return panel.colliderect(body)

    def _action_progress_rect(self):
        snapshot=self._snapshot; viewport=self._gpu_viewport
        if snapshot is None or viewport is None:
            return super()._action_progress_rect()
        pg=self.pg
        width=min(244,max(1,viewport.width-8))
        height=min(58,max(1,viewport.height-8))
        x,y,actor_height=player_projection(snapshot)
        box=pg.Rect(round(x+viewport.x-width/2),
            round(y+viewport.y-actor_height-snapshot.camera.scale*.2-height-5),width,height)
        box.clamp_ip(viewport)
        return box

    def _draw_action_progress(self,command,label,elapsed,total,fraction):
        if self._snapshot is None or self._gpu_viewport is None:
            return super()._draw_action_progress(command,label,elapsed,total,fraction)
        self._action_progress_fraction=max(0.,min(1.,float(fraction)))
        pg=self.pg; box=self._action_progress_rect()
        overlay=pg.Surface(box.size,pg.SRCALPHA)
        pg.draw.rect(overlay,(18,24,27,232),overlay.get_rect(),border_radius=6)
        pg.draw.rect(overlay,(*self._theme['accent'],220),overlay.get_rect(),1,border_radius=6)
        title=self._fit_ui_text(label,self.small_font,max(1,box.width-16))
        overlay.blit(self.small_font.render(title,True,self._theme['text']),(8,4))
        text=f'{elapsed:,}/{total:,} game min · {round(self._action_progress_fraction*100)}%'
        text=self._fit_ui_text(text,self.small_font,max(1,box.width-16))
        overlay.blit(self.small_font.render(text,True,self._theme['muted']),(8,23))
        bar=pg.Rect(8,box.height-8,max(1,box.width-16),4)
        pg.draw.rect(overlay,(51,60,63),bar,border_radius=2)
        fill=round(bar.width*self._action_progress_fraction)
        if fill:pg.draw.rect(overlay,self._theme['accent'],(bar.x,bar.y,fill,bar.height),border_radius=2)
        self.screen.blit(overlay,box.topleft)
        return box

    def _capture(self):
        if self._gl is None:return
        path=Path(os.environ.get('WORLDSEED_GPU_SCREENSHOT','logs/gpu-main.png'))
        from tools.worldseed_gpu_gameplay import _screenshot
        _screenshot(self._native_pg,self._gl,self._output_size,path)

    def _refresh_hover_only(self,*,force=False,update_display=True):
        # Never use the software renderer's tile queries on hover.
        if getattr(self,'_homestead_placement',None):
            from .blueprint_overlay import draw_placement
            draw_placement(self,force,update_display)

    def _hover_lines_for(self,*args,**kwargs):return []

    def present_game(self,registry,world,entities,sim,player_id,message='',cursor=None,
                     combat_overlay=None,stealth_overlay=None):
        pg=self.pg
        same_world=self._last_world and self._last_world[3] is sim
        self._last_world=(registry,world,entities,sim,player_id,message,cursor,combat_overlay,stealth_overlay)
        self._drawing_target=cursor is not None
        self._combat_targeting=combat_overlay is not None
        prior_hover,hover_since=self._hud_tooltip_hover,self._hud_tooltip_since
        from . import forester_hud
        self._draw_chrome('WORLDSEED // INTERIOR' if sim.interiors.player_presence() else 'WORLDSEED // LOCAL')
        viewport = forester_hud.viewport(self)
        if viewport.width<1 or viewport.height<1:return
        if getattr(self,'_preparing_arrival',False):
            viewport=self.screen.get_rect()
        self._gpu_viewport=viewport
        self.screen.fill((0,0,0,0),viewport)
        requested=display_settings.camera_pixels(self,max(28,min(56,self._tile_px)))
        scale=max(requested,ceil(sqrt(viewport.width*viewport.height/1600)))
        camera=WorldCamera(player_foot(sim),viewport.width,viewport.height,scale)
        floor_view=None
        if sim.interiors.player_presence() and (space:=sim.interiors.current_space()):
            camera,floor_view=room_cameras(camera,space)
        elif sim.interiors.player_presence() is not None:
            from worldseed.presentation.interior_finishes import interior_camera
            camera=interior_camera(camera,sim.interiors.current_plan(),
                                   display_settings.camera_pixels(self,self._tile_px))
        profiler=getattr(sim,'profiler',None)
        old_scene=getattr(self._snapshot,'interior_scene',None) if self._snapshot is not None else None
        padded = None
        if (self._held_movement and not sim.interiors.player_presence() and not self._room_exit
                and self._snapshot and not self._snapshot.interior and not camera.center.z
                and isinstance(self._world_renderer, GLWorldspaceRenderer)
                and viewport == self.screen.get_rect() and not getattr(self,'_preparing_arrival',False)):
            from worldseed.presentation.scroll_ground import padded_camera
            padded = padded_camera(camera)
        with measure_if_enabled(profiler,'gpu.scene_capture'):
            snapshot=capture_live_scene(sim,padded or camera,floor_view=floor_view,interior_memory=False)
        from worldseed.presentation.gpu_objects import gpu_resource_style
        with measure_if_enabled(profiler,'gpu.command_preparation'):
            drawing = (self._local_motion.with_fallen(self._snapshot,snapshot,sim.state)
                       if getattr(self,'_local_motion',None) else snapshot)
            frame=drawing.gpu_frame(materials=self._materials,registry=registry,
                resource_style=lambda fid:gpu_resource_style(fid,registry.resources.get(fid),self._visuals),
                # Retain exploration for later use, but show only the current
                # sight fan inside. Old object silhouettes can mimic live props.
                show_explored_memory=not snapshot.interior,viewport_offset=viewport.topleft)
        from worldseed.presentation.interior_memory_fade import update_departures
        self._interior_fades=update_departures(old_scene,snapshot.interior_scene,
            self._interior_fades,time.monotonic())
        if not same_world or snapshot.interior:
            self._room_exit=None
        elif self._snapshot is not None and self._snapshot.interior and not self._reduced_motion:
            from worldseed.presentation.room_mist import begin_exit
            self._room_exit=begin_exit(self._snapshot,self._world_commands,viewport,time.monotonic())
        if not same_world or not snapshot.interior:
            self._room_entry=None
        elif self._snapshot is not None and not self._snapshot.interior:
            from worldseed.presentation.room_entry import begin_entry
            self._room_entry=begin_entry(self._snapshot,snapshot,time.monotonic(),self._reduced_motion)
        self._snapshot=snapshot
        if not snapshot.interior or not same_world:
            self._indoor_strides = {}
        if getattr(self, "_local_sound", None) and self._focused:
            from worldseed.entities.components import Inventory
            self._local_sound.observe(snapshot, sim, entities.try_get(player_id,Vitals) or Vitals(),
                                      entities.try_get(player_id,Inventory) or Inventory())
        if padded:
            from worldseed.presentation.scroll_ground import pan_frame
            self._world_commands,self._scroll_ground=pan_frame(frame,camera,padded,self._materials)
            snapshot=self._snapshot=replace(snapshot,camera=camera)
        else:
            self._scroll_ground=None
            self._world_commands=frame.commands
        from worldseed.presentation.solar_motion import SolarMotion
        if not same_world or not getattr(self, '_solar_motion', None):
            self._solar_motion = SolarMotion()
        self._solar_motion.capture(snapshot, self._world_commands, viewport.topleft, self._world_seconds())
        if getattr(self, "_local_motion", None):
            combat = sim.state.player_combat_log
            self._local_motion.capture(drawing, self._world_commands, (entities.try_get(player_id,Vitals) or Vitals()).hp,
                                       combat[-1] if combat else None, self._world_seconds(),
                                       state=sim.state, wall=time.monotonic(),
                                       materials=self._materials, sprint=bool(pg.key.get_mods() & pg.KMOD_SHIFT))
        from worldseed.presentation.precipitation_cover import cover_commands
        self._precipitation_commands=cover_commands(self._world_commands)
        self._precipitation_dirty=True
        if getattr(self,'_preparing_arrival',False):
            return
        self._set_pointer_context(snapshot,registry,world,sim,viewport,camera)
        if not snapshot.interior and (getattr(sim.state,"cargo",None) or getattr(sim.state,"carts",None)
                                      or getattr(self,"_cargo_landing",None)):
            from .cargo_view import draw as draw_freight
            draw_freight(self,self._hover_context,snapshot.current_cells)
        pos = sim.player_pos
        cell = (pos.x, pos.y, pos.z)
        terrain_id = next((tid for point, tid in snapshot.terrain if point == cell), None)
        terrain = registry.terrains.get(terrain_id)
        place = 'Interior' if snapshot.interior else terrain.name if terrain else 'Local'
        vit = entities.try_get(player_id, Vitals) or Vitals()
        forester_hud.draw(self, sim, vit, message, place, dict(snapshot.weather))
        self._draw_target_overlays(snapshot,viewport,camera,cursor,combat_overlay,stealth_overlay)
        from worldseed.presentation.audible_motion import listen
        cue = listen(self,sim,snapshot)
        if cue:
            from .portrait_rail import sound_arc
            sound_arc(self,snapshot,cue,viewport)
            note = self.small_font.render(cue,True,(253,221,146))
            box = note.get_rect(midtop=(viewport.centerx,viewport.y+106)).inflate(26,12)
            pg.draw.rect(self.screen,(20,36,38),box,border_radius=6)
            pg.draw.rect(self.screen,(195,150,70),box,1,border_radius=6)
            self.screen.blit(note,note.get_rect(center=box.center))
        if snapshot.meters or snapshot.fires:
            from .fire_controls import gauge
            gauge(self,snapshot,viewport)
        self._speech_ink=[]
        self._speech_until=0
        if not same_world or not getattr(sim,"heard_speech",None):
            self._speech_starts = {}
        if getattr(sim,"heard_speech",None):
            from .speech_bubbles import gpu
            gpu(self,sim,viewport,snapshot)
        if self._interior_context:
            # Hover restores this layer on every mouse move. Keep the current
            # sight cones underneath the active person's outline and hint.
            self._interior_context['snapshot']=None
            if not self._room_entry and not self._drawing_target:
                from .interior_view import refresh_hover
                refresh_hover(self,update_display=False)
        if self._world_input_active():
            now = pg.time.get_ticks()
            self._update_hud_tooltip_hover(now)
            if prior_hover and self._hud_tooltip_hover and prior_hover[0] == self._hud_tooltip_hover[0]:
                self._hud_tooltip_since = hover_since
                self._tick_hud_tooltip(now, update_display=False)
        from worldseed.ui.gpu_hud import draw_help_popup
        draw_help_popup(self)
        self._blueprint_backdrop=None
        if getattr(self,'_homestead_placement',None):
            self._blueprint_backdrop=self.screen.subsurface(viewport).copy()
            self._refresh_hover_only(force=True,update_display=False)
        if not getattr(getattr(self,'_live_panels',None),'refreshing',False):
            self._composite(upload=True,animate=True)
            with measure_if_enabled(profiler,'gpu.frame_limiter'):
                self.clock.tick(120)

    def _set_pointer_context(self,snapshot,registry,world,sim,viewport,camera):
        # Legacy input uses an exact cell origin and cell size; derive both
        # from this same fractional camera rather than a second grid transform.
        origin=camera.to_screen(WorldFoot(0,0,camera.center.z))
        self._hover_context={'used':viewport.copy(),'grid_x':round(origin[0])+viewport.x,
            'grid_y':round(origin[1])+viewport.y,'left':0,'top':0,'tile_px':camera.scale,
            'z':sim.player_pos.z,'known':sim.discovered_tiles_set,'visible':sim.visible_tiles_set,
            'registry':registry,'world':world,'sim':sim,'shell_hit_regions':[]}
        from worldseed.presentation.gpu_buildings import building_hit_regions
        from worldseed.ui.scene_targets import sprite_targets
        self._hover_context['sprite_targets']=sprite_targets(snapshot,self._world_commands)
        self._hover_context['shell_hit_regions']=building_hit_regions(
            snapshot.buildings,self._world_commands,self.pg,viewport)
        self._interior_context=None
        scene=getattr(snapshot,'interior_scene',None)
        if scene is not None:
            self._set_interior_context(scene,sim,registry,viewport,snapshot.floor_camera or camera)

    def _set_interior_context(self,scene,sim,registry,viewport,camera):
        # Filled by the GPU interior adapter protocol; the simulation's existing
        # interior commands own all transitions, furniture and collision.
        from worldseed.ui.interior_view import InteriorCamera
        plan=sim.interiors.current_plan()
        origin=camera.to_world(0,0,ground_z=camera.center.z)
        sx, sy = ((camera.space.sx*camera.camera.scale,camera.space.sy*camera.camera.scale)
                  if hasattr(camera,"space") else (camera.scale/1000,camera.scale/1000))
        transform=InteriorCamera(origin.x*1000,origin.y*1000,sx,viewport.x,viewport.y,sy)
        from .room_targets import regions
        self._interior_context={'plan':plan,'sim':sim,'registry':registry,'used':viewport,
            'grounded':hasattr(camera,'space'),
            'camera':transform,'scene':scene,
            'object_regions':regions(self.pg,scene,self._world_commands,viewport,transform),
            'hover_uid':None}
        self._hover_context=None

    def _draw_target_overlays(self,snapshot,viewport,camera,cursor,combat,stealth):
        if cursor is not None and (cursor.x,cursor.y,cursor.z) in snapshot.current_cells:
            x,y=camera.to_screen(WorldFoot(cursor.x,cursor.y,cursor.z))
            self.pg.draw.rect(self.screen,self._theme['accent'],(round(x)+viewport.x,round(y)+viewport.y,round(camera.scale),round(camera.scale)),2)
        # Combat retains exact cell bounds. Stalking uses the engine's
        # authoritative watched-cell mask, not invented sight cones through
        # buildings. Render one soft contiguous region instead of grid boxes.
        if isinstance(combat,dict):
            for row in tuple(combat.get('cells',()))[:1024]:
                if not isinstance(row,dict):continue
                cell=(row.get('x'),row.get('y'),row.get('z',int(camera.center.z)))
                if cell not in snapshot.current_cells:continue
                x,y=camera.to_screen(WorldFoot(*cell))
                self.pg.draw.rect(self.screen,(215,92,68),
                    (round(x)+viewport.x,round(y)+viewport.y,round(camera.scale),round(camera.scale)),1)
        if not isinstance(stealth,dict) or not stealth.get('active',False):
            return
        pg=self.pg
        if not hasattr(pg,'Surface'):return
        overlay=getattr(self,'_stalk_overlay_surface',None)
        if overlay is None or overlay.get_size()!=viewport.size:
            overlay=pg.Surface(viewport.size,pg.SRCALPHA)
            self._stalk_overlay_surface=overlay
        else:
            overlay.fill((0,0,0,0))
        watched={}
        for row in tuple(stealth.get('cells',()))[:1024]:
            if not isinstance(row,dict):continue
            cell=(row.get('x'),row.get('y'),row.get('z',int(camera.center.z)))
            if cell in snapshot.current_cells:
                watched[cell]=bool(row.get('alert',False))
        size=max(1,round(camera.scale))
        for cell,alert in watched.items():
            sx,sy=camera.to_screen(WorldFoot(*cell))
            sx,sy=round(sx),round(sy)
            color=(212,102,75,43) if alert else (102,180,188,30)
            pg.draw.rect(overlay,color,(sx,sy,size,size))
        # Only draw OUTER boundaries, never a grid line around every tile.
        for (x,y,z),alert in watched.items():
            sx,sy=camera.to_screen(WorldFoot(x,y,z))
            sx,sy=round(sx),round(sy)
            ink=(234,149,106,165) if alert else (126,211,210,125)
            for dx,dy,edge in ((-1,0,((sx,sy),(sx,sy+size))),
                               (1,0,((sx+size,sy),(sx+size,sy+size))),
                               (0,-1,((sx,sy),(sx+size,sy))),
                               (0,1,((sx,sy+size),(sx+size,sy+size)))):
                if (x+dx,y+dy,z) not in watched:
                    pg.draw.line(overlay,ink,*edge,2)
        # An actual visible observer can show its facing and an ACTUAL
        # detection line. Unknown NPCs and private indoor rooms stay hidden.
        inside=snapshot.interior_scene
        admitted_actors=({row.uid for row in inside.actors} if inside is not None else set())
        if inside is not None and stealth.get('space_id')==inside.space_id and self._interior_context:
            from .interior_view import draw_indoor_watch
            admitted={uid[4:] for uid in admitted_actors if uid.startswith('npc:')}
            draw_indoor_watch(pg,overlay,self._interior_context['camera'],viewport,stealth,
                              admitted,(tile.bounds for tile in inside.tiles))
        for row in tuple(stealth.get('observers',()))[:32]:
            if not isinstance(row,dict):continue
            uid=row.get('uid')
            if inside is not None:
                if row.get('space_id')!=inside.space_id or 'npc:'+str(uid) not in admitted_actors:
                    continue
                foot=WorldFoot(float(row.get('x',0))/1000.,float(row.get('y',0))/1000.,camera.center.z)
            else:
                cell=(row.get('x'),row.get('y'),row.get('z',int(camera.center.z)))
                if cell not in snapshot.current_cells:continue
                foot=WorldFoot(cell[0]+.5,cell[1]+.5,cell[2])
            sx,sy=(snapshot.floor_camera or camera).to_screen(foot)
            sx,sy=round(sx),round(sy)
            facing=(int(row.get('facing_dx',0)),int(row.get('facing_dy',0)))
            active=bool(row.get('sees_player',False))
            ink=(246,139,101,220) if active else (130,219,214,210)
            pg.draw.circle(overlay,ink,(sx,sy),max(3,round(camera.scale*.12)),2)
            if facing!=(0,0):
                pg.draw.line(overlay,ink,(sx,sy),
                    (sx+facing[0]*max(7,size//2),sy+facing[1]*max(7,size//2)),2)
            if active:
                px,py,_=player_projection(snapshot)
                pg.draw.line(overlay,(248,113,78,130),(sx,sy),(round(px),round(py)),2)
        self.screen.blit(overlay,viewport.topleft)

    def restore(self):
        if self._gpu_closed:return
        from worldseed.ui.gpu_hud import close_help_popup
        close_help_popup(self)
        self._gpu_closed=True
        try:
            if self._gl is not None:
                self._report_path.parent.mkdir(parents=True,exist_ok=True)
                self._report_path.write_text(json.dumps({'status':'gpu-main-session',
                    'backend':'gpu-main','source':'main-game','saved_world_support':True,
                    'render_frames':self._gpu_presentations,'world_frames':self._gpu_world_frames,
                    'native_hardware_accepted':False,
                    'gpu':{key:self._gl.info.get(key,'unknown') for key in ('GL_VENDOR','GL_RENDERER','GL_VERSION')},
                    'last_frame':asdict(self._world_report) if self._world_report else {},
                    'precipitation_cover_frames':self._gpu_cover_frames,
                    'last_precipitation_cover':asdict(self._precipitation_report) if self._precipitation_report else {},
                    'note':'Shared main-game commands/UI/saves. CPU submission is not hardware performance acceptance.'},indent=2)+'\n',encoding='utf-8')
        finally:
            for renderer in (getattr(self,'_pickup_layer',None),getattr(self,'_inspect_layer',None),
                             self._ui_gpu,self._post,self._world_renderer):
                if renderer is not None:renderer.close()
            if self._gl is not None:self._gl.release()
            self._native_pg.quit()
