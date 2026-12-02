import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib import *
# Stricter reading test: the answer key is built from Elia's report alone; matching never sees the report.
K='''Below is Elia's report on its public consultation on: {label}.
List every distinct comment that the report attributes to one of these stakeholders: {parties}. One item per distinct comment as Elia recorded it; do not merge or split beyond what the report does.
Output ONLY a JSON array: [{{"party": "...", "point": "at most 30 words, the substance of the comment"}}]

REPORT:
{rep}'''
many([(f'key_{d}',K.format(label=lab,parties=', '.join(L),rep=read(rep))) for d,(lab,rep,L) in CONS.items()])
M='''Two lists about the same consultation responses. KEY: comments recorded by the grid operator in its own report. TOOL: positions extracted by a tool from the response letters.
For each KEY item, decide whether a TOOL item of the SAME party states the same point (same substance and direction; wording may differ). Be strict: a merely related item is not a match.
Output ONLY JSON: {{"rows":[{{"k": index of the KEY item, "covered": true or false, "t": index of the matching TOOL item or null}}]}}

KEY:
{key}

TOOL:
{tool}'''
jobs=[]
for d,(lab,rep,L) in CONS.items():
    key=[dict(k=i,**x) for i,x in enumerate(js(open(OUT+f'key_{d}.txt').read()))]
    tool=[]
    for p in L:
        for it in js(open(OUT+f'ext_{d}_{p}.txt').read()): tool.append({'t':len(tool),'party':p,'topic':it.get('topic'),'stance':it.get('stance'),'claim':it.get('claim')})
    jobs.append((f'match_{d}',M.format(key=json.dumps(key,ensure_ascii=False),tool=json.dumps(tool,ensure_ascii=False))))
many(jobs)
A=B=0
for d,(lab,rep,L) in CONS.items():
    rows=js(open(OUT+f'match_{d}.txt').read())['rows']; c=sum(bool(r['covered']) for r in rows); A+=c; B+=len(rows)
    print(f"{d} {lab[:40]:40} key {len(rows):3}  found {c:3} ({c/len(rows):.0%})")
    for r in rows:
        if not r['covered']:
            k=js(open(OUT+f'key_{d}.txt').read())[r['k']]; print('     MISSED:',k['party'],'|',k['point'][:150])
print(f"STRICT TOTAL: {A} of {B} ({A/B:.0%})")
