# A free reranker built on Google's Gemma. Paste into a new cell, run it, then run the cells of sections 3 and later again
from sentence_transformers import CrossEncoder as _CE
class GemmaReranker:
    """BAAI/bge-reranker-v2-gemma, free, built on Google's Gemma. It scores how likely the next word is Yes."""
    def __init__(self, name, device="cuda", **_):
        from transformers import AutoModelForCausalLM, AutoTokenizer
        self.tok = AutoTokenizer.from_pretrained(name, padding_side="left"); self.device = device
        self.m = AutoModelForCausalLM.from_pretrained(name, dtype=DTYPE).to(device).eval()
        ids = lambda t: self.tok(t, add_special_tokens=False)["input_ids"]
        self.ids, self.yes, self.nl = ids, ids("Yes")[0], ids("\n")
        self.ask = ids("Given a query A and a passage B, determine whether the passage contains an answer to the query by providing a prediction of either 'Yes' or 'No'.")
    def predict(self, pairs, batch_size=32, **_):
        rows = [[self.tok.bos_token_id] + self.ids("A: " + q)[:256] + self.nl + self.ids("B: " + p)[:1400] + self.nl + self.ask for q, p in pairs]
        order = sorted(range(len(rows)), key=lambda i: -len(rows[i])); out = [0.0] * len(rows)
        for a in range(0, len(order), batch_size):
            part = order[a:a + batch_size]; x = self.tok.pad({"input_ids": [rows[i] for i in part]}, return_tensors="pt").to(self.device)
            with torch.inference_mode(): s = self.m(**x, logits_to_keep=1).logits[:, -1, self.yes].float().tolist()
            for i, v in zip(part, s): out[i] = v
        return out

def CrossEncoder(name, **k): return GemmaReranker(name) if "reranker-v2-gemma" in name else _CE(name, **k)
MODELS = ["BAAI/bge-reranker-v2-gemma"]
