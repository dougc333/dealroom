# An ontology for data room review

Version 1, December 28, 2026. A draft to edit. Nothing is built from it yet.

It says which kinds of things a data room is about, how they are connected, and which rules must hold. Agents read the files and fill in facts. Code applies the rules. It uses general deal knowledge only: no names, amounts or answers from any of our rooms. Please keep it that way, or it won't work for other deals.

## 1. Kinds of things

| Thing | Facts to record |
|---|---|
| **Party** (company or person) | name, other names, role in the deal |
| **Contract** | parties, start, end, still in force? |
| **Property** | address, owned, leased or licensed, still used? |
| **Equity right** (shares, options, units) | holder, number, date of the number, paid in shares or cash |
| **Money owed** | amount, to whom, what for, when due, paid? |
| **Claim** (lawsuit, demand, audit, inquiry) | who, against whom, about what, date, open or closed |
| **Asset** (brand, software, licence) | owner, limits on its use |
| **List** (a schedule of the merger agreement) | number, what must be on it, its entries, its date |

**For every fact:** the file and an exact quote. Code checks that the quote is in the file. "Not stated" is always allowed and is better than a guess.

## 2. Links

| Group | Link | From → to |
|---|---|---|
| Who | is party to | party → contract |
| | owns or controls | party → party, property or asset |
| | is claim against | claim → party |
| What | covers | contract → property or asset |
| | amends | contract → contract |
| | is about | claim → contract, property, asset or money owed |
| Effect of the sale | needs consent from | contract → party |
| | triggers payment to | contract or equity right → party |
| Money and lists | owes to | money owed → party |
| | is listed on | any thing → list |

## 3. Rules

| # | Rule | If it is broken |
|---|---|---|
| 1 | A contract that needs consent for this sale is on a consent list. | Consent missing from the list |
| 2 | A property in use is on the property list. | Property missing |
| 3 | An equity right that still exists is on the ownership list, even if it pays cash. | Equity right missing |
| 4 | An open claim or unpaid amount is on the matching list. | Claim or debt missing |
| 5 | The same fact has the same value in every file, for the same date. | Files disagree |

Before a rule reports a problem:

- The thing existed on the date of the list.
- The list is really meant for this kind of thing. Many lists cover only "material" items above an amount.
- No entry covers it under another name.
- If one fact is missing, the result is "unclear", not "problem".

## 4. The form for a contract

The most important form, because consents were missed most often.

1. Who are the parties?
2. Is it still in force? Until when?
3. Is there a clause about transfer or assignment? Quote it.
4. Does that clause, or another one, also mention a change of control, a merger or a sale of shares? Quote it.
5. What does the other side get: a right to consent, to be told, to end the contract, or to be paid?
6. Are there exceptions?
7. Does it amend another contract, or is it amended?

Questions 3 and 4 are separate on purpose. A clause that covers only transferring the contract may not apply when the whole company is sold. That depends on how the deal is built and which law applies, so it goes to a lawyer as "unclear".

## 5. Steps

1. **Read the lists.** Match each list to the rules it belongs to.
2. **Sort the files** by type: contract, lease, letter, tax paper, minutes and so on. The type decides which form is used.
3. **Fill in one form per file.** Long files are read in parts, and the parts are joined.
4. **Join the facts.** Combine different names of the same party. A later amendment replaces the old terms, and both stay visible.
5. **Apply the rules** with code.
6. **Check what the rules flag.** A second agent sees the quote and the list, but not the first agent's opinion.
7. **Give unclear cases to a person.**

The agents share one table of facts. They don't need to chat.

## 6. Test

| Step | What | Compare with |
|---|---|---|
| A | Rule 1 on about 10 contracts, every form checked by hand | the contracts themselves |
| B | Rule 1 on the 60 files | first L4 run: 2 of 13 consent problems found |
| C | All rules on the 60 files | first L4 run: 12 of 30 found, 103 findings confirmed |
| D | The gaming room | its answers, opened only at the end |

- Step A decides. If the forms are wrong, the rules can't work.
- **Stop** if the forms are still often wrong after two rounds of fixes.
- Count two things: problems found, and wrong alarms.
- Steps B and C are not a fair test: Claude has seen the answers of that room. Step D is.

## 7. Limits

- It finds only the kinds of problems it has a rule for.
- Judgment calls, such as whether an earnings adjustment is fair, still need an agent or a person.
- It helps only as far as the forms are filled in correctly.

## 8. What we already have

| Part | Where |
|---|---|
| 11 risk categories | `dealroom_harness/pipelines/deliverable_compiler.py` |
| 14 warning signs, and links between files that share a name or number | `dealroom_harness/pipelines/entity_graph.py` |
| 159 questions in 17 areas, a source for more rules | `dealroom_harness/checklists/deal.txt` |
| Reading the lists, and checking quotes and entries | `search_app/colab/swarm_colab.py` |

## 9. For you to decide

- Are these 8 kinds enough? Candidates for later: permits, insurance policies, employees, bank loans.
- Which rule should come after rule 1?
- Who checks the 10 forms in step A?
