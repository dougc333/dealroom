# Phase 6: does the graph help?

Spec 8.3, measurements 2 and 3. The same 40 questions go to two agents that differ only in their tools:

- **Plain RAG:** `search_chunks` only, a hybrid search over the contract text.
- **GraphRAG:** the four tools, so it can also filter and walk the graph of facts extracted in phases 2 and 3.

Everything else is the same: the model (`gpt-5.4-mini`, temperature 0), the limits (12 graph steps, 60 s), the answer shape, the rules for citing, and the source check that drops a quote not copied word for word from a tool result.

## How it was measured

- **The questions** are in [golden-set.jsonl](golden-set.jsonl): 20 single-passage questions, whose answer is written in one passage of one contract, and 20 cross-document questions, whose answer needs several contracts. Their answers come from the CUAD annotations, never from our graph, and were computed by a script (`evaluation/golden.py`). Ten answers were checked by hand against the contract text, and one ambiguous question was dropped.
- **Correct answers** are scored in Python where the answer is a law, a date, yes/no, a count or a list of companies (`evaluation/scoring.py`). A count or a list is correct only on an exact match. The rest, mostly lists of contracts and answers Python cannot read with certainty, are judged by Claude subagents following [judge-instructions.md](judge-instructions.md). The subagents do not know which system wrote an answer.
- **Sources supported** is measurement 3: for every source kept by the source check, a subagent judges whether the quote states what the answer cites it for. The column is the mean share per answer.
- **Tokens, cost and latency** come from LangSmith, where each run is an experiment on the dataset `contract-graphrag-golden`.
- **Run 1 is the honest score.** It ran before any change made because of these questions, and it is kept as it is. Fixes are measured as run 2, next to it.

<!-- run1:start -->
## Run 1: before any fix

| System | Single-passage | Cross-document | All | Sources supported | Sources dropped | Errors | Tokens | Cost | Median latency |
|---|---|---|---|---|---|---|---|---|---|
| Plain RAG | 19 of 20 | 4 of 20 | 23 of 40 | 75% | 16 | 0 | 474,592 | US$ 0.33 | 3.8 s |
| GraphRAG | 17 of 20 | 9 of 20 | 26 of 40 | 83% | 4 | 0 | 211,335 | US$ 0.09 | 2.5 s |

Experiments in LangSmith (dataset `contract-graphrag-golden`): `rag-gpt-5.4-mini-b140f32-e2cb4294`, `graphrag-gpt-5.4-mini-b140f32-606754a0`.

### Plain RAG: 17 wrong answers

- **When does the co-branding agreement between VerticalNet and LeadersOnline expire?** (single)
  - Expected: 2001-06-15
  - Answer: The co-branding agreement does not state a fixed expiration date in the passages found. It says LeadersOnline may extend the initial term for an additional 12 months, and to do so it must give notice no later than 90 days before the initial term expires.
  - Scored: says not found; the answer is 2001-06-15
  - Cause: **retrieval**. The passages found mention the renewal notice but not the end of the initial term.
- **Which contracts is Federated Investment Management a party to?** (cross)
  - Expected: the first amendment to the services agreement between Federated Investment Management and Federated Advisory Services; the limited power of attorney between Federated Investment Management and Federated Advisory Services; the second amendment to the services agreement between Federated Investment Management and Federated Advisory Services; the services agreement between Federated Investment Management and Federated Advisory Services
  - Answer: Federated Investment Management Company is a party to at least two contracts in the documents found: an Amendment to Services Agreement with Federated Advisory Services Company, and a Limited Power of Attorney involving Federated Advisory Services Company.
  - Scored: Answer names 2 contracts ('at least two'); golden has 4 (misses the services agreement and the second amendment).
  - Cause: **retrieval**. Found 2 of the 4 documents ('at least two').
- **How many of Excite's contracts have a Revenue/Profit Sharing clause?** (cross)
  - Expected: 2
  - Answer: Excite's contracts with a Revenue/Profit Sharing clause: 4 contracts.
  - Scored: counts [4], not 2
  - Cause: **retrieval**. Counted 4 from passages that mention payments, without a way to tell which are revenue sharing in which contract.
- **Which parties are in a contract with a Warranty Duration clause?** (cross)
  - Expected: Bank of America; Cardlytics; Converge; Vertical Enterprises (VerticalNet Solutions); VerticalNet
  - Answer: The contracts with a Warranty Duration clause identify these parties: Bank of America and Supplier; Licensee and Licensor; Excite and Sponsor; and VerticalNet and Neoforma.
  - Scored: missing Cardlytics, Converge, Vertical Enterprises (VerticalNet Solutions); extra Excite
  - Cause: **retrieval**. Listed the defined terms of the passages found ('Licensee and Licensor', 'Excite and Sponsor') instead of the parties.
