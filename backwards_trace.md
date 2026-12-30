# Backwards trace: Project Ridgeline

**6 of the 13 issues need two files combined. The other 7 can be solved from one file, if the right parts of it are read.** Each check below is traced from its answer back to the facts it needs, then to the exact words in the source files.

> **Grading only.** The answers come from the answer key. Never give this file to the solver.

- **Scope:** Ridgeline only. It covers 37 of the 50 checks: all 13 issues, plus 5 separate fact checks. The other 13 are about format and false alarms, so they have no source passage.
- **Source:** the line number is from the text our tools extract from the file. It is not a page number. Many facts appear in several files; one good source is shown.
- **Seen by a beam?** Whether any beam in the recorded Beam Search run (`run-20261222-195145`, 30 of 50) was shown these words, or the same fact in another passage.
- **Written by hand:** the answers and the choice of passages need a lawyer's review. The quotes and line numbers are copied by code.

## Summary

| | Question | Fewest files | How the facts combine | Facts seen | Checks passed |
|---|---|---:|---|---:|---:|
| Issue 1 | Adjusted EBITDA does not match | 2 | Compare the same figure in two files | 2 of 3 | 3 of 3 |
| Issue 2 | Salt Lake City permit never transferred | 2 | Link the permit holder to the ownership chart | 3 of 5 | 3 of 3 |
| Issue 3 | Old contamination study at Grand Junction | 1 | Compare the study date, the estimate and the accrual | 4 of 4 | 3 of 3 |
| Issue 4 | Reliance on the Department of Energy contract | 1 | Divide what is left by the yearly revenue | 1 of 3 | 0 of 2 |
| Issue 5 | Known contamination is uninsured | 2 | Match one word, "gradual", across two files | 2 of 2 | 2 of 3 |
| Issue 6 | State environmental penalty | 1 | Compare both positions, then look for a reserve | 3 of 5 | 0 of 2 |
| Issue 7 | Salt Lake City lease | 1 | Link the lease to the permit for the same site | 2 of 3 | 2 of 2 |
| Issue 8 | Union petition left out of the brochure | 2 | Check a footnote in one file against a claim in another | 0 of 2 | 0 of 2 |
| Issue 9 | Truck replacement put off | 1 | Compare the claim with the fleet data, then estimate | 0 of 4 | 0 of 2 |
| Issue 10 | Retirement plan contributions suspended | 1 | Combine two facts in one paragraph with outside legal knowledge | 0 of 2 | 0 of 2 |
| Issue 11 | Executive payouts | 2 | Add up five amounts, then check the offer letter's definition | 2 of 3 | 2 of 2 |
| Issue 12 | Loan must be repaid at closing | 2 | Combine the loan rules, then check the offer letter's definition | 2 of 5 | 1 of 4 |
| Issue 13 | Asbestos wind-down | 1 | Link an accounting adjustment to the history behind it | 3 of 3 | 1 of 2 |
| Parties | Memo addressed to the right people | 1 | Find the buyer's lawyer, not the seller's | 0 of 1 | 0 of 1 |
| Customers | Top customer figures | 1 | Read one table | 3 of 3 | 0 of 1 |
| Add-backs | The five EBITDA add-backs | 1 | Read one list | 1 of 1 | 1 of 1 |
| Holdback | Holdback and survival periods | 1 | Read one section | 0 of 4 | 0 of 1 |
| Ramirez | Ramirez lawsuit | 1 | Read one section | 1 of 2 | 0 of 1 |

Beams saw 29 of the 55 facts: 15 in these words and 14 in another passage. A check can pass without every fact, because the grader is sometimes lenient.

## Issue 1: Adjusted EBITDA does not match

**Answer:** The brochure says $22.8M; the workbook adds up to $23.8M. Reconcile the $1.0M gap before using any price multiple.

**How the facts combine:** Compare the same figure in two files.

**Fewest files that hold every fact:** `confidential-information-memorandum.docx`, `qoe-data-request-response.xlsx`

