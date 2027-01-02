"""Player disciplines. Each pattern is also a real source of practice."""
from dataclasses import dataclass

# Stable save keys, including the original six. Scores apply to practice
# checks as well as the indicated actions. Creation keeps its old budget.
ATTRIBUTES = {
    "strength": ("Strength", "Lift heavier packs, strike harder and press a threat. Used for heavy forging and quarry work."),
    "agility": ("Agility", "Recover between attacks and avoid incoming blows. Also guides quick weapon movements."),
    "endurance": ("Endurance", "Start with more health and spend less stamina swimming. Governs sustained outdoor work."),
    "intellect": ("Intelligence", "Improve starting literacy and the rate of language study. Guides analysis, planning and complex mixtures."),
    "perception": ("Perception", "Spot distant movement, place ranged shots and read fishing water. Guides fine inspection."),
    "will": ("Willpower", "Keep your nerve in negotiations and confrontations. Governs disciplined training and arcane work."),
    "dexterity": ("Dexterity", "Handle precise weapons and tools. Improve delicate tasks from knife work to stitching."),
    "charisma": ("Charisma", "Win trust through conversation. Give a more convincing performance when bluffing or flattering."),
    "insight": ("Insight", "Read a listener’s doubts, bargain in person and judge the condition of hides, plants and game."),
    "memory": ("Memory", "Learn unfamiliar words faster. Remember complicated formulas, writing techniques and brewing stages."),
    "creativity": ("Creativity", "Find efficient ways to fit components, work textiles and design new equipment."),
    "focus": ("Focus", "Steady deliberate strikes, hold a line while fishing and keep control of precise workshop operations."),
}


@dataclass(frozen=True, slots=True)
class Discipline:
    key: str
    group: str
    attribute: str
    action: str
    patterns: tuple[str, ...] = ()
    label: str = ""

    @property
    def title(self):
        return self.label or self.key.replace("_", " ").title()


# Lessons in a row are ordered from introductory to advanced. Level gains
# teach patterns independently of experimentation, books and local mentors.
def _row(group, key, attribute, action, recipes="", label=""):
    return Discipline(key, group, attribute, action, tuple("core:"+r for r in recipes.split()), label)


