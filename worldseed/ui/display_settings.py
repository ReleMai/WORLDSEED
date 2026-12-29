"""Window ownership and shared physical-to-logical display coordinates."""
from __future__ import annotations

MODES = ('Fullscreen', 'Windowed fullscreen', 'Windowed')
DEFAULTS = dict(mode=MODES[0], resolution='Auto', gui_scale=100, cursor=48)
OPTIONS = {
    'mode': ('Display mode', MODES, 'Use exclusive fullscreen, a borderless desktop or a resizable window.'),
    'resolution': ('Resolution', (), 'Auto follows your monitor. Windowed fullscreen scales the image to the desktop.'),
    'gui_scale': ('GUI scale', (75, 90, 100, 110, 125, 150, 175, 200),
                  'Larger values enlarge the interface. The smallest menus still need room to fit.'),
    'cursor': ('Cursor size', (36, 48, 60), 'Change the size of the brass pointer independently of the interface.'),
}
COMMON = ((960, 540), (1024, 576), (1280, 720), (1280, 800), (1366, 768),
          (1440, 900), (1600, 900), (1920, 1080), (2560, 1440), (3840, 2160))


def choices(term, key, mode=None):
    if key != 'resolution':
        return OPTIONS[key][1]
    mode = mode or term.display_options['mode']
    w, h = term._desktop
    sizes = set(term._monitor_modes)
    if mode != MODES[0]:
        sizes.update(COMMON)
    if mode == MODES[2]:
        w, h = w-16, h-48
    values = sorted((x, y) for x, y in sizes if 800 <= x <= w and 520 <= y <= h)
    return ('Auto', *(f'{x}x{y}' for x,y in values))


