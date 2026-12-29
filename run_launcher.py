"""WORLDSEED desktop launcher. No game state or network access is needed to play."""
from __future__ import annotations

import argparse
from concurrent.futures import CancelledError
import json
import os
from pathlib import Path
from queue import Queue
import subprocess
import sys
from threading import Event, Thread
import time

import pygame as pg

from worldseed.config import ENGINE_VERSION
from worldseed.runtime_paths import mark_game_running, windows_runtime
from worldseed.ui.launcher_updates import download, fetch_updates, ReleaseError, SHA, verify_archive, INSTALLED
from worldseed.ui.launcher_view import ART, LauncherView, MUTED, NOTES, ROWS, SIZE, font, page_notes
from worldseed.ui.save_catalog import list_saves

FROZEN = getattr(sys, 'frozen', False)
ROOT = Path(sys.executable if FROZEN else __file__).resolve().parent
RUNTIME = windows_runtime() if FROZEN else ROOT
NO_CONSOLE = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def installed_commit():
    try:
        if FROZEN:
            commit = json.loads((ROOT / 'GPU_BUILD.json').read_text(encoding='utf-8'))['commit']
        else:
            commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True, timeout=2,
                                             cwd=ROOT, creationflags=NO_CONSOLE).strip()
        return commit if SHA.fullmatch(commit) else ''
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        return ''


def start_game(save=None):
    command = [str(ROOT / 'WORLDSEED_GPU.exe')] if FROZEN else [sys.executable, str(ROOT / 'run_worldseed_gpu.py')]
    if save:
        command.append('--continue-save=' + save.path.name)
    return subprocess.Popen(command, cwd=ROOT, creationflags=NO_CONSOLE,
                            env={**os.environ, 'PYINSTALLER_RESET_ENVIRONMENT': '1'})


def install_update(path, update):
    """Only the per-user setup may service an enrolled installation."""
    if (not FROZEN or not update.installer or update.version <= INSTALLED
            or update.expires <= time.time() or not (ROOT / 'installed.ini').is_file()
            or path != RUNTIME / 'Updates' / update.filename or path.is_symlink()):
        raise ReleaseError('Check for updates again.')
    verify_archive(path, update)
    subprocess.Popen([str(path), '/SILENT', '/SUPPRESSMSGBOXES', '/NORESTART',
                      '/UPDATE=1', '/DIR=' + str(ROOT)], cwd=RUNTIME, creationflags=NO_CONSOLE,
                     env={**os.environ, 'PYINSTALLER_RESET_ENVIRONMENT': '1'})


