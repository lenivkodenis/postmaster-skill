"""Проверка одного канального досье. Python 3.8+, без сети и внешних библиотек."""
import argparse
import json
import re
from datetime import date
from pathlib import Path

CRITERIA = ("strategy", "originality", "visual", "language", "accuracy", "brand", "platform", "technical")
FACT_STATES = {"verified", "unverified", "conflicting", "not_applicable"}
READY = "READY_FOR_HUMAN_APPROVAL"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def flag(record, key):
    value = record[key]
    require(isinstance(value, bool), key + ": ожидается true/false")
    return value


def one_of(value, choices, label):
    require(isinstance(value, str) and value in choices, label + ": недопустимое значение")
    return value


def text_fields(record, *keys):
    for key in keys:
        require(nonempty(record[key]), key + ": нет текста")


def score_review(scores):
    require(isinstance(scores, dict) and set(scores) == set(CRITERIA), "Нужны восемь критериев")
    applied = []
    for key in CRITERIA:
        row = scores[key]
        text_fields(row, "reason")
        score = row["score"]
        if score is not None:
            require(type(score) is int and 0 <= score <= 5, key + ": ожидается 0–5 или null")
            applied.append(score)
    return (100 * sum(applied) / (5 * len(applied)), min(applied)) if applied else (None, None)


def inspect_file(base, name):
    if not nonempty(name) or Path(name).is_absolute():
        return False
    root = base.resolve()
    target = (root / name).resolve()
    return root in target.parents and target.is_file() and target.stat().st_size > 0


def inspect_visual(base, name):
    if not inspect_file(base, name):
        return False
    path = base / name
    with path.open("rb") as stream:
        header = stream.read(32)
    return (header.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF87a", b"GIF89a"))
            or header[4:8] == b"ftyp" or (header[:4] == b"RIFF" and header[8:12] == b"WEBP")
            or header.startswith(b"\x1a\x45\xdf\xa3"))


def contact_matches(kind, expected, seen):
    """Compare a brief with a visual readback. Never use caption text here."""
    if not nonempty(expected) or not nonempty(seen):
        return False

    def normalize(text):
        text = re.sub(r"[‐‑–—]", "-", text)
        if kind == "phone":
            return re.sub(r"[\s()\-]", "", text)
        return " ".join(text.casefold().split())

    original = normalize(expected)
    if kind == "phone" and not re.fullmatch(r"\+?[0-9]+", original):
        return False
    return original == normalize(seen)


