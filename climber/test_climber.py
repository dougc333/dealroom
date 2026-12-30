"""python3 -m unittest climber/test_climber.py     free, a few seconds"""
import json, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np, search


def q(tb, doc, gold, ln=None):
    tb = np.array(tb, np.float32); z = np.zeros_like(tb); n = tb.shape[1]
    return {"tb": tb, "tt": z, "sb": tb, "st": z, "ab": z, "ld": z, "short": np.zeros(len(tb), bool), "note": np.zeros(n), "bg": np.zeros(n), "ln": np.array(ln or [1.] * n), "doc": np.array(doc), "pid": np.arange(n), "gold": np.array(gold, bool), "dfe": np.array([5., 50.]), "dfs": np.array([5., 50.])}


class T(unittest.TestCase):
    def test_more_words_first(self): self.assertEqual(search.place(q([[0, 1], [1, 1]], [1, 2], [0, 1]), 1000, search.NOW), 1)
    def test_length(self):
        x = q([[1, 1], [1, 1]], [1, 2], [0, 1], [.2, 5.]); self.assertEqual(search.place(x, 1000, search.NOW), 2)
        x = q([[1, 1], [1, 1]], [1, 2], [1, 0], [5., .2]); self.assertEqual(search.place(x, 1000, {**search.NOW, "b": 0}), 1)
    def test_cap(self):
        x = q([[3, 2, 1], [3, 2, 1]], [1, 1, 2], [0, 0, 1]); self.assertEqual(search.place(x, 1000, search.NOW), 3); self.assertEqual(search.place(x, 1000, {**search.NOW, "cap": 1}), 2)
    def test_no_right_passage(self): self.assertEqual(search.place(q([[1], [1]], [1], [0]), 1000, search.NOW), search.MISS)
    def test_guardrails(self):
        old = [[1] * 100, [99] * 100]
        self.assertEqual(search.guard(old, [[1] * 99 + [99], [1] * 100]), "room")                       # the first room drops by a point
        old = [[1] * 500 + [99] * 500]; self.assertEqual(search.guard(old, [[99] * 6 + [1] * 494 + [1] * 10 + [99] * 490]), "lost")   # 10 won, 6 lost
        self.assertEqual(search.guard(old, [[99] * 5 + [1] * 495 + [1] * 10 + [99] * 490]), "")
    def test_harness_reaches_the_maximum(self):
        got = search.round_trip(("media-recap", search.NOW)); self.assertEqual([p <= 10 for p in got], search.reachable("media-recap"))
    def test_groups(self):
        g = [json.loads(f.read_text(encoding="utf-8")) for f in search.DATA.glob("*.json")]; self.assertEqual(sorted(x["group"] for x in g), ["dev"] * 5 + ["test"] * 5); self.assertFalse(any("gaming" in x["room"] for x in g))
    def test_same_as_the_search_app(self):
        """Today's settings give what search_app measured with SQLite."""
        f = search.DATA.parent.parent / "search_app/rooms/media-recap.json"
        if not f.exists(): self.skipTest("search_app is not here")
        d = json.loads(f.read_text()); want = [bool(set(d["bm25"][x["id"]]["hits"][:10]) & set(x["passages"])) for x in d["questions"]]; self.assertEqual([p <= 10 for p in search.room_places(("media-recap", search.NOW))], want)


if __name__ == "__main__": unittest.main()
