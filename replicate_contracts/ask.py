"""The author's 40 questions to both agents, without LangSmith. Same agents, tools, prompts and scoring rules.
Where his rules can't decide, he used Claude agents as judges. Here DeepSeek judges, without knowing which system answered."""
import json, os, random, sys, time, urllib.request, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from neo4j import GraphDatabase
from openai import OpenAI
from contract_graphrag.chat.agent.agent import ask, build_agent, chat_model
from contract_graphrag.chat.agent.prompt import BASELINE_PROMPT, SYSTEM_PROMPT
from contract_graphrag.chat.agent.tools import ToolClients, build_baseline_tools, build_tools
from contract_graphrag.chat.config import get_chat_settings
from contract_graphrag.clients import embeddings_client
from contract_graphrag.config import get_settings
from contract_graphrag.evaluation.experiment import final_scores, run_question, subagent_items, summary
from contract_graphrag.evaluation.golden import OUT_PATH
from contract_graphrag.evaluation.scoring import score_answer
from contract_graphrag.http_client import open_http_client
from contract_graphrag.neo4j_db.config import get_neo4j_settings
from contract_graphrag.openarch.client import OpenArchClient
from contract_graphrag.openarch.config import get_openarch_settings
from contract_graphrag.openarch.vector_store import OpenArchVectorStore

NAMES = {"rag": "Plain search", "graphrag": "With graph"}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["reason", "correct"], "properties": {"reason": {"type": "string"}, "correct": {"type": "boolean"}}}
state = lambda: json.load(urllib.request.urlopen(os.environ["OPENAI_BASE_URL"].removesuffix("/v1")))


def answers(golden, agents, limits, out):
    systems = {}
    for name, agent in agents.items():
        file, before = out / f"{name}.json", state()
        done = {r["example"]["id"]: r for r in (json.loads(file.read_text()) if file.exists() else []) if not r["outputs"]["error"]}
        def one(q):
            if q["id"] in done: return done[q["id"]]
            t = time.time(); got = run_question(lambda x: ask(agent, x, str(uuid.uuid4()), limits), q["question"]); v = score_answer(q, got["answer"])
            print("." if got["answer"] else "x", end="", flush=True)
            return {"run_id": str(uuid.uuid4()), "seconds": round(time.time() - t, 1), "example": q, "outputs": got, "python": {"score": None if v.correct is None else int(v.correct), "comment": v.reason}}
        print(f"{NAMES[name]}: ", end="", flush=True)
        with ThreadPoolExecutor(3) as pool: rows = list(pool.map(one, golden))
        file.write_text(json.dumps(rows, indent=1, ensure_ascii=False)); print(f" ${state()['dollars'] - before['dollars']:.3f}"); systems[name] = rows
    return systems


def judge(rows, model):
    client, rules = OpenAI(timeout=900, max_retries=0), Path("docs/evaluation/judge-instructions.md").read_text().split("## Task 2")[0]
    items = [i for i in subagent_items(rows) if i["judge"] != "sources"]; random.Random(6).shuffle(items)
    def one(i):
        x = {k: i[k] for k in ("question", "golden_answer", "golden_contracts", "answer")}
        r = client.chat.completions.create(model=model, messages=[{"role": "system", "content": rules}, {"role": "user", "content": json.dumps(x, ensure_ascii=False)}], response_format={"type": "json_schema", "json_schema": {"name": "verdict", "schema": SCHEMA}})
        return {"run_id": i["run_id"], "sources": [], **json.loads(r.choices[0].message.content)}
    with ThreadPoolExecutor(4) as pool: return list(pool.map(one, items))


def report(systems, verdicts, out):
    scored = {n: final_scores(r, verdicts) for n, r in systems.items()}; t = {n: summary(s) for n, s in scored.items()}; s = state()
    gap = t["graphrag"]["cross"]["correct"] - t["rag"]["cross"]["correct"]; errors = sum(t[n]["all"]["errors"] for n in t)
    lines = [f"# Run {s['run']}: plain search against the graph, with DeepSeek", "", "| | One contract | Across contracts | All | No answer |", "|---|---|---|---|---|"]
    lines += [f"| {NAMES[n]} | {t[n]['single']['correct']} of 20 | **{t[n]['cross']['correct']} of 20** | {t[n]['all']['correct']} of 40 | {t[n]['all']['errors']} |" for n in ("rag", "graphrag")]
    lines += ["| Author, plain search | 19 of 20 | 4 of 20 | 23 of 40 | 0 |", "| Author, with graph | 17 of 20 | 9 of 20 | 26 of 40 | 0 |", "", f"The author's numbers are his first run, with gpt-5.4-mini. {len(verdicts)} answers were judged by DeepSeek, the rest by rules.", "",
        "**The rule set before the run:** the graph must beat plain search by at least 5 of the 20 questions across contracts.", ""]
    lines += [f"**No verdict yet:** {errors} questions got no answer. Start `./run.sh ask` again; only those are asked again." if errors > 2 else f"The difference is {gap:+d}, so: **{'go on' if gap >= 5 else 'stop building graphs for dealroom'}**."]
    lines += ["", f"Spent in all runs together: ${s['dollars']:.3f} by our own count."]
    for n in ("rag", "graphrag"):
        lines += ["", f"## {NAMES[n]}: every answer", ""]
        for x in scored[n]: lines += [f"- {'right' if x['correct'] else 'WRONG'}: **{x['question']}**", f"  - Gold: {x['golden']}", f"  - Answer: {' '.join(str(x['answer'] or x['error']).split())[:600]}", f"  - Why: {x['reason']}"]
    (out / "report.md").write_text("\n".join(lines) + "\n"); print("\n" + "\n".join(lines[: lines.index("## Plain search: every answer")])); print(f"All answers: {out / 'report.md'}")


def main():
    settings, limits, neo = get_settings(), get_chat_settings(), get_neo4j_settings(); golden = [json.loads(x) for x in OUT_PATH.read_text().splitlines()]
    out = Path(os.environ["RESULTS"]) / f"run{state()['run']}"; out.mkdir(parents=True, exist_ok=True)
    with open_http_client() as http, GraphDatabase.driver(neo.neo4j_uri, auth=(neo.neo4j_user, neo.neo4j_password.get_secret_value())) as driver:
        c = ToolClients(driver=driver, store=OpenArchVectorStore(OpenArchClient.from_settings(get_openarch_settings(), http)), openai_client=embeddings_client(settings, limits.agent_timeout_s, http), settings=settings)
        m = chat_model(settings, limits.agent_timeout_s, http)
        systems = answers(golden, {"rag": build_agent(build_baseline_tools(c), settings, model=m, system_prompt=BASELINE_PROMPT), "graphrag": build_agent(build_tools(c), settings, model=m, system_prompt=SYSTEM_PROMPT)}, limits, out)
    report(systems, judge([r for rows in systems.values() for r in rows], settings.llm_model), out)


if __name__ == "__main__": main()
