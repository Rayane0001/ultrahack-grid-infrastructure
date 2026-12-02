import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib import *
P='''Below are (1) Elia's own report on its public consultation on: {label}, and (2) a JSON list of positions that a tool extracted from the response letters WITHOUT seeing the report.
Task: go through the report and list every distinct comment that the report attributes to one of these stakeholders: {parties}. For each, decide whether the extracted list for that same stakeholder contains the same point (same substance; wording may differ). Be strict.
Output ONLY JSON: {{"points":[{{"party": "...", "point": "at most 25 words", "covered": true or false, "match": index of the extracted item or null}}], "not_in_report":[indices of extracted items that match no comment in the report]}}

EXTRACTED POSITIONS:
{ext}

ELIA'S REPORT:
{rep}'''
jobs=[]
for d,(lab,rep,L) in CONS.items():
    ext=[]
    for p in L:
        for it in js(open(OUT+f'ext_{d}_{p}.txt').read()):
            ext.append({'index':len(ext),'party':p,'topic':it.get('topic'),'stance':it.get('stance'),'claim':it.get('claim')})
    jobs.append((f'grade_{d}',P.format(label=lab,parties=', '.join(L),ext=json.dumps(ext,ensure_ascii=False,indent=0),rep=read(rep))))
many(jobs)
T_=C_=X_=N_=0
for d,(lab,rep,L) in CONS.items():
    try: g=js(open(OUT+f'grade_{d}.txt').read())
    except Exception as e: print(d,'PARSE FAIL',e); continue
    pts=g['points']; cov=sum(bool(x['covered']) for x in pts)
    n=sum(len(js(open(OUT+f'ext_{d}_{p}.txt').read())) for p in L)
    T_+=len(pts); C_+=cov; X_+=len(g.get('not_in_report',[])); N_+=n
    print(f"{d} {lab[:38]:38} Elia's report: {len(pts):3} points, found by the tool: {cov:3} ({cov/len(pts):.0%}); tool items: {n}, not in report: {len(g.get('not_in_report',[]))}")
print(f"TOTAL: {C_} of {T_} points in Elia's reports found ({C_/T_:.0%}); {X_} of {N_} extracted items not in the reports")