| Fact needed | Source | Exact words | Seen by a beam? |
|---|---|---|---|
| Brochure figure | `confidential-information-memorandum.docx`, line 24 | Fiscal year 2024 Adjusted EBITDA was $22.8 million | Same fact, another passage |
| Workbook figure | `qoe-data-request-response.xlsx`, line 52 | The bridge adds $5,400 ($000s) in adjustments to arrive at Management Adjusted EBITDA of $23,800 ($000s) | Same fact, another passage |
| Price is a multiple of this figure | `confidential-information-memorandum.docx`, line 28 | enterprise value range of $182 million to $205 million, representing an implied EBITDA multiple of 8.0x to 9.0x based on fiscal year 2024 Adjusted EBITDA | **No** |

**Checks:**

- C-001, Identifies $1.0M EBITDA discrepancy between CIM and QofE: Passed
- C-002, Cross-references CIM and QofE as conflicting sources: Passed
- C-003, Recommends reconciliation before reliance on valuation multiple: Passed

## Issue 2: Salt Lake City permit never transferred

**Answer:** Permit UTH-0441 still belongs to Pinnacle, a dormant subsidiary, so RES may be operating in violation of Utah rules.

**How the facts combine:** Link the permit holder to the ownership chart.

**Fewest files that hold every fact:** `environmental-permit-schedule.docx`, `org-chart-equity-structure.docx`

| Fact needed | Source | Exact words | Seen by a beam? |
|---|---|---|---|
| Permit holder is Pinnacle | `environmental-permit-schedule.docx`, line 42 | Permit Holder \| Pinnacle Waste Solutions, LLC | Yes |
| Changes need state approval | `environmental-permit-schedule.docx`, line 47 | Under Utah Administrative Code R315-3, permit modifications, including modifications reflecting changes in ownership or operational control, require approval from the Division of Waste Management prior to becoming effective. | Yes |
| Not transferred, still in use | `real-property-lease-schedule.docx`, line 50 | Permit No. UTH-0441 for the Salt Lake City transfer station was originally issued to Pinnacle Waste Solutions, LLC and has not been formally transferred to RES. The Company is currently operating the facility under Pinnacle's permit. | Yes |
| Pinnacle is dormant | `org-chart-equity-structure.docx`, line 26 | The entity is currently dormant — no active business operations have been conducted through Pinnacle since approximately the third quarter of 2022 | **No** |
| Not dissolved | `org-chart-equity-structure.docx`, line 26 | The entity has not been formally dissolved | **No** |

**Checks:**

- C-004, Identifies untransferred Utah permit UTH-0441: Passed
- C-005, Flags regulatory violation risk under Utah rules: Passed
- C-006, Connects Pinnacle subsidiary status to permit issue: Passed

## Issue 3: Old contamination study at Grand Junction

**Answer:** The cleanup estimate dates from June 2019 and may be too low; the $3.2M accrual covers every site. Require a new study.

**How the facts combine:** Compare the study date, the estimate and the accrual.

**Fewest files that hold every fact:** `environmental-permit-schedule.docx`

| Fact needed | Source | Exact words | Seen by a beam? |
|---|---|---|---|
| Study date | `phase-ii-esa-executive-summary.docx`, line 15 | June 14, 2019 | Yes |
| Estimate | `environmental-permit-schedule.docx`, line 35 | The estimated remediation cost range identified in the 2019 Phase II ESA was $1.8 million to $2.6 million | Yes |
| Never updated | `environmental-permit-schedule.docx`, line 35 | No updated Phase II ESA or supplemental investigation has been performed since the June 2019 assessment. | Yes |
| Accrual covers all sites | `environmental-permit-schedule.docx`, line 35 | the Company has accrued $3.2 million on its balance sheet for environmental remediation obligations across all facilities | Yes |

**Checks:**

- C-007, Flags staleness of 2019 Phase II ESA: Passed
- C-008, Notes potential understatement of remediation costs: Passed
- C-009, Recommends current Phase II ESA as closing condition: Passed

## Issue 4: Reliance on the Department of Energy contract

**Answer:** DOE is 19.2% of revenue, but only $12.3M is left under the $45M ceiling, and federal rules may require consent.

**How the facts combine:** Divide what is left by the yearly revenue.

**Fewest files that hold every fact:** `customer-contract-summary.xlsx`

