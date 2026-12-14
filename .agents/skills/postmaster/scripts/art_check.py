"""Проверяет досье по наблюдениям автора разбора. Не распознаёт изображение."""
import base64
import hashlib
import io
import json
import re
import sys
from pathlib import Path

WEIGHTS = {'idea':20, 'composition':20, 'type':20, 'unity':15, 'clarity':15, 'finish':10}

def clean(s):
    return re.sub(r'\s+', ' ', str(s).strip()).casefold()

def judge_concepts(packet):
    """Enforce the director's vetoes. Does not infer quality from words."""
    rows=packet.get('variants')
    if not isinstance(rows,list) or not 1<=len(rows)<=30:
        return dict(ok=False,errors=['Нужны замыслы для отбора'],variants=[])
    results=[]
    for i,row in enumerate(rows,1):
        issues=[]
        notes=set()
        for axis in ('discovery','substitution','reading'):
            entry=row.get(axis) if isinstance(row,dict) else None
            note=entry.get('observation') if isinstance(entry,dict) else None
            if not isinstance(note,str) or len(clean(note))<12 or clean(note) in notes:
                issues.append('Нет отдельного наблюдения '+axis)
            else:
                notes.add(clean(note))
            if not isinstance(entry,dict) or entry.get('ok') is not True:
                issues.append('Не пройдено '+axis)
        results.append(dict(index=i,decision='reject' if issues else 'pass',issues=issues))
    return dict(ok=all(r['decision']=='pass' for r in results),errors=[],variants=results)

def judge(packet):
    if packet.get('mode')=='concepts':
        return judge_concepts(packet)
    errors, results, signatures = [], [], []
    mode = packet.get('mode')
    if mode not in ('scenes', 'lettering', 'locked'):
        errors.append('Укажи режим scenes, lettering или locked')
    expected = packet.get('required')
    if not isinstance(expected,list) or not all(isinstance(s,str) and clean(s) for s in expected):
        errors.append('Нужен список обязательных строк')
        expected = []
    items=packet.get('variants')
    if not isinstance(items,list) or not items or len(items)>30:
        return dict(ok=False, errors=['Нужны варианты для проверки'])
    for i,row in enumerate(items,1):
        issues, notes, total = [], set(), 0
        if not isinstance(row,dict) or not row.get("image"):
            results.append(dict(index=i,score=None,issues=["Нет файла для осмотра"]))
            continue
        try:
            image_hash(Path(row["image"]))
        except (OSError, ValueError, TypeError, ImportError):
            issues.append("Нет читаемого изображения или Pillow")
        for field in ['full','at360','facts','visual','matchesBrief']:
            if row.get(field) is not True:
                issues.append('Нет подтверждения '+field)
        if row.get('defects') != []:
            issues.append('Остались дефекты или нет проверки дефектов')
        # Автор просмотра отвечает за содержание. Суммой баллов нельзя
        # компенсировать пропущенный осмотр или отрицательный вывод.
        checks=row.get('inspection')
        observations=set()
        for axis in ('hero','scale','contact','hierarchy'):
            item=checks.get(axis) if isinstance(checks,dict) else None
            note=item.get('observation') if isinstance(item,dict) else None
            if not isinstance(note,str) or len(clean(note))<12 or clean(note) in observations:
                issues.append('Нужно отдельное наблюдение '+axis)
            else:
                observations.add(clean(note))
            if not isinstance(item,dict) or item.get('ok') is not True:
                issues.append('Не пройдена проверка '+axis)
        seen=row.get('transcript')
        if not isinstance(seen,list) or not all(isinstance(s,str) for s in seen):
            issues.append('Нужна расшифровка видимых строк')
            seen=[]
        if packet.get('silent') and (seen or expected):
            issues.append('Нарушен чистый кадр')
        for line in expected:
            if clean(line) not in {clean(x) for x in seen}:
                issues.append('Сверить строку «'+line+'»')
        sig = row.get('axes')
        if not isinstance(sig,list) or len(sig)!=3 or not all(isinstance(x,str) and clean(x) for x in sig):
            issues.append('Нужны три признака')
        else:
            signature=list(map(clean,sig))
            if mode!='locked':
                for j,old in signatures:
                    if sum(x!=y for x,y in zip(signature,old))<2:
                        issues.append('Повтор варианта '+str(j))
            signatures.append((i,signature))
        for key,cap in WEIGHTS.items():
            pair=row.get(key)
            if not (isinstance(pair,list) and len(pair)==2 and type(pair[0]) is int
                    and 0<=pair[0]<=cap and isinstance(pair[1],str)
                    and len(clean(pair[1]))>=12 and clean(pair[1]) not in notes):
                issues.append('Проверь балл и отдельное наблюдение '+key)
                continue
            if pair[0]*5<cap*3:
                issues.append('Ниже минимума по критерию '+key)
            total+=pair[0]
            notes.add(clean(pair[1]))
        if len(notes)==6 and total<85:
            issues.append('Ниже порога 85')
        results.append(dict(index=i, score=total if not issues else None, issues=issues))
    return dict(ok=not errors and all(not x['issues'] for x in results), errors=errors, variants=results)

