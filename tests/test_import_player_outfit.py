"""A fitted item inherits its body frame's origin, never its own bounds."""
from io import BytesIO
import json
import unittest
from zipfile import ZipFile

from PIL import Image

from tools.import_player_outfit import DIRECTIONS, SPRITES, WALK, build_sheet


def _png(image):
    buffer = BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def _fixture(sex, *, other=False, fault=None):
    """Construct an export from the shipped body with a small off-centre item."""
    count = 3 if other else 8
    item = dict(name="Buckle", item_id="buckle", folder="items/buckle")
    clip = dict(name="Run" if other else "Trail walk", folder="clip",
                animation_group_id="run" if other else WALK[sex],
                directions={d: dict(frames=count, items_on=["buckle"]) for d in DIRECTIONS},
                framing={d: dict(width=144, height=144) for d in DIRECTIONS})
    size = 156 if sex == "male" else 148
    data = dict(canvas=dict(width=size, height=size), directions=DIRECTIONS[::-1],
                items=[item], animations=[clip])
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive, Image.open(SPRITES / f"{sex}_body.png") as body:
        for col, direction in enumerate(DIRECTIONS):
            for row in range(count + 1):
                path = (f"animations/clip/{direction}/frame_{row-1:03d}.png" if row
                        else f"rotations/{direction}.png")
                x, y = col * 96, row * 96
                dimensions = (144, 144) if row else (size, size)
                bare = Image.new("RGBA", dimensions)
                origin = (bare.width - 96) // 2, 18 + (row + col) % 7
                bare.paste(body.crop((x, y, x + 96, y + 96)), origin)
                garment = Image.new("RGBA", dimensions)
                garment.putpixel((origin[0] + 53, origin[1] + 45), (col, row, 11, 255))
                if sex == "male" and col == 0 and row == 2:
                    # The original south stride is 97 px high. The body fit
                    # drops its centre row, but the garment uses the soles.
                    cut = origin[1] + 48
                    bare.paste(bare.crop((0, cut, bare.width, cut + 48)), (0, cut + 1))
                if fault and col == 0 and row == 1:
                    if fault == "body":
                        bare.putpixel((origin[0] + 48, origin[1] + 48), (255, 0, 0, 255))
                    elif fault == "blank":
                        garment = Image.new("RGBA", dimensions)
                    elif fault == "size":
                        garment = garment.crop((0, 0, 128, 128))
                    elif fault == "clipped":
                        garment.putpixel((origin[0] - 1, 70), (1, 2, 3, 255))
                    elif fault == "missing":
                        continue
                    elif fault == "direction":
                        del clip["directions"][direction]
                    elif fault == "unfitted":
                        clip["directions"][direction]["items_on"] = []
                archive.writestr("bare/" + path, _png(bare))
                archive.writestr("items/buckle/" + path, _png(garment))
        archive.writestr("outfit.json", json.dumps(data))
    return buffer


class PlayerOutfitImportTests(unittest.TestCase):
    def test_full_walk_retains_body_and_offset_in_every_cell(self):
        for sex in WALK:
            source = _fixture(sex)
            with Image.open(SPRITES / f"{sex}_body.png") as master:
                self.assertEqual(build_sheet(source, sex).tobytes(), master.tobytes())
            layer = build_sheet(source, sex, "Buckle")
            fitted = build_sheet(source, sex, "Buckle", fit_tall=True)
            self.assertEqual(layer.size, (768, 864))
            for col in range(8):
                for row in range(9):
                    y = 44 if (sex, col, row) == ("male", 0, 2) else 45
                    self.assertEqual(layer.getpixel((col * 96 + 53, row * 96 + y)), (col, row, 11, 255))
                    self.assertEqual(fitted.getpixel((col * 96 + 53, row * 96 + 45)), (col, row, 11, 255))

    def test_separate_clip_has_no_standing_row(self):
        source = _fixture("female", other=True)
        body = build_sheet(source, "female", animation="Run")
        layer = build_sheet(source, "female", "buckle", "run")
        self.assertEqual(body.size, (768, 288))
        self.assertEqual(layer.size, body.size)
        self.assertEqual(layer.getpixel((53, 45)), (0, 1, 11, 255))
        self.assertEqual(body.getbbox()[3], 288)

    def test_incomplete_or_misaligned_exports_are_rejected(self):
        for fault, message in (("body", "does not match"), ("blank", "Empty frame"),
                               ("size", "dimensions"), ("missing", "Missing"), ("clipped", "clipped"),
                               ("direction", "Incomplete"), ("unfitted", "not been fitted")):
            with self.subTest(fault=fault), self.assertRaisesRegex(ValueError, message):
                build_sheet(_fixture("male", fault=fault), "male", "Buckle")
