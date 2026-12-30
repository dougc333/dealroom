"""The golden set: questions with known answers, built from CUAD (spec 8.3).

What: reads the CUAD annotations (master_clauses.csv) of the 30 subset
contracts and writes questions in two groups. "single" questions ask about
one named contract (its law, a date, its parties, whether it has a clause);
"cross" questions need several contracts (how many are governed by a law,
which contracts a company signed, which parties share a clause).

Why: the answers come from CUAD, written by lawyers, never from our graph,
so the graph is not graded against itself. Answers are computed, not typed,
so counts and lists are exact. Run it with:

    uv run python -m contract_graphrag.evaluation.golden
"""

import csv
import json
import random
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from contract_graphrag.evaluation.cuad_truth import truth_for
from contract_graphrag.graph_model.schema import CLAUSE_CATEGORIES
from contract_graphrag.ingestion.subset import _matches

CSV_PATH = Path("data/raw/CUAD_v1/master_clauses.csv")
OUT_PATH = Path("docs/evaluation/golden-set.jsonl")
PER_GROUP = 20
SEED = 6
# A list of more names than this is luck to get exactly right, for any system.
MAX_LIST_PARTIES = 8

# How each contract is named in a question, by its lower-case file name
# without extension. Written by hand: CUAD's own titles repeat ("SPONSORSHIP
# AGREEMENT" four times), and names taken from our graph would be the system
# under test naming its own questions.
CONTRACT_NAMES: dict[str, str] = {
    "bravateksolutionsinc_20170418_8-k_ex-10.1_10205739_ex-10.1_reseller agreement": "the reseller agreement between Bravatek Solutions and i3 Integrative Creative Solutions",
    "impressecorp_20000322_s-1a_ex-10.11_5199234_ex-10.11_co-branding agreement": "the co-branding agreement between VerticalNet and Impresse",
    "invendacorp_20000828_s-1a_ex-10.2_2588206_ex-10.2_co-branding agreement": "the co-branding agreement between At Home and e-centives",
    "leadersonlineinc_20000427_s-1a_ex-10.8_4991089_ex-10.8_co-branding agreement": "the co-branding agreement between VerticalNet and LeadersOnline",
    "neoformainc_19991202_s-1a_ex-10.26_5224521_ex-10.26_co-branding agreement": "the co-branding agreement between VerticalNet and Neoforma.com",
    "paperexchangecominc_20000322_s-1a_ex-10.4_5202103_ex-10.4_co-branding agreement": "the co-branding agreement between VerticalNet and PaperExchange.com",
    "chinarealestateinformationcorp_20090929_f-1_ex-10.32_4771615_ex-10.32_content license agreement": "the domain name and content license agreement between Beijing SINA and Beijing Yisheng Leju "
    "filed by China Real Estate Information Corp",
    "lejuholdingsltd_20140121_drs (on f-1)_ex-10.26_8473102_ex-10.26_content license agreement1": "the domain name and content license agreement between Beijing SINA and Beijing Yisheng Leju "
    "filed by Leju Holdings",
    "lejuholdingsltd_20140121_drs (on f-1)_ex-10.26_8473102_ex-10.26_content license agreement2": "the mutual termination agreement between Beijing SINA and Shanghai SINA Leju",
    "bellringbrandsinc_20190920_s-1_ex-10.12_11817081_ex-10.12_manufacturing agreement1": "the manufacturing agreement between Premier Nutrition and Stremick's Heritage Foods",
    "bellringbrandsinc_20190920_s-1_ex-10.12_11817081_ex-10.12_manufacturing agreement2": "amendment no. 1 to the manufacturing agreement between Premier Nutrition and Stremick's Heritage Foods",
    "bellringbrandsinc_20190920_s-1_ex-10.12_11817081_ex-10.12_manufacturing agreement3": "amendment no. 2 to the manufacturing agreement between Premier Nutrition and Stremick's Heritage Foods",
    "bellringbrandsinc_20190920_s-1_ex-10.12_11817081_ex-10.12_manufacturing agreement4": "amendment no. 3 to the manufacturing agreement between Premier Nutrition and Stremick's Heritage Foods",
    "gsvinc_05_15_1998-ex-10-sponsorship agreement": "the sponsorship agreement between Excite and CyberShop",
    "n2kinc_10_16_1997-ex-10.16-sponsorship agreement": "the sponsorship agreement between Excite and N2K",
    "vitaminshoppecominc_09_13_1999-ex-10.26-sponsorship agreement": "the sponsorship agreement between Excite and Vitamin Shoppe",
    "netgrocerinc_07_31_1998-ex-10.15-sponsorship agreement": "the sponsorship agreement between Excite and NetGrocer",
    "cardlyticsinc_20180112_s-1_ex-10.16_11002987_ex-10.16_maintenance agreement1": "the software license, customization and maintenance agreement between Bank of America and Cardlytics",
    "cardlyticsinc_20180112_s-1_ex-10.16_11002987_ex-10.16_maintenance agreement2": "the customization schedule to the Bank of America and Cardlytics software license agreement",
    "cardlyticsinc_20180112_s-1_ex-10.16_11002987_ex-10.16_maintenance agreement3": "the schedule dated March 2011 to the Bank of America and Cardlytics software license agreement",
    "cardlyticsinc_20180112_s-1_ex-10.16_11002987_ex-10.16_maintenance agreement4": "the product license schedule to the Bank of America and Cardlytics software license agreement",
    "sibannac,inc_12_04_2017-ex-2.1-strategic alliance agreement": "the strategic alliance agreement between Bravatek Solutions and Sibannac",
    "intelligenthighwaysolutions,inc_01_18_2018-ex-10.1-strategic alliance agreement": "the strategic alliance agreement between Bravatek Solutions and Fazync",
    "federatedgovernmentincomesecuritiesinc_04_28_2020-ex-99.serv agree-services agreement": "the services agreement between Federated Investment Management and Federated Advisory Services",
    "federatedgovernmentincomesecuritiesinc_04_28_2020-ex-99.serv agree-services agreement_amendment": "the first amendment to the services agreement between Federated Investment Management "
    "and Federated Advisory Services",
    "federatedgovernmentincomesecuritiesinc_04_28_2020-ex-99.serv agree-services agreement_secondamendment": "the second amendment to the services agreement between Federated Investment Management "
    "and Federated Advisory Services",
    "federatedgovernmentincomesecuritiesinc_04_28_2020-ex-99.serv agree-services agreement_powerof": "the limited power of attorney between Federated Investment Management and Federated Advisory Services",
    "lejuholdingsltd_03_12_2014-ex-10.34-internet channel cooperation agreement": "the internet channel cooperation agreement between Baidu and Beijing Yisheng Leju",
    "verticalnetinc_04_01_2002-ex-10.19-maintenance and support agreement": "the maintenance and support agreement between VerticalNet and Converge",
    "bellringbrands,inc_02_07_2020-ex-10.18-master supply agreement": "the master supply agreement between Premier Nutrition and Fonterra",
}

