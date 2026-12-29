"""Small, reusable illustrations for journals and reading copies."""
from worldseed.config import PACKAGE_ROOT


def subject(text):
    text = text.casefold()
    for index, terms in enumerate((
        ('village', 'town'),
        ('thread', 'sleeve', 'cloth', 'weav', 'tailor'),
        ('medicine', 'herb', 'healer', 'field', 'garden', 'farmer', 'orchard'),
        ('smith', 'steel', 'guard', 'anvil', 'metal', 'forge'),
        ('stag', 'deer', 'forest', 'hunt', 'beast'),
        ('survey', 'road', 'bridge', 'sail', 'map', 'travel'),
    )):
        if any(term in text for term in terms):
            return index
    return 0


def field_plate(term, area, index):
    size = min(area.w, area.h, 256)
    if size < 36:
        return
    if not hasattr(term, '_field_plates'):
        term._field_sheet = term.pg.image.load(str(PACKAGE_ROOT / 'assets' / 'field_plates.png'))
        term._field_plates = {}
    cache = term._field_plates
    if (index, size) not in cache:
        if len(cache) >= 24:
            cache.clear()
        tile = term._field_sheet.get_width() // 3
        art = term._field_sheet.subsurface(index % 3 * tile, index // 3 * tile, tile, tile)
        cache[index, size] = term.pg.transform.smoothscale(art, (size, size))
    image = cache[index, size]
    term.screen.blit(image, image.get_rect(center=area.center))
