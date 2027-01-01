#version 330
uniform sampler2D u_image;
uniform int u_mode;
uniform float u_gain;
in vec2 uv;
out vec4 color;

void main() {
    if (u_mode == 0) {
        // Project the current pose, softening with distance from the foot.
        vec2 at = vec2(uv.x, 1.-uv.y);
        vec2 tap = (.55 + 2.6*uv.y) / vec2(textureSize(u_image,0));
        float a = texture(u_image,at).a*.40;
        a += .15*(texture(u_image,at+tap).a + texture(u_image,at-tap).a
                + texture(u_image,at+vec2(-tap.x,tap.y)).a
                + texture(u_image,at+vec2(tap.x,-tap.y)).a);
        color = vec4(a*u_gain*(1.-smoothstep(.60,1.,uv.y)*.68));
    } else {
        // Compose in painter order. Foreground bodies occlude the glass.
        float a = texture(u_image,uv).a*u_gain;
        color = vec4(u_mode == 1 ? a : 0., 0., 0., a);
    }
}