# Readable names for CUAD's party keys (cuad_truth.party_key). A key that is
# not here is a role or a mix of names ("supplier", "heritage and premier"):
# a question that would have to list it is not made.
PARTY_NAMES: dict[str, str] = {
    "at home": "At Home",
    "bank of america n a": "Bank of America",
    "beijing baidu netcom science and technology": "Beijing Baidu Netcom Science and Technology",
    "beijing sina internet information service": "Beijing SINA Internet Information Service",
    "beijing yisheng leju information services": "Beijing Yisheng Leju Information Services",
    "bravatek solutions": "Bravatek Solutions",
    "cardlytics": "Cardlytics",
    "china online housing hong kong": "China Online Housing (Hong Kong)",
    "converge": "Converge",
    "cybershop": "CyberShop",
    "e centives": "e-centives",
    "excite": "Excite",
    "fazync": "Fazync",
    "federated advisory services": "Federated Advisory Services",
    "federated investment management": "Federated Investment Management",
    "fonterra usa": "Fonterra (USA)",
    "i3 integrative creative solutions": "i3 Integrative Creative Solutions",
    "impresse": "Impresse",
    "leadersonline": "LeadersOnline",
    "n2k": "N2K",
    "neoforma com": "Neoforma.com",
    "netgrocer": "NetGrocer",
    "paperexchange com": "PaperExchange.com",
    "premier nutrition": "Premier Nutrition",
    "shanghai sina leju information technology": "Shanghai SINA Leju Information Technology",
    "sibannac": "Sibannac",
    "stremicks heritage foods": "Stremick's Heritage Foods",
    "vertical enterprises llc formerly known as tradeum inc which d b a verticalnet solutions": "Vertical Enterprises (VerticalNet Solutions)",
    "verticalnet": "VerticalNet",
    "vitamin shoppe industries": "Vitamin Shoppe Industries",
}

