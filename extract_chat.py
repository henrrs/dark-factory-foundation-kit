"""Extract one selected conversation from an official ChatGPT export. Local only.
Usage: python extract_chat.py export.zip --contains 'pedal de guitarra' --out chat.md
If multiple conversations match, prints titles and exits; use --title for an exact title.
Exports the active branch if current_node/mapping is present. Text only, not interactive UI.
"""
import argparse,json,zipfile
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('export');p.add_argument('--contains');p.add_argument('--title');p.add_argument('--out',default='chat.md');a=p.parse_args()
if not (a.contains or a.title):p.error('Provide --contains or --title to select one conversation.')
path=Path(a.export)
if path.suffix=='.zip':
    with zipfile.ZipFile(path) as z:
        files=[n for n in z.namelist() if Path(n).name.startswith('conversations') and n.endswith('.json')]
        conversations=[c for n in files for c in json.loads(z.read(n))]
else: conversations=json.loads(path.read_text())
def messages(c):
    mapping=c.get('mapping',{}); node=c.get('current_node'); seq=[];seen=set()
    while node in mapping and node not in seen:
        seen.add(node);m=mapping[node];seq.append(m.get('message'));node=m.get('parent')
    if not seq: raise ValueError('Unsupported conversation structure: no active branch.')
    out=[]
    for m in reversed(seq):
        if not m:continue
        role=m.get('author',{}).get('role')
        if role not in ('user','assistant'):continue
        parts=m.get('content',{}).get('parts',[])
        text='\n'.join(x if isinstance(x,str) else '[Non-text part omitted]' for x in parts)
        if text.strip():out.append((role,text))
    return out
matches=[]
for c in conversations:
    if a.title and c.get('title')!=a.title:continue
    try: msgs=messages(c)
    except ValueError:continue
    if a.contains and not any(a.contains.casefold() in s.casefold() for _,s in msgs):continue
    matches.append((c,msgs))
if len(matches)!=1:
    print(f'{len(matches)} matching conversations. Refine your filter.')
    for c,_ in matches:print(c.get('title','(untitled)'))
    raise SystemExit(1)
c,msgs=matches[0]
Path(a.out).write_text('# '+c.get('title','Chat')+'\n\n'+ '\n\n'.join(f'## {r}\n\n{s}' for r,s in msgs),encoding='utf-8')
print('Wrote',a.out,'— review/redact before providing to any external tool.')
