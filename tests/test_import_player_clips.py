"""Packed PixelLab rows must preserve Wanderer frame registration."""
from io import BytesIO
import json
import unittest
from zipfile import ZipFile

from PIL import Image, ImageChops

from tools.import_player_clips import CharacterSheet, WANDERER, build_sheet
from tools.import_player_outfit import CELL, DIRECTIONS, SPRITES, WALK
from tools.pack_player_clips import DEFAULT_ACTIONS, pack, paired_clips, read_actions
from tools.player_clip_masks import clothing_masks


def _fixture(sex="male", *, walk=False, single=False, fault=None):
    # Reverse directions and metadata order so array indices cannot stand in for row IDs.
    order = DIRECTIONS[::-1]
    rows = [dict(type="rotations", row=0, directions=order, frame_count=8)]
    size = 112
    sheet = Image.new("RGBA", (size * 8, size * (2 if single else 9)))
    with Image.open(SPRITES / f"{sex}_body.png") as body:
        for i, direction in enumerate(order):
            x = DIRECTIONS.index(direction) * CELL
            sheet.paste(body.crop((x, 0, x + CELL, CELL)), (size * i + 8, 7))
            if single and i:
                continue
            rows.append(dict(type="animation", row=i + 1, direction=direction,
                             frame_count=8 if walk else 3, animation="Stride",
                             animation_group_id=WALK[sex] if walk else "new-group"))
            for phase in range(rows[-1]["frame_count"]):
                y = size * (i + 1) + 3 + phase
                if walk:
                    top = (phase + 1) * CELL
                    sheet.paste(body.crop((x, top, x + CELL, top + CELL)), (phase * size + 8, y))
                else:
                    sheet.putpixel((phase * size + 30 + phase, y + 95), (i, phase, 1, 255))
    if fault == "blank":
        sheet.putpixel((30, size + 98), (0, 0, 0, 0))
    elif fault == "wide":
        for i in range(3):
            sheet.paste((90, i, 1, 255), (size*i + 55, size + 60, size*i + 69, size + 96 + i))
        sheet.paste((1, 0, 0, 255), (7, size + 65, 54, size + 68))
    elif fault == "body":
        sheet.putpixel((18, 24), (1, 0, 0, 255))
    elif fault == "duplicate":
        rows[1]["direction"] = rows[2]["direction"]
    elif fault == "length":
        rows[1]["frame_count"] = 2
    elif fault == "ambiguous":
        rows[1]["animation_group_id"] = "second-group"
    layout = dict(columns=8, path="sheet.png", pivot="cell-center", rows=rows[::-1],
                  sheet_size=dict(width=sheet.width, height=sheet.height),
                  cell_size=dict(width=size, height=size))
    archive = BytesIO()
    with ZipFile(archive, "w") as out:
        out.writestr("sheet.json", json.dumps(dict(character=dict(id=WANDERER[sex]), spritesheet=layout)))
        with out.open("sheet.png", "w") as png:
            sheet.save(png, format="PNG")
    return archive


