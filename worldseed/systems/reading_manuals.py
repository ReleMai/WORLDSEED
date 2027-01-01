"""A manual combines its author's marginalia with the active recipe definition."""
from functools import lru_cache
import json

from worldseed.config import DATA_DIR
from .town_directions import script

ESSAYS = {
    "tech:steelmaking": "We found two brothers in the slag heap, bars drawn from one bloom. One bent easily in cold hands. The other held an edge through the entire shearing season.\n\nWhat had the second borrowed from its long night among the coals? A mere breath of black dust, the smith said. For the first time we entered the fuel alongside the metal in our books.",
    "knowledge:crop_rotation": "The steward painted the east field yellow on his map, the colour of grain. In the seventh year the harvest would scarcely cover the map itself.\n\nWe brought beans to the east and gave the west a season of quiet. The new steward keeps three maps, each showing the same fields in a different year.",
    "knowledge:preservation": "A summer village eats from a field. A winter village eats from yesterday. Walk down the street and you will find a dozen little arrangements for bringing the two together.\n\nOne house has a rack in the wind and another has a dark cellar. At the end of the street they exchange the fruits of their different fortunes.",
    "knowledge:surveying": "My assistant drew a line between two distant lamps. At daylight we discovered that the road between them crossed a ravine twice.\n\nEver since, I send the youngest surveyor to walk each line with a measured cord. The map has gained many turns. The road crews have stopped cursing my name.",
    "knowledge:medicine": "The first duty of the clerk in our little ward was to write down the time. I thought it a poor occupation until I compared our books with the old ones.\n\nWhere they saw a single fever, we could see a procession moving from door to door. We began asking where each patient had slept.",
    "knowledge:hydraulics": "The wheel by the upper bridge was scarcely turning. Down in the meadow the same stream carried whole branches away.\n\nWe followed the old mill channel and found a hundred little leaks. Closing the last one took a morning. The first sack of flour arrived at the bridge by sunset.",
}


# Trade notes are the repeated matter of a workshop edition. The opening
# account, quantities, tools, follow-on work and yield belong to the recipe.
NOTES = {
    "hunting": "I walk the line once in full daylight before I take a bundle out there. A strap that clears an ash stump on the way up can catch fast coming home under a burden. Leave one hand free for the bank.",
    "cooking": "My mother counted the people before she counted the pots. At the end of the day she wrote two figures beside the bill of fare. The first was how many sat down to supper. The second was how many asked for more.",
    "leatherwork": "Fold the scrap along the seam and watch where the grain opens. A little piece from the belly will stretch quite differently from one cut across the back. Keep your offcuts with the work until the last fitting.",
    "woodcraft": "Run a dry cloth over the timber both ways. Where it catches, look along the surface towards a low light. A change in the grain often explains why the same hand, with the same tool, left two different finishes.",
    "metalworking": "Keep a sample from the first heat. Our smith hangs it on a ring with a soft metal tag bearing the mark of the supplier. When a customer brings a broken piece back we have something to compare it with.",
    "farming": "From the road our north plot looks quite level. A shower leaves pools at one end and a dry crust at the other. I keep a separate line for each end in my book. The difference often pays for an afternoon of digging.",
    "pottery": "I put a thumb mark on the underside of a test piece. After drying I lay my thumb in the hollow again. The narrow ring left round the edge tells me how much room to allow on the next order.",
    "textiles": "Wind a little of each new thread round the edge of a card. Lay the cards together by a north window and again beside the hearth. A pair that matches by candlelight can look a season apart in daylight.",
    "butchery": "The butcher's tally has a place for every cut. The apprentice who kept the neatest account was the one who carried the baskets home. Every little parcel had a name on it before it left the table.",
    "forestry": "The clerk used to measure a day's work by counting stumps. Then he spent a wet week on the hauling team. The map in his office now shows the turn of every cart track and the width of every gate.",
    "milling": "The miller's account begins at the scales. He weighs each empty sack before it goes on the hook. In damp weather the weight of the cloth alone once cost us half a day's argument with a baker.",
    "baking": "As an apprentice I drew the oven floor on a slate. After every bake I shaded the places where the crust came out darkest. We changed the order of loading long before we changed the oven.",
    "brewing": "Every cask has two marks. One faces the aisle so the porter can find it in the dark. The other is under the rim, where the cellar keeper can still find it after the porter has scrubbed the first one off.",
    "medicine": "The keeper of our herb room writes the name of the gatherer, the meadow and the month on every bundle. In winter she lets the youngest clerk put them in order. A bundle without a label goes back to the gatherer.",
    "masonry": "On the back of my rule are the measurements of the smallest door on our street. It took a long afternoon with a very patient carter to teach me why a mason should know the size of a doorway.",
    "fishery": "In the margin I draw the moon and the height of the water on the harbour steps. A poor return at the turn of the tide means something quite different from an empty basket after a whole morning in the bay.",
    "mining": "Keep the mark of the working face on each load until the scales have settled. A single rich pocket once persuaded us to pay twice the price of a whole hillside. The marks on the next six loads told a different tale.",
    "husbandry": "Walk the yard at the same hour each morning. On a familiar round you will soon notice the quiet stall, the gate that hangs loose and the one creature that has given up its usual place at the trough.",
    "scholarship": "Put the exemplar on your left and the copy on your right. Ask a second reader to begin at the bottom and work back one line at a time. An eye that knows the whole passage by heart can skip a line without noticing.",
    "fiberwork": "Twist a short sample and hang it by the door. Take it down on a wet day and again in dry weather. Compare it each time with the length marked on the post. This little record has saved us many a short delivery.",
    "primitive_tools": "My teacher kept a tray of broken tools. A split handle told him where the grain had turned. A bright patch near an edge told him how the last owner held it. Study the tray before choosing your next piece.",
    "general": "I keep the first good piece on a high shelf. When a customer returns months later asking for another just like it, I can take it down and begin with the old measurements. Memory is a poor measuring stick.",
}

