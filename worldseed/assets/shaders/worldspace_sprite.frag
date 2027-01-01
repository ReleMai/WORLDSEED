#version 330
uniform sampler2D u_texture;
uniform float u_opacity;
uniform vec3 u_ambient;
uniform vec2 u_fade_center;
uniform float u_fade_radius;
uniform float u_local_alpha;
uniform vec4 u_sight_edges;
uniform bool u_masked;
uniform sampler2D u_sight_mask;
uniform vec4 u_mask_transform;
uniform bool u_ground;
uniform sampler2D u_ground_w;
uniform sampler2D u_ground_e;
uniform sampler2D u_ground_n;
uniform sampler2D u_ground_s;
uniform sampler2D u_ground_nw;
uniform sampler2D u_ground_ne;
uniform sampler2D u_ground_sw;
uniform sampler2D u_ground_se;
uniform vec3 u_ground_world_transform;
uniform vec4 u_ground_colors[9]; // palette + material kind
uniform vec4 u_ground_light;     // shadow direction xy, direct light, rain
uniform bool u_remembered;
uniform float u_surface_wetness;
uniform float u_snow_depth;
uniform sampler2D u_surface_mask;
uniform vec4 u_surface_window;
uniform float u_haze;
uniform sampler2D u_weather_cover;
uniform bool u_has_cover;
uniform float u_time;
uniform float u_cast_skew;
uniform vec2 u_cast_profile;
uniform vec4 u_ground_widths;
in vec2 v_uv;
in vec2 v_screen;
out vec4 fragColor;