def target(term, prefs):
    w, h = term._desktop
    if prefs['resolution'] != 'Auto':
        return tuple(map(int, prefs['resolution'].split('x')))
    if prefs['mode'] == MODES[2]:
        return min(w, max(800, w*4//5)), min(h, max(520, h*4//5))
    return w, h


def logical_size(term, width, height):
    """Record the native viewport and derive a bounded, undistorted drawing size."""
    w, h = max(1, int(width)), max(1, int(height))
    term._output_size = w, h
    prefs = getattr(term, 'display_options', DEFAULTS)
    ratio = 100 / prefs.get('gui_scale', 100)
    if prefs.get('mode') == MODES[1] and prefs['resolution'] != 'Auto':
        # Do not stretch UI or hit boxes when the render aspect differs.
        x, y = target(term, prefs)
        ratio *= min(x/w, y/h)
    ratio = min(3840/w, 2160/h, max(min(1, max(800/w, 520/h)), ratio))
    return max(1, round(w * ratio)), max(1, round(h * ratio))


def logical_point(term, pos):
    w, h = term._output_size
    return pos[0]*term.width//w, pos[1]*term.height//h


def logical_event(term, pg, event):
    size = getattr(term, '_output_size', None)
    if not hasattr(event, 'pos') or not size or size == (term.width, term.height):
        return event
    attributes = dict(event.dict, pos=logical_point(term, event.pos))
    if hasattr(event, 'rel'):
        dx, dy = event.rel
        attributes['rel'] = round(dx*term.width/size[0]), round(dy*term.height/size[1])
    return pg.event.Event(event.type, attributes)


def camera_pixels(term, pixels):
    """Keep the requested world zoom independent of the interface scale."""
    width = getattr(term, '_output_size', (term.width, term.height))[0]
    return max(12, round(pixels * term.width / width))


def open_window(term, pg, flags=0, *, forced=False):
    from .startup_options import read_settings
    term._desktop = pg.display.get_desktop_sizes()[0]
    modes = pg.display.list_modes()
    term._monitor_modes = tuple(modes) if modes and modes != -1 else (term._desktop,)
    forced = forced or pg.display.get_driver() == 'dummy' or (term.width, term.height) != (1280, 800)
    saved = {} if forced else read_settings()
    prefs = term.display_options = dict(DEFAULTS)
    for key, default in DEFAULTS.items():
        value = saved.get(key)
        if type(value) is type(default) and value in choices(term, key):
            prefs[key] = value
    if forced:
        prefs['mode'] = MODES[2]
    mode = prefs['mode']
    size = (term.width, term.height) if forced else target(term, prefs)
    if mode == MODES[1]:
        size = term._desktop
    style = {MODES[0]: pg.FULLSCREEN, MODES[1]: pg.NOFRAME, MODES[2]: pg.RESIZABLE}
    try:
        pg.display.set_mode(size, flags | style[mode])
        if mode == MODES[1]:
            pg.Window.from_display_module().set_fullscreen(desktop=True)
    except (pg.error, ValueError, AttributeError):
        if forced or mode == MODES[2]:
            raise
        prefs.update(mode=MODES[2], resolution='Auto')
        pg.display.set_mode(target(term, prefs), flags | pg.RESIZABLE)
    if not forced and prefs['mode'] == MODES[2]:
        window = pg.Window.from_display_module()
        window.minimum_size = min(size[0], 800), min(size[1], 520)
    term.width, term.height = logical_size(term, *pg.display.get_window_size())
    pg.mouse.set_visible(True)
    return term.width, term.height


def _switch(term, pg, prefs):
    # Keep SDL's single OpenGL context, materials and retained UI textures alive.
    window = pg.Window.from_display_module()
    mode = prefs['mode']
    window.set_windowed()
    window.minimum_size = (1, 1)
    window.borderless = mode == MODES[1]
    window.resizable = mode == MODES[2]
    window.size = target(term, prefs) if mode != MODES[1] else term._desktop
    if mode != MODES[2]:
        window.set_fullscreen(desktop=mode == MODES[1])
    else:
        w, h = term._desktop
        window.minimum_size = (min(w, 800), min(h, 520))
        window.position = (max(0, (w-window.size[0])//2), max(24, (h-window.size[1])//2))
    # Drop only intermediate resize notifications generated by this transition.
    pg.event.pump()
    pg.event.clear([pg.VIDEORESIZE, pg.WINDOWRESIZED])


def change(term, key, value):
    from .field_cursor import set_pointer
    pg = term._native_pg
    prefs = term.display_options
    old = prefs.copy()
    prefs[key] = value
    if key == 'cursor':
        set_pointer(pg, size=value)
        return ''
    if prefs['resolution'] not in choices(term, 'resolution'):
        prefs['resolution'] = 'Auto'
    try:
        if key == 'mode' or (key == 'resolution' and prefs['mode'] != MODES[1]):
            _switch(term, pg, prefs)
    except (pg.error, ValueError, AttributeError):
        prefs.update(old)
        try:
            _switch(term, pg, prefs)
        except (pg.error, ValueError, AttributeError):
            pass
        term._resize(*pg.display.get_window_size())
        return 'This display mode is unavailable. Try another resolution.'
    term._resize(*pg.display.get_window_size())
    term._last_mouse = logical_point(term, pg.mouse.get_pos())
    return ''


class Events:
    """Translate each physical event once, before any widget or game hit test."""
    def __init__(self, owner):
        self.owner = owner
        self.native = owner._native_pg.event

    def __getattr__(self, name):
        return getattr(self.native, name)

    def _accept(self, event):
        return logical_event(self.owner, self.owner._native_pg, event)

    def poll(self):
        return self._accept(self.native.poll())

    def wait(self, *args):
        return self._accept(self.native.wait(*args))

    def get(self, *args, **kwargs):
        return [result for event in self.native.get(*args, **kwargs)
                if (result := self._accept(event)).type != self.owner._native_pg.NOEVENT]


class _SoftwareDisplay:
    def __init__(self, owner):
        self.owner = owner
        self.native = owner._native_pg.display

    def __getattr__(self, name):
        return getattr(self.native, name)

    def flip(self):
        screen = self.owner.screen
        dest = self.native.get_surface()
        if screen is not dest:
            self.owner.pg.transform.smoothscale(screen, dest.get_size(), dest)
        self.native.flip()

    def update(self, *args, **kwargs):
        if self.owner.screen is self.native.get_surface():
            self.native.update(*args, **kwargs)
        else:
            self.flip()


class SoftwareAPI:
    def __init__(self, owner):
        self.native = owner._native_pg
        self.display = _SoftwareDisplay(owner)
        self.event = Events(owner)

    def __getattr__(self, name):
        return getattr(self.native, name)
