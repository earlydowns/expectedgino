"""Render the xG favicon set into web/static (run once; build.py copies static files into site/)."""
import os
from PIL import Image, ImageDraw, ImageFont
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "web", "static")
FONT = "/usr/share/fonts/truetype/google-fonts/ofl/roboto/Roboto[wdth,wght].ttf"
NAVY, BLUE, WHITE = (12, 26, 46), (106, 171, 241), (255, 255, 255)
def icon(size, radius_frac=0.22, pad_frac=0.0):
    S = size * 8  # supersample
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, S - 1, S - 1], radius=int(S * radius_frac), fill=NAVY)
    f = ImageFont.truetype(FONT, int(S * 0.62))
    try: f.set_variation_by_axes([800, 75])  # axes are (weight, width): extra-bold, condensed
    except Exception: pass
    wx = d.textlength("x", font=f); wg = d.textlength("G", font=f); tw = wx + wg - S * 0.02
    asc, desc = f.getmetrics(); bb = d.textbbox((0, 0), "G", font=f)
    x0 = (S - tw) / 2; y0 = (S - (bb[3] - bb[1])) / 2 - bb[1]
    d.text((x0, y0), "x", font=f, fill=BLUE); d.text((x0 + wx - S * 0.02, y0), "G", font=f, fill=WHITE)
    return im.resize((size, size), Image.LANCZOS)
os.makedirs(OUT, exist_ok=True)
icon(32).save(os.path.join(OUT, "favicon-32.png"))
icon(180, radius_frac=0).save(os.path.join(OUT, "apple-touch-icon.png"))  # iOS rounds corners itself
icon(192).save(os.path.join(OUT, "icon-192.png")); icon(512).save(os.path.join(OUT, "icon-512.png"))
icon(48).save(os.path.join(OUT, "favicon.ico"), sizes=[(16, 16), (32, 32), (48, 48)])
big = icon(256); big.save("/tmp/icon_preview.png")
print("wrote", sorted(os.listdir(OUT)))
