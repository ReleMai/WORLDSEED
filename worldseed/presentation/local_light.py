"""Eight moving lights and sixteen independent facade openings share a shadow atlas."""
from __future__ import annotations

from math import hypot, sin
from .gpu_sun_shadows import _margin

EDGE = 256
COLUMNS = 4
ROWS = 6
MAX_PORTS = 16
MAX_CASTERS = 48


def flame_position(light, carriers, pins, elapsed, index):
    """Wick and its ground projection in units of the light radius."""
    phase = elapsed*(8.7 if light.sprinting else 4.3) + index*1.93
    wave = sin(phase)*.66 + sin(phase*2.31)*.34
    flicker = sin(phase*1.54)
    if light.lantern:
        return 0., -2.01, .044*wave, .76+.026*flicker
    if light.torch_id:
        cmd = carriers.get(light.torch_id)
        if cmd is None:
            return None
        pin = pins.get(cmd.texture_id)
        if pin is None:
            return None
        a,b,c,d = cmd.bounds
        x = (a+(c-a)*pin[0]-light.x)/light.radius
        y = (b+(d-b)*pin[1]-light.y)/light.radius
        gust = 2.6 if light.sprinting else 1.
        return x,y,x+.095*wave*gust,(d-light.y)/light.radius+.05*flicker*gust
    return .12*wave, -.37+.06*flicker, .21*wave, .44+.12*flicker


def shadow_quad(light, flame, cmd):
    """Map height onto the ground away from this wick, pivoting at the feet."""
    x,y,r = light.x,light.y,light.radius
    a,b,c,d = cmd.bounds
    foot = d+cmd.light_foot
    if cmd.image_w*cmd.image_h <= 65536 and cmd.light_foot == 0.:
        foot -= (d-b)*_margin(cmd.rgba,cmd.image_w,cmd.image_h)
    px,py = ((a+c)*.5-x)/r,(foot-y)/r
    dx,dy = px-flame[2],py-flame[3]
    distance = hypot(dx,dy)
    if distance < .12 or distance > 5.8:
        return None
    # A fixture does not cast its own shadow across the pool.
    if not cmd.visual_id.startswith('actor:') and abs(px)<.52 and abs(py)<1.4:
        return None
    unit = .48/5.
    width = min(4.2,(c-a)/r)*unit
    height = min(4.,max(.05,(foot-b)/r))
    length = min(4.4,height*(.45+.32*distance)/max(.75,(flame[3]-flame[1])*.5))*unit
    nx,ny = dx/distance,dy/distance
    across = ny*width,-nx*width
    along = nx*length,ny*length
    return ((.5+px*unit-across[0]*.5,.5+py*unit-across[1]*.5),across,along)


