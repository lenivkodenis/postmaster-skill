"""Render an approved photograph and copy from a 4:5 lettering preset. Requires Pillow."""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

PRESETS = Path(__file__).resolve().parents[1] / "assets/lettering/presets.json"


def render(style, photo, copy, fonts):
    spec = json.loads(PRESETS.read_text(encoding="utf-8"))[style]
    scene = Image.new("RGB", tuple(spec["canvas"]), spec["background"])
    left, top, right, bottom = spec["photo"]
    with Image.open(photo) as source:
        source = ImageOps.exif_transpose(source).convert("RGB")
        fitted = ImageOps.contain(source, (right-left, bottom-top), Image.Resampling.LANCZOS)
        scene.paste(fitted, ((left+right-fitted.width)//2, (top+bottom-fitted.height)//2))
    overlay = Image.new("RGBA", scene.size)
    draw = ImageDraw.Draw(overlay)
    for x1, y1, x2, y2, color in spec["rules"]:
        draw.line((x1, y1, x2, y2), fill=color, width=2)
    for b in spec["blocks"]:
        words = copy[b["role"]]
        if not words:
            continue
        face = fonts[b["font"]]
        for size in range(b["size"], max(23, int(b["size"]*.7))-1, -1):
            font = ImageFont.truetype(face, size)
            if draw.textlength(words, font=font) <= b["width"]:
                break
        else:
            raise ValueError("Строка не помещается: " + b["role"])
        align_right = b["align"] == "right"
        x = b["x"] + (b["width"] if align_right else 0)
        draw.text((x, b["y"]), words, fill=b["color"], font=font, anchor="rt" if align_right else "lt")
    return Image.alpha_composite(scene.convert("RGBA"), overlay), overlay


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("style", "photo", "copy_json", "fonts_json", "new_output_dir"):
        parser.add_argument(key)
    args = parser.parse_args()
    def load(path):
        return json.loads(Path(path).read_text(encoding="utf-8"))
    master, layer = render(args.style, args.photo, load(args.copy_json), load(args.fonts_json))
    dest = Path(args.new_output_dir)
    dest.mkdir(parents=True, exist_ok=False)
    master.convert("RGB").save(dest/"master.png")
    layer.save(dest/"lettering.png")