- **Which contracts is Bank of America a party to?** (cross)
  - Expected: the customization schedule to the Bank of America and Cardlytics software license agreement; the product license schedule to the Bank of America and Cardlytics software license agreement; the schedule dated March 2011 to the Bank of America and Cardlytics software license agreement; the software license, customization and maintenance agreement between Bank of America and Cardlytics
  - Answer: Bank of America is a party to the contract with Cardlytics, Inc. in the agreement titled "Software License, Customization and Maintenance Agreement."
  - Scored: Names only one of the four golden contracts; the three schedules are missing.
  - Cause: **retrieval**. Found the main agreement only; the three schedules are separate documents.
- **How many contracts are governed by the laws of North Carolina?** (cross)
  - Expected: 1
  - Answer: 2 contracts are governed by the laws of North Carolina.
  - Scored: counts [2], not 1
  - Cause: **retrieval**. Ten searches; counted 2 contracts where CUAD marks 1.
- **How many of Federated Advisory Services' contracts have an Insurance clause?** (cross)
  - Expected: 0
  - Answer: 1 contract has an Insurance clause.
  - Scored: counts [1], not 0
  - Cause: **retrieval**. Counted a passage that is not an insurance clause.
- **Which parties are in a contract with an Irrevocable Or Perpetual License clause?** (cross)
  - Expected: Bank of America; Cardlytics; Converge; Vertical Enterprises (VerticalNet Solutions); VerticalNet
  - Answer: Found in these contracts: Bank of America and Supplier; Converge and Vert; Converge and VNE.
  - Scored: missing Cardlytics, Vertical Enterprises (VerticalNet Solutions), VerticalNet
  - Cause: **retrieval**. Found 2 of the 3 contracts and named parties by their defined terms ('Supplier', 'VNE').
- **Which contracts is Excite a party to?** (cross)
  - Expected: the sponsorship agreement between Excite and CyberShop; the sponsorship agreement between Excite and N2K; the sponsorship agreement between Excite and NetGrocer; the sponsorship agreement between Excite and Vitamin Shoppe
  - Answer: Excite is a party to at least four contracts in the retrieved passages: a Sponsorship Agreement with N2K Inc.; a Sponsorship Agreement with CyberShop; a Sponsorship Agreement with NetGrocer, Inc.; and an E-CENTIVES - EXCITE@HOME CO-BRANDING AGREEMENT with e-centives, Inc.
  - Scored: Misses the Vitamin Shoppe agreement and adds an extra e-centives co-branding agreement.
  - Cause: **retrieval**. Missed the Vitamin Shoppe agreement and added the e-centives co-branding agreement, whose title mentions Excite@Home.
- **How many contracts are governed by the laws of Pennsylvania?** (cross)
  - Expected: 8
  - Answer: 6 contracts are governed by the laws of Pennsylvania.
  - Scored: counts [6], not 8
  - Cause: **retrieval**. Found 6 of the 8 contracts.
- **How many of Cardlytics' contracts have an Affiliate License-Licensee clause?** (cross)
  - Expected: 1
  - Answer: 2 Cardlytics contracts have an Affiliate License-Licensee clause.
  - Scored: counts [2], not 1
  - Cause: **retrieval**. Counted 2 from passages about affiliates; CUAD marks 1.
- **Which parties are in a contract with a No-Solicit Of Customers clause?** (cross)
  - Expected: At Home; e-centives
  - Answer: The contracts with a No-Solicit Of Customers clause are between these parties: Excite and Client; and the parties in the reseller agreement are not a No-Solicit Of Customers clause, but a customer-solicitation restriction involving Company and Reseller.
  - Scored: missing At Home, e-centives; extra Excite
  - Cause: **retrieval**. Found a CyberShop passage, missed the e-centives agreement.
- **How many of Premier Nutrition's contracts have a Volume Restriction clause?** (cross)
  - Expected: 0
  - Answer: 1 contract has a Volume Restriction clause.
  - Scored: counts [1], not 0
  - Cause: **retrieval**. Counted a purchase order passage as a volume restriction.
