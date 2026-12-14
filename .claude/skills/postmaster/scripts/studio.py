"""Local tools for the creative workflow. No network, model or image dependencies."""
import argparse
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

LEVELS = [
    "Дилерская. Покажи предмет и проверяемое условие сразу.",
    "Коммерческая. Выдели одну пользу через действие покупателя.",
    "Имиджевая. Дай свету, материалу или паузе рассказать часть истории.",
    "Концептуальная. Соедини два смысла одной формой или жестом.",
    "Провокационная. Нарушь одно ожидание, затем честно раскрой предложение.",
]
STAGES = ["Тизер", "Раскрытие", "Основной постер", "GIF", "Напоминание", "Финал"]
LISTS = {"colors", "logos", "contacts", "likes", "avoid", "references", "chosen", "rejected"}
STRINGS = {"brand", "tone", "audience", "voice", "humor", "signature"}
METRICS = ("reach", "views", "reactions", "inquiries", "clicks")
GROUP = ("brand", "channel", "objective", "placement", "window_hours", "audience", "offer")


def need(condition, message):
    if not condition:
        raise ValueError(message)


def text(value):
    return isinstance(value, str) and 0 < len(value.strip()) <= 1000


def normalize(value):
    return " ".join(re.findall(r"\w+", value.casefold().replace("ё", "е")))


"""Сверка приёмов для автономной версии. Не читает изображения и сеть."""
import re

AXES = ("action", "lettering", "reveal")


def check_memory(rows):
    if not isinstance(rows, list) or len(rows) > 20:
        raise ValueError("Передайте до 20 последних решений салона")
    for row in rows:
        if not isinstance(row, dict) or not set(row) <= {*AXES, "ref", "verdict"}:
            raise ValueError("Оставьте только признаки приёма")
        ref = row.get("ref")
        if ref is not None and (not isinstance(ref, str) or not re.fullmatch("[0-9]{3}", ref) or not 1 <= int(ref) <= 300):
            raise ValueError("Нужен номер 001–300")
        if row.get("verdict") not in ("chosen", "rejected"):
            raise ValueError("Статус выбора не указан")
        for k in AXES:
            if k in row and (not isinstance(row[k], str) or not 0 < len(row[k].strip()) <= 140):
                raise ValueError("Для каждого признака нужно от 1 до 140 символов")
        if not ref and sum(k in row for k in AXES) < 2:
            raise ValueError("Нужен номер или два признака приёма")


def repeated_moves(ideas, memory, normalize):
    """Совпадения сигнализируют о необходимости просмотра, а не доказывают плагиат."""
    check_memory(memory)
    candidates = []
    previous = list(memory)
    for i, idea in enumerate(ideas, 1):
        for j, past in enumerate(previous):
            common = [key for key in AXES if isinstance(idea.get(key), str) and isinstance(past.get(key), str)
                      and normalize(idea[key]) and normalize(idea[key]) == normalize(past[key])]
            ref = idea.get("ref")
            if len(common) >= 2 or (ref and ref == past.get("ref")):
                candidates.append(dict(idea=i, axes=common, ref=past.get("ref"),
                                       against=past.get("verdict") if j < len(memory) else j-len(memory)+1))
        previous.append(idea)
    return candidates

def validate_profile(data):
    need(isinstance(data, dict) and data and set(data) <= LISTS | STRINGS | {"level", "memory"},
         "Оставьте только согласованные поля профиля")
    for key, value in data.items():
        if key == "memory":
            check_memory(value)
        elif key == "level":
            need(type(value) is int and 1 <= value <= 5, "Смелость от 1 до 5")
        elif key in LISTS:
            need(isinstance(value, list) and len(value) <= 60 and all(text(x) for x in value),
                 "Нужен короткий список для " + key)
        else:
            need(text(value), "Пустое поле " + key)
    return data


def dna(root, dealer, patch=None, consent=False):
    need(isinstance(dealer, str) and re.fullmatch("[a-z0-9][a-z0-9_-]{0,62}", dealer),
         "Укажите отдельный код дилера латиницей")
    path = root.resolve() / "brands" / dealer / "studio.json"
    for part in (path.parent.parent, path.parent, path):
        need(not part.is_symlink(), "Для профиля нужен обычный путь")
    old = validate_profile(json.loads(path.read_text(encoding="utf-8"))) if path.exists() else {}
    if patch is None:
        return old
    need(consent, "Для записи требуется согласие дилера")
    changes = validate_profile(patch)
    data = {**old, **changes}
    need("brand" in data, "Для нового профиля нужно название")
    need(data["brand"] == old.get("brand", data["brand"]), "Для другого дилера нужен другой код")
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(f.name, path)
    return data


