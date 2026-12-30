# Paste this in a new cell at the end of fill_the_boxes.ipynb and run it. It adds two more rerankers and downloads the file again.
MORE_RERANKERS = ["cross-encoder/ms-marco-MiniLM-L6-v2", "Qwen/Qwen3-Reranker-4B"]
import gc, json, os, time, torch
from google.colab import files
from sentence_transformers import CrossEncoder

more = R.setdefault("more", {})
for name in MORE_RERANKERS:
    mine = more.setdefault(name, {}); jobs = [(q, [p for p in pool_of(q) if str(p) not in mine.get(q["id"], {})]) for q in QS]; jobs = [j for j in jobs if j[1]]
    if not jobs: print(name, "is already done"); continue
    print(name); model = None
    try:
        model = CrossEncoder(name, device="cuda", model_kwargs={"dtype": DTYPE}); size, i, start = 32, 0, time.time()
        while i < len(jobs):
            q, new = jobs[i]
            try: s = model.predict([(q["question"], "\n".join(text_of(p))[:3000]) for p in new], batch_size=size, show_progress_bar=False, activation_fn=torch.nn.Identity())
            except torch.cuda.OutOfMemoryError:
                torch.cuda.empty_cache()
                if size == 1: raise
                size //= 2; print("  less memory than hoped, batch size is now", size); continue
            s = [float(f"{float(x):.6g}") for x in s]
            if any(x != x for x in s): raise ValueError("The model returned scores that are not numbers.")
            mine.setdefault(q["id"], {}).update({str(p): x for p, x in zip(new, s)}); i += 1
            if i == 5 or i % 25 == 0 or i == len(jobs):
                print(f"  {i} of {len(jobs)} questions, about {(time.time() - start) / i * (len(jobs) - i) / 60:.0f} min left")
                json.dump(R, open("part.json", "w")); os.replace("part.json", OUT)   # saved as it goes
    except Exception as e: print("  FAILED:", type(e).__name__, str(e)[:300])
    del model; gc.collect(); torch.cuda.empty_cache()
files.download(OUT)
