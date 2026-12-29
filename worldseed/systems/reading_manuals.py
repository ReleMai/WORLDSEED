"""A manual combines its author's marginalia with the active recipe definition."""
from functools import lru_cache
import json

from worldseed.config import DATA_DIR

ESSAYS = {
    "tech:steelmaking": "We found two brothers in the slag heap, bars drawn from one bloom. One bent easily in cold hands. The other held an edge through the entire shearing season.\n\nWhat had the second borrowed from its long night among the coals? A mere breath of black dust, the smith said. For the first time we entered the fuel alongside the metal in our books.",
    "knowledge:crop_rotation": "The steward painted the east field yellow on his map, the colour of grain. In the seventh year the harvest would scarcely cover the map itself.\n\nWe brought beans to the east and gave the west a season of quiet. The new steward keeps three maps, each showing the same fields in a different year.",
    "knowledge:preservation": "A summer village eats from a field. A winter village eats from yesterday. Walk down the street and you will find a dozen little arrangements for bringing the two together.\n\nOne house has a rack in the wind and another has a dark cellar. At the end of the street they exchange the fruits of their different fortunes.",
    "knowledge:surveying": "My assistant drew a line between two distant lamps. At daylight we discovered that the road between them crossed a ravine twice.\n\nEver since, I send the youngest surveyor to walk each line with a measured cord. The map has gained many turns. The road crews have stopped cursing my name.",
    "knowledge:medicine": "The first duty of the clerk in our little ward was to write down the time. I thought it a poor occupation until I compared our books with the old ones.\n\nWhere they saw a single fever, we could see a procession moving from door to door. We began asking where each patient had slept.",
    "knowledge:hydraulics": "The wheel by the upper bridge was scarcely turning. Down in the meadow the same stream carried whole branches away.\n\nWe followed the old mill channel and found a hundred little leaks. Closing the last one took a morning. The first sack of flour arrived at the bridge by sunset.",
}


@lru_cache(maxsize=1)
def marginalia():
    return json.loads((DATA_DIR / "reading_manuals.json").read_text(encoding="utf-8"))


def _name(key):
    return key.split(":")[-1].replace("_", " ")


def guide(registry, recipe):
    def units(items):
        return [f"{n} × {registry.items[k].name if k in registry.items else _name(k)}"
                for k, n in items.items()]
    paragraphs = []
    memory = marginalia().get(recipe.id)
    if memory:
        paragraphs.append(memory)
        paragraphs.append("[[leaf]]")
    paragraphs.append("ONE BATCH")
    ingredients = units(recipe.inputs)
    ingredients.extend(f"{n} {'unit' if n==1 else 'units'} of {_name(k)}" for k, n in recipe.input_tags.items())
    paragraphs.append("Set aside " + ", ".join(ingredients) + ".")
    where = "at the " + _name(recipe.station) if recipe.station else "by hand"
    paragraphs.append(f"Allow {recipe.minutes} minutes {where}.")
    implements = units(recipe.catalysts)
    implements.extend(f"{_name(k)} grade {n}" for k,n in recipe.tool_qualities.items())
    if implements:
        paragraphs.append("Keep within reach · " + ", ".join(implements))
    paragraphs.append("YIELD\n" + ", ".join(units(recipe.outputs)))
    return "\n\n".join(paragraphs)
