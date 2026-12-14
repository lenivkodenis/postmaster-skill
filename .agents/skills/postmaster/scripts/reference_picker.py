"""Offline lookup of composition notes. No external URL is fetched."""
import argparse
from itertools import zip_longest
import re
from pathlib import Path

LIBRARY = Path(__file__).resolve().parents[1] / "references" / "reference-library.md"
CATEGORIES = ("sales", "service", "brand", "parts")
# Ordered by usefulness of the mechanism, not by visual popularity. A case
# can serve several briefs. Each tuple contains alternative starting points.
ROUTES = {
    "gift": (26, 178, 3, 69, 113, 7, 13, 9, 32, 70, 37, 132, 84, 41, 75, 115),
    "price": (13, 37, 5, 9, 25, 33, 65, 161),
    "trade": (16, 23, 22, 18, 15, 20, 21, 17, 19, 4),
    "event": (12, 116, 28, 9, 1, 76, 80, 56),
    "winter": (1, 112, 127, 9, 26, 110, 31, 109, 199, 197, 162),
    "maintenance": (41, 70, 56, 79, 39, 51, 50, 83, 69, 76, 84),
    "launch": (122, 103, 148, 150, 115, 124, 116, 143, 144, 152),
    "suv": (140, 145, 89, 155, 142, 14, 28, 153, 154, 149),
    "tyres": (199, 197, 167, 180, 200, 166, 153, 155, 171, 175),
    "parts": (195, 192, 186, 183, 193, 187, 188, 196, 194, 190)
}
SAMPLES = {26: "r026", 32: "r032", 70: "r070", 37: "r037"}
FIELDS = ("Стиль", "Типографика", "Композиция", "Цвет", "Элементы", "Формула")


def read_library(path=LIBRARY):
    current, rows = None, {}
    for line in path.read_text(encoding="utf-8").splitlines():
        group = re.match(r"## ([1-4])\. ", line)
        if group:
            category = CATEGORIES[int(group[1]) - 1]
            current = None
        heading = re.fullmatch(r"### (\d{3}) · (.+)", line)
        if heading:
            n = int(heading[1])
            if n in rows:
                raise ValueError("Повтор номера Р%03d" % n)
            rows[n] = current = {"title": heading[2], "category": category}
        field = re.fullmatch(r"- \*\*(.+?)\*\* (.+)", line)
        if field and current is not None:
            current[field[1]] = field[2]
    if not rows or any(not all(r.get(k) for k in FIELDS) for r in rows.values()):
        raise ValueError("Не хватает полей в библиотеке")
    return rows


IDEAS = LIBRARY.with_name("idea-library.md")
IDEA_FIELDS = ("Приём", "Задача", "Мотив", "Как устроено", "Для дилера")
TOPICS = {
    "Подарок": ("gift", "sales"), "Цена": ("price", "sales"),
    "Обмен": ("trade", "sales"), "Событие": ("event", "sales"),
    "Зима": ("winter", "service"), "Сервис и ТО": ("maintenance", "service"),
    "Премьера": ("launch", "brand"), "Внедорожники": ("suv", "brand"),
    "Шины": ("tyres", "parts"), "Запчасти": ("parts", "parts"),
}


def read_ideas(path=IDEAS):
    """Index the new studies without fetching search results or image files."""
    rows, industry = {}, ""
    blocks = re.split(r"(?=^## )", path.read_text(encoding="utf-8"), flags=re.M)
    for block in blocks:
        if "### Р" not in block:
            continue
        industry, *notes = block.split("\n### Р")
        industry = industry[3:].strip()
        for note in notes:
            head, body = note.split("\n", 1)
            key, title = head.split(" · ", 1)
            n = int(key)
            fields = dict(re.findall(r"^- \*\*(.+?)\*\* (.+)$", body, re.M))
            link = re.search(r"^\[Карточка в Яндексе\]\(<(https://yandex\.ru/images/search\?[^>\s]+)>\)$", body, re.M)
            if (n in rows or n < 201 or not link or not title.strip()
                    or not all(fields.get(k, "").strip() for k in IDEA_FIELDS)
                    or fields.get("Задача") not in TOPICS):
                raise ValueError(f"Проверьте карточку Р{n}")
            topic, category = TOPICS[fields["Задача"]]
            rows[n] = {"title": title, "topic": topic, "category": category,
                       "Стиль": fields["Приём"], "Композиция": fields["Как устроено"],
                       "Формула": fields["Для дилера"], "Подборка": industry, "Мотив": fields["Мотив"],
                       "Задача": fields["Задача"], "url": link[1]}
    if sorted(rows) != list(range(201, 301)):
        raise ValueError("Нужны все карточки Р201–Р300")
    return rows