# "list" holds company names, which Python can match; "contracts" holds our
# contract names, which the agent cites by document title: those answers are
# judged by the subagents.
# Questions dropped after the hand check against the contract text (plan,
# Task 1 Review), with the reason. The selection skips them.
EXCLUDED: dict[str, str] = {
    "expiration_date:lejuholdingsltd_03_12_2014-ex-10.34-internet channel cooperation agreement": "CUAD's 2014-08-01 is computed from an expected launch date (four years from "
    "'expected to be uploaded on August 1, 2010'); the last phase ends July 31, 2014. "
    "No single date is written in the contract.",
}

AnswerKind = Literal["law", "date", "yes_no", "list", "contracts", "count"]


@dataclass(frozen=True)
class Question:
    """One golden question. `contracts` are the file keys behind the answer."""

    id: str
    group: Literal["single", "cross"]
    type: str
    question: str
    answer: str | int | list[str]
    answer_kind: AnswerKind
    contracts: list[str]


def contract_key(filename: str) -> str:
    """'NETGROCERINC_...AGREEMENT.PDF' -> 'netgrocerinc_...agreement'."""
    return filename.rsplit(".", 1)[0].lower()


def _possessive(name: str) -> str:
    """ "Excite's", but "Federated Advisory Services'"."""
    return f"{name}'" if name.endswith("s") else f"{name}'s"


def _a(word: str) -> str:
    """'an Exclusivity', 'a Non-Compete'."""
    return f"{'an' if word[0].lower() in 'aeiou' else 'a'} {word}"


def single_questions(row: dict[str, str]) -> list[Question]:
    """The questions about one contract that CUAD answers.

    A field CUAD leaves empty makes no question; a party list with a name
    that is not a company (PARTY_NAMES) makes no parties question.
    """
    key = contract_key(row["Filename"])
    name = CONTRACT_NAMES[key]  # KeyError: a contract outside the subset
    truth = truth_for(row)
    questions = []

    def add(type_: str, text: str, answer, kind: AnswerKind, suffix: str = "") -> None:
        id_ = f"{type_}:{key}" + (f":{suffix}" if suffix else "")
        questions.append(Question(id_, "single", type_, text, answer, kind, [key]))

    if truth["governing_law"]:
        add("governing_law", f"What law governs {name}?", min(truth["governing_law"]), "law")
    texts = {
        "agreement_date": f"What is the agreement date of {name}?",
        "effective_date": f"What is the effective date of {name}?",
        "expiration_date": f"When does {name} expire?",
    }
    for field, text in texts.items():
        if truth[field]:
            add(field, text, min(truth[field]), "date")
    if truth["parties"] and truth["parties"] <= PARTY_NAMES.keys():
        parties = sorted(PARTY_NAMES[p] for p in truth["parties"])
        add("parties", f"Who are the parties to {name}?", parties, "list")
    for category in CLAUSE_CATEGORIES:
        answer = "yes" if category in truth["clauses"] else "no"
        add("has_clause", f"Does {name} have {_a(category)} clause?", answer, "yes_no", category)
    return questions


