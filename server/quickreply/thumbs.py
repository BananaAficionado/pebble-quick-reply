"""Shrinks a photo to something a watch can show: a small PNG in at most 16 of its 64 colours."""

import io

from PIL import Image

MOST_BYTES = 6500  # What fits in one message to the watch, with room for the rest of it.
MOST_PIXELS = 25_000_000  # A bigger one than this didn't come from the services, which send small copies.
SHADES = (0, 85, 170, 255)
WATCH = [part for r in SHADES for g in SHADES for b in SHADES for part in (r, g, b)]


def _in(picture, colours):
    """The same picture in the given colours, with the ones in between made of dots."""
    palette = Image.new("P", (1, 1))
    palette.putpalette((colours + colours[:3] * 256)[:768])
    return picture.quantize(palette=palette, dither=Image.Dither.FLOYDSTEINBERG)


def _best(counts, most=16):
    """The colours that would be missed the most, so that a small red ball stays red."""
    def far(a, b):
        return sum((x - y) ** 2 for x, y in zip(WATCH[3 * a:3 * a + 3], WATCH[3 * b:3 * b + 3]))
    counts = [(n ** .5, i) for n, i in counts]  # Or a big sky would take them all.
    picked, off = [], {i: float("inf") for _, i in counts}
    while len(picked) < min(most, len(counts)):
        best = min((i for _, i in counts if i not in picked), key=lambda c: sum(n * min(off[i], far(i, c)) for n, i in counts))
        picked.append(best)
        off = {i: min(off[i], far(i, best)) for i in off}
    return picked


def thumbnail(data, width, height):
    """Raises ValueError or OSError if it isn't a picture that can be used."""
    with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as source:
        if source.width * source.height > MOST_PIXELS:
            raise ValueError("too big")
        source.draft("RGB", (width * 2, height * 2))
        full = source.convert("RGBA")
    plain = Image.alpha_composite(Image.new("RGBA", full.size, "white"), full).convert("RGB")
    while True:
        small = plain.copy()
        small.thumbnail((width, height))
        used = _best(_in(small, WATCH).getcolors())
        few = _in(small, [part for i in used for part in WATCH[3 * i:3 * i + 3]])
        few = few.point([i if i < len(used) else 0 for i in range(256)])
        out = io.BytesIO()
        few.save(out, "PNG", bits=4, optimize=True)
        if out.tell() <= MOST_BYTES:
            return out.getvalue()
        width, height = width * 9 // 10, height * 9 // 10