RELATED = {"bonecraft":"primitive_tools","primitive":"primitive_tools","fishing":"fishery",
           "hide_processing":"leatherwork","weapons":"primitive_tools","camp":"hunting",
           "household":"general","survival":"hunting"}

CONTINUATIONS = {
    "tech:steelmaking": (
        "The old smith would let us change one thing at a time. On the first day he marked both bars with the same punch. On the second he gave one a second mark and put it back among the coals.",
        "A year later the shearer brought the blades back for sharpening. We found the two little marks beneath his thumb. They had outlasted the account book. I have put a drawing of the punch on every page since."),
    "knowledge:crop_rotation": (
        "At first the tenants laughed at the maps. One man pointed out that his best meadow had been left entirely blank. We put him in charge of marking every place where the cattle rested at midday.",
        "By autumn the blank map had a great many marks. The tenants borrowed it for the winter meeting. When it came back there was a fourth map folded inside, showing where they meant to move the gates."),
    "knowledge:preservation": (
        "On market morning a woman came down from the hills with a basket of dried apples. The little slices were threaded on a cord. She could remember the tree each string had come from by the way she tied the ends.",
        "When the snow closed the pass we hung those strings from a beam in the hall. A feast for twenty people took the length of my outstretched arm. By spring I could reckon the days to blossom in knots."),
    "knowledge:surveying": (
        "On the western ridge the cord came back a full span shorter than it had gone out. The boy had taken it across a stream and laid it by the fire to dry. He was honest enough to tell us so.",
        "There is a row of iron studs in the yard now, set a measured distance apart. Every party lays its cord along them before leaving and again at nightfall. On rainy days the clerk brings a second sheet of paper."),
    "knowledge:medicine": (
        "One family gave us three addresses in a week. A roof had fallen in and the children had been divided among their cousins. The clerk drew a little circle for each bed and a line for each journey.",
        "On the fourth morning he asked for a map of the whole parish. The lines ran beyond the houses to a laundry by the weir. I have kept that first sheet, with the circles still marked in his careful hand."),
    "knowledge:hydraulics": (
        "In summer the washerwomen arrived with a petition. The meadow pool below their steps had grown shallow enough for the geese to walk across. I recognised the line of stones where the largest leak had been.",
        "We cut a small sluice and gave the women the key. On washing days the mill starts an hour late. There is an account of the flour in the ledger and a much better account of the water in the songs from the steps."),
}
ESSAYS = {key:"\n[[leaf]]\n".join((opening,*CONTINUATIONS[key])) for key,opening in ESSAYS.items()}


