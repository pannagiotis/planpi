"""Makes pictures of every kind, and compares what Plan Π makes of them with Pillow."""
import os, random, subprocess, sys
from PIL import Image, ImageChops, ImageDraw, ImageStat

out = sys.argv[1]
random.seed(1)


def drawing(mode, w, h):
    im = Image.new("RGBA", (w, h), (250, 240, 200, 255))
    d = ImageDraw.Draw(im)
    for i in range(12):
        x, y = random.randrange(w), random.randrange(h)
        d.ellipse((x, y, x + w // 3, y + h // 3), fill=tuple(random.randrange(256) for _ in range(3)) + (random.choice((255, 255, 120, 0)),))
    d.line((0, 0, w, h), fill=(0, 0, 0, 255), width=3)
    if mode == "RGBA":
        return im
    back = Image.new("RGB", (w, h), "white")
    back.paste(im, mask=im.getchannel("A"))
    return back.convert(mode)


made = []
def save(name, im, **options):
    path = f"{out}/corpus/{name}"
    im.save(path, **options)
    made.append(path)


for w, h in (64, 48), (37, 51), (1, 1), (9, 200):
    n = f"{w}x{h}"
    for mode in "1", "L", "P", "RGB", "RGBA":
        save(f"{mode}{n}.png", drawing(mode, w, h))
    save(f"LA{n}.png", drawing("RGBA", w, h).convert("LA"))
    save(f"p4{n}.png", drawing("RGB", w, h).quantize(12))
    save(f"p2{n}.png", drawing("RGB", w, h).quantize(4), bits=2)
    save(f"16{n}.png", drawing("L", w, h).convert("I;16"))
    save(f"{n}.gif", drawing("RGB", w, h))
    save(f"i{n}.gif", drawing("RGB", w, h).quantize(200), interlace=1)
    p = drawing("RGB", w, h).quantize(30)
    save(f"t{n}.gif", p, transparency=3)
    save(f"t{n}.png", p, transparency=3)
    for sub in 0, 1, 2:
        im = drawing("RGB", w, h)
        for prog in False, True:
            save(f"{sub}{prog}{n}.jpg", im, quality=85, subsampling=sub, progressive=prog)
    save(f"L{n}.jpg", drawing("L", w, h), quality=70)
    save(f"Lp{n}.jpg", drawing("L", w, h), quality=70, progressive=True)
    save(f"r{n}.jpg", drawing("RGB", w, h), restart_marker_blocks=2)
    for q in 10, 50, 90:
        save(f"q{q}{n}.webp", drawing("RGB", w, h), quality=q, method=q % 7)
    save(f"a{n}.webp", drawing("RGBA", w, h), quality=60)
    save(f"l{n}.webp", drawing("RGBA", w, h), lossless=True)
    save(f"l4{n}.webp", drawing("RGB", w, h).quantize(4).convert("RGB"), lossless=True)
    save(f"m{n}.webp", drawing("RGB", w, h), save_all=True, append_images=[drawing("RGB", w, h)], quality=60)
bad = 0
plain = {}
SVG = {
    "rect": ('<svg viewBox="0 0 10 10"><rect x="2" y="2" width="6" height="6" fill="#ff0000"/></svg>', {(50, 50): (255, 0, 0), (10, 10): (255, 255, 255), (79, 79): (255, 0, 0), (81, 81): (255, 255, 255)}),
    "path": ('<svg width="10" height="10"><g fill="none" stroke="#0000ff" stroke-width="2"><path d="M1 5h8M5 1v8"/></g></svg>', {(50, 50): (0, 0, 255), (30, 50): (0, 0, 255), (30, 30): (255, 255, 255)}),
    "arc": ('<svg viewBox="0 0 10 10"><path d="M5 1a4 4 0 1 0 0 8a4 4 0 100-8z M5 3a2 2 0 1 1 0 4a2 2 0 110-4z" fill-rule="evenodd"/></svg>', {(50, 50): (255, 255, 255), (50, 20): (0, 0, 0), (20, 50): (0, 0, 0), (12, 12): (255, 255, 255)}),
    "use": ('<svg viewBox="0 0 10 10"><use href="#a" fill="red" x="5"/></svg><svg><symbol id="a" viewBox="0 0 10 10"><circle cx="2.5" cy="5" r="2"/></symbol></svg>', {(75, 50): (255, 0, 0), (25, 50): (255, 255, 255)}),
    "self": ('<svg viewBox="0 0 10 10"><g id="a"><use href="#a"/><use href="#a"/><rect width="5" height="10"/></g></svg>', {(20, 50): (0, 0, 0), (80, 50): (255, 255, 255)}),
    "turned": ('<svg viewBox="0 0 10 10"><rect x="-1" y="-5" width="2" height="10" transform="translate(5 5) rotate(90)"/></svg>', {(10, 50): (0, 0, 0), (50, 10): (255, 255, 255)}),
}
for name, (text, points) in SVG.items():
    path = f"{out}/corpus/{name}.svg"
    open(path, "w").write(text)
    r = subprocess.run([f"{out}/show", path, "100", "100"], capture_output=True)
    open(f"{out}/x.ppm", "wb").write(r.stdout)
    for at, color in points.items():
        got = Image.open(f"{out}/x.ppm").getpixel(at) if r.stdout else r.stderr[-300:]
        if got != color:
            print("FAIL", path, at, got, color); bad += 1
for path in made:
    r = subprocess.run([f"{out}/show", path], capture_output=True)
    if r.returncode:
        print("FAIL", path, r.stderr[:200]); bad += 1; continue
    open(f"{out}/x.ppm", "wb").write(r.stdout)
    mine = Image.open(f"{out}/x.ppm")
    im = Image.open(path)
    if im.mode == "I;16":
        im = im.point(lambda v: v / 256).convert("L")
    im = im.convert("RGBA")
    want = Image.new("RGB", im.size, "white")
    want.paste(im, mask=im.getchannel("A"))
    diff = ImageStat.Stat(ImageChops.difference(mine, want))
    name = os.path.basename(path)
    if "False" in name:
        plain[name] = r.stdout
    if "True" in name and plain[name.replace("True", "False")] != r.stdout:     # the same numbers in another order
        print("FAIL", path, "differs from the one that isn't progressive"); bad += 1
    limit = 12 if name[0] in "12r" and path.endswith("jpg") else 1.01     # Pillow smooths colors that are stored smaller
    if max(diff.mean) > limit:
        print("FAIL", path, diff.mean); bad += 1
# Shown smaller, which has shortcuts of its own.
smooth = Image.merge("RGB", [Image.linear_gradient("L"), Image.radial_gradient("L"), Image.linear_gradient("L").rotate(90)]).resize((512, 400))
for name, options in ("s", {}), ("sp", {"progressive": True}), ("s0", {"subsampling": 0}), ("sg", {}):
    path = f"{out}/{name}.jpg"
    (smooth.convert("L") if name == "sg" else smooth).save(path, quality=92, **options)
    for w, h in (512, 400), (511, 399), (300, 234), (256, 200), (255, 199), (128, 100), (90, 70), (64, 50), (33, 20), (1, 1), (64, 400), (700, 500):
        r = subprocess.run([f"{out}/show", path, str(w), str(h)], capture_output=True)
        open(f"{out}/x.ppm", "wb").write(r.stdout)
        want = Image.open(path).convert("RGB").resize((w, h), Image.BOX)
        diff = ImageStat.Stat(ImageChops.difference(Image.open(f"{out}/x.ppm"), want))
        if max(diff.mean) > 3:
            print("FAIL", path, w, h, diff.mean); bad += 1
print(f"{len(made)} pictures and 48 in other sizes, {bad} wrong")
sys.exit(bad > 0)
