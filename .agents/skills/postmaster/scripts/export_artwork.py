"""Export an already approved opaque master or ordered frames. Requires Pillow."""
import argparse
import os
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageOps


def read_frame(path):
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGBA")
        if image.getchannel("A").getextrema()[0] != 255:
            raise ValueError("Сначала соберите кадр с согласованным фоном")
        return image.convert("RGB")


def check_export(path, kind, size, duration):
    with Image.open(path) as image:
        if image.format != kind or image.size != size:
            raise ValueError("Формат или размер изменился при экспорте")
        image.load()
        if kind == "JPEG":
            return
        first = image.convert("RGB")
        motion = False
        total = 0
        for index in range(image.n_frames):
            image.seek(index)
            frame = image.convert("RGB")
            if ImageChops.difference(first, frame).getbbox():
                motion = True
            total += image.info.get("duration", 0)
        if not motion or total != duration:
            raise ValueError("В GIF нет видимого движения или нарушен тайминг")


def export(output, sources, frame_ms=100):
    suffix = output.suffix.lower()
    if suffix not in (".jpg", ".jpeg", ".gif"):
        raise ValueError("Выберите JPEG или GIF")
    if output.exists():
        raise ValueError("Выберите новое имя версии")
    kind = "GIF" if suffix == ".gif" else "JPEG"
    if kind == "JPEG" and len(sources) != 1:
        raise ValueError("Для JPEG нужен один утверждённый мастер")
    if kind == "GIF" and (len(sources) < 2 or not 10 <= frame_ms <= 655350 or frame_ms % 10):
        raise ValueError("Для GIF нужны кадры движения и шаг в десятках миллисекунд")
    frames = [read_frame(source) for source in sources]
    first = frames[0]
    if any(frame.size != first.size for frame in frames):
        raise ValueError("Размеры кадров различаются")
    with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as temp:
        path = Path(temp.name)
    try:
        if kind == "JPEG":
            first.save(path, format=kind, quality=94, subsampling=0)
        else:
            first.save(path, format=kind, save_all=True, append_images=frames[1:],
                       loop=0, duration=frame_ms, disposal=1)
        check_export(path, kind, first.size, len(frames) * frame_ms)
        # Publish a fully verified file without replacing another concurrent export.
        os.link(path, output)
    finally:
        path.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("frames", type=Path, nargs="+")
    parser.add_argument("--frame-ms", type=int, default=100)
    args = parser.parse_args()
    try:
        export(args.output, args.frames, args.frame_ms)
    except (OSError, ValueError) as exc:
        parser.exit(1, str(exc) + "\n")
