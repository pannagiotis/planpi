#!/usr/bin/env python3
"""Makes src/font.bin and root/lib/keyboards/* from the data of a Debian system
(packages console-setup-linux, xkb-data, x11-xkb-utils, libx11-data). The results are
kept in the source tree, so this only has to run again to change them.

font.bin: 18 bytes for each character, sorted: its code (2 bytes), then 16 rows of 8
pixels. The bitmaps are in the public domain. The layouts come from xkeyboard-config."""
import ctypes
import ctypes.util
import glob
import gzip
import os
import re
import struct
import subprocess

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_psf(path):
    data = gzip.open(path).read()
    if data[:2] != b"\x36\x04" or data[3] != 16:
        return {}
    count, glyphs, i, sequence = 512 if data[2] & 1 else 256, {}, 0, False
    for (value,) in struct.iter_unpack("<H", data[4 + count * 16:]):
        if value == 0xFFFF:
            i, sequence = i + 1, False
        elif value == 0xFFFE:
            sequence = True
        elif not sequence:
            glyphs.setdefault(value, data[4 + i * 16:4 + (i + 1) * 16])
    return glyphs


# What programs for terminals use and those fonts lack: 8 pixels wide, from the row given on.
DRAWN = """
❯ 3 ##...... .##..... ..##.... ...##... ....##.. ...##... ..##.... .##..... ##......
❮ 3 ....##.. ...##... ..##.... .##..... ##...... .##..... ..##.... ...##... ....##..
❱ 3 .##..... .###.... ..###... ...###.. ....###. ...###.. ..###... .###.... .##.....
➜ 4 ....#... ....##.. .....##. ######## ######## .....##. ....##.. ....#...
➤ 4 ##...... .###.... .#####.. ..###### ..###### .#####.. .###.... ##......
⏵ 3 .#...... .##..... .###.... .####... .#####.. .####... .###.... .##..... .#......
⏴ 3 .....#.. ....##.. ...###.. ..####.. .#####.. ..####.. ...###.. ....##.. .....#..
⏶ 5 ...#.... ..###... .#####.. #######.
⏷ 5 #######. .#####.. ..###... ...#....
⏩ 3 #...#... ##..##.. ###.###. ######## ###.###. ##..##.. #...#...
⏸ 3 .##.##.. .##.##.. .##.##.. .##.##.. .##.##.. .##.##.. .##.##.. .##.##.. .##.##..
⏹ 4 .######. .######. .######. .######. .######. .######. .######.
⏺ 4 ..####.. .######. ######## ######## ######## ######## .######. ..####..
⎿ 0 ..#..... ..#..... ..#..... ..#..... ..#..... ..#..... ..#..... ..######
⏎ 4 ......#. ......#. ..#...#. .##...#. #######. .##..... ..#.....
⎯ 8 ########
✓ 3 .......# ......## ......#. .....##. #....#.. ##..##.. .##.#... ..###... ...#....
✔ 3 ......## ......## .....### #....##. ##..###. ###.##.. .#####.. ..###... ...#....
✕ 4 #.....#. ##...##. .##.##.. ..###... ..###... .##.##.. ##...##. #.....#.
✢ 4 ...#.... ...#.... ...#.... .##.##.. ...#.... ...#.... ...#....
✳ 3 ...#.... #..#..#. .#.#.#.. ..###... ###.###. ..###... .#.#.#.. #..#..#. ...#....
✱ 3 ...##... #..##..# ##.##.## .######. ...##... .######. ##.##.## #..##..# ...##...
✲ 3 ...##... #..##..# ##.##.## .##..##. ..#..#.. .##..##. ##.##.## #..##..# ...##...
✶ 3 ...#.... ...#.... ##.#.##. .#####.. ..###... .#####.. ##.#.##. ...#.... ...#....
✻ 3 ...#.... .#.#.#.. ..###... ##.#.##. ..###... ##.#.##. ..###... .#.#.#.. ...#....
✽ 3 ..###... #.###.#. ###.###. .#####.. ##.#.##. .#####.. ###.###. #.###.#. ..###...
✦ 3 ...#.... ...#.... ..###... .#####.. #######. .#####.. ..###... ...#.... ...#....
✧ 3 ...#.... ...#.... ..#.#... .#...#.. #.....#. .#...#.. ..#.#... ...#.... ...#....
★ 3 ...#.... ...#.... ..###... #######. .#####.. ..###... .#####.. .##.##.. .#...#..
☆ 3 ...#.... ...#.... ..#.#... ###.###. .#...#.. ..#.#... .#.#.#.. .##.##.. .#...#..
⚠ 3 ...#.... ..#.#... ..#.#... .#.#.#.. .#.#.#.. .#.#.#.. #.....#. #..#..#. #######.
⚡ 2 ....##.. ...##... ..##.... .##..... #######. ....##.. ...##... ..##.... .##..... .#......
ℹ 3 ...##... ...##... ........ ..###... ...##... ...##... ...##... ...##... ..####..
‣ 5 .#...... .###.... .#####.. .###.... .#......
◦ 6 ..##.... .#..#... .#..#... ..##....
⋮ 4 ...##... ...##... ........ ...##... ...##... ........ ...##... ...##...
⋯ 7 ##.##.## ##.##.##
◐ 4 ..####.. .###..#. ####...# ####...# ####...# ####...# .###..#. ..####..
◑ 4 ..####.. .#..###. #...#### #...#### #...#### #...#### .#..###. ..####..
◒ 4 ..####.. .#....#. #......# #......# ######## ######## .######. ..####..
◓ 4 ..####.. .######. ######## ######## #......# #......# .#....#. ..####..
◉ 4 ..####.. .#....#. #..##..# #.####.# #.####.# #..##..# .#....#. ..####..
◎ 4 ..####.. .#....#. #..##..# #.#..#.# #.#..#.# #..##..# .#....#. ..####..
◯ 4 ..####.. .#....#. #......# #......# #......# #......# .#....#. ..####..
□ 4 ######## #......# #......# #......# #......# #......# #......# ########
▪ 6 ..####.. ..####.. ..####.. ..####..
▫ 6 ..####.. ..#..#.. ..#..#.. ..####..
△ 4 ...#.... ..#.#... ..#.#... .#...#.. .#...#.. #.....#. #######.
▽ 4 #######. #.....#. .#...#.. .#...#.. ..#.#... ..#.#... ...#....
▷ 3 #....... ###..... #..##... #....##. #......# #....##. #..##... ###..... #.......
◁ 3 .......# .....### ...##..# .##....# #......# .##....# ...##..# .....### .......#
▸ 5 .#...... .###.... .#####.. .###.... .#......
▹ 5 .#...... .###.... .#..##.. .###.... .#......
▾ 6 #######. .#####.. ..###... ...#....
▿ 6 #######. .#...#.. ..#.#... ...#....
◇ 4 ...#.... ..#.#... .#...#.. #.....#. .#...#.. ..#.#... ...#....
◼ 5 .######. .######. .######. .######. .######. .######.
◻ 5 .######. .#....#. .#....#. .#....#. .#....#. .######.
↻ 3 ..###.#. .#...##. #....##. #....... #....... #.....#. .#...#.. ..###...
↺ 3 #.###... ##...#.. ##....#. ......#. ......#. #.....#. .#...#.. ..###...
↳ 3 .#...... .#...... .#...#.. .#...##. .####### .....##. .....#..
↪ 3 .####... #....... #....#.. #....##. .####### .....##. .....#..
↩ 3 ...####. .......# ..#....# .##....# #######. .##..... ..#.....
↯ 2 ....#... ...#.... ..#..... .####... ....#... ...#.... ..#..... .##.#... .###.... .####...
⇧ 3 ...#.... ..#.#... .#...#.. ###.###. ..#.#... ..#.#... ..#.#... ..###...
⚙ 3 ...##... .#.##.#. ..####.. .##..##. ##....## ##....## .##..##. ..####.. .#.##.#. ...##...
✏ 3 ......#. .....### ....###. ...###.. ..###... .###.... ###..... ##...... #.......
"""


