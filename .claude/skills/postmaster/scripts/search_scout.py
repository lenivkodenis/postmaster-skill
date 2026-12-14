"""Текстовый поиск по локальным дополнениям, без сети и расхода лимита."""
import json,re,sys
from pathlib import Path
def terms(text):
    return {s[:5] for s in re.findall('[а-яёa-z0-9]{3,}',text.lower())}
request=' '.join(sys.argv[1:]).strip()
query=terms(request)
base=Path(__file__).resolve().parent
snapshot=base/'mcp/studio-web/scout.json'
if not snapshot.exists():snapshot=base/'scout.json'
live=Path.home()/'Library/Application Support/PostmasterLab/Scout/data/core.json'
source=live if live.exists() else snapshot
rows=json.loads(source.read_text()) if source.exists() else []
cards={c['code']:c for c in rows if c.get('exam') and c.get('poster') is True}
results=[]
for c in cards.values():
    if request.upper().startswith('P') and request[1:2].isdigit():
        if c['code'].lower()==request.lower():results.append((1,sum(c['scores']),c))
        continue
    content=' '.join(c[k] for k in ['brand','product','proof','name','style','tags','scene','words','move','auto'])
    relevance=len(query & terms(content))
    if not query or relevance:
        results.append((relevance,sum(c['scores']),c))
for score,quality,c in sorted(results,key=lambda row:({'car':3,'near':2,'cross':1}[row[2]['category']],row[0],row[1]),reverse=True)[:5]:
    print(c['code'],c['name'],c['brand'],c['proof'],c['move'],c['words'],c['test'],c['auto'],c['url'],sep='\n')
    print()
