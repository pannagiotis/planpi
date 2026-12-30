"""The fonts in /lib/fonts: sans, serif and mono, each also bold, italic and both.

    font = fonts.get("serif-bold")
    font.widths("text", 200)        # where each character begins, at 20 pixels
    font.height(200)                # (above the baseline, below it, between lines)

Sizes are in tenths of a pixel. tools/make_fonts.py makes the files, from the Liberation fonts."""
import _font

FOLDER = "/lib/fonts"
SERIF = "serif", "times", "georgia", "garamond", "cambria", "palatino", "book", "tinos", "roman", "century"
MONO = "mono", "courier", "consol", "cousine", "code", "menlo", "typewriter"
_open = {}


def get(name):
    """The font of this name; sans if there is none."""
    font = _open.get(name)
    if font is None:
        try:
            if "/" in name:
                raise OSError
            with open(f"{FOLDER}/{name}.font", "rb") as f:
                font = _font.Font(f.read())
        except (OSError, ValueError):
            if name == "sans":
                raise
            font = get("sans")
        _open[name] = font
    return font


def like(name):
    """Which of the three families is most like a font with this name."""
    name = name.lower()
    if any(n in name for n in MONO):
        return "mono"
    return "serif" if any(n in name for n in SERIF) and "sans" not in name else "sans"
