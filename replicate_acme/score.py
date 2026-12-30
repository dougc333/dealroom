exec(open("gold.py").read().split("print(len(out)")[0].split("for i in inq:")[0])
from itertools import permutations
import sys; WHO=sys.argv[1] if len(sys.argv)>1 else "claude"
gold=json.load(open("gold.json"))
def run(kind,q):
    if kind=="sql": return [tuple(val(x) for x in r) for r in db.execute(q).fetchall()]
    return [tuple(val(x) for x in r) for r in g.query(clean(q))]
def same(gd,an,extra=True):
    """Every gold column is among the columns of the answer, row for row. Names, order and extra columns don't count."""
    if not gd or not an: return not gd and not an
    n,m=len(gd[0]),len(an[0])
    if m<n or (not extra and m!=n): return False
    want=Counter(map(tuple,gd)); cols=[[j for j in range(m) if Counter(r[j] for r in an)==Counter(r[i] for r in gd)] for i in range(n)]
    def go(i,used):
        if i==n: return Counter(tuple(r[j] for j in used) for r in an)==want
        return any(go(i+1,used+[j]) for j in cols[i] if j not in used)
    return go(0,[])
T=Counter(); K=Counter(); res={}
for k in("sql","graph"):
    A=json.load(open(f"t/{k}/answers_{WHO}.json"))
    for i,d in enumerate(gold,1):
        G=[run("sql",d["sql"]),run("graph",d["sparql"])]; 
        try: a=run(k,A[str(i)]); e=""
        except Exception as x: a=None; e=str(x)[:120]
        ok=a is not None and any(same(x,a) for x in G); st=a is not None and any(same(x,a,False) for x in G); res[k,i]=ok; T[k]+=ok; T[k+" strict"]+=st; K[k,d["kind"]]+=ok
        if not ok: print(k,i,d["kind"],d["q"][:70],"|",e or a[:2],"| gold",G[0][:2],len(G[0]),"rows, got",len(a) if a is not None else "-")
print(T); print({x:(K["sql",x],K["graph",x],sum(d["kind"]==x for d in gold)) for x in("LQLS","HQLS","LQHS","HQHS")})
