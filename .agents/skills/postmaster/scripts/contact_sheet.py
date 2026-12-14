"""Контактный лист разрешённых локальных кадров. Опциональная библиотека Pillow."""
import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Новый JPEG-файл")
    parser.add_argument("images", nargs="+", type=Path, help="Кадры в порядке сравнения")
    args = parser.parse_args()
    try:
        from PIL import Image, ImageDraw, ImageOps
    except ImportError:
        parser.exit(2, "Для листа нужен Pillow. Можно передать готовый лист или открыть кадры рядом.\n")
    columns = min(4, len(args.images))
    rows = (len(args.images) + columns - 1) // columns
    sheet = Image.new("RGB", (240 * columns, 264 * rows), "white")
    draw = ImageDraw.Draw(sheet)
    for index, path in enumerate(args.images):
        with Image.open(path) as original:
            image = ImageOps.exif_transpose(original).convert("RGB")
            image.thumbnail((232, 232))
            x, y = index % columns * 240, index // columns * 264
            sheet.paste(image, (x + (240 - image.width) // 2, y + 4))
            draw.text((x + 6, y + 240), str(index + 1), fill="black")
    with args.output.open("xb") as stream:
        sheet.save(stream, "JPEG", quality=88)


if __name__ == "__main__":
    main()
