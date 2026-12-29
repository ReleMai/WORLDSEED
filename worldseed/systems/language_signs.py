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

# Short maxims pinned up by travellers. They make no claims about local
# geography, a particular shop's supplies or work that may not be available.
NOTICES = (
    ("Two hands lifting a crate", "Town work · help your neighbour carry a heavy load."),
    ("A coin on each pan", "A fair market needs an honest scale. Check the weight before you pay."),
    ("A woman marking a tally", "Count your copper. Write the price of every sale in your book."),
    ("A ribbon around a letter", "A merchant keeps a promise even when the cost is high."),
    ("A purse on a hook", "Keep your money inside your coat. Never leave a full purse on a stall."),
    ("A sack split down the seam", "An empty sack is cheap. A broken sack can lose a whole harvest."),
    ("A lamp in a window", "Travellers need a dry bed and a hot meal after a long journey."),
    ("A wheel and a wedge", "Stop the cart on level ground. Put a stone behind each wheel."),
    ("A feather above a barrel", "Heavy goods go below. Light goods go above. Tie the cargo with rope."),
    ("A horse drinking from a bucket", "Give your horse water and time to rest before you ride again."),
    ("Two paths around a hill", "The short road over the mountain can take a day more than the valley path."),
    ("An arrow beside the sun", "At dawn the sun will rise in the east. At dusk look west."),
    ("A boat at anchor", "Ask the guide about the river before you cross. Rain can make a ford deep."),
    ("A compass on a map", "Mark the north gate and the south bridge on your map before you leave town."),
    ("A needle with a long thread", "A small tear is quick to mend. A good needle will fit in a pocket."),
    ("A flower on a glove", "The tailor uses red thread to sew a rose on soft leather."),
    ("A blade above a block", "A sharp knife will cut an apple clean. Keep your hand away from the blade."),
    ("A hammer and a pair of tongs", "The smith needs fire and iron. The carpenter needs wood and nails."),
    ("A cracked bowl", "The potter knows the clay. The baker knows the heat of the oven."),
    ("A pair of open palms", "Teach a child one skill today and learn another from a friend tomorrow."),
)


def identify(shell, cell, board):
    if board:
        return board, "board"
    if shell and getattr(shell,"function","") in PLAQUES:
        return shell.settlement_id, shell.function
    if cell and {getattr(cell,"fixture_piece_id",""),getattr(cell,"structure_piece_id","")} & {
            "core:signpost_piece","core:profession_sign_piece"}:
        return cell.settlement_id, "post"
    return None


def editions(state, town, kind):
    """A trade board carries visiting notices alongside the local posting."""
    local = language.for_town(state,town)
    if kind=="board":
        return (local,)+tuple(code for code in language.CODES if code!=local)
    return (local,)


def board_note(state, code):
    """Choose the same inscription for the pinned preview and the study command."""
    known = set(state.player_vocabulary.get(code, ()))
    start = 2 * language.CODES.index(code) if code in language.CODES else 0
    sequence = NOTICES[start:] + NOTICES[:start]
    for picture, words in sequence:
        if any(w not in known for w in language.TOKEN.findall((words+" "+picture).lower())):
            return picture, words
    return sequence[-1]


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
    codes = editions(sim.state,town,sign[1])
    code = getattr(cmd,"language_id","") or codes[0]
    if code not in codes:
        return "That sign has no writing in this language."
    words, picture = PLAQUES[sign[1]]
    known = set(sim.state.player_vocabulary.get(code, ()))
    if sign[1]=="board":
        picture, words = board_note(sim.state, code)
    else:
        words = " · ".join(words.split())
    text = words+" "+picture if sign[1]=="board" else words
    key = next((w for w in language.TOKEN.findall(text.lower()) if w not in known), None)
    note = "You recognise the entire inscription."
    if key and code!=language.TRADE:
        _,note = language.check(sim,code,key,12,"sign")
    inscription = language.translate(sim.state,code,words)
    if sign[1]=="board":
        picture = language.translate(sim.state,code,picture)
    return f"{picture} · {language.name(sim.state,code)}\n“{inscription}”\n{note}"
