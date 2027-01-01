"""Combine direct sun occlusion once per ground layer, before painting the props."""
VERTEX = """
#version 330
void main(){
    gl_Position = vec4(gl_VertexID==1 ? 3. : -1., gl_VertexID==2 ? 3. : -1., 0., 1.);
}
"""

FRAGMENT = """
#version 330
uniform sampler2D u_shade;
out vec4 color;
void main(){
    float shade = texelFetch(u_shade,ivec2(gl_FragCoord.xy),0).r;
    color = vec4(.039,.064,.101,shade);
}
"""


class ShadowMask:
    """One reusable R8 attachment. Overlapping silhouettes block the same sun."""
    def __init__(self, ctx, size):
        self.ctx = ctx
        self.texture = self.target = self.program = self.vao = None
        try:
            self.texture = ctx.texture(size,1)
            self.target = ctx.framebuffer(color_attachments=[self.texture])
            self.program = ctx.program(vertex_shader=VERTEX, fragment_shader=FRAGMENT)
            self.program['u_shade'].value = 13
            self.vao = ctx.vertex_array(self.program, [])
        except Exception:
            self.close()
            raise

    def begin(self):
        import moderngl
        self.target.use()
        self.ctx.scissor = None
        self.target.clear(0.,0.,0.,0.)
        self.ctx.blend_equation = moderngl.MAX

    def apply(self, target):
        import moderngl
        self.ctx.blend_equation = moderngl.FUNC_ADD
        (self.ctx.screen if target is None else target).use()
        self.ctx.scissor = None
        self.texture.use(location=13)
        self.vao.render(vertices=3)

    def close(self):
        for obj in (self.vao,self.program,self.target,self.texture):
            if obj is not None:
                obj.release()
