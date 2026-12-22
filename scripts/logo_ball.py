"""Cut the site's basketball out of the logo artwork, for hoop2vec/brand.py.

    python scripts/logo_ball.py LIGHT.png DARK.png

The artwork is two 3000 x 2000 files with transparent backgrounds: the mark with black brackets, and the same mark with
white ones for dark pages. brand.py draws the brackets itself, so only the ball is kept. The two balls are the same
but for the light along the right edge, which is stronger in the dark file. The site uses one ball in both themes,
with that light halfway between the two.

Writes three sizes to hoop2vec/images/: ball.webp (640 pixels) for the icons, ball-home.webp (200) for the home page,
and ball-site.webp (128) for the logo and everything else down to about 17 pixels. A small ball looks darker than a big
one, so each is brightened, the smallest most. Its seams are widened too: in the artwork they're 3 percent of the
ball's width, which is under a pixel in the top bar.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

OUT = Path(__file__).resolve().parents[1] / "hoop2vec" / "images"
CENTER, R = (1500, 1000), 910            # the ball in the artwork, in pixels
SEAM = 0.032                             # its seams' width, as a share of its diameter


def ball(path: str) -> np.ndarray:
    """The ball alone, cropped to its edges: RGBA from 0 to 1."""
    a = np.asarray(Image.open(path).convert("RGBA")).astype(np.float32) / 255
    (cx, cy), y, x = CENTER, *np.ogrid[:a.shape[0], :a.shape[1]]
    a[(x + .5 - cx) ** 2 + (y + .5 - cy) ** 2 > (R + 10) ** 2] = 0
    return a[cy - R:cy + R, cx - R:cx + R]


def widen(a: np.ndarray, seam: float) -> np.ndarray:
    """The same ball with its seams widened to ``seam`` of the diameter. The new edges take the color of the nearest
    seam, so the seams keep their own light and shade."""
    r, b = a[..., 0], a[..., 2]
    dark = ndimage.binary_opening((a[..., 3] > .8) & (r - b < .15) & (r < .47), iterations=3)   # black, not leather
    parts, n = ndimage.label(dark)
    size = np.bincount(parts.ravel())[1:]
    dark = parts == 1 + size.argmax() if n else dark                                            # all one shape
    away = ndimage.distance_transform_edt(~dark)
    inside = ndimage.distance_transform_edt(dark) > 6
    i, j = ndimage.distance_transform_edt(~inside, return_distances=False, return_indices=True)
    t = np.clip((R * (seam - SEAM) + 1.5 - away) / 3, 0, 1)[..., None]
    return np.dstack([a[..., :3] * (1 - t) + a[..., :3][i, j] * t, a[..., 3]])


def brighten(a: np.ndarray, by: float) -> np.ndarray:
    """Lift the shadows most and the highlights a little. Every color keeps its hue, so the leather stays orange."""
    light = (a[..., :3] @ np.float32([.3, .59, .11]))[..., None].clip(1e-3)
    return np.dstack([a[..., :3] * light ** -by, a[..., 3]])


def save(a: np.ndarray, size: int, name: str, quality: int):
    im = Image.fromarray((a.clip(0, 1) * 255 + .5).astype(np.uint8), "RGBA").resize((size, size), Image.LANCZOS)
    im.save(OUT / name, "WEBP", quality=quality, method=6)
    print(f"{name}: {size} px, {(OUT / name).stat().st_size:,} bytes")


def main(light: str, dark: str):
    OUT.mkdir(exist_ok=True)
    a = (ball(light) + ball(dark)) / 2
    save(brighten(a, .1), 640, "ball.webp", 90)
    save(brighten(a, .1), 200, "ball-home.webp", 82)
    save(brighten(widen(a, .05), .2), 128, "ball-site.webp", 84)


if __name__ == "__main__":
    main(*sys.argv[1:3])