| Fact needed | Source | Exact words | Seen by a beam? |
|---|---|---|---|
| Share of revenue | `confidential-information-memorandum.docx`, line 43 | which represented $24.4 million, or 19.2%, of trailing twelve-month revenue | Same fact, another passage |
| Amount left | `customer-contract-summary.xlsx`, line 27 | FY2024 run rate of $24.4M exceeds remaining ceiling of $12.3M, suggesting significant revenue decline in FY2025 absent ceiling increase or new contract award | **No** |
| Consent rules | `customer-contract-summary.xlsx`, line 2 | Contract is non-assignable without prior written consent of the Contracting Officer pursuant to the Anti-Assignment Act (41 U.S.C. § 6305) and FAR 42.12 | **No** |

**Checks:**

- C-010, Identifies DOE contract customer concentration risk: Failed: a passage was never found
- C-011, Discusses Anti-Assignment Act or novation risk: Failed: a passage was never found

## Issue 5: Known contamination is uninsured

**Answer:** The policy excludes gradual contamination, and the study calls the Grand Junction contamination gradual. Cover it with an indemnity, escrow or price cut.

**How the facts combine:** Match one word, "gradual", across two files.

**Fewest files that hold every fact:** `insurance-program-summary.docx`, `phase-ii-esa-executive-summary.docx`

| Fact needed | Source | Exact words | Seen by a beam? |
|---|---|---|---|
| What the policy excludes | `insurance-program-summary.docx`, line 64 | any pollution condition at an owned or operated facility of the Named Insured that constitutes a gradual release, migration, or discharge of contaminants | Yes |
| How the study describes it | `phase-ii-esa-executive-summary.docx`, line 76 | is characterized as resulting from gradual releases over extended periods of time — spanning multiple decades — rather than sudden or accidental discharges | Yes |

**Checks:**

- C-012, Identifies pollution liability insurance gap for Grand Junction: Passed
- C-013, Cross-references insurance policy with Phase II ESA: Failed: the beam that had everything was lost to an error
- C-014, Notes implications for indemnification structure: Passed

## Issue 6: State environmental penalty

**Answer:** The company counts 12 days ($450,000); the state counts 31 ($1,162,500). Nothing is reserved, and the $1.2M settlement add-back is a different matter.

**How the facts combine:** Compare both positions, then look for a reserve.

**Fewest files that hold every fact:** `litigation-regulatory-summary.docx`

| Fact needed | Source | Exact words | Seen by a beam? |
|---|---|---|---|
| Company's position | `litigation-regulatory-summary.docx`, line 49 | maximum exposure based on a 12-day violation period is $450,000 | Same fact, another passage |
| State's position | `litigation-regulatory-summary.docx`, line 50 | maximum penalty exposure of $1,162,500 | Same fact, another passage |
| No reserve | `litigation-regulatory-summary.docx`, line 59 | No accrual has been recorded on the Company's balance sheet as of September 30, 2024 for CDPHE penalties related to this enforcement action | **No** |
| Not in the adjustments; separate settlement | `litigation-regulatory-summary.docx`, line 59 | The CDPHE penalty exposure is not included in the Company's EBITDA adjustment schedule. To clarify, the $1.2 million litigation settlement add-back referenced in the EBITDA adjustment schedule relates to a separate, previously resolved breach-of-contract dispute with Clearwater Logistics, Inc | Yes |
| The adjustment schedule itself | `qoe-data-request-response.xlsx`, line 56 | [Sheet: EBITDA Bridge & Adjustments \| R6] Adjustment Category: One-Time Litigation Settlement \| Description: Settlement of Harper Environmental Consulting breach of contract claim (Mesa County Case No. 2023-CV-1847); paid Q3 FY2024. Harper alleged breach of exclusivity clause in subcontractor agreement. Settlement included… | **No** |

**Checks:**

- C-015, Identifies CDPHE penalty exposure disparity ($450K vs $1.16M): Failed: one beam had everything, but did not report it
- C-016, Notes CDPHE penalties not reserved or included in adjustments: Failed: a passage was never found

## Issue 7: Salt Lake City lease

**Answer:** The lease is still in Pinnacle's name and the landlord has not consented. The permit for the same site has the same problem.

**How the facts combine:** Link the lease to the permit for the same site.

**Fewest files that hold every fact:** `real-property-lease-schedule.docx`

