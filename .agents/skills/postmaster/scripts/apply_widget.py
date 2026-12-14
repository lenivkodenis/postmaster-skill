"""Insert a Postmaster text widget in a copy of an existing master SVG, offline."""
import argparse
import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

LIB = Path(__file__).resolve().parents[1] / "assets/lettering/widgets"
NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", NS)
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")


def templates():
    page = (LIB / "index.html").read_text(encoding="utf-8")
    layers = [ET.fromstring(s) for s in re.findall(r"<svg\b.*?</svg>", page, re.S)]
    return {el.get("id"): el for el in layers if el.get("id", "").startswith("w")}


def compositions():
    return {file.stem: ET.parse(file).getroot()
            for file in sorted((LIB.parent / "compositions").glob("r[0-9][0-9][0-9].svg"))}


def layout(root, code, values, box):
    if code == "w06":
        raise ValueError("В06 — кадр без надписи. Отдельный виджет не требуется.")
    layer = (compositions() if code.startswith("r") else templates())[code]
    x, y, width = box
    _, _, lw, lh = map(float, layer.get("viewBox", "0 0 640 400").split())
    height = width * lh / lw
    a, b, w, h = map(float, root.attrib["viewBox"].split())
    if (not all(map(math.isfinite, box)) or width <= 0 or
            x < a or y < b or x + width > a + w or y + height > b + h):
        raise ValueError("Виджет выходит за пределы кадра")
    fields = {node.get("data-role"): node for node in layer.iter("{" + NS + "}text")}
    if not isinstance(values, dict) or set(values) - fields.keys():
        raise ValueError("Допустимые поля — " + ", ".join(fields))
    for key, node in fields.items():
        value = values.get(key)
        if key == "date" and value in (None, ""):
            target = layer.find(".//*[@data-optional='date']")
            if target is None:
                target = node
            next(group for group in layer.iter() if target in group).remove(target)
            continue
        if not isinstance(value, str) or not value.strip() or len(value.splitlines()) != 1:
            raise ValueError("Нужна согласованная строка " + key)
        if len(node) and value.strip().endswith((".", "!", "?", "…")):
            raise ValueError("В шаблоне уже есть точка — " + key)
        node.text = value.strip()
    copy = root.find(".//*[@id='copy']")
    old = None if copy is None else copy.find("./*[@id='headline']")
    if old is None:
        raise ValueError("В мастере нет copy/headline. Проверьте структуру слоёв.")
    if code.startswith("r"):
        for node in old.iter("{" + NS + "}text"):
            if (node.get("id") or node.get("data-role")) in ("condition", "date", "dealer", "cta"):
                raise ValueError("Сначала вынесите условия, дату и реквизиты за пределы headline в copy.")
    group = ET.Element("{" + NS + "}g", {"id": "headline", "data-widget": code})
    layer.attrib.update(x=str(x), y=str(y), width=str(width), height=str(height))
    group.append(layer)
    copy.insert(list(copy).index(old), group)
    copy.remove(old)
    return root


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("master", type=Path)
    parser.add_argument("code", choices=[*templates(), *compositions()])
    parser.add_argument("values", type=Path, help="JSON с согласованным текстом")
    parser.add_argument("output", type=Path)
    parser.add_argument("--box", type=float, nargs=3, required=True, metavar=("X", "Y", "WIDTH"))
    args = parser.parse_args()
    try:
        root = layout(ET.parse(args.master).getroot(), args.code,
                      json.loads(args.values.read_text(encoding="utf-8")), args.box)
        with args.output.open("xb") as out:
            ET.ElementTree(root).write(out, encoding="utf-8", xml_declaration=True)
    except (OSError, ValueError, KeyError, ET.ParseError) as exc:
        parser.error(str(exc))
    print("Примерка сохранена. Проверьте длину строк и читаемость на 360 px.")


if __name__ == "__main__":
    main()
