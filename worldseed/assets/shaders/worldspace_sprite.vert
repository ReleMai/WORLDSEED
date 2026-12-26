#version 330
in vec2 in_position;
in vec2 in_uv;
uniform vec2 u_viewport;
uniform float u_time;
uniform float u_sway_px;
uniform vec2 u_canopy_wind;
out vec2 v_uv;
out vec2 v_screen;
void main() {
    v_uv = in_uv;
    v_screen = in_position;
    // Sway only the canopy top. The solid ground foot never moves.
    float topWeight = pow(1.0 - in_uv.y, 2.0);
    // This vertex path also draws the rain mask, keeping leaf edges aligned.
    vec2 shifted = in_position;
    if (u_sway_px > 0.0) {
        vec2 wind = u_canopy_wind / max(1.,length(u_canopy_wind));
        float gust = sin(u_time*1.13 + in_position.x*.007);
        float flutter = sin(2.17*u_time + dot(in_position,vec2(.014,.008)));
        vec2 bend = vec2(.34*gust,0.) + wind*vec2(1.,.45)*(.68+.25*gust+.19*flutter);
        shifted += u_sway_px * topWeight * clamp(bend,vec2(-1.),vec2(1.));
    }
    gl_Position = vec4(2.0 * shifted.x / u_viewport.x - 1.0,
                       1.0 - 2.0 * shifted.y / u_viewport.y, 0.0, 1.0);
}
