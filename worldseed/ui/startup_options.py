"""Presentation preferences shared by title-screen and direct launches."""
from __future__ import annotations

import json

from worldseed.config import DEFAULT_SAVE_DIR
from worldseed.ui.widgets import MenuRow
from . import display_settings

OPTIONS_PATH = DEFAULT_SAVE_DIR / 'display.json'
OPTIONS = {
    **display_settings.OPTIONS,
    'hotbar': ('Hotbar position', ('Right edge', 'Above menus'),
               'Place quick equipment vertically at the right or horizontally above the menu buttons.'),
    'hotbar_visible': ('Show hotbar', (True, False),
                       'The arrow reopens the bar. Keys 1–8 still work when it is hidden.'),
    'zoom': ('Camera zoom', (28, 32, 36, 40, 44, 48, 52, 56),
             'Choose a starting tile size. The mouse wheel adjusts it during play. Large windows may limit the widest view.'),
    'background_audio': ('Background audio', (False, True),
                         'Keep music and ambience playing while minimized. The game still pauses.'),
    'music': ('Music volume', tuple(range(0,101,5)), 'Adjust only the soundtrack.'),
    'volume': ('Game volume', tuple(range(0, 101, 5)),
               'Adjust movement sounds, work, combat and ambient weather.'),
    'tooltips': ('HUD tips', (True, False),
                 'Show descriptions when the pointer rests on a toolbar button.'),
    'temperature': ('Temperature', ('Celsius', 'Fahrenheit'),
                    'Use the same temperature unit on the map and in local weather.'),
    'motion': ('Reduced motion', (False, True),
               'Still the title landscape and reduce motion in crafting and local character effects.'),
}


def _apply(term):
    from worldseed.ui.temperature import set_unit
    prefs = term.display_options
    set_unit(prefs.get('temperature'))
    term._tile_px = prefs['zoom']
    term._reduced_motion = prefs['motion']
    if 'volume' in prefs:
        sound = term._local_sound
        if not prefs['volume'] and sound.enabled:
            sound.quiet()
        sound.gain = prefs['volume'] / 100
        if getattr(sound, 'score', None):
            sound.score.volume = prefs.get('music',100)/100
            sound.score.level(sound)
        sound.enabled = bool(sound.gain and term.pg.mixer.get_init())


def read_settings():
    try:
        data = json.loads(OPTIONS_PATH.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load_options(term):
    sound = getattr(term, '_local_sound', None)
    prefs = dict(hotbar='Right edge', hotbar_visible=True, zoom=28, temperature="Celsius", tooltips=True, motion=term._reduced_motion)
    if sound is not None:
        prefs.update(volume=round(sound.gain * 100), background_audio=False, music=100)
    saved = read_settings()
    for key, default in prefs.items():
        value = saved.get(key) if isinstance(saved, dict) else None
        if type(value) is type(default) and value in OPTIONS[key][1]:
            prefs[key] = value
    term.display_options = {**getattr(term, 'display_options', {}), **prefs}
    _apply(term)


def option_rows(term):
    for key, (name, choices, hint) in OPTIONS.items():
        if key not in term.display_options:
            continue
        value = term.display_options[key]
        if isinstance(value, str):
            label = value
        elif isinstance(value, bool):
            label = 'On' if value else 'Off'
        else:
            label = str(value) + ('%' if key in ('volume', 'music', 'gui_scale') else ' px')
        yield MenuRow(key, name, hint), label


def change_option(term, key, direction):
    is_display = key in display_settings.OPTIONS
    choices = display_settings.choices(term, key) if is_display else OPTIONS[key][1]
    current = term.display_options[key]
    if key in ('volume','music'):
        index = min(range(len(choices)), key=lambda i: abs(choices[i] - current))
        index = max(0, min(len(choices) - 1, index + direction))
    else:
        index = (choices.index(current) + direction) % len(choices)
    if is_display:
        error = display_settings.change(term, key, choices[index])
        if error:
            return error
    else:
        term.display_options[key] = choices[index]
        if key not in ('hotbar', 'hotbar_visible'):
            _apply(term)
    return save_settings(term)


def save_settings(term):
    try:
        OPTIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
        # Preserve graphics-backend-specific settings when using the fallback.
        settings = read_settings()
        settings.update(term.display_options)
        tmp = OPTIONS_PATH.with_suffix('.tmp')
        tmp.write_text(json.dumps(settings), encoding='utf-8')
        tmp.replace(OPTIONS_PATH)
    except OSError:
        return 'Changed for this session. Could not save preferences.'
    return ''
