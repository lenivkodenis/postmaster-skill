"""Проверяет досье по наблюдениям автора разбора. Не распознаёт изображение."""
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

if __name__=='__main__':
    try:
        data=judge(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')))
    except (OSError, IndexError, AttributeError, TypeError, ValueError) as exc:
        sys.exit('Проверь файл досье. '+str(exc))
    print(json.dumps(data,ensure_ascii=False,indent=2))
    sys.exit(0 if data['ok'] else 1)