class Launcher:
    def __init__(self):
        self.commit = installed_commit()
        self.build = 'Version ' + ENGINE_VERSION
        self.enrolled = FROZEN and (ROOT / 'installed.ini').is_file()
        self.save = next((s for s in list_saves(RUNTIME / 'saves') if s.resumable), None)
        self.focus = 'play'
        self.page = 0
        self.pages = page_notes(NOTES)
        self.error = ''
        self.status = 'Ready to play'
        self.status_color = MUTED
        self.update_label = 'Check for updates'
        self.results = Queue()
        self.cancel = Event()
        self.busy = False
        self.update = None
        self.folder = None
        self.child = None

    def enabled(self, key):
        if self.child:
            return False
        if self.busy and self.update:
            return key == 'update' and not self.cancel.is_set()
        return {'continue': self.save is not None, 'previous': self.page > 0,
                'next': self.page + 1 < len(self.pages), 'update': not self.busy}.get(key, True)

    def move(self, step):
        start = next((i for i, row in enumerate(ROWS) if row.key == self.focus), 0)
        for n in range(1, len(ROWS) + 1):
            key = ROWS[(start + step * n) % len(ROWS)].key
            if self.enabled(key):
                self.focus = key
                break

    def _fetch(self, update):
        try:
            if update:
                path = download(update, RUNTIME / 'Updates', cancel=self.cancel,
                                progress=lambda count: self.results.put(('progress', count)))
                self.results.put(('download', path))
            else:
                self.results.put(('feed', fetch_updates(self.commit, ROOT, RUNTIME)))
        except ReleaseError as error:
            self.results.put(('rejected', str(error)))
        except CancelledError:
            self.results.put(('cancelled', None))
        except Exception:
            self.results.put(('error', 'Download failed. Try again.' if update else 'Offline or busy. Try again later.'))

    def tick(self):
        if self.child:
            result = self.child.poll()
            if result is None:
                return time.monotonic() - self.started < 3
            if result == 0:
                return False
            self.child = None
            self.error = 'Could not start the game. See WORLDSEED logs.'
        while not self.results.empty():
            kind, value = self.results.get_nowait()
            if kind == 'progress':
                if not self.cancel.is_set():
                    self.status = f'{value / 1e6:.1f} of {self.update.size / 1e6:.1f} MB   /   {value * 100 // self.update.size}%'
                continue
            self.busy = False
            self.status_color = MUTED
            self.update_label = 'Check for updates'
            if kind == 'cancelled':
                self.status = 'Download cancelled.'
                self.update_label = 'Download update'
            elif kind in ('error', 'rejected'):
                if kind == 'rejected':
                    self.update = None
                self.status = value
                self.status_color = (242, 178, 134)
                if self.update:
                    self.update_label = 'Retry download'
            elif kind == 'download':
                if self.cancel.is_set():
                    self.status = 'Download cancelled.'
                    self.update_label = 'Download update'
                elif self.enrolled and self.update.installer and not self.child:
                    try:
                        install_update(value, self.update)
                        return False
                    except (OSError, ReleaseError):
                        self.status = 'Installation failed. Check again.'
                        self.update = None
                else:
                    self.folder = value.parent
                    self.status = 'Verified. Open setup.' if self.update.installer else 'Verified. Extract into a new folder.'
                    self.update_label = 'Open downloads'
            else:
                notes, self.status, self.update = value
                self.pages = page_notes(notes + list(NOTES))
                self.page = 0
                if self.update:
                    self.update_label = 'Download update'
                    if self.enrolled and self.update.installer and not self.child:
                        self.activate('update')
        return True

    def activate(self, key):
        if not self.enabled(key):
            return
        self.error = ''
        if key in ('next', 'previous'):
            self.page += 1 if key == 'next' else -1
        elif key == 'update':
            if self.busy:
                self.cancel.set()
                self.status = 'Cancelling…'
                return
            if self.folder:
                try:
                    os.startfile(self.folder)
                except OSError:
                    self.status = 'See WORLDSEED / Updates.'
                return
            self.busy = True
            self.cancel.clear()
            self.status = 'Downloading update…' if self.update else 'Checking Windows builds…'
            self.update_label = 'Cancel download' if self.update else 'Checking…'
            Thread(target=self._fetch, args=(self.update,), daemon=not self.update).start()
        elif key in ('play', 'continue'):
            try:
                self.child = start_game(self.save if key == 'continue' else None)
                self.started = time.monotonic()
            except OSError:
                self.error = 'Keep the launcher beside WORLDSEED_GPU.exe.'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshot', type=Path, help='Save one launcher frame, then exit without starting the game')
    args = parser.parse_args(argv)
    pg.display.init()
    pg.font.init()
    try:
        pg.display.set_caption('WORLDSEED  /  Launcher')
        pg.display.set_icon(pg.transform.smoothscale(pg.image.load(str(ART / 'worldseed.png')), (64, 64)))
        w, h = pg.display.get_desktop_sizes()[0]
        scale = min(1, (w-32)/SIZE[0], (h-80)/SIZE[1]) if w and h else 1
        size = tuple(round(side * scale) for side in SIZE)
        screen = pg.display.set_mode(size)
        from worldseed.ui.field_cursor import set_pointer
        view, state = LauncherView(), Launcher()
        if state.enrolled and not args.screenshot:
            mark_game_running(launcher=True)
            state.activate('update')
        try:
            settings = json.loads((RUNTIME / 'saves' / 'display.json').read_text(encoding='utf-8'))
            still = isinstance(settings, dict) and settings.get('motion') is True
        except (OSError, ValueError):
            settings, still = {}, False
        size_pref = settings.get('cursor') if isinstance(settings, dict) else None
        set_pointer(pg, size=size_pref if size_pref in (36, 48, 60) else 48)
        clock = pg.time.Clock()
        held = None
        last = None
        while state.tick():
            for event in pg.event.get():
                if event.type == pg.QUIT or event.type == pg.KEYDOWN and event.key == pg.K_ESCAPE:
                    state.cancel.set()
                    return 0
                if event.type == pg.KEYDOWN:
                    if event.key in (pg.K_UP, pg.K_DOWN, pg.K_TAB):
                        backwards = event.key == pg.K_UP or event.key == pg.K_TAB and event.mod & pg.KMOD_SHIFT
                        state.move(-1 if backwards else 1)
                    elif event.key in (pg.K_RETURN, pg.K_SPACE, pg.K_KP_ENTER):
                        state.activate(state.focus)
                    elif event.key in (pg.K_LEFT, pg.K_RIGHT):
                        state.activate('next' if event.key == pg.K_RIGHT else 'previous')
                if event.type == pg.MOUSEWHEEL:
                    state.activate('next' if event.y < 0 else 'previous')
                if event.type in (pg.MOUSEMOTION, pg.MOUSEBUTTONDOWN, pg.MOUSEBUTTONUP):
                    cursor = tuple(round(v / scale) for v in event.pos)
                    hit = next((k for k, r in view.rects.items() if r.collidepoint(cursor) and state.enabled(k)), None)
                    if hit:
                        state.focus = hit
                    if event.type == pg.MOUSEBUTTONDOWN and event.button == 1:
                        held = hit
                    if event.type == pg.MOUSEBUTTONUP and event.button == 1:
                        if held and held == hit:
                            state.activate(hit)
                        held = None
                if event.type in (pg.WINDOWEXPOSED, pg.WINDOWRESTORED):
                    last = None
            phase = view.gallery.phase(pg.time.get_ticks(), still)
            frame = (phase, view.gallery.tick, state.focus, state.page, state.status, state.error, state.child, state.busy)
            if frame != last:
                canvas = view.render(state, phase)
                if args.screenshot:
                    pg.image.save(canvas, str(args.screenshot))
                    return 0
                screen.blit(canvas if size == SIZE else pg.transform.smoothscale(canvas, size), (0, 0))
                pg.display.flip()
                last = frame
            clock.tick(30)
        return 0
    finally:
        font.cache_clear()
        pg.quit()


if __name__ == '__main__':
    raise SystemExit(main())
