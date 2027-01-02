#version 330
uniform sampler2D u_weather_mask;
uniform vec4 u_weather_window;
// One-pass, read-only atmospheric composite of an already-authorized FBO.
// World-aligned field motion makes clouds/rain independent of camera travel.
uniform sampler2D u_scene;
uniform sampler2D u_cover;
uniform bool u_cover_enabled;
uniform vec2 u_viewport;
uniform vec2 u_world_origin;
uniform float u_clock;
uniform float u_sun;
uniform vec3 u_sky_grade;
uniform vec2 u_horizon;
uniform float u_low_mist;
uniform int u_lanterns;
uniform int u_embers;
uniform int u_spill_only;
uniform sampler2D u_local_map;
uniform sampler2D u_glass;
uniform bool u_has_glass;
uniform int u_projected;
uniform int u_runners;
uniform int u_port_count;
uniform vec4 u_ports[16];
uniform int u_port_mask[16];
uniform vec4 u_flame[8];
uniform bool u_outdoors;
uniform float u_interior_fade;
uniform float u_rain;
uniform float u_snow;
uniform float u_fog;
uniform float u_cloud;
uniform vec2 u_wind;
uniform int u_light_count;
uniform vec4 u_light_posrad[8];
uniform vec3 u_light_color[8];
uniform int u_light_spill[8];
uniform int u_dawn_burns;
in vec2 v_uv;
out vec4 fragColor;

float hash12(vec2 v) { return fract(sin(dot(v,vec2(127.1,311.7))) * 43758.5453123); }
float smoothNoise(vec2 v) {
    vec2 i=floor(v), f=fract(v);
    f=f*f*(3.0-2.0*f);
    return mix(mix(hash12(i),hash12(i+vec2(1,0)),f.x),
               mix(hash12(i+vec2(0,1)),hash12(i+vec2(1,1)),f.x),f.y);
}
float cloudField(vec2 position) {
    vec2 uv=position/320.0;
    float c=smoothNoise(uv)*0.55 + smoothNoise(uv*2.03+17.3)*0.3
           + smoothNoise(uv*4.13+31.4)*0.15;
    return smoothstep(0.28,0.76,c);
}
float rainStreak(vec2 world, vec2 spacing, float speed, float depth) {
    // Analytic particles, not scrolling stripe textures. Back-tracing position
    // gives each falling drop a stable world-cell identity. In top-origin world
    // pixels positive Y is DOWN; adding a clock drift made the old rain rise.
    // Shearing by velocity aligns the tapered tail with the wind trajectory.
    float fall=max(120.0,speed+u_wind.y*14.0);
    // Strengthen the visible slant of ordinary winds while keeping gusts bounded.
    float crosswind = u_wind.x * (30.+44.*max(0.,1.-abs(u_wind.x)*.5));
    float lean=crosswind/fall;
    vec2 p=vec2(world.x-world.y*lean,world.y-fall*u_clock);
    vec2 cell=floor(p/spacing), local=p-cell*spacing;
    vec2 key=cell+vec2(71.3,39.7)*depth;
    float identity=hash12(key);
    // Keep the entire short tail inside its cell: no clipped segment snapping
    // when a particle crosses a queried cell boundary, and no neighbor search.
    vec2 center=spacing*vec2(mix(.12,.88,identity),
                             mix(.35,.75,hash12(key+17.1)));
    float lengthPx=mix(8.0,23.0,hash12(key+49.3))*depth;
    float along=local.y-center.y;
    float progress=clamp((along+lengthPx)/lengthPx,0.0,1.0);
    float widthPx=mix(.55,1.05,hash12(key+91.4))*depth;
    // Derivatives belong to continuous coordinates. Taking fwidth(local.x)
    // across a wrapped cell edge creates camera-dependent bright grid seams.
    float aa=max(.45,fwidth(p.x)*.5);
    float across=1.0-smoothstep(widthPx*.25,widthPx+aa,
                               abs(local.x-center.x));
    float tail=smoothstep(-lengthPx,-lengthPx*.40,along) *
               (1.0-smoothstep(-.7,1.0,along));
    float taper=mix(.35,1.0,progress);
    float population=step(hash12(key+113.8),.10+.70*u_rain);
    return across*tail*taper*population*mix(.45,1.0,hash12(key+159.2));
}
float snowFlake(vec2 world, float depth) {
    // Backtrace positive falling velocity in top-origin coordinates.
    float speed = (39.+u_wind.y*3.)*depth;
    vec2 p = world-vec2(37.*u_wind.x,speed)*u_clock;
    p.x += depth*5.*sin(world.y*.024+u_clock*1.37);
    vec2 spacing = vec2(23.,29.)*depth;
    vec2 cell=floor(p/spacing);
    vec2 center=.22+.56*vec2(hash12(cell+7.1),hash12(cell+31.8));
    float radius = length((fract(p/spacing)-center)*spacing);
    float size = mix(.6,2.8,hash12(cell+3.7))*depth;
    return (1.-smoothstep(size*.14,size+.65,radius))*step(hash12(cell+41.3),.15+.59*u_snow);
}

