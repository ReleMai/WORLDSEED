"""Local husbandry uses real creatures, active parcels and occupied troughs."""
from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64


def tend_pens(actors, minute, player):
    pens = getattr(actors.settlement_population, "active_pens", None)
    if not pens or player.z:
        return
    state = actors.state
    refresh = getattr(state.creatures, "refresh", None)
    # Look up only a local worker's current lease. Old or distant
    # reservations cannot attract a herd or slow down nearby movement.
    stations = {}
    for worker in actors.nearby_npcs(player, 64):
        if worker.occupation not in {"herder","farmer"} or not worker.tasks or worker.uid in state.interior_actors:
            continue
        lease = state.activity_reservations.get(worker.tasks[0].get("reservation_uid"))
        if (not lease or lease.phase != "husbandry" or lease.actor_uid != worker.uid
                or lease.status not in {"reserved", "active"}):
            continue
        approach = lease.use_x, lease.use_y
        present = lease.status == "active" and (worker.x,worker.y) == approach
        stations[lease.metadata["pen_id"]] = (approach, worker if present else None)
    for pen_id, (cells, members) in pens.items():
        # Keep the approach clear before the worker arrives at the trough.
        approach, keeper = stations.get(pen_id, (None, None))

        for index, uid in enumerate(members):
            animal = state.creatures.get(uid)
            if (not animal or animal.hp <= 0 or not animal.domestic or animal.pen_id != pen_id
                    or animal.z or (minute + index) % 2
                    or max(abs(player.x-animal.x), abs(player.y-animal.y)) > 64):
                continue
            start = WorldPos(animal.x, animal.y)
            if keeper and abs(start.x-keeper.x) + abs(start.y-keeper.y) == 1:
                animal.facing_dx, animal.facing_dy = keeper.x-start.x, keeper.y-start.y
                animal.panic = max(0, animal.panic-10)
                animal.alertness = max(0, animal.alertness-10)
                if animal.behavior in {"calm", "resting", "foraging", "drinking"}:
                    animal.behavior = "drinking"
                    animal.thirst = max(0, animal.thirst-5)
                continue

            draw = hash_u64(actors.seed, "pen-walk", uid, minute)
            if animal.behavior in {"calm", "resting", "foraging", "drinking"}:
                animal.behavior = "calm" if keeper else "foraging"
            if not keeper and draw % 3 == 0 and (start.x, start.y) != approach:
                continue
            choices = []
            for i, (dx,dy) in enumerate(((0,-1),(-1,0),(1,0),(0,1))):
                step = start.moved(dx,dy)
                if step == player or (step.x,step.y) == approach or (step.x,step.y) not in cells:
                    continue
                if not actors.movement_passable(animal, step, minute):
                    continue
                distance = abs(step.x-keeper.x)+abs(step.y-keeper.y) if keeper else 0
                choices.append((distance, (draw >> (8*i)) & 255, dx, dy))
            if choices:
                _, _, dx, dy = min(choices)
                animal.x += dx
                animal.y += dy
                animal.facing_dx, animal.facing_dy = dx, dy
                if refresh:
                    refresh(animal)
