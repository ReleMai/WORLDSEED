"""GPU-ready copies of indoor paintings, keyed by their original PNG bytes."""
from hashlib import sha256
from pathlib import Path
from struct import Struct
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError

MAX_EDGE = 320
DIMENSIONS = Struct("<HH")
ASSETS = Path(__file__).resolve().parents[1] / "assets"


def texture_key(path: Path) -> str:
    return f"rgba-{MAX_EDGE}/{sha256(path.read_bytes()).hexdigest()}"


def scaled_pixels(pg, surface):
    """Keep the same downsampling for the packer, mods and fallback loads."""
    w, h = surface.get_size()
    longest = max(w, h)
    if longest > MAX_EDGE:
        scaled = (max(1, round(w*MAX_EDGE/longest)), max(1, round(h*MAX_EDGE/longest)))
        surface = pg.transform.smoothscale(surface, scaled)
    return (pg.image.tobytes(surface, "RGBA"), *surface.get_size())


def packed_pixels(path: Path, archive: Path = ASSETS/"interior_gpu.zip"):
    """Fail back to the PNG on an asset change, missing bundle or corrupt entry."""
    try:
        with ZipFile(archive) as bundle:
            info = bundle.getinfo(texture_key(path))
            if info.file_size > DIMENSIONS.size + 4*MAX_EDGE**2:
                return None
            data = bundle.read(info)
    except (OSError, KeyError, BadZipFile, ZlibError, RuntimeError, EOFError):
        return None
    if len(data) >= DIMENSIONS.size:
        w, h = DIMENSIONS.unpack_from(data)
        if 0 < max(w, h) <= MAX_EDGE and min(w, h) > 0 and len(data) == DIMENSIONS.size + 4*w*h:
            return data[DIMENSIONS.size:], w, h
    return None