def catalogue_pool(rows, topic):
    auto = rows if not topic else ROUTES[topic]
    classic = (n for n in auto if n in rows and "topic" not in rows[n])
    analogies = (n for n, r in rows.items() if "topic" in r and (not topic or r["topic"] == topic))
    return [n for pair in zip_longest(classic, analogies) for n in pair if n is not None]


def select(rows, *, topic=None, category=None, ids=None, query="", style="", limit=4,
           cue="", avoid=()):
    if ids:
        if cue or avoid:
            raise ValueError("Номера запрашиваются отдельно от подсказок и исключений")
        missing = [i for i in ids if i not in rows]
        if missing:
            raise ValueError("Нет разборов с номерами " + str(missing))
        return list(dict.fromkeys(ids))
    if not (topic or category or query.strip() or style.strip() or cue.strip()):
        raise ValueError("Задайте тему, категорию, слова, стиль или номера")
    pool = catalogue_pool(rows, topic)
    cues = set(cue.casefold().replace("ё", "е").split())
    # A concrete object or spatial cue can bring in a useful analogy from
    # another brief. Unrelated cases stay out of the topic shortlist.
    candidates = dict.fromkeys(pool)
    if cues and topic:
        candidates.update(dict.fromkeys(rows))
    excluded = set(avoid)
    tokens = query.casefold().replace("ё", "е").split()
    ranking = []
    for n in candidates:
        if n in excluded:
            continue
        r = rows[n]
        if category and r["category"] != category:
            continue
        if style.casefold() not in r["Стиль"].casefold():
            continue
        content = " ".join(v for k, v in r.items() if k != "url").casefold().replace("ё", "е")
        if not all(t in content for t in tokens):
            continue
        visual = " ".join(r[k] for k in ("title", "Композиция", "Формула")).casefold().replace("ё", "е")
        hits = sum(word in visual for word in cues)
        if not hits and (n not in pool or (cues and not topic)):
            continue
        ranking.append((hits, n))
    # All cases compete on the same terms, whether or not a ready SVG exists.
    # Prefer a different subject even if two studies have different style labels.
    result, rest, repeats, seen = [], [], [], set()
    used = {rows[n].get("Мотив") for n in excluded if n in rows}
    for _, n in sorted(ranking, key=lambda row: -row[0]):
        style_name = rows[n]["Стиль"]
        subject = rows[n].get("Мотив")
        if subject and subject in used:
            repeats.append(n)
            continue
        used.add(subject)
        (rest if style_name in seen else result).append(n)
        seen.add(style_name)
    return (result + rest + repeats)[:limit]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ideas", action="store_true", help="Только новые разборы Р201–Р300")
    parser.add_argument("--topic", choices=ROUTES)
    parser.add_argument("--category", choices=CATEGORIES)
    parser.add_argument("--query", default="", help="Основы слов через пробел")
    parser.add_argument("--cue", default="", help="Что видно в кадре, например «снег стекл»")
    parser.add_argument("--avoid", type=int, nargs="+", default=(), help="Уже показанные номера")
    parser.add_argument("--style", default="")
    parser.add_argument("--ids", nargs="+", type=int)
    parser.add_argument("--limit", type=int, default=4)
    args = parser.parse_args()
    if args.limit < 1 or (args.ids and (args.topic or args.category or args.query or args.style)):
        parser.error("Номера запрашиваются отдельно. Лимит должен быть положительным.")
    try:
        params = vars(args).copy()
        rows = {} if params.pop("ideas") else read_library()
        rows.update(read_ideas())
        chosen = select(rows, **params)
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    if not chosen:
        parser.error("Совпадений нет. Уберите один фильтр или сократите запрос.")
    for n in chosen:
        row = rows[n]
        print("Р%03d · %s · %s" % (n, row["title"], row["category"]), SAMPLES.get(n, ""))
        if "topic" in row:
            print("  " + " · ".join(row[k] for k in ("Подборка", "Стиль", "Задача", "Мотив")))
            print("  Как устроено — " + row["Композиция"])
            print("  Для дилера — " + row["Формула"])
        else:
            for field in FIELDS:
                print("  " + field + " — " + row[field])


if __name__ == "__main__":
    main()