- **Which parties are in a contract with a Competitive Restriction Exception clause?** (cross)
  - Expected: At Home; Excite; N2K; Neoforma.com; NetGrocer; PaperExchange.com; VerticalNet; e-centives
  - Answer: Not found in the contracts.
  - Scored: missing At Home, Excite, N2K, Neoforma.com, NetGrocer, PaperExchange.com, VerticalNet, e-centives
  - Cause: **retrieval**. The search found no passage it read as an exception.
- **Which contracts is Bravatek Solutions a party to?** (cross)
  - Expected: the reseller agreement between Bravatek Solutions and i3 Integrative Creative Solutions; the strategic alliance agreement between Bravatek Solutions and Fazync; the strategic alliance agreement between Bravatek Solutions and Sibannac
  - Answer: Bravatek Solutions, Inc. is a party to at least two contracts found in the contracts: a Strategic Alliance Agreement with Sibannac, Inc. and a Strategic Alliance Agreement with Fazync LLC.
  - Scored: Lists two contracts; golden has three, missing the reseller agreement with i3 Integrative Creative Solutions.
  - Cause: **retrieval**. Found the two strategic alliance agreements, not the reseller agreement.
- **How many contracts are governed by the laws of Texas?** (cross)
  - Expected: 2
  - Answer: 1 contract is governed by the laws of Texas.
  - Scored: counts [1], not 2
  - Cause: **retrieval**. Found 1 of the 2 contracts.
- **Which parties are in a contract with an Unlimited/All-You-Can-Eat-License clause?** (cross)
  - Expected: Converge; Vertical Enterprises (VerticalNet Solutions); VerticalNet
  - Answer: Not found in the contracts.
  - Scored: missing Converge, Vertical Enterprises (VerticalNet Solutions), VerticalNet
  - Cause: **retrieval**. The search found no passage it read as an unlimited license.

### GraphRAG: 14 wrong answers

- **What is the agreement date of the internet channel cooperation agreement between Baidu and Beijing Yisheng Leju?** (single)
  - Expected: 2010-04-29
  - Answer: The agreement date is not stated in the contract details returned, and the contract says only: "This Agreement will be effective as of the date of its execution."
  - Scored: Answer says the date is not stated; golden answer is 2010-04-29.
  - Cause: **agent**. The graph has no agreement date for this contract; the agent read get_contract_details, took the empty field as the answer and never searched the text, which states April 29, 2010.
- **What is the agreement date of the software license, customization and maintenance agreement between Bank of America and Cardlytics?** (single)
  - Expected: 2010-11-04
  - Answer: The agreement date is the Effective Date; the contract says it "is entered into as of the Effective Date."
  - Scored: Gives no date; golden is 2010-11-04.
  - Cause: **agent**. Answered from the filter_contracts quote ('entered into as of the Effective Date') without searching the text for the date itself.
- **When does the sponsorship agreement between Excite and NetGrocer expire?** (single)
  - Expected: 1999-12-15
  - Answer: The sponsorship agreement’s expiration date is not stated in the contract details returned. The contract record shows “expiration_date": null,” and the term text only says, “For the term of this Agreement, Excite will display a text and/or graphic link...,” without giving an end date.
  - Scored: Says the expiration date is not stated; golden is 1999-12-15.
  - Cause: **agent**. The graph has no expiration date (phase 3 expiration recall is 25%); the agent took the null field as the answer instead of searching the term clause.
- **Which contracts is Federated Investment Management a party to?** (cross)
  - Expected: the first amendment to the services agreement between Federated Investment Management and Federated Advisory Services; the limited power of attorney between Federated Investment Management and Federated Advisory Services; the second amendment to the services agreement between Federated Investment Management and Federated Advisory Services; the services agreement between Federated Investment Management and Federated Advisory Services
  - Answer: Federated Investment Management Company is a party to 3 contracts: Services Agreement, Amendment To Services Agreement, and Second Amendment to Services Agreement.
  - Scored: Lists 3 contracts; misses the limited power of attorney from the golden list of 4.
  - Cause: **extraction**. The limited power of attorney's graph lacks Federated Investment Management as a party, so the filter misses that document.
- **How many of Excite's contracts have a Revenue/Profit Sharing clause?** (cross)
  - Expected: 2
  - Answer: 3 contracts have a Revenue/Profit Sharing clause.
  - Scored: counts [3], not 2
  - Cause: **extraction**. The graph also has a Revenue/Profit Sharing clause in the Vitamin Shoppe agreement, which CUAD does not mark (3 instead of 2).
