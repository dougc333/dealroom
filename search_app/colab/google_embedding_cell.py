# Google's free embedding model. Paste into a new cell, run it, then run the cells of sections 3 and later again
from sentence_transformers import SentenceTransformer as _ST
class GemmaEmbedding:
    """google/embeddinggemma-2, free. It wants its own wording around texts, and never 16-bit float16."""
    def __init__(self, name, device="cuda", **_):
        kind = torch.bfloat16 if torch.cuda.is_bf16_supported(including_emulation=False) else torch.float32
        try: self.m = _ST(name, device=device, model_kwargs={"dtype": kind}, config_kwargs={"vision_config": None, "audio_config": None})   # text only
        except Exception: self.m = _ST(name, device=device, model_kwargs={"dtype": kind})
        self.max_seq_length = self.m.max_seq_length
    def encode_query(self, texts, **k): return self.m.encode([f"task: search result | query: {t}" for t in texts], prompt="", **k)
    def encode_document(self, texts, **k): return self.m.encode(["title: {} | text: {}".format(*(t.split("\n", 1) + [""])[:2]) for t in texts], prompt="", **k)

def SentenceTransformer(name, **k): return GemmaEmbedding(name) if "embeddinggemma-2" in name else _ST(name, **k)
MODELS = ["Qwen/Qwen3-Embedding-0.6B", "nvidia/Nemotron-3-Embed-1B-BF16", "google/embeddinggemma-2", "Qwen/Qwen3-Embedding-4B"]