def evaluate(data, base, today=None):
    today = today or date.today()
    text_fields(data, "channel", "scope")
    if flag(data, "excluded"):
        text_fields(data, "exclusion_reason")
        return {"status": "EXCLUDED", "reasons": [data["exclusion_reason"]], "percent": None}
    issues = []

    def issue(status, message):
        issues.append((status, message))

    if not flag(data, "brief_confirmed"):
        issue("BRIEF_REQUIRED", "Подтвердить критичные поля брифа")
    asset = one_of(data["asset"], {"cleared", "missing", "mismatch", "not_needed"}, "asset")
    if asset == "missing":
        issue("ASSET_REQUIRED", "Нужен исходник с правами")
    if asset == "mismatch":
        issue("REWORK_REQUIRED", "В макете другой автомобиль или версия")
    require(isinstance(data["facts"], list), "facts: нужен список")
    for fact in data["facts"]:
        text_fields(fact, "claim", "scope")
        state = one_of(fact["status"], FACT_STATES, "facts.status")
        if state == "not_applicable":
            text_fields(fact, "reason")
        elif (state != "verified" or not nonempty(fact["source"]) or not fact["checked_on"]
              or date.fromisoformat(fact["checked_on"]) > today):
            issue("REWORK_REQUIRED", "Проверить или убрать тезис: " + fact["claim"])
    blockers = data["stop_factors"]
    require(isinstance(blockers, list) and all(nonempty(x) for x in blockers), "stop_factors: нужен список причин")
    for message in blockers:
        issue("REWORK_REQUIRED", message)
    policy = data["policy"]
    state = one_of(policy["status"], {"VERIFIED", "NEEDS_VERIFICATION", "NOT_SUPPORTED"}, "policy.status")
    days = data.get("max_age_days", 30)
    require(type(days) is int and days >= 0, "max_age_days: ожидается число дней")
    checked = date.fromisoformat(policy["checked_on"]) if policy["checked_on"] else None
    current = checked is not None and 0 <= (today - checked).days <= days
    access = flag(policy, "access_confirmed")
    reviewed = flag(policy, "checked_for_campaign")
    if state != "VERIFIED" or not current or not nonempty(policy["source"]) or not access or not reviewed:
        issue("POLICY_CHECK_REQUIRED", "HOLD: подтвердить применимые правила, дату и доступ; при недоступности исключить с причиной")
    ai = one_of(policy["ai"], {"allowed", "human_only", "unknown"}, "policy.ai")
    if ai == "unknown":
        issue("POLICY_CHECK_REQUIRED", "HOLD: режим AI неизвестен")
    kind = one_of(data["deliverable"], {"material", "human_assignment", "diagnosis"}, "deliverable")
    if ai == "human_only" or data["channel"] == "logbook":
        if kind == "material":
            issue("REWORK_REQUIRED", "Для этого раздела возвращай задание или диагностику вместо готового материала")
        issue("HUMAN_AUTHOR_REQUIRED", "Окончательный текст самостоятельно пишет автор")
    elif kind != "material":
        issue("HUMAN_AUTHOR_REQUIRED", "Подготовлено задание или диагностика")
    visual = data["visual"]
    required = flag(visual, "required")
    viewed = flag(visual, "viewed")
    if required and not (viewed and inspect_visual(base, visual["file"])):
        issue("CONCEPT_ONLY", "Нужен созданный и просмотренный визуал")
    contacts = data.get("poster_contacts")
    if required and not isinstance(contacts, list):
        issue("REWORK_REQUIRED", "Сверить обязательные контакты на постере с брифом")
    elif contacts:
        require(isinstance(contacts, list), "poster_contacts: нужен список")
        if not required:
            issue("REWORK_REQUIRED", "Для контактов на постере нужен просмотр макета")
        for entry in contacts:
            require(isinstance(entry, dict), "poster_contacts: нужна запись о контакте")
            field = one_of(entry.get("kind"), {"address", "phone", "other"}, "contact.kind")
            if not contact_matches(field, entry.get("expected"), entry.get("seen")):
                label = {"address": "Адрес", "phone": "Телефон", "other": "Контакт"}[field]
                issue("REWORK_REQUIRED", label + " на постере не прочитан или отличается от брифа")
    if not inspect_file(base, data["output"]):
        issue("CONCEPT_ONLY", "Нет итогового файла в папке кампании")
    percent, minimum = score_review(data["scores"])
    threshold = data.get("threshold", 85)
    require(type(threshold) in (int, float) and 0 <= threshold <= 100, "threshold: ожидается 0–100")
    if percent is None or percent < threshold or minimum < 3:
        issue("REWORK_REQUIRED", "Не пройдены применимые критерии")
    return {"status": issues[0][0] if issues else READY,
            "reasons": [msg for _, msg in issues], "percent": round(percent, 2) if percent is not None else None}


def coverage(rows):
    """Одна строка на канал. Содержательная уместность и готовность плана размечаются редактором."""
    ids, included, covered, uncovered = set(), [], [], []
    for row in rows:
        text_fields(row, "channel")
        key = row["channel"]
        require(key not in ids, "Повтор канала в расчёте: " + key)
        ids.add(key)
        active, relevant = flag(row, "active"), flag(row, "relevant")
        plan = one_of(row["plan"], {"allowed", "hold", "missing", "excluded"}, "plan")
        if not active or not relevant:
            text_fields(row, "exclusion_reason")
            require(plan == "excluded", "Для исключённого канала укажите excluded")
            continue
        require(plan != "excluded", "Укажите причину и пересмотрите уместность исключения")
        if row.get("status") in {"POLICY_CHECK_REQUIRED", "EXCLUDED"} or row.get("ai") == "unknown":
            require(plan != "allowed", "Канал с неподтверждёнными правилами нельзя засчитать: " + key)
        included.append(key)
        (covered if plan == "allowed" else uncovered).append(key)
    return {"covered": len(covered), "eligible": len(included), "uncovered": uncovered,
            "percent": round(100 * len(covered) / len(included), 2) if included else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--as-of", type=date.fromisoformat, help="Дата симуляции, ГГГГ-ММ-ДД")
    parser.add_argument("--coverage", action="store_true", help="Рассчитать покрытие из distribution.json")
    args = parser.parse_args()
    try:
        data = json.loads(args.file.read_text(encoding="utf-8"))
        result = coverage(data["channels"]) if args.coverage else evaluate(data, args.file.parent, args.as_of)
    except (OSError, KeyError, ValueError, TypeError, AttributeError) as exc:
        parser.exit(2, "Ошибка данных: " + str(exc) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if args.coverage or result["status"] == READY else 1


if __name__ == "__main__":
    raise SystemExit(main())
