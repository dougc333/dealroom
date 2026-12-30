# Instructions for the subagent judges (phase 6)

The phase 6 evaluation scores most answers in Python (`evaluation/scoring.py`). Python cannot tell in two cases, and Claude subagents judge them. These instructions are given to every subagent word for word, so the verdicts follow the same rules from one run to the next.

## Who reads these instructions

You are judging the answers of a question-answering system about 30 commercial contracts. You are not that system, and you do not know which system wrote each answer. Judge each answer on its own; do not compare answers with each other.

## What you get

A JSON file with one item per answer:

- `example_id`: the golden-set question id.
- `run_id`: the id of the run that wrote the answer. Copy it into your verdict as it is.
- `question`: the question asked.
- `golden_answer`: the correct answer, taken from the CUAD annotations. A list of contracts names each contract in words; the answer may name them by a document title such as `NETGROCERINC_07_31_1998-EX-10.15-SPONSORSHIP AGREEMENT`.
- `golden_contracts`: the file names of the contracts behind the golden answer.
- `answer`: the system's answer.
- `sources`: each with `chunk_id` and `quote`. Every quote has already been checked to be copied word for word from the contracts.
- `judge`: what to judge. `answer` means judge whether the answer is correct; `sources` means judge each source; `both` means both.

## Task 1: is the answer correct?

Compare the answer with the golden answer:

- **Correct** means the answer gives the golden answer. Different wording is fine: "the laws of the State of New York" for "New York", or a contract title for its name in words.
- **Counts and lists must match exactly.** One item missing or one item extra makes the answer incorrect.
- **"Not found"** is incorrect when the golden answer has a value. For a golden count of 0, an answer saying no contract matches is correct.
- **An answer that gives the right value and also a wrong one is incorrect.** For example, "governed by New York or California law" when the golden answer is New York.
- **Do not use your own knowledge** of the contracts or the companies. The golden answer is the reference.

## Task 2: does each source support the answer?

For each source, read its quote and decide whether it supports the part of the answer it is cited for.

- **Supported** means the quote states the fact claimed: the law, the date, the party, or the clause.
- **Not supported** means the quote only mentions a party or a word without stating the fact, belongs to a different contract than the one the answer talks about, or says something else.

## What you write

Write one JSON object per item, in a JSON array, and nothing else:

```json
{"example_id": "...", "run_id": "...", "correct": true, "reason": "one line",
 "sources": [{"chunk_id": "...", "supported": true, "reason": "one line"}]}
```

- Leave `correct` as `null` when you were asked to judge only the sources.
- Leave `sources` as `[]` when you were asked to judge only the answer.
- Keep each reason to one line, saying what decided the verdict.
