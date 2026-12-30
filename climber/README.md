# Hill climber

Finds better settings for the keyword search: change one setting, ask all dev questions again, keep it only if the score goes up and no guardrail says no. No model, no cost.

```bash
python3 climber/server.py        # needs numpy, then open http://127.0.0.1:8774
```

| | Rooms | Questions |
|---|---|---|
| Dev: the climb looks at these | media-recap, grocery, restaurant, sports, cybersecurity | 2,416 |
| Test: never used by the climb | aerospace, enterprise software, oil and gas, pharma, rail | 2,440 |
| Final test, used once on December 28, 2026 | gaming | 441 |

A fixed rule (a hash of the name) picked the groups.

## The four rules

1. **Fixed ruler.** Locked questions, an automatic score, and guardrails: no room may drop by more than half a point, and at most one question lost for every two won (first 10 results).
2. **Known maximum.** Before every climb, the right passages are pushed to the top and sent through the same code. The result must equal the maximum, or the climb doesn't start.
3. **Changes from misses.** 60 of the 658 misses were read. Four fixes came from that, each with its own setting ("from misses" on the page).
4. **Strict gate.** Same questions every time. Not better, or refused by a guardrail: it goes back.

## Result, December 28, 2026

Right passage in the first 10. The test rooms had been scored before, so gaming is the fairest column:

| | Dev | Test | **Gaming, once** | Gaming: won / lost |
|---|---|---|---|---|
| Today's settings | 68.8% | 68.2% | **68.3%** | |
| Climb without guardrails | 75.1% | 75.4% | **72.1%** | 34 / 17 |
| Climb with guardrails | 72.5% | 71.4% | **69.4%** | 14 / 9 |
| With guardrails and the fixes from misses | 73.8% | 72.5% | **71.4%** | 22 / 8 |

| Fix from reading misses, tried alone | Points (dev, first 10) | Gate |
|---|---|---|
| Keep short words such as UK, EU, IP, 10 | +0.8 | kept |
| Mark down passages that only describe columns | +0.4 | kept |
| Abbreviations: MFH also finds Marchetti Family Holdings | +0.1 | refused |
| Count the words at the start of a file for all its passages | +0.1 or worse | refused |

## The ruler undercounts

For 156 of 658 dev misses, a passage in the first 10 holds every figure and date of the known answer, but isn't marked as right. Of 14 read by Claude, about two thirds do answer the question. The labels were not changed.

## Good to know

- **Climb score:** the average of "right passage in the first 5, 10 and 20". **Maximum:** the share of questions with a right passage among the ~3,000 passages per question that share words with it.
- Choose settings by the dev rooms only. Looking at the test rooms often, and choosing by them, makes the test unfair.
- The search app doesn't use the new settings yet.
- The right passages were found by matching words of the known answers, so they favor keyword search a little.
- Every climb is saved in `runs/`. `make_data.py` makes `data/` again. `python3 -m unittest climber/test_climber.py` runs the tests.
- After a change in `ui/`: `cd climber/ui && npm install && npm run build`