def cross_questions(rows: list[dict[str, str]]) -> list[Question]:
    """The questions that need several contracts, aggregated from CUAD."""
    truths = {contract_key(r["Filename"]): truth_for(r) for r in rows}
    questions = []

    # Laws: how many contracts each one governs.
    by_law = defaultdict(list)
    for key, truth in truths.items():
        for law in truth["governing_law"]:
            by_law[law].append(key)
    for law, keys in sorted(by_law.items()):
        questions.append(
            Question(
                f"count_by_law:{law}",
                "cross",
                "count_by_law",
                f"How many contracts are governed by the laws of {law}?",
                len(keys),
                "count",
                sorted(keys),
            )
        )

    # Companies in two contracts or more: their contracts, and per clause how many have it.
    by_party = defaultdict(list)
    for key, truth in truths.items():
        for party in truth["parties"]:
            by_party[party].append(key)
    for party, keys in sorted(by_party.items()):
        if party not in PARTY_NAMES or len(keys) < 2:
            continue
        display = PARTY_NAMES[party]
        questions.append(
            Question(
                f"contracts_of_party:{party}",
                "cross",
                "contracts_of_party",
                f"Which contracts is {display} a party to?",
                sorted(CONTRACT_NAMES[k] for k in keys),
                "contracts",
                sorted(keys),
            )
        )
        for category in CLAUSE_CATEGORIES:
            with_clause = sorted(k for k in keys if category in truths[k]["clauses"])
            questions.append(
                Question(
                    f"count_party_clause:{party}:{category}",
                    "cross",
                    "count_party_clause",
                    f"How many of {_possessive(display)} contracts have {_a(category)} clause?",
                    len(with_clause),
                    "count",
                    with_clause,
                )
            )

    # Clauses: every party of the contracts that have one. A clause no
    # contract has gives no question, and neither does a list with a noisy name.
    for category in CLAUSE_CATEGORIES:
        keys = sorted(k for k, t in truths.items() if category in t["clauses"])
        parties = set().union(*(truths[k]["parties"] for k in keys)) if keys else set()
        if not keys or not parties <= PARTY_NAMES.keys() or len(parties) > MAX_LIST_PARTIES:
            continue
        questions.append(
            Question(
                f"parties_with_clause:{category}",
                "cross",
                "parties_with_clause",
                f"Which parties are in a contract with {_a(category)} clause?",
                sorted(PARTY_NAMES[p] for p in parties),
                "list",
                keys,
            )
        )
    return questions


def _mixed(questions: list[Question]) -> list[Question]:
    """Alternate yes and no, or non-zero and zero, so a few picks hold both.

    Most clauses are absent from most contracts: without this, the picks
    would be mostly "no" and 0, which test little besides "not found".
    """
    yes = [q for q in questions if q.answer not in ("no", 0)]
    no = [q for q in questions if q.answer in ("no", 0)]
    mixed = []
    for i in range(max(len(yes), len(no))):
        mixed += yes[i : i + 1] + no[i : i + 1]
    return mixed


def select(questions: list[Question], per_group: int = PER_GROUP, seed: int = SEED) -> list[Question]:
    """Pick per_group questions per group: every type in turn, shuffled by seed.

    Taking the types in turn keeps a type with hundreds of candidates (one
    per clause category) from filling the group.
    """
    rng = random.Random(seed)
    chosen = []
    for group in ("single", "cross"):
        by_type = defaultdict(list)
        for q in questions:
            if q.group == group and q.id not in EXCLUDED:
                by_type[q.type].append(q)
        queues = []
        for type_ in sorted(by_type):
            pool = by_type[type_][:]
            rng.shuffle(pool)
            if pool[0].answer_kind in ("yes_no", "count"):
                pool = _mixed(pool)
            queues.append(pool)
        picked = []
        while len(picked) < per_group and any(queues):
            for queue in queues:
                if queue and len(picked) < per_group:
                    picked.append(queue.pop(0))
        chosen += picked
    return chosen


def write_jsonl(questions: list[Question], path: Path) -> None:
    """One question per line, as JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as handle:
        for q in questions:
            handle.write(json.dumps(asdict(q), ensure_ascii=False) + "\n")


def subset_rows(csv_path: Path = CSV_PATH) -> list[dict[str, str]]:
    """The CUAD rows of the 30 subset contracts."""
    with csv_path.open(encoding="utf-8-sig", newline="") as handle:
        return [row for row in csv.DictReader(handle) if _matches(row)]


def main() -> None:
    rows = subset_rows()
    candidates = [q for r in rows for q in single_questions(r)] + cross_questions(rows)
    chosen = select(candidates)
    write_jsonl(chosen, OUT_PATH)
    counts = defaultdict(int)
    for q in chosen:
        counts[(q.group, q.type)] += 1
    print(f"{len(candidates)} candidate questions, {len(chosen)} written to {OUT_PATH}")
    for (group, type_), n in sorted(counts.items()):
        print(f"  {group:6} {type_:20} {n}")


if __name__ == "__main__":
    main()
