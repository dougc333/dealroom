#!/usr/bin/env python3
"""Export static JSON snapshots for climber/ui so it runs cleanly on Vercel without server.py."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import server  # noqa: E402

OUT = HERE / "ui" / "public" / "static"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()

    (OUT / "info.json").write_text(
        json.dumps(server.info(), ensure_ascii=False), encoding="utf-8"
    )

    rows = [server.read(f) for f in server.saved()[:30]]
    runs_list = [
        {
            "id": r["id"],
            "from": r["from"],
            "state": r["state"],
            "tried": len(r["steps"]),
            "knobs": len(r["knobs"]),
            "guard": r["guard"],
            "first": r["steps"][0]["score"],
            "score": max(s["score"] for s in r["steps"] if s["kept"]),
            "test": r["test"]
            and {
                k: {"top10": r["test"][k]["top10"], "top20": r["test"][k]["top20"]}
                for k in ("now", "best")
            },
        }
        for r in rows
        if r["steps"]
    ]
    (OUT / "runs.json").write_text(
        json.dumps(runs_list, ensure_ascii=False), encoding="utf-8"
    )

    for r in rows:
        payload = {**r, "since": 0, "busy": "", "problem": ""}
        (OUT / f"run_{r['id']}.json").write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )

    total_kb = sum(f.stat().st_size for f in OUT.glob("*.json")) / 1024
    print(f"Exported {len(rows)} climber runs + info.json to {OUT} ({total_kb:.1f} KB)")


if __name__ == "__main__":
    main()
