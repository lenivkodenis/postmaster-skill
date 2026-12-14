"""Verify a local change between two opaque lossless poster masters."""
import argparse
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw


def check(before, after, regions):
    with Image.open(before) as old, Image.open(after) as new:
        if old.format != "PNG" or new.format != "PNG" or old.size != new.size:
            raise ValueError("Нужны два PNG-мастера одинакового размера")
        if any(im.convert("RGBA").getchannel("A").getextrema()[0] != 255 for im in (old, new)):
            raise ValueError("Сравнивайте собранные непрозрачные мастера")
        diff = ImageChops.difference(old.convert("RGB"), new.convert("RGB"))
        if not diff.getbbox():
            raise ValueError("В мастере ничего не изменилось")
        width, height = old.size
        mask = ImageDraw.Draw(diff)
        for left, top, right, bottom in regions:
            if not (0 <= left < right <= width and 0 <= top < bottom <= height):
                raise ValueError("Область выходит за границы кадра")
            mask.rectangle((left, top, right - 1, bottom - 1), fill=(0, 0, 0))
        if diff.getbbox():
            raise ValueError("Изменения за пределами согласованной области")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--region", nargs=4, type=int, action="append", required=True)
    args = parser.parse_args()
    try:
        check(args.before, args.after, args.region)
    except (OSError, ValueError) as error:
        parser.exit(1, str(error) + "\n")
    print("Проверка пройдена")
