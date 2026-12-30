"""A calculator."""
from window import Window

w = Window("Calculator", width=196, height=236, resizable="no")
w.add("text", "display", "0", x=8, y=8, width=180, height=24, align="right", background="white")
KEYS = "7", "8", "9", "/", "4", "5", "6", "*", "1", "2", "3", "-", "0", ".", "=", "+", "C", "(", ")", "<"
NAMES = {"/": "divide", ".": "point"}           # not possible as names of folders
for i, key in enumerate(KEYS):
    w.add("button", NAMES.get(key, key), key, x=8 + i % 4 * 46, y=40 + i // 4 * 38, width=42, height=34,
          **({"background": "orange", "color": "white"} if key in "/*-+=" else {}))

typed = ""
for event in w.events():
    if event.kind == "click":
        key = next((k for k, name in NAMES.items() if name == event.name), event.name)
    elif event.kind == "key":
        key = {10: "=", 13: "=", 8: "<", 127: "<", 27: "C"}.get(event.values[0]) or chr(event.values[0] & 127)
        if key not in KEYS:
            continue
    else:
        continue
    if key == "C":
        typed = ""
    elif key == "<":
        typed = typed[:-1]
    elif key == "=":
        try:
            # Only digits and operators can get here. ** could take forever.
            typed = str(eval(typed)) if typed and "**" not in typed else typed
            if typed.endswith(".0"):
                typed = typed[:-2]
        except Exception:
            w["display"].text = "error"
            typed = ""
            continue
    else:
        typed += key
    w["display"].text = typed[-22:] or "0"
