"""Read one completed outdoor frame without GL queries, synchronization or world access."""
from __future__ import annotations

from collections import Counter


def monitor_gpu(terminal):
    """Observe this disposable renderer only, after enter() and before the first draw.

    FrameReport.sprites counts input rows, including those completely clipped.
    Retain just the latest list the renderer itself uploads, and count outside
    the timed frame. Coverage and world passes share a texture bank.
    """
    renderer = terminal._world_renderer
    upload = renderer._upload_quads
    bank = renderer.bank
    pending_cover = None
    observation = terminal._market_frame = {}

    def observe(work, *, coverage=False):
        nonlocal pending_cover
        upload(work, coverage=coverage)
        # Texture bindings occur after the quad upload, inside the batch loop.
        if coverage:
            pending_cover = bank.evictions
        else:
            observation.update(
                work=work, cover=pending_cover is not None,
                evictions=bank.evictions if pending_cover is None else pending_cover,
            )
            pending_cover = None

    renderer._upload_quads = observe


def _actor_kind(uid):
    if uid == 'actor:gpu-viewer':
        return 'player'
    if uid.startswith('actor:caravan:'):
        role = uid.rsplit(':', 2)[-2]
        if role in ('leader', 'porter', 'guard'):
            return 'caravan_people'
        return {'ox': 'caravan_oxen', 'wagon': 'wagons'}.get(role, 'other')
    return {'npc': 'npcs', 'body': 'bodies', 'creature': 'creatures',
            'fallen': 'fallen_poses'}.get(uid.split(':', 2)[1], 'other')


def gpu_counts(terminal) -> dict[str, int]:
    """Visible means submitted with at least one pixel clip, before overdraw."""
    frame = terminal._market_frame
    report = terminal._world_report
    if terminal._snapshot.interior or len(frame['work']) != report.scissor_regions:
        raise ValueError('expected a completed outdoor world draw')
    # One SpriteCommand can submit many quads. Neither shadows nor extra
    # material passes count as additional people.
    sprites = {id(cmd): cmd for cmd, _clip in frame['work']}
    actors = {cmd.visual_id for cmd in sprites.values() if cmd.visual_id.startswith('actor:')}
    kinds = Counter(_actor_kind(uid) for uid in actors)
    coverage = terminal._precipitation_report if frame['cover'] else None
    return {
        **{'visible_' + name: kinds[name] for name in (
            'npcs', 'bodies', 'creatures', 'player', 'caravan_people',
            'caravan_oxen', 'wagons', 'fallen_poses', 'other')},
        'visible_people': kinds['npcs'] + kinds['caravan_people'],
        'prepared_actors': len(terminal._snapshot.actors),
        'prepared_commands': len(terminal._world_commands),
        'draw_commands': report.sprites,
        'submitted_sprites': len(sprites),
        'submitted_quads': report.scissor_regions,
        'draw_calls': report.draw_calls,
        'cover_draw_calls': coverage.draw_calls if coverage else 0,
        'cover_quads': coverage.scissor_regions if coverage else 0,
        'texture_uploads': report.textures_uploaded + (coverage.textures_uploaded if coverage else 0),
        'texture_reuses': report.textures_reused + (coverage.textures_reused if coverage else 0),
        'texture_evictions': terminal._world_renderer.bank.evictions - frame['evictions'],
        'texture_bytes': report.gpu_texture_bytes,
    }


def gpu_settings(terminal) -> dict:
    """Collect static settings once, outside the timed loop."""
    camera = terminal._snapshot.camera
    info = terminal._gl.info
    return {
        'resolution': [terminal.width, terminal.height],
        'viewport': [camera.width_px, camera.height_px],
        'zoom_px': terminal._tile_px,
        'effective_tile_px': camera.scale,
        'reduced_motion': terminal._reduced_motion,
        'frame_limit_hz': 120,
        'vsync_requested': False,
        'vsync_effective': None,
        'video_driver': terminal._native_pg.display.get_driver(),
        'gl_vendor': info.get('GL_VENDOR'),
        'gl_renderer': info.get('GL_RENDERER'),
        'gl_version': info.get('GL_VERSION'),
    }