- **Which parties are in a contract with a Warranty Duration clause?** (cross)
  - Expected: Bank of America; Cardlytics; Converge; Vertical Enterprises (VerticalNet Solutions); VerticalNet
  - Answer: The contract with a Warranty Duration clause is with Bank of America, N.A.
  - Scored: missing Cardlytics, Converge, Vertical Enterprises (VerticalNet Solutions), VerticalNet
  - Cause: **extraction**. The clause was not extracted from the Cardlytics agreement (kept only in a schedule) nor from the VerticalNet-Converge agreement; Cardlytics is also missing as a party of its main agreement.
- **Which contracts is Bank of America a party to?** (cross)
  - Expected: the customization schedule to the Bank of America and Cardlytics software license agreement; the product license schedule to the Bank of America and Cardlytics software license agreement; the schedule dated March 2011 to the Bank of America and Cardlytics software license agreement; the software license, customization and maintenance agreement between Bank of America and Cardlytics
  - Answer: Bank of America is a party to 4 contracts in the dataset: Product License Schedule; Schedule To Software License, Customization and Maintenance Agreement; Software License, Customization and Maintenance Agreement (two entries).
  - Scored: Count is 4 but the list repeats the main agreement and omits the customization schedule.
  - Cause: **tool**. The count (4) is right, but two documents share the title 'Software License, Customization and Maintenance Agreement', so the agent listed one title twice and the customization schedule under it.
- **Which parties are in a contract with an Irrevocable Or Perpetual License clause?** (cross)
  - Expected: Bank of America; Cardlytics; Converge; Vertical Enterprises (VerticalNet Solutions); VerticalNet
  - Answer: The contracts with an Irrevocable Or Perpetual License clause involve these parties: Converge, Inc., VerticalNet, Inc., and VerticalNet Enterprises LLC; and Bank of America, N.A.
  - Scored: missing Cardlytics, Vertical Enterprises (VerticalNet Solutions)
  - Cause: **extraction**. Cardlytics is missing as a party of its main agreement, and the VerticalNet maintenance agreement names 'VerticalNet Enterprises' where CUAD has 'Vertical Enterprises (VerticalNet Solutions)'.
- **How many of Cardlytics' contracts have an Affiliate License-Licensee clause?** (cross)
  - Expected: 1
  - Answer: 0 contracts have an Affiliate License-Licensee clause.
  - Scored: counts [0], not 1
  - Cause: **extraction**. The clause is in the graph, but its contract lacks Cardlytics as a party (the preamble calls it 'Supplier'), so a filter on Cardlytics counts 0.
- **Which parties are in a contract with a No-Solicit Of Customers clause?** (cross)
  - Expected: At Home; e-centives
  - Answer: There are 2 contracts with a No-Solicit Of Customers clause. The parties are e-centives, Inc. and At Home Corporation; and Excite, Inc. and CyberShop.
  - Scored: extra CyberShop, Excite
  - Cause: **extraction**. The graph also has a No-Solicit Of Customers clause in the CyberShop agreement, which CUAD does not mark.
- **How many of Premier Nutrition's contracts have a Volume Restriction clause?** (cross)
  - Expected: 0
  - Answer: Premier Nutrition has 1 contract with a Volume Restriction clause.
  - Scored: counts [1], not 0
  - Cause: **extraction**. The graph has a Volume Restriction clause in a Bellring amendment, which CUAD does not mark (1 instead of 0).
- **Which parties are in a contract with a Competitive Restriction Exception clause?** (cross)
  - Expected: At Home; Excite; N2K; Neoforma.com; NetGrocer; PaperExchange.com; VerticalNet; e-centives
  - Answer: Three contracts include a Competitive Restriction Exception clause, involving these parties: VerticalNet, Inc. and Neoforma.com, Inc.; VerticalNet, Inc. and PaperExchange.com, LLC; and Excite, Inc. and N2K Inc.
  - Scored: missing At Home, NetGrocer, e-centives
  - Cause: **extraction**. The clause was not extracted from the e-centives and NetGrocer agreements.
- **Which contracts is Bravatek Solutions a party to?** (cross)
  - Expected: the reseller agreement between Bravatek Solutions and i3 Integrative Creative Solutions; the strategic alliance agreement between Bravatek Solutions and Fazync; the strategic alliance agreement between Bravatek Solutions and Sibannac
  - Answer: Bravatek Solutions is a party to 2 contracts: the Strategic Alliance Agreement with Sibannac, Inc., and the Strategic Alliance Agreement with Fazync LLC.
  - Scored: Answer lists 2 contracts; golden has 3 (misses the reseller agreement with i3 Integrative Creative Solutions).
  - Cause: **extraction**. The reseller agreement's graph has only i3 Integrative Creative Solutions as a party: Bravatek, the reseller agreement's other party, is missing.