LETTERS = "АБВ"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def image_hash(path):
    """Decode pixels, don't infer artistic quality. Ignore metadata-only changes."""
    from PIL import Image
    with Image.open(path) as im:
        require(im.format in {"JPEG", "PNG", "WEBP"} and im.width * im.height <= 50000000,
                "Нужен JPEG, PNG или WebP до 50 Мп")
        im.load()
        pixels = hashlib.sha256(str(im.size).encode())
        pixels.update(im.convert("RGBA").tobytes())
        return pixels.hexdigest()


def unpack(response, target):
    data = json.loads(Path(response).read_text(encoding="utf-8"))
    blocks = data.get("result", data)["content"]
    require(len(blocks) == 6, "Нужны три пары подпись + изображение")
    files = {}
    fingerprints = set()
    for i, letter in enumerate(LETTERS):
        label, image = blocks[2*i:2*i+2]
        require(label["type"] == "text" and label["text"].split(" · ")[0] == letter
                and image["type"] == "image" and image["mimeType"] == "image/jpeg",
                "Проверь порядок и формат ответа postmaster_posters")
        raw = base64.b64decode(image["data"], validate=True)
        fingerprints.add(image_hash(io.BytesIO(raw)))
        files[letter+".jpg"] = raw
    require(len(fingerprints) == 3, "Повтор изображения")
    folder = Path(target)
    folder.mkdir(parents=True, exist_ok=False)
    for name, raw in files.items():
        (folder/name).write_bytes(raw)
    return {"files":list(files), "status":"Откройте три файла для просмотра"}


def lines_ok(lines):
    return isinstance(lines, list) and all(isinstance(s, str) and s.strip() for s in lines)


def check_plan(folder):
    source = (folder/"prompt.txt").read_text(encoding="utf-8")
    brief = source.split("\nБриф\n",1)[1].split("\n\n",1)[0]
    fields = {}
    for line in brief.split("\n"):
        key, value = line.split(" — ",1)
        require(key not in fields, "Повтор поля")
        fields[key] = json.loads(value)
    key = re.search(r'"selection"\s*:\s*"([A-Za-z0-9+/]{12})"', source.split("\n\nТри направления",1)[1])
    require(key, "Нет ключа выбора")
    ids = base64.b64decode(key[1],validate=True)
    codes = [ids[i:i+3].decode("ascii") for i in (0,3,6)]
    require(ids.isdigit() and len(set(codes)) == 3, "Проверь ключ выбора")
    plan = json.loads((folder/"plan.json").read_text(encoding="utf-8"))
    require(fields.get("Что рекламируем") and plan["brief"] == fields, "Изменены поля брифа")
    require(set(plan["placement"]) == set(fields) and lines_ok(list(plan["placement"].values())),
            "Уточни размещение каждого поля")
    require(lines_ok(plan["unknown"]), "Укажи открытые вопросы")
    missing = plan["unknown"].copy()
    if fields.get("Цель публикации") == "Позвонить" and not (isinstance(plan.get("confirmedCall"),str) and plan["confirmedCall"].strip()):
        missing.append("Способ звонка не подтверждён")
    if re.search("подар", str(fields["Что рекламируем"]), re.I) and not (isinstance(plan.get("confirmedCondition"),str) and plan["confirmedCondition"].strip()):
        missing.append("Условие подарка не подтверждено")
    rows = plan["variants"]
    require(len(rows) == 3, "Нужны А, Б, В")
    hashes = []
    for letter, code, row in zip(LETTERS, codes, rows):
        require(row["letter"] == letter and row["code"] == code, "Нарушен порядок " + letter)
        require(lines_ok(row["lines"]) and lines_ok([row[k] for k in ("detail","mechanism","space","scene")]),
                "Неполный макет " + letter)
        style = row.get("style")
        require(has_notes(style,("focus","type","light","technique"))
                and lines_ok(style.get("keep")) and len(set(map(clean,style["keep"]))) >= 2,
                "Нужен паспорт стиля и две разные особенности "+letter)
        hashes.append(image_hash(folder/"refs"/(letter+".jpg")))
    require(len(set(hashes)) == 3 and len({clean(r["scene"]) for r in rows}) == 3,
            "Повтор оригинала или сцены")
    digest = hashlib.sha256(json.dumps([source,plan,hashes],sort_keys=True).encode()).hexdigest()
    return rows, hashes, {"digest":digest, "unknown":missing,
                          "status":"Эскиз" if missing else "На согласование"}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def has_notes(record, keys):
    return isinstance(record, dict) and all(
        isinstance(record.get(k),str) and record[k].strip() for k in keys)


