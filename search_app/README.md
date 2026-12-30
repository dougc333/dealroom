# Data room search

Each dot is one of 370 questions with a known answer. The model boxes switch on one by one, from saved results.

**BM25 + models**

![Each dot is a question going through BM25. Switching on the models moves more of them to the model.](media/bm25-models.gif)

**Beam search + models**

![Each dot is a question going through beam search. Switching on the models moves more of them to the model.](media/beam-models.gif)

**MCTS + models**

![Each dot is a question going through MCTS. Switching on the models moves more of them to the model.](media/mcts-models.gif)

Three pages about searching the 2,600 files of `media-recap`:

- **How BM25 works** (`/bm25`): type words and see every score add up, one search or a trail of searches.
- **Watch one search** (`/`): greedy, beam search and MCTS, step by step.
- **BM25, Beam search and MCTS + models** (`/bm25-models`, `/beam-models`, `/mcts-models`): animations with one dot per question and model boxes you can switch on and off. `colab/fill_the_boxes.ipynb` makes the results once; they are kept in `saved/` and `mix.py` puts every mix together from them. `lost.py` works out why a passage was missed, and `walks.py` makes the tree searches in `walks.json`. The live models are off here: a click only reads saved results.
- **FineTuning** (`/benchmarks`): the embedding and reranker results side by side, whether fine-tuning is worth it, and how it differs from the two trainings in geha.
- **Excel tools** (`/excel`): before and after adding the 5 Excel tools of `tools/xlsx_tools.py`, with BM25 only. `excel.py` measures what is within reach, `colab/excel_experiment.ipynb` makes the answers.
- **Compare search systems** (`/compare`): the same 370 questions with known answers for every system and model. Is the right passage in the top 10, or only in the top 100? Did a change make a difference?

The BM25 index is `dealroom_data/search_demo/media-recap.db`.

```bash
python3 search_app/server.py        # then open http://127.0.0.1:8771
```

- **Rules only** is free and needs no key.
- **Fireworks AI** reads each opened passage, rates it, picks what to look up next and writes a short answer with sources. A run stops at the amount you set. Replies are kept in `cache/`, so repeating a question is free.

The key goes in `search_app/.env` as `FIREWORKS_API_KEY=...`. That file is never committed. Don't put this name in the main `.env`: the older harness would then send the Fireworks key to whatever `DEALROOM_BASE_URL` points to.

| File | What it does |
|---|---|
| `server.py` | The site and its API. Only this computer can open it |
| `search.py` | Plain search, greedy, beam search and MCTS |
| `guide.py` | Everything that talks to Fireworks: prompts, prices, spending cap |
| `explain.py` | The sums behind the BM25 page. Run it to check them against SQLite |
| `lab.py`, `questions.json` | The comparison: systems, scoring, question set. Run it to redo all free systems |
| `meaning.py` | The semantic index: one row of numbers per passage from an embedding model. Costs money once; needs numpy |
| `stem.py` | A second BM25 index that joins word forms |
| `runs/` | Every run of 'Watch one search'. `<run>.json` holds the results, `<run>.calls.jsonl` every prompt and reply. `lab_runs/` does the same for the comparisons |
| `labels.jsonl` | Your marks of right and wrong. They win over the automatic matching |
| `build.py` | Makes the index again, if it is missing |
| `benchmark.py` | Makes the trajectories behind the results table (free, about 2 minutes), saved in `benchmark/` |
| `evidence.py`, `evidence.json` | Grading only: which passages hold answer-key facts. Never given to a search |
| `ui/` | The React site. After a change: `cd search_app/ui && npm install && npm run build` |

Choose the model on the page. To add one, put it with its price in `PRICES` in `guide.py`.

## Compare Hugging Face rerankers on Colab

The Compare page has the steps. `colab/compare_rerankers.ipynb` reranks BM25's first 100 passages for all 370 questions with each model and saves `reranker_results.json`. Load that file on the Compare page. The scores are worked out there, not taken from the file.
