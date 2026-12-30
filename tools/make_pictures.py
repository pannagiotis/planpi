"""make_pictures.py: draws the wallpapers in /pictures. Needs Pillow and numpy."""
import os

import numpy as np
from PIL import Image

W, H = 1920, 1080
rng = np.random.default_rng(7)
x, y = np.meshgrid(np.linspace(0, 1, W), np.linspace(0, 1, H))


def rgb(c): return np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)], float)


def ramp(t, *colors):
    """Colors one after the other, for t from 0 to 1."""
    t = np.clip(t, 0, 1)[..., None] * (len(colors) - 1)
    out = np.zeros(t.shape[:-1] + (3,))
    for i in range(len(colors) - 1):
        part = np.clip(t - i, 0, 1)
        out = np.where((t >= i), rgb(colors[i]) * (1 - part) + rgb(colors[i + 1]) * part, out)
    return out


def ridge(base, high, rough, seed):
    """A line of hills: heights for each column."""
    r = np.random.default_rng(seed)
    t, out = np.linspace(0, 1, W), np.zeros(W)
    for k in range(1, 9):
        out += np.sin(t * 2 * np.pi * (r.uniform(.7, 1.3) * 1.75 ** k) + r.uniform(0, 7)) * rough ** k
    return base - high * out


def over(image, color, mask): return image * (1 - mask[..., None]) + color * mask[..., None]
def below(line): return np.clip((y * H - line * H) + .5, 0, 1)


def save(name, image):
    noise = rng.normal(0, .8, (H, W, 1))            # keeps the colors from forming bands
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../root/home/pictures", name + ".jpg")
    Image.fromarray(np.clip(image + noise, 0, 255).astype("uint8")).save(path, quality=80, optimize=True)
    print(path, os.path.getsize(path))


def mountains():
    out = ramp(y * 1.5, "#27406B", "#7F8FB5", "#F2C6A0", "#F7DDBB")
    out += 60 * np.exp(-((x - .68) ** 2 * 3.2 + (y - .47) ** 2) * 40)[..., None] * np.array([1, .8, .5])
    for i, color in enumerate(("#A79DB5", "#7F83A6", "#586A92", "#37507A", "#203658", "#10203A")):
        line = ridge(.50 + i * .085, .075 + i * .006, .62, 20 + i)
        depth = np.clip((y - line) * 5, 0, 1)
        out = over(out, rgb(color) + depth[..., None] * 26 * (1 - i / 6), below(line))
    return out


def sea():
    level = .56
    sky = ramp(y / level, "#1D3E77", "#4C7DB4", "#F0A878", "#FFD9A0")
    sun = np.hypot((x - .5) * W / H, y - .47)
    sky += 130 * np.exp(-sun * 9)[..., None] * np.array([1, .75, .4])
    sky = over(sky, rgb("#FFF3D0"), np.clip((.045 - sun) * 600, 0, 1))
    deep = (y - level) / (1 - level)
    water = ramp(deep, "#E8A982", "#4A7FA5", "#123A63", "#0A2342")
    far = 1 / (np.clip(deep, 0, 1) + .03)
    waves = np.sin(far * 26 + np.sin(x * 9 + far * 2) * 1.5) * np.sin(x * 60 * (1.2 - np.clip(deep, 0, 1)) + far * 9)
    glitter = np.exp(-((x - .5) / (.03 + .16 * np.clip(deep, 0, 1))) ** 2) * np.clip(waves, 0, 1)
    water += (waves * 7)[..., None] + (glitter * 150)[..., None] * np.array([1, .8, .55])
    out = np.where((y > level)[..., None], water, sky)
    for cx, wide, high, color in ((.13, .17, .10, "#3C4A70"), (.90, .20, .13, "#2E3C62")):    # islands
        line = level - high * np.exp(-((np.linspace(0, 1, W) - cx) / wide * 1.8) ** 2) * (1 + .12 * (ridge(0, -1, .5, 3)))+ .012
        out = over(out, rgb(color), below(line) * (y < level) * (np.abs(x - cx) < wide))
    return out


def night():
    out = ramp(y * 1.1, "#050A1E", "#0B1A3A", "#14305A", "#1E4A6A")
    for cx, s, color, k in ((.35, 1, "#40E0A0", 0), (.62, 1.4, "#40C0D0", 2), (.5, .8, "#8060D0", 5)):
        path = .36 + .10 * np.sin(x * 5 * s + k) + .04 * np.sin(x * 13 + k)
        d = y - path
        light = np.where(d < 0, np.exp(d * 6), np.exp(-d * 28)) * (.55 + .45 * np.sin(x * 90 + 6 * np.sin(x * 7 + k)) ** 2) * np.exp(-((x - cx) * 2.4) ** 2)
        out += light[..., None] * rgb(color) * .62
    for _ in range(1100):
        a, b, light = rng.integers(0, W - 2), int(H * .8 * rng.random() ** 1.3), rng.random() ** 4 * 200 + 40
        n = 2 if light > 170 else 1
        out[b:b + n, a:a + n] += light
    for i, color in enumerate(("#0C2036", "#050E1C")):
        out = over(out, rgb(color), below(ridge(.80 + i * .08, .05, .6, 40 + i)))
    return out


def dunes():
    out = ramp(y * 1.8, "#4F8FC0", "#A8CDE0", "#F4E3C8")
    for i in range(6):
        line = .46 + i * .095 + .06 * np.sin(np.linspace(0, 1, W) * (5 - i * .4) + i * 2.1) + .015 * np.sin(np.linspace(0, 1, W) * 14 + i)
        slope = np.gradient(line) * W
        d = np.clip((y - line) * 4.5, 0, 1)
        light = np.clip(.62 - slope * .9, 0, 1)
        color = ramp(np.clip(np.broadcast_to(light, (H, W)) * (1 - d * .45), 0, 1), "#7A3E22", "#C9793F", "#F0B878", "#FFDCA8")
        out = over(out, color + (np.sin((y - line) * 420 + x * 25) * 3 * (1 - d))[..., None], below(line))
    return out


def paper():
    out = ramp((x + y) / 2, "#16325C", "#2F6FD0", "#4FB3C8")
    for i in range(7):
        line = .18 + i * .13 + .10 * np.sin(x * (3.2 + i * .25) + i * .9) + .05 * np.sin(x * 7 + i)
        near = np.exp(-np.clip(line - y, 0, 1) * 45) * (y < line)
        out = out * (1 - .28 * near[..., None])
        out = over(out, ramp((x * .8 + i / 9), "#1B3F78", "#2C73C4", "#58BFD0", "#A5E3DC") + 10, np.clip((y - line) * H, 0, 1) * .55)
    return out


os.makedirs(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../root/home/pictures"), exist_ok=True)
for name, draw in ("Mountains", mountains), ("Sea", sea), ("Night", night), ("Dunes", dunes), ("Waves", paper):
    save(name, draw())
