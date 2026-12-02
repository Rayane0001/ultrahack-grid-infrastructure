import sys, hashlib; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib import *
DESC={'FEBEG':'the federation of Belgian electricity and gas companies (generators and suppliers)','Febeliec':'the federation of Belgian industrial energy consumers','BOP':'the Belgian Offshore Platform (offshore wind farm owners)','Yuso':'an aggregator and balancing party for renewables and batteries'}
CASES=[('B3018','FEBEG'),('B3018','Febeliec'),('B3023','FEBEG'),('B3023','Febeliec'),('B3023','BOP'),('B3047','FEBEG'),('B3047','Febeliec'),('B3047','Yuso')]
order=list(CONS)
def ext(d,p): return js(open(OUT+f'ext_{d}_{p}.txt').read())
def hist(d,p):
    h=[]
    for e in order[:order.index(d)]:
        if p in CONS[e][2]:
            h+= [{'consultation':CONS[e][0],'topic':i.get('topic'),'stance':i.get('stance'),'claim':i.get('claim'),'quote':i.get('quote')} for i in ext(e,p)]
    return h
P='''Elia, the Belgian grid operator, is opening this public consultation: {label}. Its explanatory note is below. {party}, {desc}, will respond.
{history}
Predict the points {party} will make in its response. Give exactly 8 predicted points, most likely first.
Output ONLY a JSON array; each item: {{"point": "at most 30 words, specific to this proposal", "stance": "supports" or "opposes" or "asks_change" or "asks_clarification", "based_on": "the earlier consultation and topic you rely on, or none"}}
Generic statements (for example: asks for more clarity) are worthless; be specific.

EXPLANATORY NOTE:
{note}'''
jobs=[]
for d,p in CASES:
    note=read(f'NOTE_{d}.txt'); h=hist(d,p)
    jobs.append((f'pred_{d}_{p}_H',P.format(label=CONS[d][0],party=p,desc=DESC[p],note=note,history='Here is everything '+p+' said in earlier Elia consultations (JSON):\n'+json.dumps(h,ensure_ascii=False)+'\n')))
    jobs.append((f'pred_{d}_{p}_N',P.format(label=CONS[d][0],party=p,desc=DESC[p],note=note,history='')))
many(jobs)
G='''A market party ({party}) responded to an Elia consultation. Below are the ACTUAL points of its letter, then two lists of points that were PREDICTED before the letter existed, list X and list Y.
For each actual point, decide whether list X anticipated it and whether list Y anticipated it. "Anticipated" means the same substance and the same direction; a generic prediction does not count. Be strict and treat both lists equally.
Output ONLY JSON: {{"rows":[{{"i": index of the actual point, "X": true or false, "Y": true or false}}]}}

ACTUAL POINTS:
{act}

LIST X:
{x}

LIST Y:
{y}'''
gj=[]; flip={}
for d,p in CASES:
    act=[{'i':k,'topic':i.get('topic'),'stance':i.get('stance'),'claim':i.get('claim')} for k,i in enumerate(ext(d,p))]
    H=[{'point':i['point'],'stance':i['stance']} for i in js(open(OUT+f'pred_{d}_{p}_H.txt').read())]
    N=[{'point':i['point'],'stance':i['stance']} for i in js(open(OUT+f'pred_{d}_{p}_N.txt').read())]
    f=int(hashlib.md5((d+p).encode()).hexdigest(),16)%2; flip[(d,p)]=f  # blind: which list is X
    x,y=(H,N) if f==0 else (N,H)
    gj.append((f'pgrade_{d}_{p}',G.format(party=p,act=json.dumps(act,ensure_ascii=False),x=json.dumps(x,ensure_ascii=False),y=json.dumps(y,ensure_ascii=False))))
many(gj)
TH=TN=TA=0
for d,p in CASES:
    rows=js(open(OUT+f'pgrade_{d}_{p}.txt').read())['rows']; f=flip[(d,p)]
    h=sum(bool(r['X' if f==0 else 'Y']) for r in rows); n=sum(bool(r['Y' if f==0 else 'X']) for r in rows)
    TH+=h; TN+=n; TA+=len(rows)
    print(f"{d} {p:9} actual points {len(rows):2}; anticipated with history {h:2}, without {n:2}; history items {len(hist(d,p))}")
print(f"TOTAL: {TA} actual points; anticipated with the party's history {TH} ({TH/TA:.0%}), without {TN} ({TN/TA:.0%})")
