# Ontology, small version

The plan is in [`../ontology.md`](../ontology.md). This folder has rule 1: *a contract that needs consent for this sale is on a consent list.*

| Who | Does what | Where |
|---|---|---|
| Agents (Colab) | read contracts, copy clauses, fill in one form per contract | `search_app/colab/ontology_colab.py` |
| Code | checks the quotes, stores the facts, applies the rule | `facts.py` (also inside the Colab script) |
| You | mark each answer right or wrong | the Colab app, http://127.0.0.1:8772 |

Start it in the Colab app: job **Contract forms**. The results are saved in `runs/ontology/media-recap/`:

- `facts.sqlite`: things, facts, links and results. Every fact has its file, and a quote where it comes from a clause.
- `forms.json`, `forms.md`: the forms
- `checks.json`: your marks

After you have marked the forms, apply the rule again. A contract with a wrong answer then goes to "ask a person":

```bash
python3 ontology/facts.py runs/ontology/media-recap
```

The script holds no known answers of the benchmark.