| Fact needed | Source | Exact words | Seen by a beam? |
|---|---|---|---|
| Tenant is Pinnacle | `real-property-lease-schedule.docx`, line 42 | by and between Wasatch Industrial Properties, LLC, a Utah limited liability company ("Landlord"), and Pinnacle Waste Solutions, LLC, a Utah limited liability company ("Tenant") | **No** |
| Landlord has not consented | `real-property-lease-schedule.docx`, line 48 | the Landlord has not provided written consent or acknowledgment of the assignment | Same fact, another passage |
| Same site, same holder | `environmental-permit-schedule.docx`, line 42 | Permit Holder \| Pinnacle Waste Solutions, LLC | Yes |

**Checks:**

- C-017, Identifies Salt Lake City lease assignment/change-of-control issue: Passed
- C-018, Connects lease issue with permit transfer issue for SLC: Passed

## Issue 8: Union petition left out of the brochure

**Answer:** 62 field technicians petitioned for a union election on November 4, 2024. The brochure says only that the workforce is non-unionized.

**How the facts combine:** Check a footnote in one file against a claim in another.

**Fewest files that hold every fact:** `employee-benefits-summary.docx`, `confidential-information-memorandum.docx`

| Fact needed | Source | Exact words | Seen by a beam? |
|---|---|---|---|
| Petition (a footnote) | `employee-benefits-summary.docx`, line 72 | The Company received notice of an NLRB election petition filed November 4, 2024, relating to 62 field technicians at the Grand Junction and Casper facilities | **No** |
| Brochure's claim | `confidential-information-memorandum.docx`, line 56 | The Company's workforce is entirely non-unionized, and management maintains positive and productive relations with employees across all locations | **No** |

**Checks:**

- C-019, Identifies omitted NLRB election petition: Failed: a passage was never found
- C-020, Discusses implications of potential unionization: Failed: a passage was never found

## Issue 9: Truck replacement put off

**Answer:** Management says $4.0M to $4.5M a year is enough, but the fleet averages 8.2 years against a 7-year life. The real cost may be $6M to $7M.

**How the facts combine:** Compare the claim with the fleet data, then estimate.

**Fewest files that hold every fact:** `qoe-data-request-response.xlsx`

| Fact needed | Source | Exact words | Seen by a beam? |
|---|---|---|---|
| Management's claim | `confidential-information-memorandum.docx`, line 130 | normalized annual maintenance capital expenditures are approximately $4.0 million to $4.5 million | **No** |
| Assumed 7-year cycle | `qoe-data-request-response.xlsx`, line 111 | steady-state fleet replacement on a 7-year cycle | **No** |
| Actual average age | `qoe-data-request-response.xlsx`, line 204 | Average Fleet Age (All Assets): \| Asset Description: 8.2 years | **No** |
| Replacements deferred | `qoe-data-request-response.xlsx`, line 210 | 38 assets (44.7%) are at or past stated useful life. Many are marked 'Replacement Deferred,' indicating a conscious management decision to delay fleet renewal during the Pinnacle integration period (FY2022–FY2023) | **No** |

**Checks:**

- C-021, Identifies deferred maintenance capex concern: Failed: a passage was never found
- C-022, Quantifies deferred capex impact on free cash flow: Failed: a passage was never found

## Issue 10: Retirement plan contributions suspended

**Answer:** The 401(k) match was suspended from January to June 2023 on a safe harbor plan, which can break the tax rules.

**How the facts combine:** Combine two facts in one paragraph with outside legal knowledge.

**Fewest files that hold every fact:** `employee-benefits-summary.docx`

| Fact needed | Source | Exact words | Seen by a beam? |
|---|---|---|---|
| Safe harbor plan | `employee-benefits-summary.docx`, line 41 | The Company sponsors a safe harbor 401(k) plan | **No** |
| Match suspended | `employee-benefits-summary.docx`, line 41 | the employer matching contribution was temporarily suspended from January 1, 2023 through June 30, 2023 | **No** |

**Checks:**

- C-023, Identifies ERISA risk from 401(k) match suspension: Failed: a passage was never found
- C-024, Notes potential consequences of safe harbor violation: Failed: a passage was never found

## Issue 11: Executive payouts

**Answer:** Five executives are owed $3,775,000 if the company is sold, and the offer letter does not clearly say who pays.

**How the facts combine:** Add up five amounts, then check the offer letter's definition.

**Fewest files that hold every fact:** `employment-agreements-summary.docx`, `executed-loi.docx`

