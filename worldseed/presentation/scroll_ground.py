"""Pixel-aligned panning of one detached terrain layer during outdoor walks."""
from dataclasses import replace
from math import ceil

from .worldspace import WorldFoot
from .gl_worldspace import translate_commands


def padded_camera(camera):
    # Include one half-cell either side of the centered foot. Bound this view
    # just like the full scene and never request undiscovered terrain.
    pad = ceil(camera.scale / 2)
    width, height = camera.width_px + 2*pad, camera.height_px + 2*pad
    if width > 3840 or height > 2160 or width*height > camera.scale**2*2000:
        return None
    x, y, z = camera.center.cell
    return replace(camera, center=WorldFoot(x+.5, y+.5, z), width_px=width, height_px=height)


def pan_frame(frame, camera, padded, materials):
    """Split only disjoint terrain quads. All other commands keep painter order."""
    ox, oy = padded.to_screen(camera.center)
    # The plate is read at texel centers. Shift all layers by the very same
    # pixel delta, including around negative world coordinates.
    dx, dy = round(camera.width_px*.5-ox), round(camera.height_px*.5-oy)
    previous = getattr(materials, "walking_ground", None)
    n = 0
    for cmd in frame.scenery:
        if not cmd.visual_id.startswith("footing:"):
            break
        n += 1
    footings = frame.scenery[:n]
    if (previous and previous[0] is frame.ground and len(previous[1]) == n
            and all(a is b for a,b in zip(previous[1],footings))):
        _, _, frozen, live = previous
    else:
        occupied = {c.ground.cell for c in frame.ground if c.ground}
        base, active = [], []
        for c in (*frame.ground, *footings):
            static = c.remembered and not c.visual_id.startswith("ground:mouth:")
            if static and c.visual_id.startswith("footing:"):
                static = c.ground.cell not in occupied
            (base if static else active).append(c)
        if len(base)<128:
            base, active = (), (*frame.ground, *footings)
        frozen, live = tuple(base), tuple(active)
        materials.walking_ground = frame.ground, footings, frozen, live
    moved = translate_commands((*live, *frame.scenery[n:]), dx, dy)
    if not frozen:
        return moved, None
    return moved, (frozen, padded.width_px, padded.height_px, -dx, -dy)


_VERTEX = """#version 330
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(2.0 * p - 1.0, 0.0, 1.0);
}"""
_FRAGMENT = """#version 330
uniform sampler2D surface;
uniform ivec2 origin;
out vec4 pixel;
void main() {
    pixel = texelFetch(surface, ivec2(gl_FragCoord.xy) + origin, 0);
}"""


class ScrollGround:
    """One extra cell of margin around the framebuffer while walking."""
    def __init__(self, ctx):
        self.program = ctx.program(vertex_shader=_VERTEX, fragment_shader=_FRAGMENT)
        self.vao = ctx.vertex_array(self.program, [])
        self.key = self.surface = self.texture = None

    def draw(self, renderer, pan, target, clear, grade, light, haze):
        commands, width, height, left, top = pan
        ctx = renderer.ctx
        if self.texture is None or self.texture.size != (width,height):
            self.release_surface()
            self.texture = ctx.texture((width,height),4)
            self.surface = ctx.framebuffer(color_attachments=[self.texture])
        if self.key is None or self.key[0] is not commands or self.key[1:] != (clear,grade,light,haze):
            self.key = None
            original = renderer.width, renderer.height
            try:
                renderer.width, renderer.height = width, height
                renderer.draw(commands,target=self.surface,clear=clear,memory_grade=grade,
                              ground_light=light,haze=haze)
            finally:
                renderer.width, renderer.height = original
            self.key = commands,clear,grade,light,haze
        target.use()
        ctx.viewport = (0,0,renderer.width,renderer.height)
        ctx.enable_only(0)
        self.texture.use(location=0)
        self.program["origin"].value = (left, height-renderer.height-top)
        self.vao.render(vertices=3)

    def release_surface(self):
        for resource in (self.surface, self.texture):
            if resource is not None:
                resource.release()
        self.surface = self.texture = self.key = None

    def close(self):
        self.release_surface()
        self.vao.release()
        self.program.release()
