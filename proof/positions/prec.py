import sys, hashlib; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib import *
CASES=[('B3018','FEBEG'),('B3018','Febeliec'),('B3023','FEBEG'),('B3023','Febeliec'),('B3023','BOP'),('B3047','FEBEG'),('B3047','Febeliec'),('B3047','Yuso')]
G='''A market party ({party}) responded to a public consultation. Below are the ACTUAL points of its letter, then 16 PREDICTIONS made before the letter existed.
For each prediction, decide whether the party actually made that point in its letter (same substance and same direction; a merely related point does not count). Be strict.
Output ONLY JSON: {{"rows":[{{"p": index of the prediction, "made": true or false}}]}}

ACTUAL POINTS:
{act}

PREDICTIONS:
{pred}'''
jobs=[]; meta={}
for d,p in CASES:
    act=[{'topic':i.get('topic'),'stance':i.get('stance'),'claim':i.get('claim')} for i in js(open(OUT+f'ext_{d}_{p}.txt').read())]
    H=js(open(OUT+f'pred_{d}_{p}_H.txt').read()); N=js(open(OUT+f'pred_{d}_{p}_N.txt').read())
    mix=[('H',x) for x in H]+[('N',x) for x in N]
    mix.sort(key=lambda t: hashlib.md5((d+p+t[1]['point']).encode()).hexdigest())  # blind shuffle
    meta[(d,p)]=[t[0] for t in mix]
    jobs.append((f'prec_{d}_{p}',G.format(party=p,act=json.dumps(act,ensure_ascii=False),pred=json.dumps([{'p':i,'point':t[1]['point'],'stance':t[1]['stance']} for i,t in enumerate(mix)],ensure_ascii=False))))
many(jobs)
TH=TN=CH=CN=0
for d,p in CASES:
    rows=js(open(OUT+f'prec_{d}_{p}.txt').read())['rows']; lab=meta[(d,p)]
    h=sum(bool(r['made']) for r in rows if lab[r['p']]=='H'); n=sum(bool(r['made']) for r in rows if lab[r['p']]=='N')
    nh=lab.count('H'); nn=lab.count('N'); TH+=h; TN+=n; CH+=nh; CN+=nn
    print(f"{d} {p:9} predictions that came true: with history {h}/{nh}, without {n}/{nn}")
print(f"TOTAL predictions that came true: with history {TH}/{CH} ({TH/CH:.0%}), without {TN}/{CN} ({TN/CN:.0%})")
