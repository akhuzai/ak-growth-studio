import sys,json,hashlib;from meta import M;from scripts import S
c=sys.argv[1];o=[]
for g in sys.argv[2:]:
    n=f"d3_{g}_{S[g][0]}.mp4";t,d,k=M[g];o.append(dict(commit=c,name=n,sha256=hashlib.sha256(open('/tmp/pub/'+n,'rb').read()).hexdigest(),title=t,description=d,tags=k))
print(json.dumps(o,ensure_ascii=False))