def review(ideas):
    """Screen descriptions only. The art director must still inspect the actual export."""
    need(isinstance(ideas, list) and 1 <= len(ideas) <= 10, "Нужны варианты одной задачи")
    flags = []
    seen = {}
    for i, row in enumerate(ideas, 1):
        need(isinstance(row, dict), "Нужна карточка")
        for key in ("headline", "scene", "device", "product", "proof", "risk", "camera"):
            if not text(row.get(key)):
                flags.append([i, "не заполнено", key])
        for key in ("device", "scene", "headline"):
            if text(row.get(key)):
                value = (key, normalize(row[key]))
                if value in seen:
                    flags.append([i, "повтор", key, seen[value]])
                else:
                    seen[value] = i
    return {"count": len(ideas), "revise": flags, "visual_review_required": True}


def stats(rows):
    need(isinstance(rows, list) and rows, "Нет измерений")
    out, ids, groups = [], set(), {}
    for r in rows:
        need(isinstance(r, dict) and text(r.get("id")) and text(r.get("idea")), "Нужны id и идея")
        need(set(r) <= set(GROUP + METRICS + ("id", "idea", "period", "budget")),
             "Проверьте названия полей. Передавайте только агрегаты")
        need(r["id"] not in ids, "Дублируется id публикации")
        ids.add(r["id"])
        for k in METRICS + ("window_hours", "budget"):
            v = r.get(k)
            need(v is None or (type(v) is int and 0 <= v <= 10**12), "Проверьте " + k)
        for k in GROUP + ("period",):
            if k != "window_hours":
                need(r.get(k) is None or text(r[k]), "Проверьте " + k)
        reach = r.get("reach")
        item = {"id": r["id"], "idea": r["idea"], "period": r.get("period"),
                **{k: r.get(k) for k in METRICS}}
        for k in ("reactions", "inquiries", "clicks"):
            item[k + "_per_1000"] = round(1000 * r[k] / reach, 3) if reach and r.get(k) is not None else None
        missing = [k for k in GROUP + ("period", "reach") if not r.get(k)]
        if r.get("placement") not in ("organic", "paid"):
            missing.append("placement_type")
        if r.get("placement") == "paid" and not r.get("budget"):
            missing.append("budget")
        item["missing"] = missing
        if not missing:
            key = tuple(r[k] for k in GROUP) + (r.get("budget") if r["placement"] == "paid" else None,)
            groups.setdefault(key, []).append(r["id"])
        out.append(item)
    return {"posts": out, "comparable": [v for v in groups.values() if len(v) >= 2],
            "note": "Частоты на 1000 охваченных. Сверьте периоды, состав аудитории и условия. Причинность не установлена."}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="mode", required=True)
    for mode in ("review",):
        review_parser = subs.add_parser(mode)
        review_parser.add_argument("--dealer")
        review_parser.add_argument("--root", type=Path, default=Path.cwd())
        review_parser.add_argument("file", help="JSON или - для ввода без файла")
    d = subs.add_parser("dna")
    d.add_argument("dealer")
    d.add_argument("--root", type=Path, default=Path.cwd())
    d.add_argument("--save", action="store_true", help="Прочитать согласованные изменения из stdin")
    d.add_argument("--consent", action="store_true")
    import sys
    a = p.parse_args()
    try:
        if a.mode == "dna":
            if a.save and not a.consent:
                p.error("Сначала получите разрешение на сохранение")
            result = dna(a.root, a.dealer, json.load(sys.stdin) if a.save else None, a.consent)
        else:
            data = json.load(sys.stdin) if a.file == "-" else json.loads(Path(a.file).read_text(encoding="utf-8"))
            result = review(data)
            history = dna(a.root, a.dealer).get("memory", []) if a.dealer else []
            result["history_count"] = len(history)
            result["repeat_review"] = repeated_moves(data, history, normalize)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, TypeError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