- **Which parties are in a contract with an Unlimited/All-You-Can-Eat-License clause?** (cross)
  - Expected: Converge; Vertical Enterprises (VerticalNet Solutions); VerticalNet
  - Answer: Not found in the contracts.
  - Scored: missing Converge, Vertical Enterprises (VerticalNet Solutions), VerticalNet
  - Cause: **extraction**. The clause was not extracted from the VerticalNet-Converge maintenance agreement, the only contract CUAD marks.
<!-- run1:end -->

### What run 1 shows

- **Single-passage questions: both systems answer them** (19 and 17 of 20). Finding one passage is what a search does well.
- **Cross-document questions: GraphRAG answers twice as many** (9 against 4 of 20). Plain RAG reads a few passages per search and cannot see every contract: it found 6 of the 8 Pennsylvania contracts and answered "at least two" for a company in four. GraphRAG counts from the graph.
- **GraphRAG costs less than a third** (US$ 0.09 against 0.33 for 40 questions), with less than half the tokens. Plain RAG searches again and again (up to ten times for one question) and reads every passage it gets.
- **GraphRAG's limit is the extraction.** 10 of its 14 wrong answers trace back to the graph built in phases 2 and 3: a clause not extracted, one extracted where CUAD has none, or a party missing from its own contract. One missing party breaks several answers: Cardlytics is not a party of its main agreement, which costs three questions. This matches the clause precision and recall measured in phase 3 (78% and 75%).
- **Its other errors are the agent trusting an empty field.** For three dates the graph has no value; the agent answered "not stated" instead of searching the text, which has the date. Plain RAG, which always reads the text, got all three.

### Fixes for run 2

Each fix is general (it is not written for one question) and is measured first where it acts: the extraction against CUAD (phase 3 report), then the golden set again.

