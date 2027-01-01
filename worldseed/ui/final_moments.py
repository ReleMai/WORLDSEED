"""A bounded last view of the player before the living checkpoint reloads."""
from dataclasses import replace

from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import model_surface, player_look
from worldseed.presentation.fall_motion import SECONDS


def play(term, sim):
    if getattr(term, '_reduced_motion', False) or getattr(term, 'screen', None) is None:
        return
    try:
        motion = getattr(term, '_local_motion', None)
        snapshot = getattr(term, '_snapshot', None)
        if motion and snapshot and snapshot.viewer_look:
            # Repaint only the admitted player and shadow. Do not request a
            # new scene from a session already unwinding after a fatal action.
            commands = term._world_commands
            term._room_entry = term._room_exit = None
            try:
                for pose in _frames(term, snapshot.viewer_look.pose):
                    term._world_commands = motion.animate(commands, 0, pose, reduced=True)
                    motion.settle = False
                    term.screen.fill((0, 0, 0, max(0, pose.phase-4) * 52))
                    term.pg.display.flip()
            finally:
                term._world_commands = commands
        else:
            # Software frames are already flattened. Isolate the equipped
            # character against a dark background instead of drawing it twice.
            look = player_look(sim.state)
            stage = term.screen.get_rect()
            for pose in _frames(term, look.pose):
                term.screen.fill((20, 24, 28))
                image = model_surface(term.pg, replace(look, pose=pose), min(288, stage.h))
                term.screen.blit(image, image.get_rect(center=stage.center))
                term.pg.display.flip()
    except Exception as exc:
        # A lost display or a failed texture cannot prevent checkpoint recovery.
        sim.debug.exception('death_animation', exc)


def _frames(term, original):
    first = 3 if original.action == 'downed' else 0
    for phase in range(first, 8):
        term.pg.event.pump()
        yield Pose(original.dx, original.dy, 'die', phase)
        term.clock.tick(round(8 / SECONDS['die']))
