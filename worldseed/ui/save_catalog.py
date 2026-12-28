"""Read-only save list shared by the title screen and the Windows launcher."""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
import json
import math
from pathlib import Path
import sqlite3
import time

from worldseed.config import SAVE_SCHEMA_VERSION


@dataclass(frozen=True, slots=True)
class SaveSummary:
    path: Path
    world_name: str
    player_name: str
    origin: str
    clock_minute: int
    turn: int
    last_saved: float
    engine_version: str
    valid: bool = True
    error: str = ""
    checkpoint: bool = True

    @property
    def resumable(self) -> bool:
        return self.valid and self.checkpoint

    @property
    def day(self) -> int:
        return max(1, self.clock_minute // 1440 + 1)

    @property
    def saved_label(self) -> str:
        return time.strftime('%Y-%m-%d %H:%M', time.localtime(self.last_saved)) if self.last_saved else 'unknown'


def inspect_save(path: Path) -> SaveSummary:
    """Exclude partial new-world files before offering Continue. Never open a writer."""
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=.2)) as db:
            meta = {key: json.loads(value) for key, value in db.execute(
                "SELECT key, value_json FROM world_meta WHERE key IN "
                "('save_schema','world_seed','world_name','turn','engine_version',"
                "'last_saved_at','player_name','player_origin')")}
            if not 1 <= int(meta['save_schema']) <= SAVE_SCHEMA_VERSION:
                raise ValueError('Incompatible save version')
            if not bytes.fromhex(meta['world_seed']):
                raise ValueError('Missing world seed')
            # Seed-only worlds remain available for explicit Load. Continue must
            # never drop the player into a fresh spawn after an interrupted save.
            position = db.execute("SELECT payload_json FROM components WHERE entity_id=1 AND kind='Position'").fetchone()
            if position:
                point = json.loads(position[0])
                for key in ('x', 'y'):
                    int(point[key])
            row = db.execute('SELECT payload_json FROM sim_state WHERE slot=1').fetchone()
            state = json.loads(row[0]) if row else {}
            if not isinstance(state, dict):
                raise ValueError('Invalid world state')
            stamp = float(meta.get('last_saved_at') or path.stat().st_mtime)
            if not math.isfinite(stamp) or stamp < 0:
                raise ValueError('Invalid checkpoint date')
            time.localtime(stamp)
            return SaveSummary(path, str(meta.get('world_name', path.stem)),
                               str(state.get('player_name', meta.get('player_name', 'Wanderer'))),
                               str(state.get('player_origin', meta.get('player_origin', 'wanderer'))),
                               int(state.get('clock_minute', 480)), int(meta.get('turn', 0)), stamp,
                               str(meta.get('engine_version', 'unknown')), checkpoint=bool(position))
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        return SaveSummary(path, path.stem, '?', '?', 0, 0, 0, '?', False, str(exc))


def list_saves(directory: Path) -> list[SaveSummary]:
    rows = (inspect_save(p) for p in directory.glob('*.db') if p.is_file() and not p.is_symlink())
    return sorted(rows, key=lambda s: (not s.resumable, not s.valid, -s.last_saved, s.path.name))