float groundHash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}
float groundNoise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 s = f * f * (3.0 - 2.0 * f);
    return mix(mix(groundHash(i), groundHash(i + vec2(1.0, 0.0)), s.x),
               mix(groundHash(i + vec2(0.0, 1.0)), groundHash(i + vec2(1.0)), s.x), s.y);
}
vec2 mirrorGround(vec2 p) {
    // A triangular wave is continuous even when source artwork itself does
    // not tile. Rotated, unequal scales suppress its original tile strokes.
    return 1.0 - abs(mod(p, 2.0) - 1.0);
}
struct Surface {
    vec4 color;
    vec4 physical; // gradient, relief, water coverage
};
Surface groundMaterial(sampler2D image, vec4 palette, vec2 uvA, vec2 uvB, float shade) {
    vec4 detail = mix(texture(image, uvA), texture(image, uvB), .23);
    if (palette.w > .5) {
        vec3 albedo = mix(palette.rgb, detail.rgb, .63);
        // Differentiate each continuous material, then interpolate the
        // slopes. A derivative of the tile blend would see the cell wrap
        // in helper fragments just outside the primitive and draw a grid.
        vec2 gradient = vec2(dFdx(detail.a),-dFdy(detail.a));
        return Surface(vec4(albedo * shade, 1.0), vec4(gradient,detail.a-.5,0.0));
    }
    return Surface(vec4(mix(palette.rgb,detail.rgb,.44)*shade,detail.a),
                   vec4(0.,0.,0.,max(0.,-palette.w)));
}
Surface blendGround(Surface a, Surface b, float weight) {
    // Relief determines which surface protrudes through the other. Reversing
    // both materials and complementing weight yields exactly the same join.
    // Solid barriers keep zero influence and water retains its shoreline.
    float relief = clamp((b.physical.z-a.physical.z)*2.8,-.8,.8);
    float land = 1.-max(a.physical.w,b.physical.w);
    float w = weight + weight*(1.-weight)*relief*land;
    return Surface(mix(a.color,b.color,w), mix(a.physical,b.physical,w));
}
// One elliptical impact per world-space patch. Offset each center and
// lifetime independently so standing water doesn't pulse in unison.
float impact(vec2 world, float rain, float standing) {
    vec2 p = world * vec2(1.27,1.84);
    vec2 cell = floor(p);
    float seed = groundHash(cell + vec2(9.7,3.1));
    float age = fract(u_time * (.8 + seed*.52) + 7.2*seed);
    vec2 center = .33+.34*vec2(groundHash(cell),groundHash(cell+43.7));
    float radius = length(fract(p)-center);
    float spread = .026+.305*age;
    float edge = clamp(u_ground_world_transform.z*1.55,.022,.09);
    float ring = 1.-smoothstep(.0,edge,abs(radius-spread));
    float glint = (1.-smoothstep(0.,edge*1.35,radius))*(1.-smoothstep(0.,.22,age));
    float strength = smoothstep(.0,.045,age)*(1.-smoothstep(.12,.92,age));
    return strength * (glint + ring*standing) * rain * step(seed,.2+.8*rain);
}
vec4 illuminateGround(Surface ground, vec2 world, float broad, float fine) {
    float h = ground.physical.z;
    vec2 gradient = ground.physical.xy / u_ground_world_transform.z;
    float sun = u_ground_light.z;
    // Unknown/remembered ground never reports present rain, cover or puddles.
    float exposed = u_remembered ? 0. : 1.;
    if (u_has_cover && !u_remembered) {
        exposed -= texelFetch(u_weather_cover,ivec2(gl_FragCoord.xy),0).r;
    }
    if (u_surface_window.z > 0. && exposed > 0.) {
        vec2 uv = (world / u_ground_world_transform.z - u_surface_window.xy)*u_surface_window.zw;
        exposed *= texture(u_surface_mask,clamp(uv,0.,1.)).a;
    }
    float rain = u_ground_light.w*exposed;
    float wet = max(u_surface_wetness,.4*u_ground_light.w)*exposed;
    vec2 slope = gradient * .25;
    float incidence = dot(slope, u_ground_light.xy) / sqrt(1.0+dot(slope,slope));
    float relief = clamp(incidence * (.25 + .61*sun), -.30, .35);
    float shelter = clamp(h*.45,-.13,.09);
    vec3 color = ground.color.rgb * (1.0 + relief + shelter);
    float water = ground.physical.w;
    if (u_snow_depth > 0. && exposed > .001 && water < .999) {
        // Powder first catches in hollows, then buries the ridge lines.
        float drift = .52*broad + .29*fine + .19*groundNoise(world*16.) + .18*h;
        float edge = min(1.18, .08 + sqrt(u_snow_depth)*.90);
        float dust = (1.-smoothstep(edge-.18,edge+.07,drift))*exposed*(1.-water);
        vec3 ice = mix(vec3(.59,.71,.82),vec3(.94,.966,.992),.32+.36*sun+.32*fine);
        color = mix(color,ice*(.78+relief*.72+.25*broad+.11*fine), .96*dust);
        wet *= 1.-dust;
    }
    float pool = 0.;
    if (wet > .025) {
        // Low, smooth pockets hold the sky longer. Relief comes from the
        // same displacement sample as the dry surface, with no extra atlas.
        float basin = .56*broad + .44*fine + .46*h;
        float low = 1.0 - smoothstep(.095,.31,basin);
        pool = smoothstep(.22,.85,wet)*low*(1.-water);
        float damp = smoothstep(.0,.84,wet*(1. + (.49-basin)*.85))*(1.-water);
        color *= vec3(1.) - vec3(.10,.075,.04)*damp;
        color += vec3(.15,.19,.21)*damp*smoothstep(.07,.64,incidence);
        vec3 reflection = mix(vec3(.19,.25,.30),vec3(.60,.70,.75),.42+.45*sun);
        color = mix(color,reflection, .46*pool);
    }
    if (water > .001) {
        // A static last-seen sheet keeps memory independent of frame time.
        float t = u_remembered ? 0.0 : u_time;
        vec2 p = world * vec2(2.8,5.1);
        float swell = sin(p.y+sin(p.x*.93+t*.48)+t*.86);
        float ripple = sin(p.x*.87+p.y*2.72+2.4*swell-t*1.42);
        float crest = sin(p.y*4.65 - p.x*1.3 + 1.3*ripple + t*1.1);
        float flash = smoothstep(1.37,2.0,ripple+crest)*smoothstep(-.35,.8,swell);
        vec3 sky = vec3(.52,.73,.80) * (sun*.39+.06) * flash;
        vec3 wave = color * (.95+.05*swell+.043*ripple+.14*(broad-.5)) + sky;
        color = mix(color, wave, water);
        // A narrow pale fringe follows the admitted shore blend, not tile edges.
        color += vec3(.10,.15,.14) * 4.*water*(1.-water) * (.72+.28*crest);
    }
    if (rain > .0) {
        float splash = impact(world,rain,max(pool,water));
        color += vec3(.26,.31,.34)*splash;
    }
    return vec4(color,ground.color.a);
}
float groundEdge(float distanceToEdge, float width) {
    if (width <= 0.0) return 0.0;
    return .5 * (1.0 - smoothstep(0.0, width, distanceToEdge));
}
vec4 groundTexel(vec2 world) {
    // At a pixel-center seam, the previous quad can own the fragment.
    // fract(world) wraps its far edge to zero and picks the opposite
    // neighbor. Use the owning quad for weights, world space for detail.
    vec2 cell = clamp(v_uv, 0.0, 1.0);
    vec2 warp = vec2(groundNoise(world * .13 + 9.2),
                     groundNoise(world * .13 - 13.1)) - .5;
    vec2 p = world + warp * .85;
    mat2 rotateA = mat2(.92106, .38942, -.38942, .92106);
    mat2 rotateB = mat2(.45360, -.89121, .89121, .45360);
    vec2 uvA = mirrorGround(rotateA * p * .051 + vec2(.24, .63));
    vec2 uvB = mirrorGround(rotateB * p * .112 + vec2(.81, .19));
    float broad = groundNoise(world * .21 + warp * .7);
    float fine = groundNoise(world * 1.37 + vec2(4.7, 17.3));
    float grain = groundNoise(world * 23.7 + vec2(31.4, 8.7));
    float shade = .865 + .20 * broad + .070 * fine + .041 * (grain - .5);
    // Adjacent admitted cells use the same world-anchored width modulation.
    // At an edge the initial coverage is half on both sides, before relief.
    float widthNoise = .78 + .38*groundNoise(world*.81 + vec2(7.1,2.4)) + .26*fine;
    vec4 widths = min(vec4(.5), u_ground_widths * widthNoise);
    bool west = cell.x < .5;
    bool north = cell.y < .5;
    float wx = groundEdge(west ? cell.x : 1.0-cell.x, west ? widths.x : widths.y);
    float wy = groundEdge(north ? cell.y : 1.0-cell.y, north ? widths.z : widths.w);
    Surface horizontal;
    Surface vertical;
    Surface diagonal;
    if (west) horizontal = groundMaterial(u_ground_w, u_ground_colors[1], uvA, uvB, shade);
    else horizontal = groundMaterial(u_ground_e, u_ground_colors[2], uvA, uvB, shade);
    if (north) vertical = groundMaterial(u_ground_n, u_ground_colors[3], uvA, uvB, shade);
    else vertical = groundMaterial(u_ground_s, u_ground_colors[4], uvA, uvB, shade);
    if (north && west) diagonal = groundMaterial(u_ground_nw, u_ground_colors[5], uvA, uvB, shade);
    else if (north) diagonal = groundMaterial(u_ground_ne, u_ground_colors[6], uvA, uvB, shade);
    else if (west) diagonal = groundMaterial(u_ground_sw, u_ground_colors[7], uvA, uvB, shade);
    else diagonal = groundMaterial(u_ground_se, u_ground_colors[8], uvA, uvB, shade);
    Surface center = groundMaterial(u_texture, u_ground_colors[0], uvA, uvB, shade);
    // Separable bilinear weights give the same four material contributions
    // from either side of an edge and all four sides of a mixed corner.
    // Nine bounded bindings require fewer than GL 3.3's 16 fragment units;
    // only four material functions contribute at any given pixel.
    Surface surface = blendGround(blendGround(center,horizontal,wx),
                                  blendGround(vertical,diagonal,wx),wy);
    return illuminateGround(surface,world,broad,fine);
}
void main() {
    // Source bytes and mesh UVs are both top-first. Ordinary sprites retain
    // their original UV/alpha behavior; only detached ground uses world UVs.
    vec4 texel;
    if (u_ground) {
        vec2 world = u_ground_world_transform.xy + v_screen * u_ground_world_transform.z;
        texel = groundTexel(world);
    } else if (abs(u_cast_skew) < 1.) {
        float width = 1.0-abs(u_cast_skew);
        float u = (v_uv.x+min(0.,u_cast_skew)-u_cast_skew*v_uv.y)/width;
        vec2 uv = vec2(u,1.-v_uv.y);
        // A ray from the receiving ground can meet the near wall, roof
        // or far wall. Integrate across footprint depth in height space.
        float depth = u_cast_profile.x;
        float alpha = 0.;
        if (depth > 0.) {
            float low = max(0., (v_uv.y-depth)/(1.-depth));
            float high = min(1., v_uv.y/(1.-depth));
            // Clip the light segment to the footprint before sampling. An
            // edge-on wall must not turn into a staircase of isolated slices.
            if (abs(u_cast_skew)>.0001) {
                float a = (v_uv.x+min(0.,u_cast_skew))/u_cast_skew;
                float b = a-width/u_cast_skew;
                low = max(low,min(a,b));
                high = min(high,max(a,b));
            }
            if (high<low) discard;
            // The roof recedes from the eaves towards the ridge. Extruding
            // its full height all the way to the front corners made square
            // hooks at the ends of slanting shadows. Soften both wall planes
            // and the lateral edges in the same height-space intersection.
            float softness = .014+.005*u_cast_profile.y;
            for (int i=0; i<32; ++i) {
                float h = mix(low,high,(float(i)+.5)/32.);
                float s = (v_uv.x+min(0.,u_cast_skew)-u_cast_skew*h)/width;
                float z = (v_uv.y-(1.-depth)*h)/depth;
                float roof = smoothstep(.50,1.,h);
                // Round the back corners inside the eaves. A slanting ray
                // can graze a hip without revealing a rectangular wall cap.
                float back = max(0.,1.-z*3.4);
                float side = min(s,1.-s) - .012 - .055*roof - .105*back*back;
                float edge = min(side,(min(z,1.-z)-.39*roof)*depth);
                float penumbra = softness*(.21+1.55*h);
                float cover = textureLod(u_texture,vec2(s,1.-h),0.).a;
                cover *= smoothstep(-.003,penumbra,edge);
                alpha = max(alpha,cover);
                if (alpha>.98) break;
            }
            alpha *= smoothstep(0.,softness,high-low);
        } else if (u>=0. && u<=1.) {
            vec2 stepUV = (.45 + (1.1+u_cast_profile.y)*v_uv.y)/vec2(textureSize(u_texture,0));
            alpha = .40*texture(u_texture,uv).a
                    + .15*(texture(u_texture,uv+stepUV).a+texture(u_texture,uv-stepUV).a
                          +texture(u_texture,uv+vec2(stepUV.x,-stepUV.y)).a
                          +texture(u_texture,uv+vec2(-stepUV.x,stepUV.y)).a);
        }
        texel = vec4(.039,.064,.101,alpha*(1.-.24*v_uv.y));
    } else {
        texel = texture(u_texture, v_uv);
        // The same sky ray that casts the silhouette lights its facing edge.
        // Probe just inside the alpha contour, preserving the original inks.
        if (!u_remembered && u_ground_light.z>0. && texel.a>.25) {
            vec2 light = normalize(-u_ground_light.xy);
            vec2 tap = light * 1.6/vec2(textureSize(u_texture,0));
            float edge = texture(u_texture,v_uv-tap).a-texture(u_texture,v_uv+tap).a;
            float slope = dot(light, .5*(v_uv-.5));
            vec3 sun = vec3(1.,.84,.55)*max(0.,edge)*.20;
            texel.rgb *= 1.+u_ground_light.z*(sun+vec3(slope*.28+min(edge,0.)*.12));
        }
    }
    float opacity = u_opacity;
    if (u_masked) {
        vec2 uv=(v_screen-u_mask_transform.xy)*u_mask_transform.zw;
        opacity *= texture(u_sight_mask,uv).a;
    }
    if (u_fade_radius > 0.0) {
        float distance_px = distance(v_screen, u_fade_center);
        float blend = smoothstep(u_fade_radius * 0.70, u_fade_radius, distance_px);
        opacity *= mix(u_local_alpha, 1.0, blend);
    }
    // Entire attenuation lies INSIDE the presently admitted ground cell.
    // This is never applied to roofs, characters, moving creatures or memory.
    if (u_ground || dot(u_sight_edges,vec4(1.0))>0.0) {
        float west = 1.0 - smoothstep(0.0, 0.44, v_uv.x);
        float east = 1.0 - smoothstep(0.0, 0.44, 1.0-v_uv.x);
        float north = 1.0 - smoothstep(0.0, 0.44, v_uv.y);
        float south = 1.0 - smoothstep(0.0, 0.44, 1.0-v_uv.y);
        opacity *= (1.0-u_sight_edges.x*west)*(1.0-u_sight_edges.y*east)
                 *(1.0-u_sight_edges.z*north)*(1.0-u_sight_edges.w*south);
    }
    // Match the sky cast over explored ground. Only current sight receives moving banks.
    vec3 tinted = mix(texel.rgb,vec3(.64,.70,.78),.35*u_haze);
    // The R8 sun pass takes the strongest blocker at each admitted pixel.
    if (abs(u_cast_skew)<1.) fragColor = vec4(texel.a*opacity);
    else fragColor = vec4(tinted * u_ambient, texel.a * opacity);
}
