"""Поиск похожих описаний в истории бренда и канала. Не анализирует пиксели."""
import argparse
import json
import re
from difflib import SequenceMatcher
from pathlib import Path


def normalize(value):
    return " ".join(re.findall(r"\w+", value.lower().replace("ё", "е")))


def similar(left, right):
    a, b = normalize(left), normalize(right)
    return SequenceMatcher(None, a, b, autojunk=False).ratio() if a and b else 0


def compare(history, candidate):
    rows = [row for row in history if (row["brand"], row["channel"]) == (candidate["brand"], candidate["channel"])][-20:]
    hits = []
    for row in rows:
        signals = {field: round(similar(row[field], candidate[field]), 3)
                   for field in ("hook", "topic", "visual_signature", "cta")}
        if signals["hook"] >= .72 or (signals["topic"] >= .8 and signals["visual_signature"] >= .8):
            hits.append({"id": row["id"], "signals": signals})
    return {"history_status": "HISTORY_AVAILABLE" if rows else "HISTORY_UNAVAILABLE",
            "compared": len(rows), "candidates_for_review": hits}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("history", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    try:
        candidate = json.loads(args.candidate.read_text(encoding="utf-8"))
        history = []
        if args.history.exists():
            history = [json.loads(line) for line in args.history.read_text(encoding="utf-8").splitlines() if line.strip()]
        print(json.dumps(compare(history, candidate), ensure_ascii=False, indent=2))
    except (OSError, KeyError, ValueError, TypeError, AttributeError) as exc:
        parser.exit(2, "Ошибка данных: " + str(exc) + "\n")


if __name__ == "__main__":
    main()
