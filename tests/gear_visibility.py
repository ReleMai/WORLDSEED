"""Check the original art to decide when a single slot can be fully hidden."""
import pygame as pg

from worldseed.presentation.player_sprites import DIRECTIONS, sheet


def hidden_wrist(sex, pose, slot):
    if pose.dx == 0 or pose.action not in ('walk', 'idle'):
        return False
    far = (('offhand', 'left_hand', 'left_arm', 'left_ring') if pose.dx > 0 else
           ('hand', 'right_hand', 'right_arm', 'right_ring'))
    if slot not in far:
        return False
    col = DIRECTIONS.index((pose.dx, pose.dy))
    row = pose.phase+1 if pose.action == 'walk' else 0
    gloves = sheet(pg, sex, 'plated_mining_gauntlets').subsurface((col*96, row*96, 96, 96))
    return len(pg.mask.from_surface(gloves, 0).connected_components(10)) == 1
