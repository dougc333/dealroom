"""Do the questions of a checklist lead to the passages that matter? Search only: no model, no cost.

    python3 dealroom_harness/checklists/test_reach.py [checklist.txt]

For each of the 370 points of media-recap whose passages are known: is one of them among the results of any question?
"random" opens the same number of passages without reading a question: the checklist is only worth something if it beats that."""

from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "search_app")]
import lab  # noqa: E402
import search  # noqa: E402

STOP = set("what how who why when where does did has have were was been and being which their there them they any own only more than rather because".split())


def questions(path: Path) -> list:
    return [x.strip() for x in path.read_text(encoding="utf-8").splitlines() if x.strip().endswith("?") and not x.startswith("#")]


def results(room, question: str, k: int) -> list:
    return room.look_up([w for w in search.tokens(question) if w not in STOP], k)


def one_per_file(pids: list, doc: dict, k: int) -> list:
    out, seen = [], set()
    for p in pids:
        if doc[p] not in seen:
            seen.add(doc[p])
            out.append(p)
            if len(out) == k:
                break
    return out


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("deal.txt")
    qs, room, marks = questions(path), search.Room(), lab.labels()
    doc = dict(room.db.execute("select id, doc from passages"))
    truth = [lab.truth(q, marks) for q in lab.QUESTIONS]
    truth_files = [{doc[p] for p in t} for t in truth]
    long = {q: results(room, q, 600) for q in qs}
    ids, rng, n = sorted(doc), random.Random(0), len(truth)
    print(f"{len(qs)} questions, {n} points, {len(ids):,} passages of about 250 tokens\n")
    print("| results per question | passages opened | tokens | point's passage found | random | files opened | point's file found | random |\n|---|---|---|---|---|---|---|---|")
    for wide in (False, True):
        for k in (8, 20, 50, 100):
            opened = set().union(*(one_per_file(r, doc, k) if wide else r[:k] for r in long.values()))
            files = {doc[p] for p in opened}
            hit = sum(bool(t & opened) for t in truth)
            chance = sum(sum(bool(t & s) for t in truth) for s in (set(rng.sample(ids, len(opened))) for _ in range(20))) / 20
            some = sorted(set(doc.values()))
            by_file = sum(sum(bool(t & s) for t in truth_files) for s in (set(rng.sample(some, len(files))) for _ in range(20))) / 20
            print(f"| {k}{', one per file' if wide else ''} | {len(opened):,} | {len(opened) * 250 / 1e6:.1f}M | {hit} ({hit / n:.0%}) | {chance / n:.0%} | {len(files):,} | {sum(bool(t & files) for t in truth_files) / n:.0%} | {by_file / n:.0%} |")


if __name__ == "__main__":
    main()
