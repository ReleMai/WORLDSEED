"""The title and scenario pages each have a four-plane, seamless landscape."""
from worldseed.config import PACKAGE_ROOT


class TitleParallax:
    def __init__(self, pg):
        self.pg = pg
        self.key = None
        self.layers = ()

    def paint(self, screen, now, *, harbor=False, still=False):
        width, height = screen.get_size()
        name = "harbor" if harbor else "valley"
        # Retain only the active scene, scale crisp source pixels once on resize.
        if self.key != (name, height):
            root = PACKAGE_ROOT / "assets/sprites/title"
            size = (round(height * 4 / 3), height)
            self.layers = tuple(self.pg.transform.scale(
                self.pg.image.load(str(root / f"{name}{i}.png")), size) for i in range(4))
            self.key = name, height
        for layer, speed in zip(self.layers, (0, 1, 2, 4)):
            span = layer.get_width()
            drift = 0 if still else round(now * speed * height / 144000)
            left = ((width-span)//2 - drift) % span
            for x in range(left-span, width, span):
                screen.blit(layer, (x, 0))
