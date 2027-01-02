"""Each outcome replaces the previous one for that part of the job."""
GROUPS = (
    ("true_heat", "scaled"),
    ("hot_charge",),
    ("second_life", "fine_alloy"),
    ("clean_cast", "splash", "short_cast"),
    ("set_early", "fresh_heat"),
    ("sound_bar", "poor_bar"),
    ("true_blow", "cold_blow", "crushed"),
    ("ready_edge", "lost_temper"),
    ("quenched", "master_smith", "mended"),
)


def stories(Mood):
    return {
        "true_heat": (65, Mood("A steady fire","fire","Kept a melt in its working range",3,1)),
        "scaled": (50, Mood("Choked by scale","fire","Overheated a charge and lost purity",-3,-1)),
        "hot_charge": (40, Mood("First light of iron","fire","Lifted glowing iron with tongs",2)),
        "second_life": (80, Mood("Nothing wasted","hammer","Recovered metal from scrap",2,2)),
        "fine_alloy": (90, Mood("A fine alloy","ingot","Balanced copper and tin within a point of 10%",3,3)),
        "clean_cast": (70, Mood("A silver thread","ingot","Filled the mold without spilling",3,2)),
        "splash": (45, Mood("Scorched boots","boot","Splashed metal over the mold rim",-2,-2)),
        "short_cast": (75, Mood("Came up short","hammer","Lost a casting to spillage",-4,-2)),
        "set_early": (35, Mood("Frozen in the pot","ingot","The crucible cooled before the mold filled",-2)),
        "fresh_heat": (45, Mood("Back in the fire","fire","Recovered a cold charge",2)),
        "sound_bar": (90, Mood("A sound ingot","ingot","Drew a clean bar from the mold",2,1)),
        "poor_bar": (55, Mood("A rough casting","ingot","Collected a bar below 45 quality",-2,-1)),
        "true_blow": (30, Mood("Finding the rhythm","hammer","Struck a hot section squarely",2)),
        "cold_blow": (45, Mood("A jarring blow","hammer","A mistimed or cold strike damaged the work",-3)),
        "crushed": (100, Mood("Split on the anvil","hammer","Fractured the piece under the hammer",-5,-3)),
        "ready_edge": (70, Mood("True to form","sword","Finished every section of the pattern",3,2)),
        "lost_temper": (40, Mood("Too cold to harden","water","Brought cold work to the trough",-2)),
        "quenched": (90, Mood("The hiss of steel","water","Completed a final quench",3,2)),
        "master_smith": (180, Mood("A maker’s mark","sword","Finished a precise piece from fine stock",5,5)),
        "mended": (90, Mood("Good as new","hammer","Restored worn metal at the anvil",2,3)),
    }
