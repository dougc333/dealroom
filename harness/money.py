"""The spending limit. Before an agent starts, its share is set aside; afterwards the real cost takes its place.
If the computer stops in between, the share stays counted, so the total can only be too high, never too low."""
import json, threading
from pathlib import Path
try: import fcntl
except ImportError: fcntl = None

HERE = Path(__file__).resolve().parent; BOOK = HERE / "runs/spent.jsonl"; LOCK = threading.Lock()


class TooMuch(Exception): pass


def limit(): return float(json.loads((HERE / "config.json").read_text())["total_cap_usd"])


def lines():
    last = {}
    for l in BOOK.read_text().splitlines() if BOOK.exists() else []:
        try: r = json.loads(l); last[r["key"]] = r
        except (ValueError, KeyError): pass
    return last


def total(): return round(sum(r["usd"] for r in lines().values()), 6)


def write(key, usd, state, check=False):
    with LOCK:
        BOOK.parent.mkdir(parents=True, exist_ok=True)
        with BOOK.open("a") as f:
            if fcntl: fcntl.flock(f, fcntl.LOCK_EX)
            if check and total() + usd > limit() + 1e-9: raise TooMuch(f"${total():.2f} of ${limit():.2f} is spent or set aside, so ${usd:.2f} more isn't possible.")
            f.write(json.dumps({"key": key, "usd": round(usd, 6), "state": state}) + "\n")


def set_aside(key, usd): write(key, usd, "set aside", True)
def settle(key, usd): write(key, usd, "spent")
