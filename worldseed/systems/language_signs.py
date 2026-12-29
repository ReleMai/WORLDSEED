"""Short inscriptions attached to existing boards, posts and trade plaques."""
from worldseed.core.coords import WorldPos
from .state import pos_key
from . import language

# Each set has a recognisable object painted beside a short written message.
PLAQUES = {
    "smithy": ("iron fire tools", "An anvil and a pair of tongs"),
    "market": ("market trade coin", "Crossed scales"),
    "inn": ("food drink night", "A jug beside a bed"),
    "brewery": ("drink cup barrel", "A foaming mug"),
    "bakery": ("bread flour oven", "A loaf on a peel"),
    "mill": ("grain flour sack", "A stone wheel"),
    "tannery": ("leather work hide", "A stretched hide"),
    "weavery": ("cloth thread work", "A shuttle"),
    "fishery": ("fish river water", "A fish and a net"),
    "butcher": ("meat knife fire", "A cleaver"),
    "shrine": ("sun light hope", "A lit candle"),
    "clinic": ("help rest medicine", "A mortar"),
    "archive": ("book story read", "An open book"),
    "library": ("book story read", "An open book"),
    "school": ("learn read write", "A quill"),
    "barracks": ("guard gate watch", "A shield"),
    "watchhouse": ("guard gate watch", "A shield"),
    "pottery": ("cup clay fire", "A clay pot"),
    "workshop": ("tools work trade", "A hammer"),
    "board": ("town work help", "A list of notices"),
    "post": ("road gate town", "An arrow"),
}


def identify(shell, cell, board):
    if board:
        return board, "board"
    if shell and getattr(shell,"function","") in PLAQUES:
        return shell.settlement_id, shell.function
    if cell and {getattr(cell,"fixture_piece_id",""),getattr(cell,"structure_piece_id","")} & {
            "core:signpost_piece","core:profession_sign_piece"}:
        return cell.settlement_id, "post"
    return None


def examine(sim, cmd):
    p = sim.player_pos
    if (sim.interiors.player_presence() or cmd.z != p.z or cmd.z != 0
            or abs(cmd.x-p.x)+abs(cmd.y-p.y)>2
            or pos_key(cmd.x,cmd.y,cmd.z) not in sim.visible_tiles_set):
        return "Stand within two tiles of a sign you can see."
    physical = sim.settlement_physicalization
    point = WorldPos(cmd.x,cmd.y,cmd.z)
    sign = identify(physical.shell_at(point),physical.cell_at(point),physical.board_at(point))
    town = sim.state.settlements.get(sign[0]) if sign else None
    if not town or town.culture_id not in sim.state.cultures:
        return "There is no legible inscription here."
    code = town.culture_id
    words, picture = PLAQUES[sign[1]]
    known = sim.state.player_vocabulary.get(code, ())
    key = next((key for key in words.split() if key not in known), None)
    note = "You recognise the entire inscription."
    if key and language.level(sim.state,code)<language.FLUENT:
        _,note = language.check(sim,code,key,12,"sign")
    inscription = language.translate(sim.state,code," · ".join(words.split()))
    return f"{picture} · {language.name(sim.state,code)}\n“{inscription}”\n{note}"
