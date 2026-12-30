"""The author's steps 6 and 7 (facts from every contract, then a check of every clause), several calls at a time instead of one.
Same functions and prompts as his extract.py and clause_check.py.    python ../build_graph.py [--only VITAMIN]"""
import argparse, json, sys, urllib.request, os
from concurrent.futures import ThreadPoolExecutor
from openai import OpenAI
from contract_graphrag.config import get_settings
from contract_graphrag.graph_model.schema import ContractGraph
from contract_graphrag.ingestion.extraction.build import preamble
from contract_graphrag.ingestion.extraction.clause_check import CHECKED_DIR, CHECKS_DIR, check_file
from contract_graphrag.ingestion.extraction.extract import CHUNKS_DIR, FACTS_DIR, REPORTS_DIR, extract_to_file, load_chunks
from contract_graphrag.ingestion.extraction.llm import ExtractionError, check_clause, extract_chunk, extract_header

p = argparse.ArgumentParser(); p.add_argument("--only", default=""); a = p.parse_args()
model, client = get_settings().llm_model, OpenAI(timeout=900, max_retries=0)
money = lambda: json.load(urllib.request.urlopen(os.environ["OPENAI_BASE_URL"].removesuffix("/v1")))["dollars"]
paths = [x for x in sorted(CHUNKS_DIR.glob("*.json")) if a.only.upper() in x.name.upper()] or sys.exit("No contracts found.")
for d in (FACTS_DIR, CHECKS_DIR, CHECKED_DIR): d.mkdir(parents=True, exist_ok=True)
begin, failed = money(), []
with ThreadPoolExecutor(8) as pool:
    for n, path in enumerate(paths, 1):
        name = f"{n}/{len(paths)} {path.stem[:60]}"
        try:
            # Ask everything in parallel first; the bridge saves the answers. The author's own function then finds them all there.
            chunks = load_chunks(path); pre = preamble(chunks)
            header = extract_header({"id": pre[0]["id"], "text": "\n\n".join(c["text"] for c in pre)}, client=client, model=model)
            list(pool.map(lambda c: extract_chunk(c, header.parties, client=client, model=model), chunks))
            graph, _ = extract_to_file(path, client, model=model, out_dir=FACTS_DIR, report_dir=REPORTS_DIR)
            text = {c["id"]: c["text"] for c in chunks}
            list(pool.map(lambda c: check_clause(c, text[c.chunk_id], client=client, model=model), graph.clauses))
            told = check_file(path.name, client=client, model=model)
            print(f"{name}: {len(chunks)} parts, {sum(v['fits'] for v in told)} of {len(told)} clauses kept, ${money():.3f}", flush=True)
        except ExtractionError as e:
            (CHECKED_DIR / path.name).unlink(missing_ok=True); failed.append(path.stem); print(f"{name}: FAILED, {str(e)[-300:]}", flush=True)
            if any(x in str(e) for x in ("The limit of", "says 401", "says 402", "says 403", "is not set")): break
print(f"This step cost ${money() - begin:.3f} by our own count. {len(failed)} failed.")
if failed: sys.exit("Start the same command again: only what is missing is paid for.")
