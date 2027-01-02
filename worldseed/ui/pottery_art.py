"""Wheel projection. Only the player's measured radii determine the silhouette."""
from functools import lru_cache
from math import atan, cos, exp, pi, sin, sqrt, tau


AXIS, BASE = 292, 387
_STUDIO = (100, 103, 412, 347)


def _color(rgb):
    return tuple(min(255, max(0, round(v))) for v in rgb)


@lru_cache(maxsize=128)
def _light_row(pg, tilt):
    """Sample the normal of a turning ring under a window and warm grazing light."""
    row = pg.Surface((192, 1), pg.SRCALPHA)
    up, side = sin(tilt / 20), cos(tilt / 20)
    for col in range(192):
        x = (col - 95.5) / 96
        z = sqrt(1 - x*x)
        key = max(0, (.56*z - .60*x)*side + .57*up)
        edge = max(0, (.97*x - .26*z)*side + .28*up)**3
        gloss = exp(-((x + .42)*7)**2 - ((up - .28)*3.2)**2)
        reflected = exp(-((x + .69)*17)**2 - ((up - .14)*3)**2)
        light = .25 + .78*key + .7*edge + .07*z
        shine = gloss*62 + reflected*27 + (1-z)**4 * 56
        row.set_at((col, 0), _color((223*light + shine, 129*light + shine + 4,
                                     81*light + shine + 9)))
    return row


def _radii(widths, height):
    # Cubic interpolation preserves the contact points. Clamp to the interval
    # so even a severe gouge cannot push the preview outside the measured wall.
    padded = (widths[0], *widths, widths[-1], widths[-1])
    for line in range(height + 1):
        i, part = divmod(line*(len(widths)-1), height)
        a, b, c, d = padded[i:i+4]
        t = part / height
        value = b + t * ((c-a) + t*((2*a-5*b+4*c-d) + t*(3*b-3*c+d-a))) / 2
        yield max(min(b, c), min(max(b, c), value))


