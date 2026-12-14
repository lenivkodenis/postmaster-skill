"""Build a self-contained comparison from local Postmaster proofs, without modifying them."""
import argparse
import base64
import html
import json
from pathlib import Path
import re

TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "fitting-room.html"


def required(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Заполните поле " + field)
    return value.strip()


def local_file(folder, value):
    path = (folder / required(value, "файл")).resolve()
    if not path.is_relative_to(folder) or not path.is_file():
        raise ValueError("Нужен локальный файл внутри папки примерки")
    return path


def render(config):
    folder = config.resolve().parent
    data = json.loads(config.read_text(encoding="utf-8"))
    title = required(data["title"], "title")
    edition = required(data["round"], "round")
    mode = data.get("mode", "lettering")
    if mode not in ("ideas", "lettering"):
        raise ValueError("Выберите режим ideas или lettering")
    ideas = mode == "ideas"
    choices = data["variants"]
    if not isinstance(choices, list) or len(choices) < 2:
        raise ValueError("Для сравнения нужны хотя бы два варианта")
    ids, seen, cards = set(), set(), []
    scenes = set()
    for row in choices:
        if ideas or "scene" in row:
            scene = required(row.get("scene"), "scene").casefold()
            if ideas and scene in scenes:
                raise ValueError("Одна сцена повторяется. Для надписей на одном кадре используйте lettering")
            if not ideas and scenes and scene not in scenes:
                raise ValueError("Для разных сцен выберите ideas")
            scenes.add(scene)
        number = required(row["id"], "id")
        if not re.fullmatch("[0-9]{2,3}", number) or number in ids:
            raise ValueError("У каждого варианта должен быть свой номер")
        ids.add(number)
        title_text = required(row["name"], "name")
        focus = required(row["focus"], "focus")
        if row.get("master"):
            local_file(folder, row["master"])
        photo = local_file(folder, row["preview"])
        binary = photo.read_bytes()
        if binary in seen:
            raise ValueError("Два варианта содержат один и тот же экспорт")
        seen.add(binary)
        if binary.startswith(b"\xff\xd8\xff"):
            mime = "jpeg"
        elif binary.startswith(b"\x89PNG\r\n\x1a\n"):
            mime = "png"
        else:
            raise ValueError("Для примерки нужен статичный JPEG или PNG")
        encoded = base64.b64encode(binary).decode("ascii")
        label = html.escape(title_text)
        cards.append(f'''<article data-id="{number}">
<button class="zoom" aria-label="Увеличить {number}. {label}"><img src="data:image/{mime};base64,{encoded}" alt="{number}. {label}"><span aria-hidden="true">↗</span></button>
<div class="caption"><b>{number}</b><h2>{label}</h2></div>
<p>{html.escape(focus)}</p>
<div class="actions"><button class="pick" aria-pressed="false" aria-label="Выбрать {number}">Выбрать</button>
<label><input type="checkbox" aria-label="Сравнить {number}">Сравнить</label></div></article>''')
    values = {"TITLE": html.escape(title), "ROUND": html.escape(edition),
              "QUESTION": "Какую идею развиваем?" if ideas else "Какую подачу оставим?",
              "MORE": ("Покажите другие идеи с теми же условиями." if ideas else
                       "Покажите ещё варианты на этом кадре."),
              "CARDS": "\n".join(cards), "COLUMNS": str(min(4, len(cards)))}
    return re.sub(r"\{\{([A-Z]+)\}\}", lambda match: values[match[1]],
                  TEMPLATE.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        page = render(args.config)
        with args.output.open("x", encoding="utf-8") as output:
            output.write(page)
    except (OSError, KeyError, ValueError, TypeError) as error:
        parser.error(str(error))
    print(args.output)


if __name__ == "__main__":
    main()
