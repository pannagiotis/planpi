"""Chooses what is behind the windows: a picture from /home/pictures or /home/downloads, or colors. It is kept in /home/settings/general."""
import settings
from gallery import WIDTH, Gallery, ask
from window import Window

PAPERS = "#2C4A6E #16202E", "#2E6B4F #12261C", "#7A4A78 #2A1830", "#A0603C #301C12", "#5A6470 #20242A", "#101418", "#3C7FB0 #BFD8E6", "#D8C8A8 #8A7450"


def mark():
    """A frame around the one in use."""
    now = settings.load().get("wallpaper", PAPERS[0])
    for choices in colors, gallery.paths:
        for name, value in choices.items():
            w[name].set(background="#2F6FD0" if value == now else None)
    w["now"].text = "Now: " + now


w = Window("Background", width=WIDTH, height=430, resizable="no")
w.add("text", "t1", "Colors", x=16, y=12, color="blue")
colors = {}
for i, paper in enumerate(PAPERS):
    frame = w.add("box", f"color {i}", x=14 + i * 84, y=34, width=78, height=44)
    frame.add("button", "use", " ", x=4, y=4, width=70, height=36, background=paper.split()[0])
    colors[f"color {i}"] = paper
w.add("button", "other", "Another picture...", x=16, y=-36)
w.add("text", "now", x=190, y=-31, width=-12, height=16, color="grey")
gallery = Gallery(w, 92)
mark()
for event in w.events():
    if event.kind == "click" and event.name == "other":
        paper = ask("Background", "Use")
    elif event.kind == "click" and event.name.partition("/")[0] in colors:
        paper = colors[event.name.partition("/")[0]]
    else:
        paper = gallery.event(event)
    if paper:
        settings.change("wallpaper", paper)
    if paper or event.name == "more":
        mark()