def draw(font):
    """Adds DRAWN, and what can be computed: parts of a cell, and the dots that show progress."""
    for line in DRAWN.split("\n"):
        if line:
            code, top, *rows = line.split()
            rows = [int(r.replace(".", "0").replace("#", "1"), 2) for r in rows]
            font.setdefault(ord(code), bytes(int(top)) + bytes(rows) + bytes(16 - int(top) - len(rows)))
    for i in range(8):                          # from below, and from the left
        font.setdefault(0x2581 + i, bytes(14 - 2 * i) + b"\xff" * (2 + 2 * i))
        font.setdefault(0x2588 + i, bytes([0xFF << i & 0xFF]) * 16)
    font.setdefault(0x2594, b"\xff\xff" + bytes(14))
    font.setdefault(0x2595, b"\1" * 16)
    for i, quarters in enumerate((4, 8, 1, 13, 9, 7, 11, 2, 6, 14)):            # 1 2 above, 4 8 below
        upper, lower = ((0xF0 if q & 1 else 0) | (0x0F if q & 2 else 0) for q in (quarters, quarters >> 2))
        font.setdefault(0x2596 + i, bytes([upper] * 8 + [lower] * 8))
    for dots in range(256):
        rows = bytearray(16)
        for bit, (x, y) in enumerate(((0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2), (0, 3), (1, 3))):
            if dots >> bit & 1:
                for r in (1, 2):
                    rows[y * 4 + r] |= 0x06 if x else 0x60
        font.setdefault(0x2800 + dots, bytes(rows))


