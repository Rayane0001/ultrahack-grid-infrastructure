import re,sys
LIM={'Title':80,'Summary':280,'Problem':600,'Solution':800,'Description':1500}
t=open(sys.argv[1]).read()
for name,lim in LIM.items():
    m=re.search(rf'^## {name}[^\n]*\n+```text\n(.*?)\n```',t,re.S|re.M)
    if not m: print(name,'MISSING'); continue
    n=len(m.group(1)); print(f'{name:12} {n:5}/{lim} {"OK" if n<=lim else "OVER by "+str(n-lim)}')
