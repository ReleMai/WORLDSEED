"""WORLDSEED G8-candidate OpenGL sprite renderer; explicit native opt-in only.

The legacy pygame Surface renderer remains supported. This module owns no
world, saves, physics, NPC queries, keyboard, mouse or game time. A caller that
owns ONE pygame OPENGL window supplies already-authorized, projected commands.
RGBA textures are immutable by (id, revision), budgeted with LRU eviction.
SDL2 Renderer is NOT a shader backend. No SDL dummy or test-only GL context is
counted as Windows performance validation.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field, fields, replace
from math import isfinite, ceil
from itertools import groupby
from pathlib import Path
from struct import pack
from typing import Iterable

MAX_COMMANDS = 4096
MAX_CLIPS_PER_COMMAND = 2048
MAX_FRAME_DRAW_GROUPS = 16384
MAX_TEXTURE_EDGE = 4096
DEFAULT_TEXTURE_BUDGET = 128 * 1024 * 1024
MAX_TEXTURE_BUDGET = 256 * 1024 * 1024
MAX_FRAME_VERTICES = 6 * MAX_COMMANDS
SHADER_DIR = Path(__file__).resolve().parents[1] / 'assets' / 'shaders'


class GPUBackendUnavailable(RuntimeError):
    """GPU candidate cannot render safely; caller must retain software path."""


@dataclass(frozen=True, slots=True)
class GroundTexture:
    """An already-authorized immutable neighboring ground material."""
    texture_id: str
    revision: int
    rgba: bytes
    image_w: int
    image_h: int
    color: tuple[float, float, float]
    kind: int = 0  # -1 water, 0 ordinary RGBA, 1 opaque RGB + displacement

    def __post_init__(self):
        if self.kind not in (-1,0,1):
            raise ValueError('invalid ground material kind')
        if not self.texture_id or type(self.revision) is not int or self.revision < 0:
            raise ValueError('invalid ground material identity')
        if any(type(x) is not int or not 1 <= x <= MAX_TEXTURE_EDGE
               for x in (self.image_w, self.image_h)):
            raise ValueError('ground dimensions outside bounded limits')
        if not isinstance(self.rgba, bytes) or len(self.rgba) != self.image_w*self.image_h*4:
            raise ValueError('expected exact ground RGBA bytes')
        if (not isinstance(self.color, tuple) or len(self.color) != 3 or
                any(not _finite(x) or not 0 <= x <= 1 for x in self.color)):
            raise ValueError('invalid ground palette')


@dataclass(frozen=True, slots=True)
class GroundBlend:
    """Detached ground metadata; neighbors are ordered W/E/N/S/NW/NE/SW/SE.

    Each command remains clipped to its authorized cell. The renderer may
    sample these supplied images, but cannot look up another world cell.
    Zero width preserves hard features and the boundary of player knowledge.
    """
    cell: tuple[int, int]
    neighbors: tuple[GroundTexture, ...]
    widths: tuple[float, float, float, float]
    color: tuple[float, float, float]
    kind: int = 0
    # Ground material bindings are immutable across camera translations.
    binding_key: tuple = field(init=False, compare=False, repr=False)

    def __post_init__(self):
        if self.kind not in (-1,0,1):
            raise ValueError('invalid ground material kind')
        if (not isinstance(self.cell, tuple) or len(self.cell) != 2 or
                any(type(x) is not int for x in self.cell)):
            raise ValueError('ground requires an integer world cell')
        if (not isinstance(self.neighbors, tuple) or len(self.neighbors) != 8 or
                any(not isinstance(x, GroundTexture) for x in self.neighbors)):
            raise ValueError('ground requires eight detached neighbor materials')
        if (not isinstance(self.widths, tuple) or len(self.widths) != 4 or
                any(not _finite(x) or not 0 <= x <= .5 for x in self.widths)):
            raise ValueError('invalid ground transition widths')
        if (not isinstance(self.color, tuple) or len(self.color) != 3 or
                any(not _finite(x) or not 0 <= x <= 1 for x in self.color)):
            raise ValueError('invalid ground palette')
        object.__setattr__(self, 'binding_key', (
            tuple((n.texture_id,n.revision,n.image_w,n.image_h,n.color,n.kind)
                  for n in self.neighbors), self.widths, self.color, self.kind))


@dataclass(frozen=True, slots=True)
class SightMask:
    texture_id: str
    revision: int
    rgba: bytes
    image_w: int
    image_h: int
    bounds: tuple[float,float,float,float]

    def __post_init__(self):
        if (not self.texture_id or type(self.revision) is not int or self.revision<0
                or any(type(v) is not int or not 1<=v<=256 for v in (self.image_w,self.image_h))
                or not isinstance(self.rgba,bytes) or len(self.rgba)!=self.image_w*self.image_h*4
                or len(self.bounds)!=4 or any(not _finite(v) for v in self.bounds)
                or self.bounds[0]>=self.bounds[2] or self.bounds[1]>=self.bounds[3]):
            raise ValueError('invalid bounded sight mask')


@dataclass(frozen=True, slots=True)
class SpriteCommand:
    """An already-authorized screen-space sprite; clip rects are mandatory.

    RGBA bytes use tightly-packed, straight-alpha, top-first row order.
    Texture identity/revision must change when pixels change. Parent resource
    and hit target are *not* inferred from size or clip; command is draw-only.
    """
    visual_id: str
    texture_id: str
    revision: int
    rgba: bytes
    image_w: int
    image_h: int
    bounds: tuple[float, float, float, float]
    clip_rects: tuple[tuple[float, float, float, float], ...]
    opacity: float = 1.0
    fade_center: tuple[float, float] = (0.0, 0.0)
    fade_radius: float = 0.0
    local_alpha: float = 1.0
    sway_px: float = 0.0
    ground: GroundBlend | None = None
    remembered: bool = False
    # W/E/N/S alpha easing, only for the already-admitted ground sprite.
    sight_edges: tuple[float, float, float, float] = (0., 0., 0., 0.)
    sight_mask: SightMask | None = None
    precipitation_cover: bool = False
    cast_skew: float | None = None
    cast_profile: tuple[float,float] = (0., 1.)
    panes: SpriteCommand | None = None
    # Relative to the bottom so panning and interpolated movement stay aligned.
    light_foot: float | None = None
    outlets: tuple = ()

    def __post_init__(self):
        if self.light_foot is not None and not _finite(self.light_foot):
            raise ValueError('invalid light projection anchor')
        if self.panes is not None and (not isinstance(self.panes, SpriteCommand) or self.panes.panes is not None):
            raise ValueError('invalid emissive material')
        if type(self.precipitation_cover) is not bool:
            raise ValueError('precipitation cover classification must be boolean')
        if self.cast_skew is not None and (not _finite(self.cast_skew) or abs(self.cast_skew)>=1):
            raise ValueError('invalid shadow projection')
        if (not isinstance(self.cast_profile,tuple) or len(self.cast_profile)!=2 or
                not all(_finite(x) for x in self.cast_profile) or
                not 0<=self.cast_profile[0]<1 or not 0<=self.cast_profile[1]<=5):
            raise ValueError('invalid shadow profile')
        if self.sight_mask is not None and not isinstance(self.sight_mask,SightMask):
            raise ValueError('invalid sight mask')
        if not self.visual_id or not self.texture_id:
            raise ValueError('sprite IDs are mandatory')
        if type(self.revision) is not int or self.revision < 0:
            raise ValueError('invalid sprite material revision')
        if any(type(x) is not int or x < 1 or x > MAX_TEXTURE_EDGE
               for x in (self.image_w, self.image_h)):
            raise ValueError('texture dimensions outside bounded limits')
        if not isinstance(self.rgba, bytes) or len(self.rgba) != self.image_w*self.image_h*4:
            raise ValueError('expected exact RGBA texture bytes')
        if len(self.bounds) != 4 or any(not _finite(x) for x in self.bounds):
            raise ValueError('invalid sprite bounds')
        x0,y0,x1,y1=self.bounds
        if x1<=x0 or y1<=y0:
            raise ValueError('sprite rectangle inverted')
        if not isinstance(self.clip_rects, tuple) or len(self.clip_rects)>MAX_CLIPS_PER_COMMAND:
            raise ValueError('sprite FOW clips must be an immutable bounded tuple')
        for item in self.clip_rects:
            if not isinstance(item, tuple) or len(item)!=4 or any(not _finite(x) for x in item):
                raise ValueError('invalid sight clip rectangle')
        if (not _finite(self.opacity) or not 0<=self.opacity<=1 or
            not _finite(self.fade_radius) or self.fade_radius<0 or
            not _finite(self.local_alpha) or not 0<=self.local_alpha<=1 or
            not _finite(self.sway_px) or abs(self.sway_px)>6 or
            len(self.fade_center)!=2 or any(not _finite(x) for x in self.fade_center)):
            raise ValueError('invalid material alpha parameters')
        if self.ground is not None and not isinstance(self.ground, GroundBlend):
            raise ValueError('invalid detached ground metadata')
        if type(self.remembered) is not bool:
            raise ValueError('remembered sprite classification must be boolean')
        if (len(self.sight_edges)!=4 or any(not _finite(v) or v<0. or v>1. for v in self.sight_edges)):
            raise ValueError('sight easing must be a bounded four-edge vector')
        if self.ground is None and any(self.sight_edges) and not self.visual_id.startswith('ground:'):
            raise ValueError('only ground geometry can soften a sight boundary')


def _finite(x):
    return type(x) in (int,float) and isfinite(x)


_STATIC_FIELDS = tuple(f.name for f in fields(SpriteCommand)
                       if f.name not in ('bounds','clip_rects','fade_center','sight_mask'))


def _place_sprite(command, bounds, clips, fade_center, mask):
    """Reuse immutable material fields for an already authorized projection."""
    moved = object.__new__(SpriteCommand)
    put = object.__setattr__
    for name in _STATIC_FIELDS:
        put(moved, name, getattr(command, name))
    put(moved, 'bounds', bounds)
    put(moved, 'clip_rects', clips)
    put(moved, 'fade_center', fade_center)
    put(moved, 'sight_mask', mask)
    return moved


def remembered_sprite(command, mask):
    """Freeze a validated sprite without rebuilding its material or visibility clips."""
    if not isinstance(command, SpriteCommand) or (mask is not None and not isinstance(mask, SightMask)):
        raise ValueError("expected a projected sprite and optional sight mask")
    frozen = _place_sprite(command, command.bounds, command.clip_rects, command.fade_center, mask)
    put = object.__setattr__
    put(frozen, "visual_id", "memory:" + command.visual_id)
    put(frozen, "opacity", .62)
    put(frozen, "remembered", True)
    put(frozen, "fade_radius", 0.)
    put(frozen, "local_alpha", 1.)
    put(frozen, "sway_px", 0.)
    put(frozen, "precipitation_cover", False)
    return frozen


def translate_commands(commands, dx, dy, *, fixed_viewport=False):
    """Pan already validated, immutable draws. No admission or material changes.

    This is the hot path for fractional walking and viewport placement. The
    only permitted operation is a shared, finite translation of all geometry.
    Reuse the identical viewport clip and mask across a whole ground layer.
    """
    if not _finite(dx) or not _finite(dy) or abs(dx)>65536 or abs(dy)>65536:
        raise ValueError('invalid screen translation')
    if not dx and not dy:
        return tuple(commands)
    def shift(rect):
        a,b,c,d=rect
        return (a+dx,b+dy,c+dx,d+dy)
    result=[]
    masks={}
    last_clip=None
    for command in commands:
        if not isinstance(command,SpriteCommand):
            raise ValueError('expected sprite commands')
        if command.clip_rects is not last_clip:
            last_clip=command.clip_rects
            clips=last_clip if fixed_viewport else tuple(map(shift,last_clip))
        mask=command.sight_mask
        if mask is not None:
            key=id(mask)
            if key not in masks:
                masks[key]=replace(mask,bounds=shift(mask.bounds))
            mask=masks[key]
        # A translation preserves sizes, clip counts and all validated static
        # fields. Do not call the general constructor again per clip and tile.
        center=(command.fade_center[0]+dx,command.fade_center[1]+dy)
        result.append(_place_sprite(command,shift(command.bounds),clips,center,mask))
    return tuple(result)


def pixel_clip(rect, width: int, height: int):
    """Top-left-origin integer clip for a GL bottom-left scissor.

    Only pixels whose sample centers lie inside the source are admitted.
    Adjacent fractional rectangles therefore partition samples without gaps.
    No memory/remembered-cell fall-through is permitted.
    """
    x0,y0,x1,y1=rect
    x=max(0,ceil(x0-.5)); y=max(0,ceil(y0-.5))
    right=min(width,ceil(x1-.5)); bottom=min(height,ceil(y1-.5))
    if right<=x or bottom<=y:
        return None
    return (x,height-bottom,right-x,bottom-y)


def _crop_in_mesh(cmd):
    # Moving canopies need a screen-space scissor after vertex displacement.
    return (cmd.sway_px == 0 and cmd.visual_id.startswith(
        ("interior-", "interior:", "footing:", "memory:", "building:", "building-door:",
         "sun-shadow:", "object:", "feature:", "actor:")))


def vertex_bytes(bounds):
    """Two 2D textured triangles (position xy, UV uv) with top-first UV."""
    x0,y0,x1,y1=bounds
    return pack('<24f',x0,y0,0,0,x1,y0,1,0,x0,y1,0,1,
                x0,y1,0,1,x1,y0,1,0,x1,y1,1,1)


def clipped_vertex_bytes(bounds, clip, height):
    """Pixel-exact scissored interior floor quad with unchanged texture UVs.

    The original GPU scissor is computed by pixel_clip before this call.
    A cropped mesh is restricted to precisely those admitted pixel centers,
    so many static floor patches may render in one draw call. UVs remain
    anchored to the original half-metre floor cell, not the cropped fragment.
    """
    x0,y0,x1,y1=bounds
    sx,gl_y,sw,sh=clip
    a=max(x0,float(sx))
    b=max(y0,float(height-gl_y-sh))
    c=min(x1,float(sx+sw))
    d=min(y1,float(height-gl_y))
    if c<=a or d<=b:
        return pack('<24f',*(0. for _ in range(24)))
    iw,ih=1./(x1-x0),1./(y1-y0)
    ua,ub=(a-x0)*iw,(c-x0)*iw
    va,vb=(b-y0)*ih,(d-y0)*ih
    return pack('<24f',a,b,ua,va,c,b,ub,va,a,d,ua,vb,
                a,d,ua,vb,c,b,ub,va,c,d,ub,vb)


class TextureBank:
    """Explicit bounded LRU. A failed upload never leaves a bogus cached entry."""
    def __init__(self,ctx,byte_limit=DEFAULT_TEXTURE_BUDGET):
        if type(byte_limit) is not int or not 4096<=byte_limit<=MAX_TEXTURE_BUDGET:
            raise ValueError('invalid GPU texture cache budget')
        self.ctx=ctx
        self.limit=byte_limit
        self.bytes=0
        self.uploads=0
        self.reuses=0
        self.evictions=0
        self._cache=OrderedDict()

    def texture_for(self,command):
        key=(command.texture_id,command.revision,command.image_w,command.image_h)
        prior=self._cache.get(key)
        if prior is not None:
            self._cache.move_to_end(key)
            self.reuses+=1
            return prior[0]
        size=command.image_w*command.image_h*4
        if size>self.limit:
            raise GPUBackendUnavailable('single GPU sprite exceeds texture limit')
        try:
            texture=self.ctx.texture((command.image_w,command.image_h),4,command.rgba)
            texture.repeat_x=False;texture.repeat_y=False
            # Transparent edges must not bleed from repeat pixels.
            try:
                import moderngl
            except ImportError:
                moderngl = None  # pure-test fake GL only
            if moderngl is not None and hasattr(moderngl, "LINEAR"):
                texture.filter=(moderngl.LINEAR,moderngl.LINEAR)
        except Exception as exc:
            raise GPUBackendUnavailable(f'OpenGL upload failed: {type(exc).__name__}') from exc
        while self.bytes+size>self.limit:
            _,(removed,sz)=self._cache.popitem(last=False)
            try:removed.release()
            finally:self.bytes-=sz;self.evictions+=1
        self._cache[key]=(texture,size)
        self.bytes+=size
        self.uploads+=1
        return texture

    def close(self):
        for tex,_ in self._cache.values():tex.release()
        self._cache.clear();self.bytes=0


@dataclass(frozen=True,slots=True)
class FrameReport:
    sprites: int
    draw_calls: int
    triangles: int
    textures_uploaded: int
    textures_reused: int
    gpu_texture_bytes: int
    scissor_regions: int


class GLWorldspaceRenderer:
    """Shader-capable GPU renderer using caller-owned GL context/window.

    The software renderer's SDL event/window owner must relinquish ownership
    BEFORE constructing a live instance. This class never calls set_mode() or
    flips/swallows events itself. The standalone probe owns that lifecycle.
    """
    def __init__(self,ctx,width,height,*,texture_budget=DEFAULT_TEXTURE_BUDGET,
                 vertex_shader=None,fragment_shader=None):
        if type(width) is not int or type(height) is not int or not 1<=width<=3840 or not 1<=height<=2160:
            raise ValueError('invalid framebuffer dimensions')
        self.ctx=ctx
        self.width=width;self.height=height
        self.bank=TextureBank(ctx,texture_budget)
        # This sampler spans two render passes. A town's worth of new sprite
        # uploads on the first outdoor frame can evict an ordinary LRU entry
        # before the compositor uses it. Give it a separate, one-mask budget.
        self._weather_masks=TextureBank(ctx,256*256*4)
        self._closed=False
        self.program=None;self.vbo=None;self.vao=None
        self._cover_program=self._cover_vao=None
        self._sun_mask=None
        self._vertex_shader_source=None
        self.scroll_ground=None
        self._memory_surface = self._memory_color = self._memory_key = None
        self._town_target=self._town_color=self._town_frame=None
        try:
            self._vertex_shader_source=vertex_shader or (SHADER_DIR/'worldspace_sprite.vert').read_text()
            self.program=ctx.program(
                vertex_shader=self._vertex_shader_source,
                fragment_shader=fragment_shader or (SHADER_DIR/'worldspace_sprite.frag').read_text())
            self.vbo=ctx.buffer(reserve=96*MAX_FRAME_DRAW_GROUPS)
            self.vao=ctx.vertex_array(self.program,[(self.vbo,'2f 2f','in_position','in_uv')])
        except Exception as exc:
            self.close()
            raise GPUBackendUnavailable(f'OpenGL shader/VAO failed: {type(exc).__name__}') from exc

    def weather_texture(self, mask: SightMask):
        """Keep a window live through both wet-ground and atmosphere draws."""
        if self._closed:
            raise GPUBackendUnavailable('renderer is closed')
        return self._weather_masks.texture_for(mask)

    def resize(self,width,height):
        if self._closed:raise GPUBackendUnavailable('renderer is closed')
        if type(width) is not int or type(height) is not int or not 1<=width<=3840 or not 1<=height<=2160:
            raise ValueError('invalid framebuffer resize')
        self.width=width;self.height=height
        self._release_town()
        # Textures are source art and independent of viewport; no reupload.

    def _release_town(self):
        if self._sun_mask is not None:
            self._sun_mask.close()
            self._sun_mask=None
        if self.scroll_ground is not None:
            self.scroll_ground.close()
            self.scroll_ground=None
        for item in (self._town_target, self._town_color, self._memory_surface, self._memory_color):
            if item is not None:
                item.release()
        self._town_target=self._town_color=self._town_frame=None
        self._memory_surface = self._memory_color = self._memory_key = None

    def remembered_ground(self, commands, target, clear, grade, light, haze):
        """Keep only the last, time-independent ground pass.

        Base cell quads never overlap. Leave overlays, live water/precipitation,
        facades and actors in their original order. A changed admission mask,
        pan or resize replaces the immutable command identities.
        """
        if self._memory_key is not None:
            prefix, prior, live = self._memory_key
            if (prior == (clear, grade, light, haze) and len(commands) >= len(prefix)
                    and all(a is b for a,b in zip(prefix,commands))):
                self.ctx.copy_framebuffer(target, self._memory_surface)
                return (*live, *commands[len(prefix):]), None
        frozen, live = [], []
        for cmd in commands:
            if not cmd.visual_id.startswith('ground:') or cmd.visual_id.startswith('ground:mouth:'):
                break
            (frozen if cmd.remembered else live).append(cmd)
        if len(frozen) < 128:
            return commands, clear
        if self._memory_surface is None:
            self._memory_color = self.ctx.texture((self.width,self.height),4)
            self._memory_surface = self.ctx.framebuffer(color_attachments=[self._memory_color])
        self._memory_key = None
        self.draw(frozen, target=self._memory_surface, clear=clear, memory_grade=grade,
                  ground_light=light, haze=haze)
        n = len(frozen)+len(live)
        self._memory_key = tuple(commands[:n]), (clear, grade, light, haze), tuple(live)
        self.ctx.copy_framebuffer(target,self._memory_surface)
        return (*live,*commands[n:]), None

    def cutaway(self, commands, frame, target, clear, grade):
        """Reuse just the immutable remembered town. Never cache an indoor actor."""
        if frame is None:
            if self._town_target is not None:
                self._release_town()
            return commands,clear
        background=frame.commands
        n=len(background)
        if not n or n>len(commands) or any(a is not b for a,b in zip(background,commands)):
            return commands,clear
        if self._town_target is None:
            self._town_color=self.ctx.texture((self.width,self.height),4)
            self._town_target=self.ctx.framebuffer(color_attachments=[self._town_color])
        if self._town_frame is not frame:
            self.draw(background, target=self._town_target, clear=clear, memory_grade=grade)
            self._town_frame=frame
        self.ctx.copy_framebuffer(target,self._town_target)
        return commands[n:],None

    def _upload_quads(self, work, *, coverage=False):
        # Upload once before the first draw. Overwriting offset zero for
        # every material makes the driver wait on the preceding draw.
        if work:
            self.vbo.write(b"".join(
                clipped_vertex_bytes(cmd.bounds, clip, self.height)
                if (cmd.sway_px == 0 if coverage else _crop_in_mesh(cmd))
                else vertex_bytes(cmd.bounds) for cmd, clip in work))

    def draw(self,commands:Iterable[SpriteCommand],*,clear=(0.03,0.045,0.04,1),
             ambient=(1.0,1.0,1.0),target=None,frame_time_seconds=0.,coverage_only=False,
             memory_grade=None, ground_light=(0.,0.,0.,0.), wetness=0., snow_depth=0., weather_cover=None,
             wind=(0.,0.), weather_window=None, haze=0.):
        if self._closed:raise GPUBackendUnavailable('renderer is closed')
        if not _finite(frame_time_seconds) or not 0 <= frame_time_seconds <= 1e9:
            raise ValueError('invalid shader clock')
        if len(ground_light)!=4 or any(not _finite(v) or abs(v)>1 for v in ground_light):
            raise ValueError('invalid surface light')
        if not _finite(haze) or not 0 <= haze <= 1:
            raise ValueError('invalid atmospheric haze')
        if not _finite(wetness) or not 0 <= wetness <= 1:
            raise ValueError('invalid surface wetness')
        if len(wind)!=2 or any(not _finite(v) or abs(v)>4 for v in wind):
            raise ValueError('invalid canopy wind')
        if type(coverage_only) is not bool:
            raise ValueError('coverage mode must be boolean')
        rows=tuple(commands)
        if len(rows)>MAX_COMMANDS or any(not isinstance(c,SpriteCommand) for c in rows):
            raise ValueError('GPU frame exceeds bounded command contract')
        if len(ambient)!=3 or any(not _finite(x) or not 0<=x<=1 for x in ambient):
            raise ValueError('invalid GPU ambient grade')
        if memory_grade is not None and (len(memory_grade)!=3 or
                any(not _finite(x) or not 0<=x<=1.34 for x in memory_grade)):
            raise ValueError('invalid explored ground grade')
        if coverage_only:
            return self._draw_coverage(rows,target,frame_time_seconds,wind)
        # All ground commands share one camera transform. World positions are
        # derived from screen positions, never from a per-cell UV restart. In
        # particular the cell coordinate is absent from the batching key.
        ground_transform = None
        for cmd in rows:
            if cmd.ground is None:
                continue
            x0,y0,x1,y1 = cmd.bounds
            scale = x1-x0
            if abs((y1-y0)-scale) > 1e-6*max(1., scale):
                raise ValueError('ground bounds must represent one square world cell')
            transform = (cmd.ground.cell[0]-x0/scale,
                         cmd.ground.cell[1]-y0/scale, 1./scale)
            if ground_transform is None:
                ground_transform = transform
            elif any(abs(a-b) > 1e-5*max(1., abs(a), abs(b))
                     for a,b in zip(ground_transform, transform)):
                raise ValueError('ground commands must share one world camera')
        # Fail before partial frame on invalid material and huge clip budgets.
        work=[]
        # Adjacent ground and backing tiles usually share a viewport rectangle.
        # Only reuse an identical input from this frame, never a nearby clip.
        previous_rect=None
        for cmd in rows:
            for rect in cmd.clip_rects:
                if rect is not previous_rect:
                    clip=pixel_clip(rect,self.width,self.height)
                    previous_rect=rect
                if clip:
                    work.append((cmd,clip))
                    if len(work)>MAX_FRAME_DRAW_GROUPS:
                        raise ValueError('too many GPU visibility clip operations')
        if clear is not None and (len(clear)!=4 or any(not _finite(x) or not 0<=x<=1 for x in clear)):
            raise ValueError('invalid framebuffer clear color')
        import moderngl
        casting=False
        try:
            (self.ctx.screen if target is None else target).use()
            self.ctx.viewport=(0,0,self.width,self.height)
            self.ctx.enable_only(moderngl.BLEND)
            self.ctx.blend_func=(moderngl.SRC_ALPHA,moderngl.ONE_MINUS_SRC_ALPHA)
            # Remembered RGB layers preserve transparent classification alpha;
            # current opaque ground writes 1. Unknown remains transparent black.
            if clear is not None:
                self.ctx.clear(*clear)
            self.program['u_viewport'].value=(self.width,self.height)
            self.program['u_texture'].value=0
            self.program['u_sight_mask'].value=9
            for index, name in enumerate(('u_ground_w','u_ground_e','u_ground_n','u_ground_s',
                                          'u_ground_nw','u_ground_ne','u_ground_sw','u_ground_se'),1):
                self.program[name].value=index
            self.program['u_ground_world_transform'].value=ground_transform or (0.,0.,1.)
            self.program['u_ground_light'].value=ground_light
            self.program['u_surface_wetness'].value=wetness
            self.program['u_snow_depth'].value=snow_depth
            self.program['u_canopy_wind'].value=wind
            # The precipitation pass has already resolved roof edges and
            # moving crowns. Reuse its R8 image while drawing wet ground.
            self.program['u_weather_cover'].value=10
            self.program['u_has_cover'].value=weather_cover is not None
            if weather_cover is not None:
                weather_cover.use(location=10)
            self.program['u_haze'].value=haze
            self.program['u_surface_mask'].value=11
            surface_window=(0.,0.,0.,0.)
            if weather_window is not None:
                texture,(x,y,right,bottom)=weather_window
                texture.use(location=11)
                surface_window=(x,y,1./(right-x),1./(bottom-y))
            self.program['u_surface_window'].value=surface_window
            last_grade=None
            last_state=None
            last_blend=None
            last_clip=None
            last_mask=None
            self.program['u_time'].value=frame_time_seconds
            rendered=0
            uploads_before=self.bank.uploads
            reuses_before=self.bank.reuses
            def batch_key(row):
                cmd,clip=row
                ground=cmd.ground
                material_key = None if ground is None else ground.binding_key
                floor=_crop_in_mesh(cmd)
                return (cmd.texture_id,cmd.revision,cmd.image_w,cmd.image_h,
                        None if floor else clip,cmd.opacity,cmd.fade_center,
                        cmd.fade_radius,cmd.local_alpha,cmd.sway_px,
                        material_key,cmd.remembered,cmd.sight_edges,cmd.cast_skew,cmd.cast_profile,
                        None if cmd.sight_mask is None else
                        (cmd.sight_mask.texture_id,cmd.sight_mask.revision,
                         cmd.sight_mask.image_w,cmd.sight_mask.image_h,cmd.sight_mask.bounds))
            self._upload_quads(work)
            offset=0
            for _key, group in groupby(work,key=batch_key):
                values=tuple(group)
                for first in range(0,len(values),64):
                    batch=values[first:first+64]
                    cmd,clip=batch[0]
                    if casting != (cmd.cast_skew is not None):
                        casting = not casting
                        last_clip = None
                        if casting:
                            if self._sun_mask is None:
                                from .shadow_mask import ShadowMask
                                self._sun_mask = ShadowMask(self.ctx,(self.width,self.height))
                            self._sun_mask.begin()
                        else:
                            self._sun_mask.apply(target)
                            rendered += 1
                    if cmd.remembered!=last_blend:
                        self.program['u_remembered'].value=cmd.remembered
                        self.ctx.blend_func = ((moderngl.SRC_ALPHA,moderngl.ONE_MINUS_SRC_ALPHA,
                                               moderngl.ZERO,moderngl.ONE) if cmd.remembered else
                                              (moderngl.SRC_ALPHA,moderngl.ONE_MINUS_SRC_ALPHA))
                        last_blend=cmd.remembered
                    ground=cmd.ground
                    mask=cmd.sight_mask
                    # Last-seen props and roads share the outdoor sky grade.
                    # Indoor memory already carries its own lighting.
                    exterior=ground is not None or cmd.visual_id.startswith(('ground:', 'memory:'))
                    grade=memory_grade if memory_grade and cmd.remembered and exterior else ambient
                    if grade!=last_grade:
                        self.program['u_ambient'].value=tuple(grade)
                        last_grade=grade
                    if ground is not None or mask is not None:
                        # Every simultaneously bound image must fit. Sequential
                        # LRU touches retain all ground images and the mask until draw.
                        textures=(cmd,*(ground.neighbors if ground is not None else ()),
                                  *((mask,) if mask is not None else ()))
                        unique={(t.texture_id,t.revision,t.image_w,t.image_h):
                                t.image_w*t.image_h*4 for t in textures}
                        if sum(unique.values())>self.bank.limit:
                            raise GPUBackendUnavailable('ground material set exceeds texture limit')
                    tex=self.bank.texture_for(cmd)
                    tex.use(location=0)
                    if ground is not None:
                        for location,neighbor in enumerate(ground.neighbors,1):
                            self.bank.texture_for(neighbor).use(location=location)
                        self.program['u_ground_colors'].value=((*ground.color,ground.kind),
                            *((*n.color,n.kind) for n in ground.neighbors))
                        self.program['u_ground_widths'].value=ground.widths
                    clipped_floor=_key[4] is None
                    scissor=(0,0,self.width,self.height) if clipped_floor else clip
                    if scissor!=last_clip:
                        self.ctx.scissor=scissor
                        last_clip=scissor
                    # Shader constants are shared by most neighboring batches.
                    # Reset every draw pass, including after a coverage pass.
                    state=(ground is not None,cmd.opacity,mask is not None,cmd.sight_edges,
                           cmd.fade_center,cmd.fade_radius,
                           cmd.local_alpha,cmd.sway_px,cmd.cast_skew if cmd.cast_skew is not None else 2.,cmd.cast_profile)
                    if state!=last_state:
                        for i,name in enumerate(('u_ground','u_opacity','u_masked','u_sight_edges',
                                'u_fade_center','u_fade_radius',
                                'u_local_alpha','u_sway_px','u_cast_skew','u_cast_profile')):
                            if last_state is None or state[i]!=last_state[i]:
                                self.program[name].value=state[i]
                        last_state=state
                    if mask is not None:
                        self.bank.texture_for(mask).use(location=9)
                        if last_mask!=mask.bounds:
                            a,b,c,d=mask.bounds
                            self.program['u_mask_transform'].value=(a,b,1/(c-a),1/(d-b))
                            last_mask=mask.bounds
                    self.vao.render(vertices=6*len(batch), first=offset)
                    offset+=6*len(batch)
                    rendered+=1
            if casting:
                self._sun_mask.apply(target)
                rendered += 1
            self.ctx.scissor=None
            return FrameReport(len(rows),rendered,len(work)*2,
                               self.bank.uploads-uploads_before,
                               self.bank.reuses-reuses_before,
                               self.bank.bytes,len(work))
        except GPUBackendUnavailable:
            self.ctx.scissor=None
            raise
        except Exception as exc:
            self.ctx.scissor=None
            raise GPUBackendUnavailable(f'OpenGL frame failed: {type(exc).__name__}') from exc
        finally:
            if casting:
                self.ctx.blend_equation = moderngl.FUNC_ADD

    def _ensure_cover_program(self):
        """Compile a tiny cover-only pipeline without specializing ground shaders."""
        if self._cover_program is not None:return
        program=vao=None
        try:
            program=self.ctx.program(vertex_shader=self._vertex_shader_source,
                fragment_shader=(SHADER_DIR/'worldspace_cover.frag').read_text())
            vao=self.ctx.vertex_array(program,[(self.vbo,'2f 2f','in_position','in_uv')])
        except Exception as exc:
            if vao is not None:vao.release()
            if program is not None:program.release()
            raise GPUBackendUnavailable(f'OpenGL cover initialization failed: {type(exc).__name__}') from exc
        self._cover_program,self._cover_vao=program,vao

    def _draw_coverage(self,rows,target,frame_time_seconds,wind):
        rows=tuple(cmd for cmd in rows if cmd.precipitation_cover and not cmd.remembered)
        work=[]
        for cmd in rows:
            for rect in cmd.clip_rects:
                clip=pixel_clip(rect,self.width,self.height)
                if clip:
                    work.append((cmd,clip))
                    if len(work)>MAX_FRAME_DRAW_GROUPS:
                        raise ValueError('too many GPU coverage clip operations')
        uploads_before=self.bank.uploads;reuses_before=self.bank.reuses
        try:
            if work:self._ensure_cover_program()
            (self.ctx.screen if target is None else target).use()
            self.ctx.viewport=(0,0,self.width,self.height)
            self.ctx.scissor=None
            import moderngl
            self.ctx.enable_only(moderngl.BLEND)
            self.ctx.blend_func=(moderngl.SRC_ALPHA,moderngl.ONE_MINUS_SRC_ALPHA)
            self.ctx.clear(0.,0.,0.,0.)
            rendered=0
            if work:
                self._upload_quads(work, coverage=True)
                offset=0
                program=self._cover_program
                program['u_viewport'].value=(self.width,self.height)
                program['u_texture'].value=0
                program['u_time'].value=frame_time_seconds
                program['u_canopy_wind'].value=wind
                def key(row):
                    cmd,clip=row
                    # Static roofs can crop exact sight clips into shared UV
                    # meshes. Swaying crowns keep the original GPU scissors.
                    return (cmd.texture_id,cmd.revision,cmd.image_w,cmd.image_h,
                            None if cmd.sway_px==0 else clip,cmd.sway_px)
                for material,group in groupby(work,key=key):
                    values=tuple(group)
                    for first in range(0,len(values),64):
                        batch=values[first:first+64]
                        cmd,clip=batch[0]
                        self.bank.texture_for(cmd).use(location=0)
                        clipped_static=material[4] is None
                        self.ctx.scissor=(0,0,self.width,self.height) if clipped_static else clip
                        program['u_sway_px'].value=cmd.sway_px
                        self._cover_vao.render(vertices=6*len(batch), first=offset)
                        offset+=6*len(batch)
                        rendered+=1
            return FrameReport(len(rows),rendered,len(work)*2,
                self.bank.uploads-uploads_before,self.bank.reuses-reuses_before,self.bank.bytes,len(work))
        except GPUBackendUnavailable:
            raise
        except Exception as exc:
            raise GPUBackendUnavailable(f'OpenGL cover frame failed: {type(exc).__name__}') from exc
        finally:
            self.ctx.scissor=None

    def close(self):
        if self._closed:return
        self._closed=True
        self._release_town()
        self.bank.close()
        self._weather_masks.close()
        for item in (self._cover_vao,self._cover_program,self.vao,self.vbo,self.program):
            if item is not None:
                try:item.release()
                except Exception:pass


def commands_from_projected(scene,texture_source):
    """Adapt G1 immutable *authorized* visuals; caller supplies RGBA assets.

    `texture_source(visual)` returns (id, revision, raw_rgba, image_w, image_h)
    or None to omit intentional non-art probe objects. No terrain/world reads.
    No sorting beyond G1 projected order; sprite/interaction IDs stay separate.
    """
    from .worldspace import VisualLayer
    fades={f.cover_instance_id:f for f in scene.cover_fades}
    result=[]
    for visual in scene.visuals:
        if visual.remembered_only:continue
        source=texture_source(visual)
        if source is None:continue
        tid,rev,rgba,w,h=source
        fade=fades.get(visual.instance.instance_id)
        result.append(SpriteCommand(
            visual.instance.instance_id,tid,rev,rgba,w,h,
            visual.screen_bounds,visual.clip_rects,
            light_foot=(visual.screen_foot[1]-visual.screen_bounds[3]
                        if visual.instance.layer>=VisualLayer.GROUNDED else None),
            fade_center=fade.screen_center if fade else (0,0),
            fade_radius=fade.radius_px if fade else 0,
            local_alpha=fade.local_alpha if fade else 1,
        ))
    return tuple(result)
