from __future__ import annotations

import time
from contextlib import contextmanager

from worldseed.config import REALTIME_MAX_CATCHUP_MINUTES, REALTIME_SECONDS_PER_GAME_MINUTE


# UI tokens and stored selections are pace slots, not multipliers.
PACE = {1: 1, 2: 4, 3: 8}


class RealtimeSimulationDriver:
    """Convert monotonic wall time into bounded authoritative game minutes.

    The UI owns neither the clock nor simulation effects.  It only asks this
    controller to pump; the controller calls the simulation's explicit
    real-time advancement API.  Supplying ``now`` keeps the conversion fully
    testable without sleeping.
    """

    def __init__(self, simulation, *, seconds_per_game_minute: float = REALTIME_SECONDS_PER_GAME_MINUTE,
                 max_catchup_minutes: int = REALTIME_MAX_CATCHUP_MINUTES):
        self.simulation = simulation
        self.seconds_per_game_minute = max(0.05, float(seconds_per_game_minute))
        self.max_catchup_minutes = max(1, int(max_catchup_minutes))
        self._last = None
        self._accumulator = 0.0
        self.paused = False
        self.speed = 1
        self._pause_depth = 0

    @property
    def effective_paused(self) -> bool:
        """Explicit pause, scoped UI/focus holds and combat are independent."""
        return bool(self.paused or self._pause_depth or
                    getattr(self.simulation, 'combat_active', lambda: False)())

    def reset_baseline(self, now: float | None = None) -> None:
        """Discard elapsed presentation time without changing player controls."""
        self._last = time.monotonic() if now is None else float(now)
        self._accumulator = 0.0

    def resume(self, now: float | None = None) -> None:
        self.paused = False
        self.reset_baseline(now)

    def set_speed(self, speed: int, now: float | None = None) -> None:
        """Change pace without releasing an explicit pause or a scoped hold."""
        if type(speed) is not int or speed not in (1, 2, 3):
            raise ValueError('Choose speed button 1, 2 or 3.')
        if speed != self.speed:
            self.speed = speed
            self.reset_baseline(now)

    def play(self, speed: int, now: float | None = None) -> None:
        """An explicit speed click releases manual pause, never combat or modal holds."""
        self.set_speed(speed, now)
        if self.paused:
            self.resume(now)

    @property
    def multiplier(self):
        return PACE[self.speed]

    def toggle_pause(self, now: float | None = None) -> bool:
        if self.paused:
            self.resume(now)
        else:
            self.pause()
        return self.paused

    def resume_for_movement(self, now: float | None = None) -> None:
        """Walking cancels fast-forward while preserving all pause owners."""
        self.set_speed(1, now)

    def pause(self) -> None:
        self.paused = True
        self._last = None
        self._accumulator = 0.0

    @contextmanager
    def pause_realtime(self):
        """Hold the clock without changing an existing explicit pause.

        Conversation routes can acquire nested holds. Wall time spent reading
        is discarded even when nobody pumps the driver while the route is open;
        release starts a fresh baseline rather than catching up that interval.
        Explicit pause/resume and combat retain their own pause semantics.
        """
        self._pause_depth += 1
        self._last = None
        self._accumulator = 0.0
        try:
            yield
        finally:
            self._pause_depth -= 1
            self._last = None if self.paused or self._pause_depth else time.monotonic()
            self._accumulator = 0.0

    def pump(self, now: float | None = None) -> int:
        current = time.monotonic() if now is None else float(now)
        combat_active=getattr(self.simulation,'combat_active',lambda:False)
        if self.paused or self._pause_depth or combat_active():
            self._last = current
            self._accumulator = 0.0
            self._combat_paused=bool(combat_active())
            return 0
        if getattr(self,'_combat_paused',False):
            # The last threat disappeared during an action/menu. Start a fresh
            # wall-clock baseline instead of replaying time spent deciding.
            self._combat_paused=False
            self._last=current
            self._accumulator=0.0
            return 0
        if self._last is None:
            self._last = current
            return 0
        elapsed = max(0.0, current - self._last)
        self._last = current
        self._accumulator += elapsed * self.multiplier
        minutes = int(self._accumulator / self.seconds_per_game_minute)
        if minutes <= 0:
            return 0
        minutes = min(minutes, self.max_catchup_minutes)
        self._accumulator -= minutes * self.seconds_per_game_minute
        # Discard excess backlog after a stall.  Offline advancement owns long
        # absences; an unfocused window must not burst through hours on return.
        cap = self.seconds_per_game_minute * self.max_catchup_minutes
        self._accumulator = min(self._accumulator, cap)
        advanced=self.simulation.advance_realtime(minutes)
        if combat_active():
            self._accumulator=0.0
            self._combat_paused=True
        # Older adapters did not return elapsed minutes; keep their pump API.
        return minutes if advanced is None else int(advanced)