@lru_cache(maxsize=1)
def _grain(pg):
    # A small repeatable grain tile keeps animation independent of game RNG.
    tile = pg.Surface((64, 64))
    for n in range(4096):
        v = 255 - ((n*317 ^ (n*n*103 >> 7)) % 18)
        tile.set_at((n % 64, n // 64), (v, v, v))
    return tile


def _lip(pg, body, radius, depth):
    """Rounded rolled lip and shadow inside the throat, in doubled pixels."""
    cx = body.get_width() // 2
    def oval(dy, inset, color):
        w = radius - inset
        h = depth - inset//4
        pg.draw.ellipse(body, color, (cx-w, depth-h+dy, 2*w, 2*h))
    oval(8, 0, (145, 68, 44))
    oval(6, 0, (204, 108, 65))
    oval(3, 0, (229, 144, 87))
    oval(0, 0, (245, 171, 113))
    oval(0, 4, (255, 204, 143))
    oval(1, 8, (211, 131, 85))
    oval(1, 11, (132, 66, 42))
    oval(3, 13, (78, 38, 28))
    # Light reaches the far right inner wall. Leave the near edge in shade.
    w, h = radius - 15, depth - 5
    for j in range(-h + 1, h):
        half = round(w*sqrt(1-(j/h)**2))
        u = (j+h)/(2*h)
        for k in range(14):
            v = k/14
            f = (1-u)**1.3 * (.25 + v*.83)
            y = depth + 3 + j
            x = cx - half + round(2*half*v)
            pg.draw.line(body, _color((58+135*f, 28+78*f, 21+50*f)),
                         (x, y), (x+round(2*half/14), y))


def _depth(radius):
    return min(15, max(5, round(.13*radius) + 1))


@lru_cache(maxsize=8)
def _body(pg, widths, height):
    """Draw twice actual size for smooth edges on small necks and steep shoulders."""
    center = max(widths)*2
    top, foot = 2*_depth(widths[0]), 2*_depth(widths[-1])
    length = height*2
    body = pg.Surface((center*2, length+top+foot), pg.SRCALPHA)
    rings = tuple(_radii(widths, length))
    normals = pg.Surface((192, length+foot), pg.SRCALPHA)
    for y in range(length+1):
        # Average the normal over a fingertip's width to round each transition.
        lo, hi = max(0, y-14), min(length, y+14)
        slope = 2*(rings[hi]-rings[lo]) / (hi-lo)
        tilt = round(20*atan(slope))
        normals.blit(_light_row(pg, tilt), (0, y))
    for j in range(1, foot):
        normals.blit(_light_row(pg, max(-27, tilt-j*2)), (0, length+j))

    # At a slight downward viewing angle the front of each lit ring projects
    # below its sides. Bend the light map only, retaining exact contact widths.
    curved = normals.copy()
    for x in range(192):
        dz = round((sqrt(1-((x-95.5)/96)**2)-.55)*center*.09)
        curved.blit(normals, (x, dz), (x, 0, 1, length+foot))
    for y, radius in enumerate(rings + (rings[-1],)*(foot-1)):
        r = round(radius*2)
        row = curved.subsurface((0, y, 192, 1))
        if y <= length:
            pg.transform.smoothscale(row, (r*2, 1), body.subsurface((center-r, top+y, 2*r, 1)))
        else:
            half = round(r*sqrt(1-((y-length)/foot)**2))
            body.blit(pg.transform.smoothscale(row, (r*2, 1)), (center-half, top+y),
                      (r-half, 0, 2*half, 1))

    # Throwing lines follow the curve of the front surface. RGB-only blends
    # preserve the alpha silhouette on undercuts.
    shade = pg.Surface(body.get_size())
    shade.fill((255, 255, 255))
    sheen = pg.Surface(body.get_size())
    for y in range(9, length-3, 9):
        r, d = round(2*rings[y]), 2*_depth(rings[y])
        box = pg.Rect(center-r, top+y-d+round(2*sin(y*.18)), 2*r, 2*d)
        tone = 232 + round(11*sin(y*.71))
        pg.draw.arc(shade, (tone,)*3, box, pi, 2*pi, 2)
        pg.draw.arc(sheen, (10, 8, 6), box.move(0, 2), pi*1.06, 1.76*pi, 1)
    body.blit(shade, (0, 0), special_flags=pg.BLEND_RGB_MULT)
    body.blit(sheen, (0, 0), special_flags=pg.BLEND_RGB_ADD)
    _lip(pg, body, 2*widths[0], top)
    return pg.transform.smoothscale(body, (center, body.get_height()//2))


def vessel_surface(pg, widths, height, phase=0.0, wet=55):
    """Return a tight transparent projection for either the wheel or a kiln slot."""
    body = _body(pg, tuple(widths), height).copy()
    # Slip and pores rotate with the clay, while the window reflection stays put.
    grain = _grain(pg)
    for x in range(round(512*(phase/tau))%64-64, body.get_width(), 64):
        for y in range(0, body.get_height(), 64):
            body.blit(grain, (x, y), special_flags=pg.BLEND_RGB_MULT)
    if wet < 50:
        tone = (50-wet)//2
        body.fill((tone, tone, tone), special_flags=pg.BLEND_RGB_ADD)
    elif wet > 55:
        body.fill((252-(wet-55)//2,)*3, special_flags=pg.BLEND_RGB_MULT)
    # Narrow slip ridges catch the window as they pass through the light.
    center = body.get_width()//2
    for i, r in enumerate(widths[2:-1], 2):
        strength = max(0, cos(phase*3+i*.47)) ** 3
        v = round(wet*.65*strength)
        x = center - round(r*.42)
        y = _depth(widths[0]) + round(height*i/(len(widths)-1)) + _depth(r)//2
        if y > 2*_depth(widths[0]):
            body.fill((v, v, v), (x-r//15, y, r//8, 1), special_flags=pg.BLEND_RGB_ADD)
    return body


@lru_cache(maxsize=1)
def _workroom(pg):
    """Out-of-focus window, drying shelf and worktop behind the sharp wheel."""
    scene = pg.Surface(_STUDIO[2:])
    scene.fill((45, 36, 28))
    for i in range(9):
        pg.draw.rect(scene, (66-i*4, 52-i*3, 38-i*2), (i*49, 0, 45, 275))
    for x in range(-16, 125, 47):
        for y in range(-30, 139, 61):
            pg.draw.rect(scene, (157-y//4, 151-y//3, 114-y//4), (x, y, 39, 51))
    for x in range(0, 110, 22):
        pg.draw.line(scene, (93, 91, 72), (42, 135), (x, 71+x%31), 4)
    pg.draw.rect(scene, (120, 87, 54), (0, 144, 129, 7))
    for row in (83, 194):
        pg.draw.rect(scene, (23, 21, 17), (237, row, 180, 22))
        pg.draw.rect(scene, (88, 62, 39), (237, row, 180, 7))
        for i, x in enumerate((267, 307, 360, 405)):
            h = 26 + (i*17 + row) % 41
            tint = (102, 61, 41) if i != 2 else (42, 56, 47)
            pg.draw.ellipse(scene, tint, (x-21, row-h, 42, h))
            pg.draw.rect(scene, tint, (x-9, row-h-9, 18, 26))
            pg.draw.ellipse(scene, (159, 114, 72), (x-13, row-h-10, 26, 6))
            pg.draw.ellipse(scene, (141, 100, 63), (x-16, row-h+6, 7, h//3))
    for x in range(5, 73, 7):
        pg.draw.line(scene, (140, 90, 52), (x, 152+x%24), (47, 260), 5)
    pg.draw.ellipse(scene, (103, 61, 39), (18, 215, 63, 62))
    pg.draw.rect(scene, (119, 74, 45), (18, 210, 61, 14))
    for y in range(263, 347, 14):
        pg.draw.rect(scene, (103-(y%9), 66, 41), (0, y, 412, 12))
    haze = pg.Surface((52, 44))
    for i in range(52):
        for j in range(44):
            light = exp(-((i-5)/15)**2 - ((j-5)/16)**2)
            haze.set_at((i, j), _color((73*light, 54*light, 36*light)))
    scene.blit(pg.transform.smoothscale(haze, scene.get_size()), (0, 0), special_flags=pg.BLEND_RGB_ADD)
    scene = pg.transform.gaussian_blur(scene, 5)
    # Seat the wheel on the bench with a soft contact shadow.
    for i in range(15):
        pg.draw.ellipse(scene, (90-5*i, 59-3*i, 37-2*i), (3+i, 273+i, 396-2*i, 86-2*i))
    return scene


@lru_cache(maxsize=1)
def _wheelhead(pg):
    head = pg.Surface((360, 80), pg.SRCALPHA)
    for y, color in ((17, (44, 27, 21)), (15, (112, 68, 42)), (13, (73, 44, 32)),
                     (10, (111, 69, 44)), (6, (80, 48, 34)), (3, (165, 111, 75)),
                     (1, (240, 191, 132)), (0, (170, 127, 87))):
        pg.draw.ellipse(head, color, (0, y, 360, 60))
    for r in range(177, 0, -1):
        h = max(1, round(r/6))
        value = 14*sin(r*.55) + 7*cos(3*r)
        if r in (173, 151, 120, 85):
            value -= 52
        pg.draw.ellipse(head, _color((185+value, 147+value, 108+value)),
                        (180-r, 30-h, 2*r, 2*h))
    return head


def draw_wheel(bench):
    pg, canvas, phase = bench.pg, bench.canvas, bench.phase
    canvas.blit(_workroom(pg), _STUDIO[:2])
    canvas.blit(_wheelhead(pg), (AXIS-180, BASE-30))
    for r, start, arc in ((165, 0, 1.2), (140, 1.7, .45), (156, 3, .84), (113, 4.6, 1.57)):
        box = pg.Rect(AXIS-r, BASE-r//6, r*2, r//3)
        pg.draw.arc(canvas, (151, 99, 68), box, start-phase, start+arc-phase, 3)
        pg.draw.arc(canvas, (220, 173, 126), box, start-phase, start+arc*.8-phase, 1)
    for i in range(46):
        angle = phase + 2.4*i
        radius = 107 + (i*37) % 67
        x = AXIS+round(radius*cos(angle))
        y = BASE+round(radius*sin(angle)/6)
        pg.draw.ellipse(canvas, (212, 177, 134) if i%2 else (127, 87, 57),
                        (x, y, 2+i%6, 1+i%3))
    widths, height = bench.work.widths, bench.pattern.height
    foot = widths[-1]
    for extra, color in ((15, (155, 108, 78)), (10, (126, 80, 57)), (4, (74, 42, 29))):
        w, h = foot+extra, _depth(foot)+extra//2
        pg.draw.ellipse(canvas, color, (AXIS-w+extra//2, BASE-h+2, 2*w, 2*h))
    clay = vessel_surface(pg, widths, height, phase, bench.controls[2])
    canvas.blit(clay, clay.get_rect(midtop=(AXIS, BASE-height-_depth(widths[0]))))