def make_font():
    font = {}
    for family in "VGA16", "TerminusBoldVGA16", "Fixed16":
        for path in sorted(glob.glob(f"/usr/share/consolefonts/*-{family}.psf.gz")):
            for code, glyph in read_psf(path).items():
                if code >= 32:
                    font.setdefault(code, glyph)
    font[0xFFFD] = bytes([0, 0, 0x7E, 0x42, 0x42, 0x42, 0x42, 0x42, 0x42, 0x42, 0x42, 0x7E, 0, 0, 0, 0])
    font[0xA0] = bytes(16)
    font.setdefault(0x20AC, font[0xFFFD])
    draw(font)
    with open(HERE + "/src/font.bin", "wb") as f:
        for code in sorted(font):
            f.write(struct.pack("<H16s", code, font[code]))
    print(len(font), "characters")
    return font


ROWS = (["TLDE"] + [f"AE{i:02}" for i in range(1, 13)], [f"AD{i:02}" for i in range(1, 13)] + ["BKSL"],
        [f"AC{i:02}" for i in range(1, 12)], ["LSGT"] + [f"AB{i:02}" for i in range(1, 11)])
DEAD = {"grave": "`", "acute": "´", "circumflex": "^", "tilde": "~", "macron": "¯", "breve": "˘", "abovedot": "˙",
        "diaeresis": "¨", "abovering": "˚", "doubleacute": "˝", "caron": "ˇ", "cedilla": "¸", "ogonek": "˛"}
LAYOUTS = {"us": ("us", "English (US)"), "uk": ("gb", "English (UK)"), "gr": ("gr", "Greek"), "de": ("de", "German"),
           "fr": ("fr", "French"), "es": ("es", "Spanish"), "it": ("it", "Italian"), "pt": ("pt", "Portuguese"),
           "br": ("br", "Portuguese (Brazil)"), "ru": ("ru", "Russian"), "ua": ("ua", "Ukrainian"),
           "bg": ("bg", "Bulgarian"), "rs": ("rs", "Serbian"), "mk": ("mk", "Macedonian"), "tr": ("tr", "Turkish"),
           "pl": ("pl", "Polish"), "cz": ("cz", "Czech"), "sk": ("sk", "Slovak"), "hu": ("hu", "Hungarian"),
           "ro": ("ro", "Romanian"), "hr": ("hr", "Croatian"), "al": ("al", "Albanian"), "se": ("se", "Swedish"),
           "no": ("no", "Norwegian"), "dk": ("dk", "Danish"), "fi": ("fi", "Finnish"), "is": ("is", "Icelandic"),
           "ch": ("ch", "German (Switzerland)"), "be": ("be", "Belgian"), "il": ("il", "Hebrew"),
           "am": ("am", "Armenian"), "ge": ("ge", "Georgian")}