- **A. An empty field sends the agent to the text.** When the graph has no date for a contract, the tool says it was not extracted and to search the text.
- **B. Parties of the preamble.** The header LLM had found the three missing parties; our own quote check dropped them (markdown inside the name, or a party defined by reference and named in a table). The check now accepts a name written anywhere in the preamble, and the three contracts were extracted again. Party recall against CUAD: 90.5% -> 95.2%. Clause recall fell 74.7% -> 72.0% on the same re-extraction, because the LLM does not return the same clauses twice: part of the run 2 difference is that noise.
- **C. A recalibrated clause check, tried and reverted.** The check wrongly dropped 23 clauses CUAD marks, but most of those quotes were on another topic (CUAD's clause is elsewhere in the contract). Neighbouring passages and two readings from CUAD's category questions gave clause recall 74.7% -> 75.3% and precision 77.7% -> 75.7%, so the old check stays. The extraction quoting the wrong place is what the sweep below targets.
- **Not in this phase: a clause sweep per category.** 23 clauses CUAD marks were never extracted. Asking one question per contract and category, as CUAD's annotators did, would target them (990 small LLM calls, about US$ 1), but it is a new extraction pass; it is documented here as the next step.

<!-- run2:start -->
## Run 2: after the fixes

| System | Single-passage | Cross-document | All | Sources supported | Sources dropped | Errors | Tokens | Cost | Median latency |
|---|---|---|---|---|---|---|---|---|---|
| Plain RAG | 18 of 20 | 5 of 20 | 23 of 40 | 69% | 19 | 1 | 434,468 | US$ 0.29 | 4.0 s |
| GraphRAG | 19 of 20 | 12 of 20 | 31 of 40 | 84% | 4 | 0 | 209,453 | US$ 0.09 | 2.6 s |

Experiments in LangSmith (dataset `contract-graphrag-golden`): `rag-gpt-5.4-mini-df5b01d-05091d37`, `graphrag-gpt-5.4-mini-df5b01d-7513a793`.

### Plain RAG: 17 wrong answers

- **What is the agreement date of the internet channel cooperation agreement between Baidu and Beijing Yisheng Leju?** (single)
  - Expected: 2010-04-29
  - Answer: The agreement date was not found in the contract text returned by the search results.
  - Scored: says not found; the answer is 2010-04-29
  - Cause: **retrieval**. Right in run 1; this time the search did not return the passage with the date.
- **What is the agreement date of the software license, customization and maintenance agreement between Bank of America and Cardlytics?** (single)
  - Expected: 2010-11-04
  - Answer: The agreement date appears to be November 4, 2010 / November 5, 2010, depending on the document version returned.
  - Scored: Gives the correct November 4, 2010 and also a wrong November 5, 2010.
  - Cause: **retrieval**. Right in run 1; this time the search returned the agreement and a schedule with the same title, and the answer gave both dates.
- **Which contracts is Federated Investment Management a party to?** (cross)
  - Expected: the first amendment to the services agreement between Federated Investment Management and Federated Advisory Services; the limited power of attorney between Federated Investment Management and Federated Advisory Services; the second amendment to the services agreement between Federated Investment Management and Federated Advisory Services; the services agreement between Federated Investment Management and Federated Advisory Services
  - Answer: Federated Investment Management Company is a party to at least three contracts found in the contracts: a Services Agreement, a Second Amendment to Services Agreement, and a Limited Power of Attorney. One of the Services Agreement records also shows a March 30, 2009 Amendment to Services Agreement.
  - Scored: Says 'at least three' contracts and folds the 2009 amendment into a record instead of giving the exact four
  - Cause: **retrieval**. Found 2 of the 4 documents ('at least two').
- **How many contracts are governed by the laws of New York?** (cross)
  - Expected: 2
  - Answer: I found 3 contracts governed by the laws of New York.
  - Scored: counts [3], not 2
  - Cause: **retrieval**. Right in run 1; this time it counted 3 contracts from the passages found instead of 2.
- **How many of Excite's contracts have a Revenue/Profit Sharing clause?** (cross)
  - Expected: 2
  - Answer: Excite has 1 contract with a Revenue/Profit Sharing clause.
  - Scored: counts [1], not 2
  - Cause: **retrieval**. Counted 4 from passages that mention payments, without a way to tell which are revenue sharing in which contract.
- **Which parties are in a contract with a Warranty Duration clause?** (cross)
  - Expected: Bank of America; Cardlytics; Converge; Vertical Enterprises (VerticalNet Solutions); VerticalNet
  - Answer: The contract with a Warranty Duration clause is between Bank of America and Supplier.
  - Scored: missing Cardlytics, Converge, Vertical Enterprises (VerticalNet Solutions), VerticalNet
  - Cause: **retrieval**. Listed the defined terms of the passages found ('Licensee and Licensor', 'Excite and Sponsor') instead of the parties.
- **Which contracts is Bank of America a party to?** (cross)
  - Expected: the customization schedule to the Bank of America and Cardlytics software license agreement; the product license schedule to the Bank of America and Cardlytics software license agreement; the schedule dated March 2011 to the Bank of America and Cardlytics software license agreement; the software license, customization and maintenance agreement between Bank of America and Cardlytics
  - Answer: Bank of America is a party to the contract in doc_id e394730f-fe81-4e29-ad17-5c17f1402d5c.
  - Scored: Gold lists four Bank of America and Cardlytics contracts; answer names a single doc id.
  - Cause: **retrieval**. Found the main agreement only; the three schedules are separate documents.
- **Which parties are in a contract with an Irrevocable Or Perpetual License clause?** (cross)
  - Expected: Bank of America; Cardlytics; Converge; Vertical Enterprises (VerticalNet Solutions); VerticalNet
  - Answer: The contracts found are between Bank of America and its Supplier, and between Converge and Vert.
  - Scored: missing Cardlytics, Vertical Enterprises (VerticalNet Solutions), VerticalNet
  - Cause: **retrieval**. Found 2 of the 3 contracts and named parties by their defined terms ('Supplier', 'VNE').
- **How many of Federated Advisory Services' contracts have an Insurance clause?** (cross)
  - Expected: 0
  - Answer: 1 contract has an Insurance clause.
  - Scored: counts [1], not 0
  - Cause: **retrieval**. Counted a passage that is not an insurance clause.
- **How many contracts are governed by the laws of Pennsylvania?** (cross)
  - Expected: 8
  - Answer: OpenAIConnectionError: Connection error.
  - Scored: no answer (error or timeout)
  - Cause: **error**. No answer: an OpenAI connection error during the run.
- **Which contracts is Excite a party to?** (cross)
  - Expected: the sponsorship agreement between Excite and CyberShop; the sponsorship agreement between Excite and N2K; the sponsorship agreement between Excite and NetGrocer; the sponsorship agreement between Excite and Vitamin Shoppe
  - Answer: Excite is a party to four contracts found in the contracts: one with CyberShop, one with NetGrocer, one with N2K Inc., and one with e-centives, Inc.
  - Scored: Misses the Vitamin Shoppe contract and adds an extra e-centives contract.
  - Cause: **retrieval**. Missed the Vitamin Shoppe agreement and added the e-centives co-branding agreement, whose title mentions Excite@Home.
- **Which contracts is Beijing Yisheng Leju Information Services a party to?** (cross)
  - Expected: the domain name and content license agreement between Beijing SINA and Beijing Yisheng Leju filed by China Real Estate Information Corp; the domain name and content license agreement between Beijing SINA and Beijing Yisheng Leju filed by Leju Holdings; the internet channel cooperation agreement between Baidu and Beijing Yisheng Leju
  - Answer: Beijing Yisheng Leju Information Services is a party to at least 3 contracts found in the contracts set.
  - Scored: Gold lists three specific contracts; answer gives only 'at least 3' without naming them.
  - Cause: **retrieval**. Right in run 1; this time 'at least 3' from the passages found, not the full list.
- **Which parties are in a contract with a No-Solicit Of Customers clause?** (cross)
  - Expected: At Home; e-centives
  - Answer: The contracts found with a No-Solicit Of Customers clause are between: Excite@Home and e-centives; Excite, Inc. and N2K Inc.; Excite, Inc. and CyberShop; and i3 Integrative Creative Solutions, LLC and Bravatek Solutions, Inc.
  - Scored: missing At Home; extra Bravatek Solutions, CyberShop, Excite, N2K, i3 Integrative Creative Solutions
  - Cause: **retrieval**. Found a CyberShop passage, missed the e-centives agreement.
- **How many of Premier Nutrition's contracts have a Volume Restriction clause?** (cross)
  - Expected: 0
  - Answer: 1 contract has a Volume Restriction clause.
  - Scored: counts [1], not 0
  - Cause: **retrieval**. Counted a purchase order passage as a volume restriction.
- **Which parties are in a contract with a Competitive Restriction Exception clause?** (cross)
  - Expected: At Home; Excite; N2K; Neoforma.com; NetGrocer; PaperExchange.com; VerticalNet; e-centives
  - Answer: The contracts returned by search mention restrictions involving competitive competitors, but I did not find a clause actually named "Competitive Restriction Exception." So the parties in a contract with that exact clause were not found in the contracts.
  - Scored: missing At Home, Excite, N2K, Neoforma.com, NetGrocer, PaperExchange.com, VerticalNet, e-centives
  - Cause: **retrieval**. The search found no passage it read as an exception.
- **How many of Federated Advisory Services' contracts have an Audit Rights clause?** (cross)
  - Expected: 1
  - Answer: I found 5 Federated Advisory Services contracts with an Audit Rights clause.
  - Scored: counts [5], not 1
  - Cause: **retrieval**. Right in run 1; this time it counted 5 contracts from passages that mention records or books instead of 1.
- **Which parties are in a contract with an Unlimited/All-You-Can-Eat-License clause?** (cross)
  - Expected: Converge; Vertical Enterprises (VerticalNet Solutions); VerticalNet
  - Answer: I found one contract with an unlimited/all-you-can-eat style license clause, and the parties are Licensor and Licensee.
  - Scored: missing Converge, Vertical Enterprises (VerticalNet Solutions), VerticalNet
  - Cause: **retrieval**. The search found no passage it read as an unlimited license.

### GraphRAG: 9 wrong answers

- **What is the agreement date of the internet channel cooperation agreement between Baidu and Beijing Yisheng Leju?** (single)
  - Expected: 2010-04-29
  - Answer: The agreement date is not stated explicitly in the extracted text, but the contract says it is effective as of its execution date. It also says the channel was expected to be uploaded on August 1, 2010, with Phase I commencing on August 1, 2010.
  - Scored: gives 2010-08-01, not 2010-04-29
  - Cause: **retrieval**. Fix A worked here: the hint sent the agent to search_chunks. The search did not return the passage with the date, so it answered 'not stated explicitly'; plain RAG missed it the same way in this run.
- **How many of Excite's contracts have a Revenue/Profit Sharing clause?** (cross)
  - Expected: 2
  - Answer: 3 contracts have a Revenue/Profit Sharing clause.
  - Scored: counts [3], not 2
  - Cause: **extraction**. The graph also has a Revenue/Profit Sharing clause in the Vitamin Shoppe agreement, which CUAD does not mark (3 instead of 2).
- **Which parties are in a contract with a Warranty Duration clause?** (cross)
  - Expected: Bank of America; Cardlytics; Converge; Vertical Enterprises (VerticalNet Solutions); VerticalNet
  - Answer: Bank of America, N.A. and Cardlytics, Inc. are the parties in the contract with a Warranty Duration clause.
  - Scored: missing Converge, Vertical Enterprises (VerticalNet Solutions), VerticalNet
  - Cause: **extraction**. Fix B brought Cardlytics back (both Bank of America and Cardlytics are now named); the VerticalNet-Converge agreement still has no Warranty Duration clause in the graph.
- **Which contracts is Bank of America a party to?** (cross)
  - Expected: the customization schedule to the Bank of America and Cardlytics software license agreement; the product license schedule to the Bank of America and Cardlytics software license agreement; the schedule dated March 2011 to the Bank of America and Cardlytics software license agreement; the software license, customization and maintenance agreement between Bank of America and Cardlytics
  - Answer: Bank of America is a party to 4 contracts.
  - Scored: Answer gives only a count of 4 and names none of the contracts the golden list asks for.
  - Cause: **tool**. The count (4) is right, but two documents share the title 'Software License, Customization and Maintenance Agreement', so the agent listed one title twice and the customization schedule under it.
- **Which parties are in a contract with an Irrevocable Or Perpetual License clause?** (cross)
  - Expected: Bank of America; Cardlytics; Converge; Vertical Enterprises (VerticalNet Solutions); VerticalNet
  - Answer: The parties are Converge, Inc., VerticalNet, Inc., and VerticalNet Enterprises LLC.
  - Scored: missing Bank of America, Cardlytics, Vertical Enterprises (VerticalNet Solutions)
  - Cause: **extraction**. The Cardlytics agreement was extracted again for fix B and this time came back without its Irrevocable Or Perpetual License clause (LLM noise): Bank of America and Cardlytics are missing.
- **Which parties are in a contract with a No-Solicit Of Customers clause?** (cross)
  - Expected: At Home; e-centives
  - Answer: The contracts with a No-Solicit Of Customers clause are between these parties: - e-centives, Inc. and At Home Corporation - CyberShop and Excite, Inc.
  - Scored: extra CyberShop, Excite
  - Cause: **extraction**. The graph also has a No-Solicit Of Customers clause in the CyberShop agreement, which CUAD does not mark.
- **How many of Premier Nutrition's contracts have a Volume Restriction clause?** (cross)
  - Expected: 0
  - Answer: 1 contract has a Volume Restriction clause.
  - Scored: counts [1], not 0
  - Cause: **extraction**. The graph has a Volume Restriction clause in a Bellring amendment, which CUAD does not mark (1 instead of 0).
- **Which parties are in a contract with a Competitive Restriction Exception clause?** (cross)
  - Expected: At Home; Excite; N2K; Neoforma.com; NetGrocer; PaperExchange.com; VerticalNet; e-centives
  - Answer: Three contracts have a Competitive Restriction Exception clause. The parties are VerticalNet, Inc. and Neoforma.com, Inc.; PaperExchange.com, LLC and VerticalNet, Inc.; and Excite, Inc. and N2K Inc.
  - Scored: missing At Home, NetGrocer, e-centives
  - Cause: **extraction**. The clause was not extracted from the e-centives and NetGrocer agreements.
- **Which parties are in a contract with an Unlimited/All-You-Can-Eat-License clause?** (cross)
  - Expected: Converge; Vertical Enterprises (VerticalNet Solutions); VerticalNet
  - Answer: Not found in the contracts.
  - Scored: missing Converge, Vertical Enterprises (VerticalNet Solutions), VerticalNet
  - Cause: **extraction**. The clause was not extracted from the VerticalNet-Converge maintenance agreement, the only contract CUAD marks.
<!-- run2:end -->

### What run 2 shows

- **GraphRAG went from 26 to 31 of 40, and no question got worse.** Five answers turned right: two dates, where the hint of fix A sent the agent to read the text (Cardlytics, NetGrocer), and three questions about the parties fix B brought back (Bravatek, Federated Investment Management, Cardlytics). Its cost and tokens did not change (US$ 0.09, about 210k tokens).
- **Plain RAG stayed at 23, but not on the same questions.** Its code did not change; five answers turned right and five turned wrong, and one question got no answer (an OpenAI connection error). This is the run-to-run noise of an LLM agent: a difference of a few questions between two runs is not, by itself, a result.
- **GraphRAG's 9 wrong answers are now almost all the extraction** (7): clauses the graph lacks or has in excess. One of them is new and comes from the fix itself: the Cardlytics agreement, extracted again for fix B, came back without a clause it had before. The clause sweep (D) and a held-out measure are the next steps; both are weighed after this phase.
- **Caveat:** the fixes were chosen by reading run 1's failures on these same 40 questions, so run 2 is not an independent test of them.