def _units(registry, items):
    return [f"{n} × {registry.items[k].name if k in registry.items else _name(k)}"
            for k, n in items.items()]


def _materials(registry, recipe):
    ingredients = _units(registry, recipe.inputs)
    ingredients.extend(f"{n} {'unit' if n==1 else 'units'} of {_name(k)}" for k,n in recipe.input_tags.items())
    return ", ".join(ingredients)


def _order(registry, recipe):
    """Keep the printed example tied to the recipe, independent of player perks."""
    from .crafting import batch_recipe

    orders = script().get("orders", {}).get("choices", {})
    story = orders.get(recipe.id.removeprefix("core:")) if recipe.id.startswith("core:") else None
    rows = ["THE APPRENTICE'S ORDER"]
    if story:
        rows.append(story["text"])
    # A heat treatment cannot be submitted as a bulk job.
    if recipe.process:
        count = 1
        rows.append("Work one batch at a time. Keep a separate tally for each heat.")
    elif story:
        count = 1
        rows.append("Prepare one batch for this order.")
    else:
        count = 2 + recipe.minutes % 4
        rows.append(f"For market day, prepare {count} batches. Reckon the whole order before going to the storekeeper.")
    order = batch_recipe(recipe, count)
    materials = _materials(registry, order)
    if materials:
        rows.append("Draw from stores · " + materials)
    if recipe.catalysts or recipe.tool_qualities:
        rows.append("Use the same implements throughout. Return them when the order is complete.")
    rows.append(f"Workshop estimate · {recipe.minutes*count} minutes before adjustments.")
    rows.append("Count out · " + ", ".join(_units(registry, order.outputs)))
    return "\n\n".join(rows)


def _use(registry, recipe):
    # The route may change when a mod changes recipe inputs or outputs.
    output = next(iter(recipe.outputs),None)
    if not output or output not in registry.items:
        return ""
    more = [r for r in registry.recipes.values()
            if output in r.inputs and r.id!=recipe.id and r.category!="misc_recovery"]
    if not more:
        return ""
    item = registry.items[output].name
    lines = [f"At the trade hall the following orders call for {item}. "
             "The figure beside each entry is the quantity of our work they take for one batch."]
    lines.extend(f"{r.name}   ·   {r.inputs[output]}" for r in sorted(more,key=lambda r:r.id)[:6])
    return "\n\n".join(["FURTHER WORK",*lines])



@lru_cache(maxsize=1)
def marginalia():
    return json.loads((DATA_DIR / "reading_manuals.json").read_text(encoding="utf-8"))


def _name(key):
    return key.split(":")[-1].replace("_", " ")


def guide(registry, recipe):
    paragraphs = []
    memory = marginalia().get(recipe.id)
    if memory:
        paragraphs.append(memory)
        paragraphs.append("[[leaf]]")
    paragraphs.append("ONE BATCH")
    paragraphs.append("Set aside " + _materials(registry, recipe) + ".")
    where = "at the " + _name(recipe.station) if recipe.station else "by hand"
    paragraphs.append(f"Workshop estimate · {recipe.minutes} minutes {where}. "
                      "Your tools, skill and working conditions can change the time.")
    implements = _units(registry, recipe.catalysts)
    implements.extend(f"{_name(k)} grade {n}" for k,n in recipe.tool_qualities.items())
    if implements:
        paragraphs.append("Keep within reach · " + ", ".join(implements))
    paragraphs.append("YIELD\n" + ", ".join(_units(registry, recipe.outputs)))
    section = RELATED.get(recipe.category,recipe.category)
    paragraphs.extend(("[[leaf]]",_order(registry,recipe),
                       "[[leaf]]","A NOTE FROM THE GUILD",NOTES.get(section,NOTES["general"])))
    extra = _use(registry,recipe)
    if extra:
        paragraphs.extend(("[[leaf]]",extra))
    return "\n\n".join(paragraphs)