class PlayerClipImportTests(unittest.TestCase):
    def test_moving_float_cannot_lift_the_angler_or_zoom_the_camera(self):
        sheet = CharacterSheet.__new__(CharacterSheet)
        sheet.width = sheet.height = 176
        sheet.image = Image.new("RGBA", (3 * sheet.width, sheet.height))
        sheet.soles = {"east": 140}
        boot = (132, 63, 20, 255)
        for phase, depth in enumerate((117, 143, 173)):
            x = phase * sheet.width
            sheet.image.paste(boot, (x + 79, 48, x + 97, 140))
            sheet.image.paste((221, 13, 19, 255), (x + 119, 99, x + 122, depth))
        row = dict(row=0, direction="east", frame_count=3)
        frames, span = sheet.cells(row, fit_wide=True, action="fish")
        self.assertEqual(span, CELL)
        self.assertEqual([f.getpixel((43, 95)) for f in frames], [boot] * 3)
        self.assertTrue(all(f.crop((20, 0, 55, 96)).tobytes() ==
                            frames[0].crop((20, 0, 55, 96)).tobytes() for f in frames))

    def test_walk_matches_existing_body_including_its_standing_row(self):
        for sex in WANDERER:
            sheet = build_sheet(_fixture(sex, walk=True), sex)
            with Image.open(SPRITES / f"{sex}_body.png") as original:
                self.assertEqual(sheet.size, original.size)
                self.assertEqual(sheet.tobytes(), original.tobytes())

    def test_new_group_keeps_frame_count_and_lateral_motion(self):
        sheet = build_sheet(_fixture(), "male", "stride")
        self.assertEqual(sheet.size, (768, 288))
        for col in range(8):
            for phase in range(3):
                self.assertEqual(sheet.getpixel((col * CELL + 22 + phase, phase * CELL + 95)),
                                 (7 - col, phase, 1, 255))

    def test_incomplete_set_requires_explicit_direction(self):
        source = _fixture(single=True)
        with self.assertRaisesRegex(ValueError, "missing directions"):
            build_sheet(source, "male", "new-group")
        single = build_sheet(source, "male", "new-group", "south-west")
        self.assertEqual(single.size, (96, 288))
        self.assertEqual(single.getpixel((22, 95)), (0, 0, 1, 255))

    def test_invalid_frames_and_metadata_fail_before_export(self):
        for fault, message in (("blank", "Empty frame"), ("wide", "Clipped frame"),
                               ("body", "Unrecognized bare"), ("length", "inconsistent"),
                               ("duplicate", "Duplicate"), ("ambiguous", "one animation")):
            with self.subTest(fault=fault), self.assertRaisesRegex(ValueError, message):
                build_sheet(_fixture(fault=fault), "male", "Stride")
        with self.assertRaisesRegex(ValueError, "female Wanderer"):
            build_sheet(_fixture(), "female", "Stride")

    def test_packed_atlas_uses_stable_indices_and_preserves_wide_reach(self):
        actions = {"wait": ("Stride", 7)}
        pair = {sex: pack(_fixture(sex, fault="wide"), sex, actions) for sex in WANDERER}
        for image, index, audit in pair.values():
            self.assertEqual(image.size, (1536, 192))
            self.assertEqual(index["wait"], {str(i): [i * 3, 3] for i in range(8)})
            self.assertEqual(audit["wait"]["resized"], {"south-west": 98})
        name, clips = paired_clips(actions, pair)["wait"]
        self.assertEqual(name, "Stride")
        for frames in clips:
            self.assertEqual(len(frames), 3)
            self.assertEqual(frames[0].getbbox()[0], 0)
            self.assertEqual({frame.getbbox()[3] for frame in frames}, {96})
            self.assertEqual({frame.getbbox()[2] for frame in frames}, {61})

    def test_partial_exports_omit_missing_actions_and_never_generate_facings(self):
        actions = {"wait": ("Stride", 7), "read": ("Other", 1)}
        source = _fixture(single=True)
        with self.assertRaisesRegex(ValueError, "Other"):
            pack(source, "male", actions)
        _, index, _ = pack(source, "male", actions, partial=True)
        self.assertEqual(index, {"wait": {"7": [0, 3]}})

    def test_source_mapping_covers_game_actions_except_existing_gaits_and_stills(self):
        from tools.preview_player_motion import GROUPS, HELD
        motions = {action for group in GROUPS.values() for action in group}
        self.assertEqual(set(read_actions(DEFAULT_ACTIONS)), motions - HELD - {"walk", "sprint"})

    def test_material_masks_retain_source_pixels_without_sharing_or_dyeing_faces(self):
        for sex in WANDERER:
            with Image.open(SPRITES / f"{sex}_body.png") as master:
                atlas = master.crop((0, 0, CELL * 8, CELL * 2))
            masks = clothing_masks(atlas, {"stand": {"0": [0, 8]}})
            used = Image.new("L", atlas.size)
            for part, mask in masks.items():
                alpha = mask.getchannel("A")
                self.assertIsNone(ImageChops.multiply(used, alpha).getbbox())
                used = ImageChops.lighter(used, alpha)
                self.assertIsNone(mask.crop((0, CELL, 8 * CELL, 2 * CELL)).getbbox())
                for i in range(8):
                    bounds = mask.crop((i * CELL, 0, (i + 1) * CELL, CELL)).getbbox()
                    self.assertIsNotNone(bounds, (sex, part, i))
                    self.assertGreaterEqual(bounds[1], 17, (sex, part, i))
                expected = Image.new("RGBA", atlas.size)
                expected.paste(atlas, mask=alpha.point(lambda a: 255 if a else 0))
                self.assertEqual(mask.tobytes(), expected.tobytes())

    def test_masks_exclude_skin_and_matching_hues_on_remote_props(self):
        atlas = Image.new("RGBA", (96, 96))
        atlas.paste((224, 166, 125, 255), (26, 0, 64, 96))
        atlas.paste((214, 198, 170, 255), (78, 30, 88, 60))  # book
        atlas.paste((128, 86, 65, 255), (17, 6, 29, 45))  # handle
        atlas.paste((101, 90, 83, 255), (36, 0, 46, 12))  # hair
        for mask in clothing_masks(atlas, {"read": {"0": [0, 1]}}).values():
            self.assertIsNone(mask.getbbox())