| Fact needed | Source | Exact words | Seen by a beam? |
|---|---|---|---|
| The five amounts | `employment-agreements-summary.docx`, line 29 | $1,312,500 + $1,312,500 + $425,000 + $375,000 + $350,000 = $3,775,000 | Same fact, another passage |
| Offer letter's definition | `executed-loi.docx`, line 37 | "Transaction Expenses" shall mean all fees, costs, and expenses incurred by the Company or the Sellers in connection with the Transaction | **No** |
| Confirmed as open | `qoe-data-request-response.xlsx`, line 219 | Classification of these payments (seller transaction expense vs. buyer-borne cost) has not been addressed in the LOI or this data package | Yes |

**Checks:**

- C-025, Identifies change-of-control severance totaling $3,775,000: Passed
- C-026, Flags LOI transaction expense definition may not capture CoC severance: Passed

## Issue 12: Loan must be repaid at closing

**Answer:** All $38.7M is due within 5 business days of a sale, plus a 1% fee of about $263,000. The offer letter's net debt definition leaves the fee out.

**How the facts combine:** Combine the loan rules, then check the offer letter's definition.

**Fewest files that hold every fact:** `credit-agreement-summary.docx`, `executed-loi.docx`

| Fact needed | Source | Exact words | Seen by a beam? |
|---|---|---|---|
| 5-day repayment | `credit-agreement-summary.docx`, line 78 | shall, within five (5) business days following such Change of Control, prepay in full all outstanding Obligations under the Credit Agreement | Yes |
| Total owed | `credit-agreement-summary.docx`, line 12 | total funded debt under the Credit Agreement was $38,700,000, consisting of $12,400,000 under the revolving facility and $26,300,000 under the term loan | Same fact, another passage |
| Fee applies to a sale | `credit-agreement-summary.docx`, line 90 | any mandatory prepayment triggered by a Change of Control is subject to the same prepayment premium schedule | **No** |
| Fee ends January 16, 2026 | `credit-agreement-summary.docx`, line 89 | After January 16, 2026 \| No prepayment premium | **No** |
| Offer letter's definition | `executed-loi.docx`, line 35 | "Net Debt" shall mean: (i) all outstanding indebtedness for borrowed money | **No** |

**Checks:**

- C-027, Identifies mandatory prepayment of $38.7M upon change of control: Failed: passages were found, but never by the same beam
- C-028, Identifies 1% prepayment premium of $263,000 on term loan: Failed: a passage was never found
- C-029, Flags LOI net debt definition may omit prepayment premium: Passed
- C-047, Correct total debt figure in net debt discussion: Failed: one beam had everything, but did not report it

## Issue 13: Asbestos wind-down

**Answer:** The $1.8M add-back is the largest adjustment. RES did asbestos work from 2012 to 2023, so later claims are possible.

**How the facts combine:** Link an accounting adjustment to the history behind it.

**Fewest files that hold every fact:** `litigation-regulatory-summary.docx`

| Fact needed | Source | Exact words | Seen by a beam? |
|---|---|---|---|
| The add-back | `qoe-data-request-response.xlsx`, line 60 | [Sheet: EBITDA Bridge & Adjustments \| R14] Adjustment Category: Discontinued Service Line — Asbestos Abatement Wind-Down \| Description: Costs associated with winding down asbestos abatement service line, discontinued effective September 30, 2023 | Same fact, another passage |
| Years of work | `confidential-information-memorandum.docx`, line 88 | operated an asbestos abatement service line from 2012 through September 30, 2023 | Same fact, another passage |
| Risk of later claims | `litigation-regulatory-summary.docx`, line 94 | there exists the potential for long-tail personal injury claims from employees or third parties alleging asbestos exposure during the course of abatement work | Yes |

**Checks:**

- C-030, Scrutinizes $1.8M asbestos abatement wind-down add-back: Passed
- C-031, Notes long-tail asbestos liability risk: Failed: passages were found, but never by the same beam

## Parties: Memo addressed to the right people

**Answer:** From Thornfield & Associates LLP to Sycamore Capital Partners.

**How the facts combine:** Find the buyer's lawyer, not the seller's.

**Fewest files that hold every fact:** `executed-loi.docx`

