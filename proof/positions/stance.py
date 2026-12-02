import sys, collections; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib import *
DESC={'FEBEG':'the federation of Belgian electricity and gas companies (generators and suppliers)','Febeliec':'the federation of Belgian industrial energy consumers','BOP':'the Belgian Offshore Platform (offshore wind farm owners)','Yuso':'an aggregator and balancing party for renewables and batteries'}
CASES=[('B3018','FEBEG'),('B3018','Febeliec'),('B3023','FEBEG'),('B3023','Febeliec'),('B3023','BOP'),('B3047','FEBEG'),('B3047','Febeliec'),('B3047','Yuso'),('B3143','FEBEG'),('B3143','Febeliec')]
order=list(CONS)
def ext(d,p): return js(open(OUT+f'ext_{d}_{p}.txt').read())
def hist(d,p):
    return [{'consultation':CONS[e][0],'topic':i.get('topic'),'stance':i.get('stance'),'claim':i.get('claim')} for e in order[:order.index(d)] if p in CONS[e][2] for i in ext(e,p)]
P='''Elia, the Belgian grid operator, ran a public consultation on: {label}. {party}, {desc}, commented on the topics listed below.
{history}
For each topic, predict the stance {party} took: "supports" (agrees or welcomes), "opposes" (rejects), "asks_change" (wants it modified or raises a concern), or "asks_clarification" (asks a question).
Output ONLY a JSON array, one item per topic in the same order: [{{"i": index, "stance": "..."}}]

TOPICS:
{topics}'''
jobs=[]
for d,p in CASES:
    topics=json.dumps([{'i':k,'topic':i.get('topic')} for k,i in enumerate(ext(d,p))],ensure_ascii=False)
    jobs.append((f'st_{d}_{p}_H',P.format(label=CONS[d][0],party=p,desc=DESC[p],topics=topics,history='Everything '+p+' said in earlier Elia consultations (JSON):\n'+json.dumps(hist(d,p),ensure_ascii=False)+'\n')))
    jobs.append((f'st_{d}_{p}_N',P.format(label=CONS[d][0],party=p,desc=DESC[p],topics=topics,history='')))
many(jobs)
tot=collections.Counter()
for d,p in CASES:
    act=[i.get('stance') for i in ext(d,p)]
    maj=collections.Counter(h['stance'] for h in hist(d,p)).most_common(1)[0][0]
    row={}
    for c in 'HN':
        pr={x['i']:x['stance'] for x in js(open(OUT+f'st_{d}_{p}_{c}.txt').read())}
        row[c]=sum(pr.get(i)==a for i,a in enumerate(act))
    row['M']=sum(a==maj for a in act)
    for k,v in row.items(): tot[k]+=v
    tot['n']+=len(act)
    print(f"{d} {p:9} topics {len(act):2}  right: with history {row['H']:2}, without {row['N']:2}, 'most frequent past stance' ({maj}) {row['M']:2}")
n=tot['n']; print(f"TOTAL {n} topics: with history {tot['H']} ({tot['H']/n:.0%}), without {tot['N']} ({tot['N']/n:.0%}), most frequent past stance {tot['M']} ({tot['M']/n:.0%})")
print('actual stance mix:',collections.Counter(i.get('stance') for d,p in CASES for i in ext(d,p)))
