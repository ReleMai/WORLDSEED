"""Both clients fit the same posts to the admitted fence cells."""
from worldseed.presentation.yard_art import fence, rail_mask


def is_fence(piece):
    return bool(piece and {'fence', 'gate'} & set(getattr(piece, 'tags', ())))


def connection_bits(key, cells, registry):
    def occupies(q):
        cell = cells.get(q)
        return cell is not None and is_fence(registry.settlement_pieces.get(cell.structure_piece_id))
    mask = rail_mask(key,occupies)
    # Legacy software expects the four low bits in compass order N E S W.
    return (mask&~15) | ((mask&4)>>2) | (mask&2) | ((mask&8)>>1) | ((mask&1)<<3)


def fence_surface(term, piece, size, bits):
    cache = getattr(term, '_fence_surface_cache', None)
    if cache is None:
        cache = term._fence_surface_cache = {}
    gate = 'gate' in set(getattr(piece, 'tags', ()))
    key = (gate,size,bits)
    if key not in cache:
        if len(cache) >= 256:
            cache.clear()
        mask = (bits&~15) | ((bits&8)>>3) | (bits&2) | ((bits&1)<<2) | ((bits&4)<<1)
        source = fence(term.pg,mask,gate)
        cache[key] = term.pg.transform.smoothscale(source,(size,size))
    return cache[key]
