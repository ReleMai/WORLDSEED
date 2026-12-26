"""Regenerate the optional indoor GPU source cache with python -m tools.pack_interior_textures."""
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from worldseed.presentation.interior_textures import (
    ASSETS, DIMENSIONS, MAX_EDGE, scaled_pixels, texture_key,
)


def build():
    import pygame
    from worldseed.presentation.visuals import VisualRegistry
    visuals = VisualRegistry.load_default()
    files = [path for category in ("containers", "interiors")
             for path in (ASSETS/"sprites"/category).rglob("*.png")]
    files.extend(visuals.base_dir/path for path in visuals.manifest["building_doors"].values())
    output = ASSETS/"interior_gpu.zip"
    temporary = output.with_suffix(".tmp")
    with ZipFile(temporary, "w") as bundle:
        for path in sorted(files):
            surface = pygame.image.load(str(path))
            if max(surface.get_size()) <= MAX_EDGE:
                continue
            key = texture_key(path)
            if key in bundle.namelist():
                continue
            pixels, w, h = scaled_pixels(pygame, surface)
            info = ZipInfo(key)
            info.create_system = 0
            bundle.writestr(info, DIMENSIONS.pack(w, h)+pixels, compress_type=ZIP_DEFLATED)
        print(f"Packed {len(bundle.infolist())} GPU materials.")
    temporary.replace(output)


if __name__ == "__main__":
    build()
