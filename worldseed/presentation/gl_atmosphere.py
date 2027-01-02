"""Windows GPU-first G5/G6: a single OpenGL postprocess for sun, fires, fog, clouds, rain/snow.

Visual ONLY. No weather simulation, light propagation, LOS, stealth, time advance,
world generation, or game persistence. Source colors already represent authorized
world pixels; the shader never asks for terrain beyond current visibility.

The caller owns a single pygame OPENGL context and drives the frame loop. The
original software presentation module is not imported or modified.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import cos, isfinite, pi
from pathlib import Path
from struct import pack

from .gl_worldspace import GPUBackendUnavailable

MAX_LIGHTS = 8
MAX_FRAMEBUFFER_BYTES = 48 * 1024 * 1024
SHADER_DIR = Path(__file__).resolve().parents[1] / 'assets' / 'shaders'


def _finite(value):
    return type(value) in (int, float) and isfinite(value)


def daylight(minute: int) -> float:
    """Continuous and wrap-safe approximation, with a real dusk/dawn gradient."""
    if type(minute) is not int:
        raise ValueError('game minute must be an integer')
    hour = (minute % 1440) / 60.0
    # Solar altitude peaks at noon; below-horizon still leaves moonlight.
    solar = cos((hour - 12.0) * pi / 12.0)
    t = max(0., min(1., (solar + 0.23) / 1.17))
    t = t*t*(3 - 2*t)
    return 0.18 + 0.82*t


@dataclass(frozen=True, slots=True)
class WorldLight:
    """Bounded already-authorized visual light; screen xy, pixel radius."""
    x: float
    y: float
    radius: float
    strength: float
    color: tuple[float, float, float] = (1.0, 0.67, 0.36)
    spill: int = 0
    dawn_burn: bool = False
    lantern: bool = False
    torch_id: str = ""
    sprinting: bool = False
    spill_only: bool = False
    embers: bool = False

    def __post_init__(self):
        if any(not _finite(v) for v in (self.x,self.y,self.radius,self.strength,*self.color)):
            raise ValueError('light contains non-finite parameters')
        if not 1 <= self.radius <= 2048 or not 0 <= self.strength <= 2:
            raise ValueError('light out of bounded range')
        if len(self.color) != 3 or any(not 0 <= c <= 1. for c in self.color):
            raise ValueError('light color channels outside unit interval')
        if type(self.spill) is not int or not 0<=self.spill<1<<25:
            raise ValueError('invalid light footprint')


@dataclass(frozen=True, slots=True)
class AtmosphereFrame:
    """Read-only presentation inputs in world-pixel coordinates."""
    minute: int
    rain: float = 0.0
    snow: float = 0.0
    fog: float = 0.0
    cloud: float = 0.0
    wind_x: float = 0.0
    wind_y: float = 0.0
    elapsed_seconds: float = 0.0
    camera_pixel_x: float = 0.0
    camera_pixel_y: float = 0.0
    lights: tuple[WorldLight, ...] = ()
    sun: float | None = None
    outdoors: bool = False
    wetness: float = 0.0
    interior_fade: float = 0.0
    humidity: float = 0.0

    def surface_light(self):
        if not self.outdoors:return (0.,0.,0.,0.)
        from .gpu_sun_shadows import solar_position
        x,y,direct,_ = solar_position(self.minute,self.cloud)
        return x*direct,y*direct,direct,self.rain

    def horizon(self):
        """Season-relative low light. A short twilight remains after the sun sets."""
        if not self.outdoors:
            return 0., 0.
        from worldseed.world.lighting import LightingSystem
        day = LightingSystem().at(self.minute)
        minute = self.minute % 1440
        def glow(delta):
            t = max(0., 1.-abs(delta-24)/(192 if delta>24 else 100))
            return t*t*(3.-2.*t) * (1.-.74*self.cloud)
        return glow(minute-day.sunrise_minute), glow(day.sunset_minute-minute)

    def ground_mist(self):
        if not self.outdoors or self.snow or self.rain:
            return 0.
        # Dry mornings stay clear. Prevailing fog survives even in a breeze.
        moisture = max(self.wetness, max(0., (self.humidity-.67)/.33))
        wind = (self.wind_x**2 + self.wind_y**2)**.5
        return self.horizon()[0]*max(self.fog, moisture*max(0., 1.-wind))*.90

    def sky_grade(self):
        """Share the same horizon warmth between live and remembered ground."""
        sun = daylight(self.minute) if self.sun is None else self.sun
        if self.outdoors:
            dawn, dusk = self.horizon()
            light = max(0., min(1., (sun-.098)/.84))
            # Keep cool detail in the darks, with separate gold and rose horizons.
            return tuple((night+(day-night)*light+a*dawn+b*dusk)*(1.-self.rain*cast)
                         for night,day,a,b,cast in ((.205,1.02,.265,.185,.095),
                                                   (.305,.99,-.04,-.145,.068),
                                                   (.565,.96,-.24,-.19,.02)))
        # Broad overcast tint also reaches remembered terrain. Only live
        # surfaces get the fine wet detail, splashes and moving shadows.
        return tuple(night+(day-night)*sun for night,day in ((.38,1.02),(.48,.98),(.72,.94)))

    def terrain_grade(self):
        """Static ambient palette for explored ground, independent of visual time.

        Match the sun and mean cloud shade of worldspace_post.frag. Moving
        shadows, local light sources and precipitation still require live sight.
        """
        sun = daylight(self.minute) if self.sun is None else self.sun
        light = 1. - self.cloud * (.06 + .20 * sun) * .5
        return tuple(light * value for value in self.sky_grade())

    def __post_init__(self):
        daylight(self.minute)
        if self.sun is not None and (not _finite(self.sun) or not 0 <= self.sun <= 1):
            raise ValueError('authoritative sun factor must be 0..1')
        for v in (self.rain,self.snow,self.fog,self.cloud,self.wetness,self.interior_fade,self.humidity):
            if not _finite(v) or not 0 <= v <= 1:
                raise ValueError('precipitation/cloud/fog values must be 0..1')
        for v in (self.wind_x,self.wind_y):
            if not _finite(v) or abs(v) > 4:
                raise ValueError('weather wind vector must be -4..4')
        if (not _finite(self.elapsed_seconds) or not 0 <= self.elapsed_seconds <= 1e9 or
            not _finite(self.camera_pixel_x) or not _finite(self.camera_pixel_y)):
            raise ValueError('invalid animation clock or world camera offset')
        if not isinstance(self.lights,tuple) or len(self.lights) > MAX_LIGHTS or not all(isinstance(x,WorldLight) for x in self.lights):
            raise ValueError('invalid bounded visual lights')
        if self.rain and self.snow:
            raise ValueError('rain and snow precipitation must be exclusive')


def weather_frame(weather, *, minute, elapsed_seconds, camera_pixel_x=0,
                  camera_pixel_y=0, lights=()):
    """Bridge the existing weather dict to bounded, shader-only parameters."""
    kind = str(weather.get('kind','')).casefold()
    rain = max(0., min(1., float(weather.get('rain',0)) / 100.))
    snow = rain if 'snow' in kind or 'blizzard' in kind or weather.get('snow', 0) else 0.
    if snow:rain = 0.
    return AtmosphereFrame(
        minute=int(minute), rain=rain, snow=snow,
        humidity=max(0.,min(1.,float(weather.get('humidity',0))/100.)),
        wetness=max(0.,min(1.,float(weather.get('wetness',0))/100.)),
        fog=max(0.,min(1.,float(weather.get('fog',0))/100.)),
        cloud=max(0.,min(1.,float(weather.get('cloud_cover',0))/100.)),
        wind_x=max(-4.,min(4.,float(weather.get('wind_dx',0)))),
        wind_y=max(-4.,min(4.,float(weather.get('wind_dy',0)))),
        elapsed_seconds=float(elapsed_seconds),
        camera_pixel_x=float(camera_pixel_x),camera_pixel_y=float(camera_pixel_y),
        lights=tuple(lights))


class GLAtmospherePass:
    """Zero-CPU-readback, resize-aware framebuffer and weather/light compositor.

    The source GPU scene renders to ``scene_target``. One fullscreen shader
    shades it to the single SDL window. No intermediate pygame Surface, second
    SDL Renderer, or copy to the CPU per frame. RGBA8 scene and R8 cover targets
    together retain five bytes per viewport pixel. Optional light maps add a
    512 KiB atlas and at most 1920×1080 bytes of window coverage.
    """
    def __init__(self, ctx, width, height, *, vertex_shader=None,fragment_shader=None):
        self.ctx = ctx
        self.width = self.height = 0
        self.program = self.vbo = self.vao = None
        self.scene_color = self.scene_target = None
        self.local_maps = None
        self.cover_color = self.cover_target = None
        self.closed = False
        try:
            self.program=ctx.program(
                vertex_shader=vertex_shader or (SHADER_DIR/'worldspace_post.vert').read_text(encoding='utf-8'),
                fragment_shader=fragment_shader or (SHADER_DIR/'worldspace_post.frag').read_text(encoding='utf-8'))
            from .gl_worldspace import vertex_bytes
            self.vbo=ctx.buffer(vertex_bytes((0.,0.,1.,1.)))
            self.vao=ctx.vertex_array(self.program,[(self.vbo,'2f 2f','in_position','in_uv')])
            self.resize(width,height)
        except Exception as exc:
            self.close()
            raise GPUBackendUnavailable(f'OpenGL atmosphere initialization failed: {type(exc).__name__}') from exc

    def resize(self,width,height):
        if self.closed:raise GPUBackendUnavailable('atmosphere renderer is closed')
        if type(width) is not int or type(height) is not int or not 1<=width<=3840 or not 1<=height<=2160 or width*height*5>MAX_FRAMEBUFFER_BYTES:
            raise ValueError('unsupported bounded atmosphere target size')
        if (width,height)==(self.width,self.height):return
        texture=target=cover_texture=cover_target=None
        try:
            texture=self.ctx.texture((width,height),4)
            texture.repeat_x=False;texture.repeat_y=False
            target=self.ctx.framebuffer(color_attachments=[texture])
            cover_texture=self.ctx.texture((width,height),1)
            cover_texture.repeat_x=False;cover_texture.repeat_y=False
            cover_target=self.ctx.framebuffer(color_attachments=[cover_texture])
            # Storage allocation is unspecified until cleared. Initialize on
            # the GPU before swapping, so new targets are deterministically empty.
            self.ctx.scissor=None
            cover_target.clear(0.,0.,0.,0.)
        except Exception as exc:
            if cover_target is not None:cover_target.release()
            if cover_texture is not None:cover_texture.release()
            if target is not None:target.release()
            if texture is not None:texture.release()
            raise GPUBackendUnavailable(f'OpenGL atmosphere resize failed: {type(exc).__name__}') from exc
        old_target,old_texture=self.scene_target,self.scene_color
        old_cover_target,old_cover_texture=self.cover_target,self.cover_color
        self.scene_color,self.scene_target=texture,target
        self.cover_color,self.cover_target=cover_texture,cover_target
        self.width,self.height=width,height
        if old_target is not None:old_target.release()
        if old_texture is not None:old_texture.release()
        if old_cover_target is not None:old_cover_target.release()
        if old_cover_texture is not None:old_cover_texture.release()

    def clear_cover(self):
        """Clear stale coverage without CPU readback or a world-state query."""
        if self.closed:raise GPUBackendUnavailable('atmosphere renderer is closed')
        self.cover_target.use()
        self.ctx.viewport=(0,0,self.width,self.height)
        self.ctx.scissor=None
        self.ctx.clear(0.,0.,0.,0.)

    def present(self, fx:AtmosphereFrame, *, cover_enabled=False, weather_window=None,
                local_scene=None):
        if self.closed:raise GPUBackendUnavailable('atmosphere renderer is closed')
        if not isinstance(fx,AtmosphereFrame):raise TypeError('AtmosphereFrame required')
        if type(cover_enabled) is not bool:raise ValueError('cover enabled must be boolean')
        try:
            import moderngl
            projected,glass,offsets,ports = 0,False,[],[]
            if local_scene is not None and fx.outdoors:
                commands,bank,pins,*emission = local_scene
                eyes = emission[0] if emission else {}
                rows = [c for c in commands if (c.light_foot is not None or c.panes or
                        c.visual_id.startswith(('building:', 'building-door:'))) and not c.remembered]
                if fx.lights or any(c.panes or c.outlets or c.texture_id in eyes for c in rows):
                    if self.local_maps is None:
                        from .local_light import LocalLightMaps
                        self.local_maps = LocalLightMaps(self.ctx, SHADER_DIR)
                    projected,glass,offsets,ports = self.local_maps.render(
                        fx,rows,bank,pins,(self.width,self.height),eyes)
            self.program['u_local_map'].value = 3
            self.program['u_glass'].value = 4
            self.program['u_has_glass'].value = glass
            self.program['u_projected'].value = projected
            self.program['u_runners'].value = sum(1<<i for i,f in enumerate(fx.lights) if f.sprinting)
            self.program['u_port_count'].value = len(ports)
            if ports:
                padded_ports = ports + [(0.,0.,1.,0.,0)]*(16-len(ports))
                self.program['u_ports'].write(pack('<64f',*(v for row in padded_ports for v in row[:4])))
                self.program['u_port_mask'].write(pack('<16i',*(row[4] for row in padded_ports)))
            self.program['u_flame'].write(pack('<32f',*offsets,*([0.]*(32-len(offsets)))))
            self.ctx.screen.use()
            # Only the opening shot reframes the world. The HUD and captions
            # still use the logical display's full unscaled viewport.
            self.ctx.viewport=(getattr(self,'arrival_viewport',None) or
                               (0,0,*getattr(self,'output_size',(self.width,self.height))))
            self.ctx.scissor=None
            self.ctx.disable(moderngl.BLEND)
            self.scene_color.use(location=0)
            self.cover_color.use(location=1)
            self.program['u_scene'].value=0
            self.program['u_cover'].value=1
            self.program['u_cover_enabled'].value=cover_enabled
            self.program['u_weather_mask'].value=2
            self.program['u_weather_window'].value=(0.,0.,0.,0.)
            if weather_window is not None:
                texture,(x,y,right,bottom)=weather_window
                texture.use(location=2)
                self.program['u_weather_window'].value=(x,y,1./(right-x),1./(bottom-y))
            self.program['u_viewport'].value=(self.width,self.height)
            self.program['u_world_origin'].value=(fx.camera_pixel_x,fx.camera_pixel_y)
            self.program['u_clock'].value=fx.elapsed_seconds
            self.program['u_sun'].value=daylight(fx.minute) if fx.sun is None else fx.sun
            self.program['u_sky_grade'].value=fx.sky_grade()
            self.program['u_horizon'].value=fx.horizon()
            self.program['u_low_mist'].value=fx.ground_mist()
            self.program['u_spill_only'].value=sum(1 << i for i, light in enumerate(fx.lights)
                                                   if light.spill_only)
            self.program['u_lanterns'].value=sum(1 << i for i, light in enumerate(fx.lights)
                                                 if light.lantern)
            self.program['u_embers'].value=sum(1 << i for i, light in enumerate(fx.lights)
                                              if light.embers)
            self.program['u_outdoors'].value=fx.outdoors
            self.program['u_interior_fade'].value=fx.interior_fade
            self.program['u_rain'].value=fx.rain
            self.program['u_snow'].value=fx.snow
            self.program['u_fog'].value=fx.fog
            self.program['u_cloud'].value=fx.cloud
            self.program['u_wind'].value=(fx.wind_x,fx.wind_y)
            self.program['u_light_count'].value=len(fx.lights)
            self.program['u_dawn_burns'].value=sum(1 << i for i, light in enumerate(fx.lights)
                                                    if light.dawn_burn)
            # Suppress the pool as well if the pose temporarily hides its torch.
            padded = tuple(row if not row.torch_id or projected & (1<<i) else None
                           for i,row in enumerate(fx.lights)) + (None,)*(MAX_LIGHTS-len(fx.lights))
            self.program['u_light_spill'].write(pack('<8i',*(row.spill if row else 0 for row in padded)))
            self.program['u_light_posrad'].write(pack('<32f',*(v for row in padded for v in ((row.x,row.y,row.radius,row.strength) if row else (0.,0.,1.,0.)))))
            self.program['u_light_color'].write(pack('<24f',*(v for row in padded for v in (row.color if row else (0.,0.,0.)))))
            self.vao.render(vertices=6)
        except Exception as exc:
            raise GPUBackendUnavailable(f'OpenGL atmosphere present failed: {type(exc).__name__}') from exc

    def close(self):
        if self.closed:return
        self.closed=True
        if self.local_maps is not None:
            self.local_maps.close()
        for object_ in (self.scene_target,self.scene_color,self.cover_target,self.cover_color,self.vao,self.vbo,self.program):
            if object_ is not None:
                try:object_.release()
                except Exception:pass
        self.scene_target=self.scene_color=None
        self.cover_target=self.cover_color=None
