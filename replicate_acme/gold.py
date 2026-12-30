import rdflib,sqlite3,re,json
from collections import Counter
Q=rdflib.Namespace("http://models.data.world/benchmarks/QandA#"); b=rdflib.Graph().parse("src/investigation/acme-benchmark.ttl"); g=rdflib.Graph().parse("graph.nt",format="nt"); db=sqlite3.connect("acme.db")
import datetime
db.create_function("DATE_DIFF",3,lambda a,b,u:None if None in(a,b) else (datetime.date.fromisoformat(str(b)[:10])-datetime.date.fromisoformat(str(a)[:10])).days)
inq=list(b.subjects(rdflib.RDF.type,Q.Inquiry)); out=[]
def clean(q):
    """The queries ask a service of data.world for the graph. Here the graph is local, so that wrapper goes."""
    while (m:=re.search(r"(?i)service\s+[^\s{]+\s*\{",q)):
        i,d=m.end(),1
        while d: d+={"{":1,"}":-1}.get(q[i],0); i+=1
        q=q[:m.start()]+"{"+q[m.end():i-1]+"}"+q[i:]
    return "PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>\nPREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>\nPREFIX xsd: <http://www.w3.org/2001/XMLSchema#>\n"+q
def val(v):
    if v is None: return None
    try: return round(float(v),2)
    except (TypeError,ValueError): return str(v).replace("T"," ")[:10] if re.match(r"\d{4}-\d\d-\d\d",str(v)) else str(v)
def rows(r): return Counter(tuple(sorted((str(val(x)) for x in t))) for t in r)
for i in inq:
    e={}; 
    for q in b.objects(i,Q.expects): e[str(b.value(q,Q.inLanguage)).split("#")[1]]=str(b.value(q,Q.queryText)); lab=str(b.value(q,rdflib.DCTERMS.title) or "")
    d={"q":str(b.value(i,Q.prompt)),"kind":lab.split(":")[0],"sql":e.get("SQL"),"sparql":e.get("SPARQL")}
    try: d["rs"]=rows(db.execute(d["sql"]).fetchall())
    except Exception as x: d["es"]=str(x)[:90]
    try: d["rk"]=rows([tuple(r) for r in g.query(clean(d["sparql"]))])
    except Exception as x: d["ek"]=str(x)[:110].replace("\n"," ")
    out.append(d)
print(len(out),Counter(d["kind"] for d in out)); print("SQL ok",sum("rs" in d for d in out),"SPARQL ok",sum("rk" in d for d in out),"SPARQL nonempty",sum(bool(d.get("rk")) for d in out),"same",sum(d.get("rs")==d.get("rk") and "rs" in d for d in out))
for d in out:
    if d.get("rs")!=d.get("rk") or "rs" not in d: print("-",d["q"][:75],"|",d.get("es") or (sum(d["rs"].values()),list(d["rs"])[:1]),"|",d.get("ek") or (sum(d["rk"].values()),list(d["rk"])[:1]))