// Two overlapping banks ride the prevailing wind at different speeds.
// Shallow curls break the long edges apart without a camera-centered fade.
float fogBank(vec2 world) {
    vec2 wind = u_wind / max(1.,length(u_wind));
    vec2 drift = (vec2(1.25,.41) + wind*18.) * u_clock;
    vec2 p = (world-drift*.56) / vec2(285.,158.);
    vec2 curl = vec2(smoothNoise(p*1.6+7.3),smoothNoise(p*2.3-31.2))-.5;
    float deep = smoothNoise(p+curl*.67);
    vec2 q = (world-drift) / vec2(147.,75.) + curl*1.34;
    float veil = smoothNoise(q+4.2);
    float wisp = smoothNoise(q*vec2(1.94,2.67)+curl*.89);
    float band = smoothstep(.22,.81,.52*deep+.33*veil+.15*wisp);
    return (.02+.45*band+.08*wisp)*u_fog;
}
// A still field of cool haze under the explored map. Only the authorized
// framebuffer contributes terrain. Unseen pixels contain zero RGB, so the
// same blend paints pure mist there. No sampling across walls or cell edges.
vec3 frontier(vec3 color, vec2 world, float clear) {
    if (!u_outdoors || clear >= 1.) return color;
    float bank = .74*cloudField(world * vec2(.73,1.26))
               + .26*cloudField(world * vec2(2.55,4.41)+51.);
    vec3 mist = mix(vec3(.285,.36,.415),vec3(.43,.50,.54),bank) * u_sky_grade;
    float amount = (1.-clear)*(.47+.10*bank)*(1.-u_interior_fade);
    float grey = dot(color,vec3(.25,.62,.13));
    return mix(mix(color,vec3(grey),amount*.52),mist,amount);
}
void main() {
    vec2 topScreen = vec2(v_uv.x, 1.0-v_uv.y) * u_viewport;
    vec2 world=topScreen+u_world_origin;
    vec4 original=texture(u_scene,vec2(v_uv.x,v_uv.y));
    float live = 1.0;
    float clear = smoothstep(0.,.55,original.a);
    if (u_weather_window.z > 0.0) {
        vec2 maskUV = (world - u_weather_window.xy) * u_weather_window.zw;
        vec4 sight = texture(u_weather_mask, clamp(maskUV,0.0,1.0));
        live = sight.a;
        clear = smoothstep(.18,.85,sight.r);
    }
    // Zero-alpha memory contains static, pre-graded RGB. Exclude it and
    // the blank backdrop from lights, moving weather and precipitation.
    // Keep very faint live edges graded at night to prevent a bright rim.
    if (original.a < 0.25) {
        vec3 base = original.rgb;
        if (u_outdoors && original.a > 0.) base *= u_sky_grade;
        // Suppress the dark rim where a soft silhouette meets blank space.
        float coverage = smoothstep(.03,.27,length(base));
        fragColor=vec4(frontier(base,world,min(clear,coverage)),1.);
        return;
    }
    float exposure = live * (u_cover_enabled ? 1.0-texture(u_cover,v_uv).r : 1.0);
    float night=1.0-u_sun;
    // Twilight desaturation and moon blue are light grades, not a world-state query.
    vec3 grade=mix(u_sky_grade,vec3(1.),u_interior_fade);
    // Moving, smooth cloud penumbrae across the land; no camera-locked circles.
    vec2 cloudDrift=vec2(u_wind.x+0.25,u_wind.y+0.06)*u_clock*10.0;
    float cloud=cloudField(world-cloudDrift);
    float cloudShadow=u_cloud*mix(.5,cloud,live)*(0.06+0.20*u_sun);
    vec3 scene=original.rgb*grade*(1.0-cloudShadow);
    if (u_outdoors && live>0.) {
        float value=dot(original.rgb,vec3(.27,.59,.14));
        // Moonlight desaturates red roofs without lifting the black outlines.
        float moon=smoothstep(.54,.90,night);
        vec3 blue=vec3(.22,.34,.66)*value*(1.-cloudShadow);
        scene=mix(scene,blue,moon*live*.65);
        // Low-angle light warms bright surfaces. The shaded side stays cool.
        float gold=u_horizon.x, rose=u_horizon.y;
        float lit=smoothstep(.12,.70,value);
        vec3 horizon=mix(vec3(.065,.056,.14),vec3(.18,.124,.046),lit);
        scene+=live*value*(horizon*gold+vec3(.115,.057,.096)*rose);
    }
    // Sunlit edges of moving banks. Offset from the ground penumbra and
    // sheared by wind, with the brightest silver edge on the thin flank.
    if (u_cloud > 0.0 && live > 0.0) {
        vec2 sky = world - cloudDrift*1.55 + vec2(52.,-98.);
        float bank = cloudField(sky*vec2(.93,1.35));
        float curl = smoothNoise(sky/51.+bank*2.4);
        float cover = smoothstep(.76-.43*u_cloud,.93,bank+.18*(curl-.5));
        float silver = 4.*cover*(1.-cover);
        vec3 lit = mix(vec3(.13,.18,.26),vec3(.78,.84,.88),u_sun);
        scene=mix(scene,lit,(cover*.17+silver*.09)*u_cloud*live);
    }
    // Each emissive light is evaluated in PIXELS and can brighten only an
    // existing scene pixel; shadows, NPC admission and roofs stay external.
    if (u_has_glass) {
        vec3 pane = texture(u_glass,vec2(v_uv.x,1.-v_uv.y)).rgb;
        float warmth = .97+.045*sin(2.1*u_clock+.018*world.x);
        scene += pane*warmth*1.20*(.45+.65*night);
    }
    vec3 rainLight=vec3(0.0);
    for (int i=0;i<u_port_count;i++) {
        vec4 port=u_ports[i];
        vec2 delta=(topScreen-port.xy)/port.z;
        int axis=u_port_mask[i]>>25;
        vec2 forward=axis==0?vec2(0.,1.):axis==1?vec2(-1.,0.):axis==2?vec2(0.,-1.):vec2(1.,0.);
        vec2 q=vec2(dot(delta,vec2(forward.y,-forward.x)),dot(delta,forward));
        bool door=port.w>0.;
        if (abs(q.x)>1.2 || q.y>2.98 || q.y< (door ? -1.32 : -.12)) continue;
        float pulse=.96+.05*sin(3.7*u_clock+float(i)*2.3)+.025*sin(9.1*u_clock+float(i));
        if (door && q.y<0.) {
            float inset=1.-smoothstep(.12,.35,abs(q.x));
            if (axis!=0) inset*=smoothstep(-.79,-.42,q.y);
            scene+=live*pulse*port.w*inset*smoothstep(-1.32,-.35,q.y)*vec3(.64,.29,.06);
            continue;
        }
        ivec2 cell=ivec2(floor(delta+vec2(2.5)-forward*.5));
        if ((u_port_mask[i] & (1<<(cell.y*5+cell.x)))==0) continue;
        float span=(door?.285:.17)+.18*q.y;
        float beam=1.-smoothstep(span*.48,span+.14+.15*q.y,abs(q.x));
        if (!door) {
            float sash=smoothstep(.025,.18,abs(q.x)/span);
            beam*=mix(.52,1.,sash)*(.64+.36*smoothstep(.02,.14,abs(q.y-.85)));
        }
        float edge=smoothstep(-.12,.09,q.y)*(1.-smoothstep(.10,door?2.95:2.56,q.y));
        vec2 uv=.5+delta*.16;
        vec2 tile=vec2(i%4,2+i/4);
        float shade=texture(u_local_map,(tile+clamp(uv,.003,.997))/vec2(4.,6.)).r;
        float flux=live*pulse*(door?port.w*.88:.72)*beam*edge*(1.-.98*shade);
        vec3 bounce=flux*(original.rgb*vec3(1.42,.82,.24)+vec3(.22,.098,.018));
        scene+=bounce*clamp(1.18-scene.r*.66,.38,1.);
        rainLight+=bounce*.42;
    }
    for (int i=0;i<8;i++) {
        if(i>=u_light_count)break;
        vec4 l=u_light_posrad[i];
        vec2 delta = (topScreen-l.xy)/max(1.0,l.z);
        float d=length(delta);
        float attenuation=pow(clamp(1.0-d,0.0,1.0),2.0)*l.w;
        bool projected = (u_projected & (1 << i)) != 0;
        bool lantern = (u_lanterns & (1 << i)) != 0;
        bool ember = (u_embers & (1 << i)) != 0;
        if (projected || lantern) {
            // Lantern glass sits 2.01 radii above the nominal cell center.
            vec4 wick = projected ? u_flame[i] : vec4(0.,-2.01,0.,.76);
            bool fringe = (u_spill_only & (1 << i)) != 0;
            bool running = (u_runners & (1<<i))!=0;
            float phase = u_clock*(running?8.7:4.3)+float(i)*1.93;
            float pulse = 1.+(running?.19:lantern?.04:.078)*(sin(phase)+.52*sin(phase*2.31));
            float flame = length(delta-wick.xy);
            float hot = 1.-smoothstep(.034,lantern?.26:.21,flame);
            vec3 glow = hot*vec3(1.,.81,.37)+exp(-2.75*flame*flame)*vec3(.64,.29,.052);
            float pool = 0.;
            vec2 uv = .5+delta*(.48/5.);
            if (all(greaterThanEqual(uv,vec2(0.))) && all(lessThan(uv,vec2(1.)))) {
                ivec2 cell = ivec2(floor(uv*5.));
                int bit = cell.y*5+cell.x;
                if ((!fringe && bit==12) || (u_light_spill[i] & (1<<bit))!=0) {
                    vec2 tile = vec2(i%4,i/4);
                    float shade = projected ?
                        texture(u_local_map,(tile+clamp(uv,.003,.997))/vec2(4.,6.)).r : 0.;
                    float dist = length(delta-mix(wick.zw,wick.xy,.27));
                    pool = exp(-(lantern?.080:.118)*dist*dist)*(1.-smoothstep(3.65,5.2,d))*(1.-.96*shade);
                    if (ember) pool*=1.-smoothstep(1.25,1.5/.48,d);
                    if (lantern || ember) {
                        // Feather the last admitted patch of road, without
                        // bleeding through a wall or into remembered terrain.
                        int mask = u_light_spill[i] | (fringe ? 0 : (1<<12));
                        vec2 edge = fract(uv*5.);
                        if (cell.x==0 || (mask & (1<<(bit-1)))==0) pool*=smoothstep(0.,.37,edge.x);
                        if (cell.x==4 || (mask & (1<<(bit+1)))==0) pool*=smoothstep(0.,.37,1.-edge.x);
                        if (cell.y==0 || (mask & (1<<(bit-5)))==0) pool*=smoothstep(0.,.37,edge.y);
                        if (cell.y==4 || (mask & (1<<(bit+5)))==0) pool*=smoothstep(0.,.37,1.-edge.y);
                    }
                }
            }
            // Keep the core visible at the raised wick but stop the halo
            // outside of the admitted light footprint.
            if (fringe || (pool==0. && flame>1.)) glow = vec3(0.);
            vec3 bounce = pool*(original.rgb*vec3(1.64,.91,.32)+vec3(.15,.066,.014));
            scene += live*l.w*pulse*(glow+bounce*(.25+.80*night)*clamp(1.15-scene.r*.65,.4,1.));
            rainLight += live*(glow+bounce)*.42;
            continue;
        }
        if (u_light_spill[i]!=0 && d<5.) {
            ivec2 cell=ivec2(floor(delta*.48+vec2(.5)));
            int bit=(cell.y+2)*5+cell.x+2;
            if (bit==12 || (u_light_spill[i] & (1<<bit))!=0) {
                float pulse=.94+.04*sin(u_clock*5.6+float(i))+.02*sin(u_clock*12.1);
                // Fade at the outer edge of the one-cell ring around a low stack.
                float pool=1.-smoothstep(.0,ember ? 1.5/.48 : 5.,d);
                attenuation+=pool*pool*pulse*l.w*(.20+night*.87);
            }
        }
        scene += original.rgb * u_light_color[i] * attenuation*(0.65+0.25*night);
        // Only the visible source cell gets sparks. There is no fire object.
        if ((u_dawn_burns & (1 << i)) != 0 && d < 1.) {
            float phase=u_clock*5.2+float(i)*3.7;
            float h=.55-.5*delta.y;
            float sway=delta.x+.07*sin(phase+9.*h);
            float taper=.47-.38*h+.055*sin(phase*2.+15.*sway);
            float flame=(1.-smoothstep(.0,taper,abs(sway))) *
                smoothstep(.1,.35,h)*(1.-smoothstep(.54,.88,h));
            float sparks=0.;
            for (int j=0;j<9;j++) {
                float f=float(j);
                float rise=fract(phase*.19+f*.382);
                vec2 ember=vec2(.52*sin(f*7.8+rise*1.8),.44-1.33*rise);
                sparks+=(1.-smoothstep(.008,.065,length(delta-ember)))*(1.-rise*.65);
            }
            scene+=l.w*(1.-smoothstep(.82,1.,d))*
                (vec3(1.85,.68,.10)*flame+vec3(1.65,1.04,.36)*sparks);
        }
        rainLight += u_light_color[i]*attenuation*.16;
    }
    if (u_low_mist>0. && live>0.) {
        vec2 p=(world-vec2(9.,1.6)*u_clock-u_wind*13.*u_clock)/vec2(245.,52.);
        float curl=smoothNoise(p*.76);
        float ribbon=smoothstep(.28,.8,smoothNoise(p+vec2(0.,curl*.8)));
        float veil=u_low_mist*(.12+.45*ribbon)*(.45+.55*curl);
        vec3 dawn=mix(vec3(.59,.64,.76),vec3(1.,.83,.60),.28+.48*ribbon);
        scene=mix(scene,dawn,veil*exposure);
    }
    if (u_fog>0.0 && live>0.0) {
        float mist = fogBank(world)*live;
        vec3 scattered = mix(vec3(.115,.17,.24),vec3(.75,.80,.83),u_sun);
        // Warm sources scatter into humid air only within their admitted footprint.
        scattered += rainLight*.55;
        scene=mix(scene,scattered,1.-exp(-1.34*mist));
    }
    // Three sparse depth bands vary spacing, fall speed, width and exposure.
    // Independent non-integral spacing breaks the old 10x38-pixel stripe grid.
    // No simulation RNG, extra particles/buffers, readback or world queries.
    if (u_rain>0.0) {
        float rain=rainStreak(world,vec2(17.,61.),255.,.75)*.45
                  +rainStreak(world+vec2(137.,61.),vec2(17.,71.),350.,1.0)*.70
                  +rainStreak(world+vec2(53.,193.),vec2(25.,109.),470.,1.4)*.85;
        // In drizzle, thin the drops rather than making them nearly invisible.
        vec3 rainColor=vec3(.60,.70,.76)*(.095+.26*u_sun)+rainLight;
        scene+=rainColor*min(1.10,rain)*sqrt(u_rain)*exposure;
    }
    if (u_snow>0.) {
        float snow=snowFlake(world,.74)*.54+snowFlake(world+vec2(120.,37.),1.28)*.78;
        scene+=vec3(.76,.85,.91)*snow*u_snow*(.25+.37*u_sun)*exposure;
    }
    // Fully opaque full-window presentation; HUD ownership remains caller-side.
    fragColor=vec4(clamp(frontier(scene,world,clear),0.0,1.0),1.0);
}
