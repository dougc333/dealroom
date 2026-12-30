import csv,glob,os,re,sqlite3,json
from pathlib import Path
S=Path("src"); db=Path("acme.db"); db.unlink(missing_ok=True); c=sqlite3.connect(db)
for f in sorted((S/"data").glob("*.csv")):
    r=list(csv.reader(open(f,encoding="utf-8-sig"))); h=[x.strip().lower() for x in r[0]]; n=f.stem.lower()
    keep=[i for i,a in enumerate(h) if a and h.index(a)==i]; r=[[x[i] if i<len(x) else "" for i in keep] for x in r]; h=[h[i] for i in keep]
    def ty(i):
        v=[x[i] for x in r[1:] if i<len(x) and x[i] not in("","NULL")]
        if h[i].endswith("_amount"): return "real"     # money, so that a ratio isn't cut to a whole number
        try: [int(x) for x in v]; return "integer"
        except ValueError: pass
        try: [float(x) for x in v]; return "real"
        except ValueError: return "text"
    t=[ty(i) if len(r)>1 else "text" for i in range(len(h))]
    conv={"integer":int,"real":float,"text":str}
    c.execute(f'create table "{n}"('+",".join(f'"{a}" {b}' for a,b in zip(h,t))+")")
    for x in r[1:]:
        x=x+[""]*(len(h)-len(x)); c.execute(f'insert into "{n}" values({",".join("?"*len(h))})',[None if v in("","NULL") else conv[k](v) for v,k in zip(x,t)])
c.commit(); print(len(c.execute("select name from sqlite_master").fetchall()),"tables")
m=open(S/"data/data.world_P&C_Insurance_Ontology_V1.r2rml").read(); m=re.sub(r'rr:tableName "myinsurancecompany\.omg-pc-database\.([^"]+)"',r'rr:tableName "\1"',m); m=m.replace("/Policy-Holder-{","/PolicyHolder-{").replace("/Underwriting-Assessment-{","/UnderwritingAssessment-{")  # the published mapping spells these two in two ways, so links led nowhere
open("map.ttl","w").write(m); print("maps",m.count("a rr:TriplesMap"),"bad names",m.count("myinsurancecompany.omg"))
import rdflib
from rdflib import RDF,URIRef,Literal
from urllib.parse import quote
R=rdflib.Namespace("http://www.w3.org/ns/r2rml#"); M=rdflib.Graph().parse("map.ttl",format="turtle"); g=rdflib.Graph(); c.row_factory=sqlite3.Row; bad=[]
def fill(t,row):
    v=[row.get(k.lower()) for k in re.findall(r"\{([^}]+)\}",t)]
    if any(x is None for x in v): return None
    it=iter(v); return re.sub(r"\{[^}]+\}",lambda _:quote(str(next(it)),safe=""),t)
def term(o,row):
    if (t:=M.value(o,R.template)): x=fill(str(t),row); return URIRef(x) if x and M.value(o,R.termType)!=R.Literal else (Literal(x) if x else None)
    if (k:=M.value(o,R.column)): x=row.get(str(k).strip('"').lower()); return None if x is None else Literal(x)
    return M.value(o,R.constant)
for t in M.subjects(RDF.type,R.TriplesMap):
    L=M.value(t,R.logicalTable); q=M.value(L,R.sqlQuery); sql=str(q) if q else f'select * from "{str(M.value(L,R.tableName)).lower()}"'
    try: rows=[{k.lower():r[k] for k in r.keys()} for r in c.execute(sql)]
    except sqlite3.Error as e: bad.append((str(t).split("#")[1],str(e)[:80])); continue
    sm=M.value(t,R.subjectMap)
    for row in rows:
        s=term(sm,row)
        if s is None: continue
        for k in M.objects(sm,R["class"]): g.add((s,RDF.type,k))
        for po in M.objects(t,R.predicateObjectMap):
            p=M.value(po,R.predicate) or M.value(M.value(po,R.predicateMap),R.constant); o=term(M.value(po,R.objectMap),row) if M.value(po,R.objectMap) else M.value(po,R.object)
            if o is not None and p is not None: g.add((s,p,o))
# what the ontology itself says about kinds: whoever stands at the end of "has loss payment" is a loss payment
O=rdflib.Graph().parse("src/ontology/insurance.ttl",format="turtle"); S=rdflib.RDFS; plain=len(g)
for p in O.subjects(S.range,None):
    k=O.value(p,S.range); d=O.value(p,S.domain)
    for s,o in list(g.subject_objects(p)):
        if d is not None and isinstance(d,URIRef): g.add((s,RDF.type,d))
        if isinstance(o,URIRef) and isinstance(k,URIRef): g.add((o,RDF.type,k))
XS=rdflib.XSD
for p in O.subjects(S.range,None):          # a date is a date if the ontology says so, not just text
    k=O.value(p,S.range)
    if k in (XS.date,XS.dateTime):
        for s,o in list(g.subject_objects(p)):
            v=str(o)[:10]
            if isinstance(o,Literal) and re.fullmatch(r"\d{4}-\d\d-\d\d",v): g.remove((s,p,o)); g.add((s,p,Literal(v if k==XS.date else v+"T00:00:00",datatype=k)))
print("facts",plain,"+",len(g)-plain,"kinds from the ontology")
g.serialize("graph.nt",format="nt",encoding="utf-8"); print("triples",len(g),"maps that failed",len(bad),bad[:6])
