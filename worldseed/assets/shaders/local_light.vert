#version 330
uniform vec2 u_base;
uniform vec2 u_across;
uniform vec2 u_along;
out vec2 uv;

void main() {
    uv = vec2(gl_VertexID & 1, gl_VertexID >> 1);
    // The atlas is addressed in game coordinates, positive y down.
    vec2 p = u_base + uv.x*u_across + uv.y*u_along;
    gl_Position = vec4(2.*p - 1., 0., 1.);
}