def _catalog():
    def row(*args):
        return _row(group,*args)
    group = "Combat"
    yield row("melee","strength","Fight at close quarters. Improve force, accuracy and recovery with all melee weapons.")
    yield row("shield","endurance","Raise a shield before being struck. Improve blocks and shield bashes.")
    yield row("unarmed","agility","Land jabs, crosses and kicks without a weapon. Learn to recover your footing.")
    yield row("swords","agility","Cut with the edge or thrust with the point. Fighting improves every sword move.")
    yield row("axes","strength","Swing a fighting axe and recover from overhead chops.")
    yield row("knives","dexterity","Fight with a short blade. Keep control through rapid slices and stabs.")
    yield row("spears","agility","Thrust at reach or turn a spear shaft to strike nearby enemies.")
    yield row("clubs","strength","Deliver solid blunt blows with a club or cudgel.")
    yield row("staves","agility","Use a staff for quick blows and heavier crushing attacks.")
    yield row("war_picks","strength","Hook or spike a foe with a mining pick used as a weapon.")
    yield row("archery","perception","Loose arrows at moving targets. Cover still stops a shot.")
    yield row("slings","dexterity","Release a sling stone at the right point of the swing.")
    yield row("throwing","focus","Throw javelins and other hand-thrown weapons. Aim before committing your ammunition.")
    yield row("precision","focus","Choose the Precise stance. Place a deliberate blow on a difficult target.")
    yield row("power_attacks","strength","Choose Aggressive attacks. Turn a full wind-up into a more reliable strike.")
    yield row("evasion","agility","React to incoming enemy attacks. Reduce their chance of connecting.")
    yield row("marksmanship","perception","Place ranged shots with any projectile weapon, including thrown weapons.")
    group = "Crafting"
    yield row("crafting","creativity","Craft components and assemble equipment. Shorten general crafting and construction work.")
    yield row("carpentry","creativity","Fit boards, frames and storage boxes at a workbench.",
              "craft_planed_board wood_storage_box craft_bentwood_frame craft_fitted_grip craft_wooden_dowels oak_bucket")
    yield row("woodcarving","dexterity","Carve useful shapes from dry stock.","wooden_bowl craft_carve_replacement_handles craft_levered_nutcracker")
    yield row("joinery","intellect","Make tools for joining timber.","craft_woodworking_mallet craft_carpenter_brace craft_wood_plane")
    yield row("bowmaking","focus","Bend and join resilient limbs.","short_bow craft_laminated_bow_limbs craft_recurve_hunting_bow craft_hunting_reflex_bow")
    yield row("fletching","dexterity","Make straight shafts and balanced projectiles.",
              "wood_arrow craft_shaft_bundle craft_make_fletched_arrows craft_bone_arrow_point craft_feather_fletching "
              "poisoned_arrow flame_arrow tar_dipped_arrow bodkin_arrow blunt_arrow")
    yield row("polecraft","strength","Fit spearheads and folding shafts.","wooden_spear craft_barbed_hunting_spear craft_folding_pole_spear")
    yield row("shieldmaking","strength","Bind wood and wicker into shields.","wicker_shield wood_round_shield craft_ribbed_wood_shield craft_pitch_laminated_shield")
    yield row("basketry","creativity","Build light woven frames and containers.","wicker_basket wicker_shield craft_seed_cleaning_screen")
    yield row("construction","strength","Raise structures, furnish rooms and advance homestead projects. Cut building time.")
    yield row("toolmaking","creativity","Fit primitive handles and tool heads.","stone_hammer stone_axe stone_pick crude_hoe")
    yield row("knapping","dexterity","Strike flakes and shape serviceable stone edges.","stone_flake crude_knife stone_knife")
    yield row("salvaging","perception","Finish salvage jobs. Recover more material and earn salvage perks.")
    yield row("reclamation","insight","Separate usable material from broken household goods.",
              "reclaim_village_wood reclaim_village_metal reclaim_village_mixed reclaim_village_stone reclaim_village_glass reclaim_village_ceramic")
    yield row("recycling","creativity","Sort organic scraps into reusable stock.",
              "reclaim_wild_plant reclaim_animal_bone reclaim_village_provisions reclaim_village_cloth reclaim_village_paper reclaim_village_leather reclaim_animal_cloth reclaim_animal_leather")
    group = "Metalwork"
    yield row("smithing","strength","Hammer hot metal into tools, weapons and fittings. Improve forge work across the trade.",
              "iron_bloom iron_pick steel_sword","Blacksmithing")
    yield row("smelting","endurance","Manage ore charges, heat and slag.","copper_ingot iron_bloom craft_smelt_sorted_iron_fragments craft_smelt_selected_copper_granules")
    yield row("steelmaking","intellect","Refine blooms and control the heat cycle.","steel_billet normalize_steel temper_steel quench_steel")
    yield row("bladesmithing","focus","Shape weapons on the anvil. At rank 5 the Named weapons talent can give fine work a name.","craft_iron_chisel iron_sword steel_sword craft_iron_adze greatsword greataxe","Weapon Smithing")
    yield row("armorsmithing","strength","Raise helmets, shields and plate. At rank 5 the Named armor talent can give fine work a name.","iron_helmet craft_segmented_armor_plates steel_helmet craft_iron_lamellar_vest","Armor Smithing")
    yield row("metal_fittings","dexterity","Shape small fittings and forge hardware.","craft_forge_fasteners craft_rivet_set craft_hinge_pair lockpick craft_shear_iron_offcuts")
    yield row("coppersmithing","creativity","Draw and shape copper stock.","craft_draw_copper_wire craft_copper_sheet copper_hoops")
    yield row("toolsmithing","strength","Forge tool blanks and working heads. Accurate blows and clean stock raise tool power.","craft_iron_tool_blank iron_pick steel_pick craft_socketed_iron_hoe sledgehammer craft_armor_hammer craft_smith_hammer craft_smith_tongs","Tool Smithing")
    yield row("engineering","intellect","Construct fine drivers, moving frames and iron mechanisms.","craft_claw_hammer craft_salvage_driver craft_metal_frame_saw")
    yield row("metal_shields","endurance","Balance a shield’s plate thickness against its weight.","iron_heater_shield steel_tower_shield")
    group = "Textiles"
    yield row("cordmaking","dexterity","Twist and splice fibers for lashing.","plant_cordage sinew_cord reclaim_plant_fiber craft_braided_wool_cord twist_mixed_cord_line string rope crude_hand_ties")
    yield row("fiberwork","perception","Clean fibers from wild grasses and scrap.","strip_fibrous_plants tease_fine_plant_fiber reclaim_plant_fiber craft_save_fiber_from_pulp")
    yield row("spinning","focus","Spin yarn and fine threads for the loom.","craft_wool_roving craft_spun_yarn craft_waxed_thread craft_braided_wool_cord")
    yield row("weaving","dexterity","Set warp and weft for woven panels.","weave_cloth craft_linen_panel craft_canvas_panel woven_scarf")
    yield row("tailoring","creativity","Cut cloth to fit and reinforce seams.","craft_cut_cloth_offcuts craft_layered_winter_trousers craft_sailcloth_travel_coat craft_reinforced_cloth")
    yield row("quilting","will","Build up protective layers with close stitching.","craft_felt_padding craft_padded_coif craft_quilted_jerkin forearm_wrap")
    yield row("tanning","endurance","Cure hides by removing flesh and working in oils.","scrape_hide tan_leather_workshop craft_cured_leather_panel craft_hide_fleshing_beam")
    yield row("leatherwork","dexterity","Cut laces and use an awl on flexible goods.","leather_sash craft_leather_lace craft_leatherworker_awl leather_glove waterskin craft_trim_leather_offcuts")
    yield row("hide_armor","strength","Form stiff protection from thick skins.","leather_bracers leather_vest craft_hardened_leather_cuirass leather_leggings leather_hood shin_guard")
    yield row("cobbling","focus","Fit gaiters and boots to support travel.","walking_boot craft_reinforced_gaiters")
    yield row("furriery","insight","Match pelts and felt for warm clothing.","craft_fur_felt craft_fur_lined_hood craft_pasture_winter_coat craft_wool_lined_mitts game_felt game_lynx")
    yield row("leather_finishing","memory","Condition leather and strengthen its surface.","craft_oiled_leather craft_hardened_leather craft_riveted_work_gloves craft_condition_leather_with_tallow craft_tallow_dressing")
    yield row("binding","dexterity","Wrap joints and grips with non-slip strips.","craft_fur_grip_pad craft_leather_grip_wrap craft_layered_hunter_bracers game_wrap")
    yield row("rawhide","strength","Stretch rawhide over shield frames.","rawhide_buckler hide_kite_shield craft_horn_faced_buckler")
    group = "Stone & clay"
    yield row("mining","strength","Extract metals from rock and sink new shafts. Reduce time spent excavating.")
    yield row("prospecting","perception","Separate ore and identify useful fragments.","craft_washed_ore_fragments craft_copper_granules craft_ore_sifting_screen craft_geologists_hammer")
    yield row("quarrying","endurance","Harvest large boulders and shape splitting tools.","craft_sift_crushed_stone craft_iron_splitting_wedges craft_heavy_quarry_pick craft_hardened_ore_auger")
    yield row("lapidary","focus","Select, grind and polish crystal faces.","craft_polishing_slurry craft_sorted_crystal_faces craft_crystal_burnisher craft_polished_crystal_lens")
    yield row("mining_gear","creativity","Make protection for hazardous excavations.","craft_padded_mining_cap craft_plated_mining_gauntlets")
    yield row("masonry","strength","Dress stone blocks and mix mortars.","dress_stone craft_mortar_mix craft_bind_dressed_blocks craft_mason_hand_hammer")
    yield row("grinding","endurance","Produce abrasives and grinding surfaces.","craft_abrasive_powder craft_grinding_slab craft_granite_pestle craft_grooved_mill_pestle")
    yield row("stonecutting","dexterity","Finish sharp stone and crystal edges.","craft_stone_blade_blank craft_notched_stone_knife craft_crystal_edge_scalpel craft_flint_hide_scraper")
    yield row("hafting","strength","Mount heavy heads onto shafts.","club craft_quarry_sledge craft_basalt_head_mace craft_horn_shod_staff")
    yield row("pottery","creativity","Temper clay and throw vessels.","clay_pot craft_tempered_clay throw_clay_pot craft_ceramic_mould")
    yield row("kiln_firing","memory","Control firing and recycle failed pieces.","craft_break_defective_pottery craft_kiln_grog craft_stoneware_crucible craft_kiln_piercing_spike")
    yield row("ceramics","dexterity","Make small, hard and accurately sized clay tools.","craft_ceramic_thimble craft_ceramic_pestle craft_hardened_ceramic_edge craft_glazed_lure_bead")
    yield row("filtration","intellect","Choose porous materials and shape filters.","craft_ceramic_filter_media craft_porous_filter_candle craft_ceramic_distillation_coil")
    group = "Food & drink"
    yield row("cooking","insight","Cook meals using available ingredients. Improve preparation time at the hearth.")
    yield row("milling","endurance","Grind grains and pulse flours.","mill_flour craft_barley_meal craft_cornmeal craft_wholegrain_flour craft_bean_flour pantry_cracked_wild_grain")
    yield row("sifting","perception","Separate fine starch, bran and seed meals.","craft_flax_meal craft_cattail_starch craft_fine_sifted_flour craft_root_flour craft_mushroom_powder")
    yield row("baking","memory","Mix dough and judge when bread is ready.",
              "craft_bread_dough rustic_bread craft_unleavened_flatbread craft_bean_crispbread egg_corncake "
              "pantry_raw_berry_custard pantry_berry_custard pantry_raw_berry_fish_parcel pantry_kelp_baked_fish")
    yield row("pastry","dexterity","Prepare filled breads, pies and dumplings.",
              "craft_corn_griddle_cake craft_root_dumplings craft_savory_hand_pie berry_barley_bun_recipe "
              "craft_steam_raised_grain_bun pantry_raw_nettle_fold pantry_nettle_turnover pantry_raw_berry_tart pantry_wild_berry_tart")
    yield row("sourdough","will","Maintain a starter and use a second bake for keeping quality.","craft_sourdough_starter craft_sourdough_loaf craft_twice_baked_rusk")
    yield row("roasting","perception","Sear, roast and grill game.",
              "cooked_meat game_grill game_roast craft_seared_game_portions "
              "pantry_raw_trout_skewer pantry_trout_skewer pantry_raw_root_broil pantry_bolete_root_roast "
              "pantry_raw_berry_glaze_roast pantry_berry_glazed_haunch")
    yield row("stewing","insight","Cook roots and bones down into stock.",
              "craft_root_broth craft_bone_stock craft_thickened_mushroom_soup hearth_root_stew_recipe craft_braised_meat "
              "pantry_diced_wild_roots pantry_raw_poultry_stew pantry_poultry_stew pantry_raw_mussel_pot pantry_mussel_chowder "
              "pantry_raw_stuffed_cabbage pantry_braised_cabbage_rolls pantry_raw_mushroom_pilaf pantry_woodland_pilaf")
    yield row("camp_cooking","creativity","Use a campfire to prepare gathered foods.",
              "craft_wilted_greens craft_grain_porridge craft_roasted_grain_crumble game_marrow milk_porridge "
              "pantry_chopped_nettles pantry_raw_game_hash pantry_crisp_game_hash pantry_raw_nettle_eggs pantry_nettle_omelet "
              "pantry_raw_nettle_cakes pantry_nettle_fritters pantry_raw_blueberry_porridge pantry_blueberry_porridge "
              "pantry_raw_grain_patties pantry_hearth_patties")
    yield row("preserving","memory","Concentrate fruit and seal cooked meat.","craft_berry_reduction craft_fruit_preserve craft_potted_meat pantry_pressed_berry_juice")
    yield row("trail_food","endurance","Make light meals that travel well.","craft_trail_hardtack craft_flax_travel_cake craft_travel_stew_concentrate game_pemmican game_trail")
    yield row("brewing","memory","Malt grain and prepare ales.",
              "craft_malted_grain craft_brewing_wort brew_small_ale craft_grain_table_beer brew_brown_ale "
              "brew_hop_beer brew_rye_whiskey pantry_blueberry_malt_mix pantry_blueberry_malt")
    yield row("fermentation","intellect","Work with live cultures and acid preservation.",
              "craft_grain_vinegar craft_cabbage_ferment craft_filtered_malt_culture craft_soured_root_pickle craft_coastal_kelp_vinegar brew_red_wine")
    yield row("infusion","insight","Steep aromatic plants into drinks.",
              "craft_botanical_brewing_sachet craft_moonmint_infusion craft_frost_sage_brew craft_malt_tonic_drink craft_spiced_grain_cordial "
              "pantry_raspberry_brew_mix pantry_hot_raspberry_punch pantry_minted_berry_mix pantry_moonmint_cooler "
              "pantry_strawberry_milk_mix pantry_strawberry_posset")
    group = "Outdoors"
    yield row("survival","endurance","Boil water or work with field equipment. Reduce the time to secure drinking water.")
    yield row("athletics","endurance","Walk under a heavy load. Use footwork in combat to avoid enemy blows.")
    yield row("swimming","endurance","Cross deep water. Reduce stamina spent per stroke.")
    yield row("naturalism","insight","Read living resources while gathering. Improve your efficiency collecting wild plants.")
    yield row("foraging","perception","Harvest edible plants and useful wild materials. Improve harvest speed.")
    yield row("woodcutting","strength","Fell trees and prepare forestry tools. Work through wood more quickly.")
    yield row("forestry","endurance","Process timber and burn charcoal. Shovel finished stacks for better fuel.","craft_split_sound_wood craft_sort_brush_offcuts craft_hardwood_blank")
    yield row("lumber_tools","strength","Make edged logging tools.","craft_timber_wedge craft_splitting_maul craft_felling_axe craft_timber_hook")
    yield row("sawing","dexterity","Prepare saws, borers and heavy cutting tools.","craft_wood_boring_auger craft_loggers_mattock craft_tensioned_timber_saw")
    yield row("barkcraft","creativity","Process bark, pitch and forest fibers.","craft_collect_bark_pitch craft_pitch_binder craft_bark_lined_forester_hood craft_bark_felt pack_scrap_tinder")
    yield row("farming","endurance","Till, irrigate, sow, fertilize and harvest plots. Reduce field work time.")
    yield row("seed_saving","perception","Select viable seeds for new plots.","save_seed_wild_grain save_seed_wild_carrot save_seed_wild_onion")
    yield row("soilcraft","intellect","Work the soil and prepare compost and amendments.","craft_compost_blend bone_meal craft_mineralized_compost_meal")
    yield row("farm_tools","strength","Build handles and working edges for farm implements.","digging_stick craft_garden_dibber craft_harvest_sickle craft_winnowing_sickle craft_soil_turning_fork craft_root_lifting_spade craft_long_handled_field_hoe")
    yield row("husbandry","insight","Prepare pasture fibers, horn and bristles.","craft_pasture_fiber_bundle craft_bristle_brush craft_horn_button_set craft_horn_seam_needle")
    group = "Hunt & fish"
    yield row("hunting","perception","Aim at animals, shoot projectiles and work carcasses. Improve ranged accuracy.")
    yield row("field_dressing","dexterity","Skin game and examine carcasses. Improve skinning and anatomy work.")
    yield row("butchery","strength","Portion game and remove bones. Improve yields at the butcher’s table.")
    yield row("meat_cutting","insight","Trim and portion market cuts.","game_joint game_rib_trim game_market_cut game_loins butcher_game_workshop")
    yield row("charcuterie","memory","Mince cuts and prepare sausage.","game_mince craft_minced_game game_sausage craft_smoked_offal_sausage")
    yield row("bonecraft","dexterity","Trim and carve useful bones.","bone_needle bone_awl craft_articulated_bone_awl craft_carved_bone_barb craft_crush_clean_bone")
    yield row("horncraft","creativity","Shape and laminate horn products.","game_horn game_buttons craft_horn_laminate")
    yield row("sinew_work","focus","Extract and twist tendons.","sinew_from_offcuts sinew_cord craft_sinew_stripper")
    yield row("skinning_tools","dexterity","Prepare blades and scrapers for dressing animals.","craft_bone_hunting_knife craft_antler_skinning_knife craft_tracker_skinning_set game_skins game_sort")
    yield row("butcher_tools","strength","Forge cleavers and cutters for the butcher’s bench.","craft_bone_marrow_scoop craft_butcher_cleaver craft_bone_hand_shears")
    yield row("hunting_gear","agility","Assemble slings and throwing darts.","sling_stone sling craft_weighted_hide_sling craft_antler_throwing_dart game_vanes")
    yield row("fishing","perception","Fish with hands, nets, rods or spears. Improve your chances and spend less time fishing.")
    yield row("angling","focus","Fish with a rod and fit better rods.","reed_rod wood_rod craft_jointed_fishing_rod craft_spring_tension_fishing_rod")
    yield row("netting","strength","Cast nets and make weighted meshes.","fishing_net craft_knotted_cast_net craft_weighted_river_net")
    yield row("spearfishing","agility","Strike fish with a spear and make barbed tridents.","fishing_spear craft_barbed_fishing_trident")
    yield row("line_making","dexterity","Choose strands and prepare line.","twist_mixed_cord_line braided_line craft_waxed_casting_line sinew_line craft_twisted_reed_line")
    yield row("luremaking","creativity","Carve hooks, floats and spinning lures.","craft_carved_bone_hook spoon_lure craft_articulated_spinner_lure craft_float_rig craft_copper_spinner_blade game_hook")
    yield row("fish_curing","memory","Trim, dry, smoke and preserve fish.","craft_split_fish_fillets smoke_bass craft_rack_dried_fish craft_vinegar_preserved_fish")
    group = "Medicine"
    yield row("medicine","intellect","Treat wounds and make medical supplies. Improve treatment efficacy.")
    yield row("first_aid","dexterity","Make clean dressings and protective bandages.","bandage craft_clean_dressing_pad craft_finish_clean_bandages")
    yield row("splinting","focus","Build frames and braces for broken limbs.","splint craft_fitted_splint_frame craft_brace_fitted_splints")
    yield row("herbalism","insight","Sort and prepare medicinal plants.","herbal_tonic craft_bitter_herbal_extract craft_silverleaf_powder")
    yield row("alchemy","intellect","Blend botanical tonics and concentrated extracts.","apothecary_tonic craft_filtered_herb_concentrate craft_compound_botanical_tonic craft_orchid_lotus_essence")
    yield row("salves","creativity","Make ointments and cleansing pastes.","craft_marsh_resin_balm craft_stonecrop_cleansing_paste")
    yield row("soapmaking","memory","Use fats and plant oils in soap.","soap_fat soap craft_cure_botanical_soap craft_rendered_tallow")
    yield row("adhesives","intellect","Prepare pastes and glues.","craft_grain_binder_paste craft_hide_glue craft_pressed_plant_binder")
    group = "Social"
    yield row("stealing","dexterity","Lift goods quietly. Training steadies your hand and lets you manage heavier objects.")
    yield row("stealth","agility","Crouch to move quietly. Strike an unaware opponent from behind for an opening advantage.","","Sneaking")
    yield row("lockpicking","dexterity","Align pins on doors, chests and gates. At rank 4, use tempered picks for slower sweeps and wider targets.","crude_lockpick tempered_lockpick")
    yield row("conversation","charisma","Ask about work or well-being. Build trust with people you meet.")
    yield row("persuasion","charisma","Try to resolve a confrontation peacefully. Improve the chance of parley.")
    yield row("intimidation","will","Demand a purse. Stronger threats overcome resistance more easily but still risk a crime report.")
    yield row("lying","charisma","Claim an influential acquaintance. A convincing story builds trust. A failed bluff costs it.")
    yield row("manipulation","insight","Flatter a listener to gain favor. Obvious flattery risks losing trust.")
    yield row("etiquette","insight","Offer food or water as a gift. Well-chosen gifts earn additional trust.")
    yield row("trading","charisma","Buy or sell with people. Improve market bargaining terms.")
    yield row("haggling","insight","Buy directly from residents. Negotiate lower purchase prices.")
    yield row("appraisal","perception","Sell spare items to residents. Recognize their value to earn a better price.")
    yield row("listening","perception","Stay near people talking to each other. Pick out distant words and save useful news in your journal.")
    group = "Study"
    yield row("linguistics","memory","Learn words from conversations and written texts. Increase the pace of language learning.","","Language Learning")
    yield row("reading","focus","Read books carefully. Recognize familiar words and absorb new vocabulary faster.")
    yield row("translation","intellect","Decipher unfamiliar scripts. Transfer patterns across languages.")
    yield row("writing","dexterity","Make pens and writing materials. Recall foreign script.","craft_carbon_pigment craft_prepare_writing_stock craft_bookbinders_needle")
    yield row("scholarship","memory","Study at the writing bench. Improve literacy and language study.")
    yield row("papermaking","endurance","Turn wet pulp and scraps into useful writing stock.","craft_plant_fiber_pulp craft_recycled_rag_paper parchment blend_plant_pulp craft_save_fiber_from_pulp")
    yield row("bookbinding","focus","Prepare paper backing, cord and bindings.","craft_binding_cord craft_pressed_pulp_board craft_sealed_paper_panel")
    yield row("lamination","creativity","Build paper layers into protective gear.","craft_layered_paper_cap craft_layered_paper_coat craft_laminated_paper_shield")
    yield row("optics","perception","Cut and mount lenses for fine work.","craft_polished_crystal_lens craft_lens_mounted_needle")
    yield row("jewelry","creativity","Shape ornaments from carved bone and beads.","bone_ring bead_necklace")
    yield row("arcana","will","Complete rituals and cast spells. Concentration shortens successful rituals.")


SKILLS = {s.key:s for s in _catalog()}
GROUPS = tuple(dict.fromkeys(s.group for s in SKILLS.values()))
SPECIALTIES = {}
for _skill in SKILLS.values():
    for _pattern in _skill.patterns:
        SPECIALTIES[_pattern] = (*SPECIALTIES.get(_pattern, ()), _skill.key)