class LocalLightMaps:
    """One small R8 tile per source. Max blending prevents doubled darkness."""
    def __init__(self, ctx, shader_dir):
        self.ctx = ctx
        self.program = ctx.program(
            vertex_shader=(shader_dir/'local_light.vert').read_text(encoding='utf8'),
            fragment_shader=(shader_dir/'local_light.frag').read_text(encoding='utf8'))
        self.vao = ctx.vertex_array(self.program,[])
        self.program['u_image'].value = 0
        self.atlas = self._target((COLUMNS*EDGE,ROWS*EDGE))
        self.windows = None

    def _target(self,size,channels=1):
        texture = self.ctx.texture(size,channels)
        texture.repeat_x = texture.repeat_y = False
        return self.ctx.framebuffer(color_attachments=[texture])

    @staticmethod
    def _release(target):
        if target is not None:
            target.color_attachments[0].release()
            target.release()

    def close(self):
        self._release(self.windows)
        self._release(self.atlas)
        self.vao.release()
        self.program.release()

    def _draw(self, bank, texture, mode, quad, gain):
        import moderngl
        texture = bank.texture_for(texture)
        texture.use(location=0)
        self.program['u_mode'].value = mode
        self.program['u_gain'].value = gain
        for name,value in zip(('u_base','u_across','u_along'),quad):
            self.program[name].value = value
        self.vao.render(vertices=4,mode=moderngl.TRIANGLE_STRIP)

    def _glass(self,bank,rows,size,eyes):
        import moderngl
        w,h = size
        scale = min(1.,1920/w,1080/h)
        extent = max(1,round(w*scale)),max(1,round(h*scale))
        if self.windows is None or self.windows.size != extent:
            fresh = self._target(extent,3)
            self._release(self.windows)
            self.windows = fresh
        self.windows.use()
        self.ctx.viewport = (0,0,*extent)
        self.windows.clear()
        self.ctx.blend_func = moderngl.ONE,moderngl.ONE_MINUS_SRC_ALPHA
        lit = []
        for cmd in rows:
            a,b,c,d = cmd.bounds
            quad = (a/w,b/h),((c-a)/w,0.),(0.,(d-b)/h)
            if any(a<r and c>l and b<f and d>t for l,t,r,f in lit):
                self._draw(bank,cmd,2,quad,cmd.opacity)
            if cmd.visual_id.startswith('actor:creature:') and cmd.texture_id in eyes:
                tint,marks = eyes[cmd.texture_id]
                self.program['u_eyes'].value = marks
                self.program['u_tint'].value = tint
                self._draw(bank,cmd,3,quad,cmd.opacity)
                lit.append(cmd.bounds)
            if cmd.panes:
                self._draw(bank,cmd.panes,1,quad,cmd.opacity)
                lit.append(cmd.bounds)

    def _cast(self,i,light,flame,rows,bank):
        self.ctx.viewport = (i%COLUMNS*EDGE,i//COLUMNS*EDGE,EDGE,EDGE)
        count = 0
        for cmd in rows:
            if cmd.light_foot is None or cmd.visual_id == light.torch_id:
                continue
            a,b,c,d = cmd.bounds
            if abs((a+c)*.5-light.x)>5.6*light.radius or abs(d+cmd.light_foot-light.y)>5.6*light.radius:
                continue
            if i>=8:
                x,y = (a+c)*.5-light.x,d+cmd.light_foot-light.y
                if x*flame[2]+y*flame[3]>0 or abs(x*flame[3]-y*flame[2])>light.radius:
                    continue
            quad = shadow_quad(light,flame,cmd)
            if quad:
                self._draw(bank,cmd,0,quad,cmd.opacity)
                count += 1
                if count == MAX_CASTERS:
                    break

    @staticmethod
    def _ports(rows,size):
        from .portal_art import FRAMES
        w,h = size
        ports = []
        for cmd in rows:
            if not cmd.outlets or cmd.remembered:
                continue
            amount = -1.
            if cmd.visual_id.startswith('building-door:'):
                amount = int(cmd.texture_id.rsplit(':',1)[-1])/FRAMES
                if not amount:
                    continue
            a,b,_,_ = cmd.bounds
            for dx,dy,scale,mask in cmd.outlets:
                x,y = a+dx,b+dy
                if -scale<x<w+scale and -3*scale<y<h+2*scale:
                    ports.append((x,y,scale,amount,mask))
        ports.sort(key=lambda p:(p[3]<0,(p[0]-w*.5)**2+(p[1]-h*.5)**2))
        return ports[:MAX_PORTS]

    def render(self, fx, rows, bank, pins, size, eyes):
        import moderngl
        carriers = {c.visual_id:c for c in rows if c.visual_id.startswith('actor:')}
        glass = any(c.panes or c.texture_id in eyes for c in rows)
        ports = self._ports(rows,size)
        enabled = 0
        offsets = []
        self.ctx.scissor = None
        self.ctx.enable_only(moderngl.BLEND)
        try:
            if glass:
                self._glass(bank,rows,size,eyes)
            if fx.lights or ports:
                self.atlas.use()
                self.ctx.viewport = (0,0,*self.atlas.size)
                self.atlas.clear()
                self.ctx.blend_equation = moderngl.MAX
                self.ctx.blend_func = moderngl.ONE,moderngl.ONE
            for i,light in enumerate(fx.lights):
                flame = flame_position(light,carriers,pins,fx.elapsed_seconds,i)
                offsets.extend(flame or (0.,0.,0.,0.))
                if flame is None or light.dawn_burn:
                    continue
                enabled |= 1<<i
                self._cast(i,light,flame,rows,bank)
            if ports:
                from .gl_atmosphere import WorldLight
                from .portal_art import OUTWARD
                for i,(x,y,scale,amount,mask) in enumerate(ports,8):
                    origin = WorldLight(x,y,.60*scale,1.)
                    dx,dy = OUTWARD[mask>>25]
                    self._cast(i,origin,(0.,-1.8,-.38*dx,-.38*dy),rows,bank)
        finally:
            self.ctx.blend_equation = moderngl.FUNC_ADD
            self.ctx.blend_func = moderngl.SRC_ALPHA,moderngl.ONE_MINUS_SRC_ALPHA
            self.ctx.disable(moderngl.BLEND)
        if enabled or ports:
            self.atlas.color_attachments[0].use(location=3)
        if glass:
            self.windows.color_attachments[0].use(location=4)
        return enabled,glass,offsets,ports