def check_look(folder):
    rows, hashes, check = check_plan(folder)
    require((folder/"plan.sha256").read_text().strip() == check["digest"],
            "Изменились бриф, план или оригиналы. Согласуй заново")
    looks = read_json(folder/"look.json")
    require(isinstance(looks,list) and len(looks)==3, "Нужны три первых осмотра")
    for row, obs in zip(rows,looks):
        letter = row["letter"]
        require(obs["letter"] == letter and obs["view360"] is True and obs["full"] is True,
                "Нет полного осмотра и миниатюры "+letter)
        final = image_hash(folder/(letter+".png"))
        require(final not in hashes, "Копия оригинала либо повтор результата")
        hashes.append(final)
        require(obs["image"] == final,"Файл изменён после просмотра")
        require(lines_ok(obs["transcript"]) and has_notes(obs,("reading","geometry"))
                and isinstance(obs["physical"],bool),"Неполный первый осмотр "+letter)
    stamp = hashlib.sha256(json.dumps([check["digest"],looks],sort_keys=True).encode()).hexdigest()
    return rows, looks, check, stamp


def review(folder):
    rows, looks, check, stamp = check_look(folder)
    require((folder/"look.sha256").read_text().strip() == stamp,
            "Изменён первый осмотр. Проведи новую проверку")
    reports = read_json(folder/"review.json")
    require(isinstance(reports,list) and len(reports)==3, "Нужны три сверки")
    check.update(variants=[], revisions=[], show=[])
    for row, obs, report in zip(rows, looks, reports):
        letter = row["letter"]
        require(report["letter"] == letter and report["code"] == row["code"], "Перепутаны работы")
        require(report["image"] == obs["image"],"Версия не совпадает с первым осмотром")
        require(lines_ok(report["defects"]), "Проверь протокол")
        defects = report["defects"].copy()
        if not obs["physical"]:
            defects.append(obs["geometry"])
        if list(map(clean,obs["transcript"])) != list(map(clean,row["lines"])):
            defects.append("Расхождение с утверждёнными строками")
        failures = set()
        for axis in ("mechanism","space","style","readability","brief"):
            item = report.get(axis)
            require(has_notes(item,("note",)) and isinstance(item.get("ok"),bool),
                    "Нет наблюдения "+axis)
            if not item["ok"]:
                failures.add(axis)
                defects.append(item["note"])
        if defects:
            fix = report.get("repair")
            require(has_notes(fix, ("preserve","change","verify")), "Нет задания на правку "+letter)
            owner = "Арт-директор" if failures.intersection({"mechanism","space","style","brief"}) else "Исполнитель"
            check["revisions"].append(dict(letter=letter,code=row["code"],owner=owner,
                image=obs["image"],reasons=defects,preserve=fix["preserve"],change=fix["change"],
                verify=fix["verify"],autoGenerate=False))
        else:
            check["show"].append(letter)
        check["variants"].append(dict(letter=letter,defects=defects,
                                     status="Переделать" if defects else check["status"]))
    check["status"] = "Сверены файлы и записи. Художественную оценку даёт проверяющий"
    return check


def run(args):
    if args[0]=="unpack":
        return unpack(args[1],args[2])
    if args[0]=="plan":
        folder = Path(args[1])
        check = check_plan(folder)[2]
        with (folder/"plan.sha256").open("x") as f:
            f.write(check["digest"]+"\n")
        return check
    if args[0]=="look":
        folder = Path(args[1])
        stamp = check_look(folder)[3]
        with (folder/"look.sha256").open("x") as f:
            f.write(stamp+"\n")
        return {"digest":stamp,"status":"Первый осмотр записан. Сверь с оригиналами"}
    if args[0]=="review":
        return review(Path(args[1]))
    if args[0]=="fingerprint":
        return {p:image_hash(p) for p in args[1:]}
    path = Path(args[0]).resolve()
    packet = json.loads(path.read_text(encoding="utf-8"))
    for row in packet.get("variants", []):
        if isinstance(row, dict) and isinstance(row.get("image"),str) and row["image"]:
            row["image"] = str(path.parent / row["image"])
    return judge(packet)


if __name__=="__main__":
    try:
        data=run(sys.argv[1:])
    except (OSError, IndexError, AttributeError, TypeError, ValueError, KeyError, ImportError) as exc:
        sys.exit("Проверь комплект и наличие Pillow. "+str(exc))
    print(json.dumps(data,ensure_ascii=False,indent=2))
    sys.exit(0 if data.get("ok",True) and not any(v.get("defects") for v in data.get("variants",[])) else 1)
