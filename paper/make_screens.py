"""Crop and arrange the dashboard screenshots (docs/screenshots) into figures for the manuscript (paper/figures)."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
S, F = ROOT / "docs" / "screenshots", ROOT / "paper" / "figures"
F.mkdir(exist_ok=True)


def font(size):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"):
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def fit(im, width):
    return im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)


# 1 live fleet view of the Rust + Svelte stack (its own page, selected asset)
fit(Image.open(S / "09_stack_rust_svelte.png").convert("RGB"), 1300).save(F / "screen_live_view.png", optimize=True)

# 2 stack arena: who is winning + scoreboard + time series (crop of the full-page capture)
im = Image.open(S / "02_stack_arena_live.png").convert("RGB")
fit(im.crop((0, 60, im.width, 1530)), 1300).save(F / "screen_arena.png", optimize=True)

# 3 the same Live view in the five stacks (top part of each page)
names = [("09_stack_rust_svelte", "Rust + Svelte"), ("10_stack_python_react", "Python + React"), ("11_stack_python_angular", "Python + Angular"),
         ("12_stack_java_react", "Java + React"), ("13_stack_java_angular", "Java + Angular")]
w, h, lab = 640, 400, 30
canvas = Image.new("RGB", (w * 2 + 10, (h + lab) * 3 + 20), (13, 17, 23))
d = ImageDraw.Draw(canvas)
for i, (n, title) in enumerate(names):
    x, y = (i % 2) * (w + 10), (i // 2) * (h + lab + 10)
    p = Image.open(S / f"{n}.png").convert("RGB")
    p = p.crop((0, 0, p.width, round(p.width * h / w)))
    canvas.paste(p.resize((w, h), Image.LANCZOS), (x, y + lab))
    d.text((x + 8, y + 5), title, fill=(255, 255, 255), font=font(18))
canvas.save(F / "screen_five_stacks.png", optimize=True)

# 4 stack results page (controlled measurements)
im = Image.open(S / "03_stack_results.png").convert("RGB")
fit(im.crop((0, 0, im.width, 1400)), 1300).save(F / "screen_stack_results.png", optimize=True)
for p in sorted(F.glob("screen_*.png")):
    print(p.name, Image.open(p).size, p.stat().st_size // 1024, "KiB")
