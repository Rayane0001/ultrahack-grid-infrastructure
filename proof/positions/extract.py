import sys; sys.path.insert(0,__import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib import *
P='''Below is one response letter sent by a market party ({party}) to a public consultation run by Elia, the Belgian grid operator, on: {label}.
Extract every distinct position the party takes. Output ONLY a JSON array. Each item:
{{"topic": neutral description of the proposal element or issue, at most 12 words, in English,
  "stance": one of "supports", "opposes", "asks_change", "asks_clarification", "other",
  "claim": what the party says, at most 30 words, in English,
  "quote": an excerpt of 8 to 40 words copied EXACTLY and contiguously from the letter, in the letter's language}}
Rules: one item per distinct point. Every item needs a quote. Add nothing that is not in the letter. No commentary.

LETTER:
'''
jobs=[(f'ext_{d}_{p}',P.format(party=p,label=lab)+read(f)) for d,(lab,rep,L) in CONS.items() for p,f in L.items()]
print(len(jobs),'letters'); many(jobs)
tot=bad=0
for d,(lab,rep,L) in CONS.items():
    for p,f in L.items():
        try: items=js(open(OUT+f'ext_{d}_{p}.txt').read())
        except Exception as e: print(d,p,'PARSE FAIL',e); continue
        norm=lambda s: re.sub(r'[\s­]+',' ',s.replace('’',"'").replace('“','"').replace('”','"')).strip().lower()
        src=norm(read(f)); ok=sum(norm(i.get('quote',''))[:400] in src for i in items)
        tot+=len(items); bad+=len(items)-ok
        print(d,p,len(items),'positions, quotes verbatim:',ok)
print('TOTAL',tot,'positions; quotes not found verbatim:',bad)