xkb = ctypes.CDLL(ctypes.util.find_library("xkbcommon"))
xkb.xkb_keysym_from_name.restype = ctypes.c_uint32
xkb.xkb_keysym_to_utf32.restype = ctypes.c_uint32


def character(symbol):
    if symbol.startswith("dead_"):
        return DEAD.get(symbol[5:], " ")
    code = xkb.xkb_keysym_to_utf32(xkb.xkb_keysym_from_name(symbol.encode(), 0))
    return chr(code) if 32 < code < 0x10000 and not 0x7F <= code < 0xA0 else " "


def compositions():
    """[(dead character, letter, result)] from X's table."""
    out = []
    table = open("/usr/share/X11/locale/en_US.UTF-8/Compose", encoding="utf-8").read()
    for keys, result in re.findall(r'^((?:<\w+> ?)+)\s*: "(.)"', table, re.M):
        keys = re.findall(r"<(\w+)>", keys)
        if len(keys) == 2 and keys[0][5:] in DEAD and keys[0].startswith("dead_") and not keys[1].startswith("dead_"):
            out.append((DEAD[keys[0][5:]], character(keys[1]), result))
    return out


def make_layouts(font):
    composed = compositions()
    for name, (layout, title) in LAYOUTS.items():
        keymap = ('xkb_keymap { xkb_keycodes { include "evdev+aliases(qwerty)" }; xkb_types { include "complete" }; '
                  'xkb_compat { include "complete" }; xkb_symbols { include "pc+%s" }; };' % layout)
        text = subprocess.run(["xkbcomp", "-w0", "-xkb", "-", "-"], input=keymap, capture_output=True, text=True, check=True).stdout
        keys = {}
        for key, body in re.findall(r"key <(\w+)>\s*\{(.*?)\};", text, re.S):
            symbols = re.search(r"\[([^\]]*)\]\s*\}?$", body.strip()) or re.search(r"symbols\[Group1\]=\s*\[([^\]]*)\]", body)
            if symbols:
                keys[key] = [s.strip() for s in symbols.group(1).split(",")]
        levels = []
        for level in 0, 1, 2:
            levels.append(["".join(character(keys[k][level]) if len(keys.get(k, ())) > level else " " for k in row).rstrip()
                           for row in ROWS])
        used = set("".join("".join(rows) for rows in levels))
        dead = {DEAD[s[5:]] for k in keys.values() for s in k[:3] if s.startswith("dead_") and s[5:] in DEAD}
        letters = used | {c.upper() for c in used if len(c.upper()) == 1}
        lines = [f"# {title}", "plain:"] + levels[0] + ["shift:"] + levels[1]
        if any(levels[2]) and name != "us":
            lines += ["altgr:"] + levels[2]
        if dead & used:
            lines.append("dead:")
            for d in sorted(dead & used):
                words = sorted({d + base + result for mark, base, result in composed
                                if mark == d and base in letters and base not in " '´" and ord(result) in font})
                for i in range(0, len(words), 16):
                    lines.append(" ".join(words[i:i + 16]))
        if name == "gr":                    # a dead key's result may be another dead key
            lines.append("¨´΅ ´¨΅ ΅ιΐ ΅υΰ")
        with open(f"{HERE}/root/lib/keyboards/{name}", "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    print(len(LAYOUTS), "layouts")


if __name__ == "__main__":
    make_layouts(make_font())