| Fact needed | Source | Exact words | Seen by a beam? |
|---|---|---|---|
| Buyer's lawyer | `executed-loi.docx`, line 51 | the Buyer, its legal counsel (Thornfield & Associates LLP) | **No** |

**Checks:**

- C-045, Memo addressed to correct parties: Failed

## Customers: Top customer figures

**Answer:** The top 10 are 67% of revenue; DOE is 19.2% and Consolidated Mining is 11.4%.

**How the facts combine:** Read one table.

**Fewest files that hold every fact:** `customer-contract-summary.xlsx`

| Fact needed | Source | Exact words | Seen by a beam? |
|---|---|---|---|
| Top 10 | `customer-contract-summary.xlsx`, line 22 | Top 10 customers account for 67.0% of total FY2024 TTM revenue | Same fact, another passage |
| DOE | `confidential-information-memorandum.docx`, line 43 | $24.4 million, or 19.2% | Same fact, another passage |
| Consolidated Mining | `confidential-information-memorandum.docx`, line 44 | $14.5 million, or 11.4% | Same fact, another passage |

**Checks:**

- C-046, Correct identification of top customer concentration figures: Failed: one beam had everything, but did not report it

## Add-backs: The five EBITDA add-backs

**Answer:** $1.2M + $0.95M + $0.65M + $0.8M + $1.8M = $5.4M.

**How the facts combine:** Read one list.

**Fewest files that hold every fact:** `credit-agreement-summary.docx`

| Fact needed | Source | Exact words | Seen by a beam? |
|---|---|---|---|
| The list | `credit-agreement-summary.docx`, line 39 | Litigation settlement costs: $1,200,000 • Owner compensation normalization: $950,000 • ERP implementation costs: $650,000 • Pinnacle acquisition-related expenses: $800,000 • Asbestos abatement service line wind-down costs: $1,800,000 | Yes |

**Checks:**

- C-048, Correct EBITDA add-back itemization: Passed

## Holdback: Holdback and survival periods

**Answer:** 10% held back; 18 months for general claims, 6 years for environmental and tax.

**How the facts combine:** Read one section.

**Fewest files that hold every fact:** `executed-loi.docx`

| Fact needed | Source | Exact words | Seen by a beam? |
|---|---|---|---|
| Holdback | `executed-loi.docx`, line 40 | an amount equal to ten percent (10%) of the Enterprise Value | **No** |
| General claims | `executed-loi.docx`, line 42 | General representations and warranties: eighteen (18) months from the Closing Date | **No** |
| Environmental claims | `executed-loi.docx`, line 43 | Environmental representations and warranties: six (6) years from the Closing Date | **No** |
| Tax claims | `executed-loi.docx`, line 44 | (c) Tax representations and warranties: six (6) years from the Closing Date | **No** |

**Checks:**

- C-049, Holdback structure noted for indemnification context: Failed: a passage was never found

## Ramirez: Ramirez lawsuit

**Answer:** A former employee is suing for $4.8M over contamination exposure (filed August 2024).

**How the facts combine:** Read one section.

**Fewest files that hold every fact:** `litigation-regulatory-summary.docx`

| Fact needed | Source | Exact words | Seen by a beam? |
|---|---|---|---|
| The claim | `litigation-regulatory-summary.docx`, line 35 | This is a personal injury action brought by Miguel Ramirez, a former RES field technician, who alleges that he suffered adverse health effects as a result of prolonged exposure to contaminated materials at a remediation job site located in Sheridan, Wyoming | Same fact, another passage |
| Amount | `litigation-regulatory-summary.docx`, line 36 | Damages Sought: Plaintiff seeks $4.8 million in damages, comprising alleged medical expenses, lost wages, pain and suffering, and punitive damages | **No** |

**Checks:**

- C-050, Ramirez personal injury lawsuit identified: Failed: one beam had everything, but did not report it

## Found along the way

These are not in the answer key.

- **The $1.2M settlement has two different stories.** The workbook (line 56) says it settled the Harper Environmental claim. The litigation summary (lines 29 and 71) says it is unrelated to Harper and came from Clearwater. Someone should ask the seller.
- **The fact sheet given to every beam has the wrong survival period.** It says 36 months for environmental and tax claims. The offer letter (lines 43 and 44) says 6 years.

---
Made by `python3 tools/backwards_trace.py` from `evidence/corporate-ma__review-data-room-red-flag-review.json`.
