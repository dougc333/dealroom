"""Lets DeepSeek write the queries.   python ask.py        about 3 cents, stops at $0.25. Then: python score.py deepseek"""
import json,os,re,sys,time,urllib.request,urllib.error
from concurrent.futures import ThreadPoolExecutor
URL=os.environ.get("HYPERBOLIC_URL","https://api.hyperbolic.ai/inference/v1"); NAME="deepseek-v4-flash-0731"; IN,OUT,LIMIT=0.06,0.18,0.25
key=os.environ.get("HYPERBOLIC_API_KEY","").strip() or sys.exit("HYPERBOLIC_API_KEY is not set in this shell. Run: source ~/.zshrc"); spent=[0.0]
RULE={"sql":("tables.sql","THE TABLES","Write one SQL query (SQLite dialect) that answers the question, using only these tables."),"graph":("ontology.ttl","THE ONTOLOGY","Write one SPARQL 1.1 SELECT query that answers the question, using only the classes and properties of this ontology. Include the PREFIX lines.")}
def one(job):
    k,q=job; f,head,rule=RULE[k]
    if spent[0]>LIMIT: return None
    b={"model":NAME,"temperature":0,"max_tokens":5000,"messages":[{"role":"user","content":f"{head}\n{open(f't/{k}/{f}').read()}\n\n{rule} Return only the columns the question asks for. Answer with the query alone.\n\nQUESTION: {q['question']}"}]}
    for wait in (5,20,60,None):
        try: r=json.loads(urllib.request.urlopen(urllib.request.Request(URL+"/chat/completions",json.dumps(b).encode(),{"Content-Type":"application/json","Authorization":"Bearer "+key}),timeout=300).read()); break
        except urllib.error.HTTPError as e:
            if e.code in (401,402,403) or wait is None: os._exit(print(f"Hyperbolic says {e.code}. Nothing more is asked.") or 1)
        except OSError:
            if wait is None: return None
        time.sleep(wait)
    u=r.get("usage",{}); spent[0]+=(u.get("prompt_tokens",0)*IN+u.get("completion_tokens",0)*OUT)/1e6
    t=re.sub(r"(?s)<think>.*?</think>","",r["choices"][0]["message"].get("content") or ""); m=re.search(r"(?s)```(?:\w+)?\n(.*?)```",t); return (m.group(1) if m else t).strip()
for k in RULE:
    qs=json.load(open(f"t/{k}/questions.json"))
    with ThreadPoolExecutor(8) as p: a=list(p.map(one,[(k,q) for q in qs]))
    json.dump({str(q["n"]):x or "" for q,x in zip(qs,a)},open(f"t/{k}/answers_deepseek.json","w"),indent=1); print(k,sum(bool(x) for x in a),"queries,",f"${spent[0]:.3f}",flush=True)
