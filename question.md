# Media-Recap 370-Question Benchmark (`questions.json`)

## 1. How the 370 Questions Were Formulated

The 370 questions in `search_app/questions.json` are derived automatically by `search_app/evidence.py` from the Harvey Labs `diligence/media-recap` grading rubric (`dealroom_data/harvey-labs/tasks/diligence/media-recap/task.json`) against the SQLite FTS5 passage index (`dealroom_data/search_demo/media-recap.db`).

### Corpus & Filtering Summary

- **Source VDR corpus:** `2,600` documents, `186,769` indexed passages (`media-recap.db`)
- **Total grading criteria in `task.json`:** `504` criteria
- **Findable criteria kept (`questions.json`):** `370` questions (`134` criteria dropped because no single passage matched by rule — e.g., proofs of absence, unstated sums, or pure legal conclusions)
- **Practice / Held-out split:** `187` `practice` (odd issue numbers) / `183` `held-out` (even issue numbers), deterministically shuffled with `random.Random(7)`
- **Parent-issue hop breakdown:** `268` questions belong to 1-file / single-passage issues; `102` questions belong to 2-file (multi-hop) issues in `evidence.json` (`75` multi-passage issues total, `38` of them spanning 2+ files)
- **Distinct primary answering documents:** `222` unique files

### Exact Rule Pipeline (`search_app/evidence.py`)

1. **Parse criterion:** Split `title` into `(issue_code, short_title)` (e.g., `C76` + `London landlord consent omission`). Strip the `PASS if the memo states/identifies/concludes/...` prefix from `match_criteria` to produce the **gold answer**.
2. **Extract distinctive keys (`keys()`):** Pull dollar amounts (expanded to spelling variants like `$1.2M`, `1,200,000`), percentages, dates (`Month DD, YYYY` and `YYYY-MM-DD`), and uppercase alphanumeric codes (e.g., `HAL-MPX-2019-0422`).
3. **Weight terms by IDF:** Tokenize non-stop words (`len > 2`) and numbers from `short_title + gold_answer`, compute `weight = log(N / (df + 1))` against `media-recap.db`.
4. **Build candidate pool:** Run FTS5 BM25 queries (top 400 passages each) for the 7 rarest terms (`OR`-joined) plus each numeric/key spelling.
5. **Rule-match passages:** A passage matches if:
   - Weighted term coverage `>= 0.45` (when keys exist) and at least one key spelling appears verbatim, **or**
   - Weighted term coverage `>= 0.62` (when no keys exist).
6. **Keep sharpest hits:** Keep passages within `0.15` of the best coverage score (`top - 0.15`), and keep the criterion only if `1 <= len(hits) <= 60`.
7. **Multi-hop issue grouping (`evidence.json`):** Group findable facts by parent `issue` (`C0..C149`). If an issue has `>= 2` facts with no single passage covering all of them, record whether all facts can be satisfied within `1` file or require `2`+ distinct files.

> **Note on Hops:** Each individual row in `questions.json` is a single atomic fact (1-hop at the question level, answerable by any of its matched passages). The **Hops** column below reports whether its **parent issue** in `evidence.json` requires **1 hop** (single passage or 1 file) or **2 hops** (combining facts across 2+ distinct files).

---

## 2. All 370 Questions, Gold Answers, Hops, Documents & Snippets

### 1. `C-198` (C76 · held-out) — London landlord consent omission
- **Gold Answer:** Schedule 4.4 omits the Great Portland Estates plc consent required by the London lease change-of-control provision.
- **Hops:** **2** — 2 hops (parent issue `C76` needs 5 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-international-and-canada-facilities-landlord-consen.xlsx` (passage `50383`, chunk/part `6`) (+2 other passage(s) in same doc)
- **Chunk / Snippet:**
> Tracker ID (text): INT-CAN-001 | Jurisdiction / City (text): London, UK | Operating Entity (text): Meridian Media UK Ltd. | Premises Address (text): 15 Great Marlborough Street, London W1F 7HL | Landlord or Workspace Licensor (text): Great Portland Estates plc | Facility Type (text): International headquarters lease | Size or Seat Count (text): 210,000 square feet | Size Numeric (number): 210000 | Size Unit (text): square feet | Expiration Date (date/text): 2032-09-29 | Rent or License Fee (currency/text): £14,800,000 annual rent | Currency (text): GBP | Rent Frequency (text): Annual | Consent/NOC Provision Summary (long text): Change-in-cont ...

### 2. `C-269` (C101 · practice) — Cavalry consent absence
- **Gold Answer:** no Cavalry Toys consent or waiver under Section 18.5 of the master toy license is present.
- **Hops:** **2** — 2 hops (parent issue `C101` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/cavalry-toys-marketing-support-settlement-correspondence-dated-august-.docx` (passage `58641`, chunk/part `16`); also matched in 2 other doc(s): `13.0 Litigation Claims and Legal Operations/13.3 Legal Holds Preservation and Records Management/legal-hold-notice-cavalry-toys-settlement-and-license-correspondence.docx`, `6.0 Commercial Contracts and Revenue Relationships/6.3 Consumer Products and Merchandising Licenses/settlement-agreement-and-mutual-release-cavalry-toys-february-2024.docx`
- **Chunk / Snippet:**
> Cavalry’s August 19, 2024 correspondence reserves all remedies under Section 6.2, including termination of exclusivity and injunctive relief. Cavalry also reserves:
> •  specific performance;
> •  all rights to enforce Section 2.1;
> •  all rights to enforce Section 2.3;
> •  all rights under the Master Toy License Agreement, including exclusivity and Licensed Field protections;
> •  all rights under the February 14, 2024 settlement agreement; and
> •  all rights, claims, defenses, offsets, credits, and remedies at law or in equity.
> Nothing in this correspondence is a waiver, election of remedies, amendment, modification, release, accord and satisfaction ...

### 3. `C-189` (C73 · practice) — News leadership retention absence
- **Gold Answer:** executed retention award agreements or term sheets for Vanessa Ortiz and Alan McPhee are absent.
- **Hops:** **2** — 2 hops (parent issue `C73` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `3.0 Capitalization Securities and Equity Awards/3.2 Equity Award Forms and Key Grants/july-2024-psu-change-in-control-treatment-approval-packet.docx` (passage `74963`, chunk/part `12`); also matched in 1 other doc(s): `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/company-cash-retention-pool-schedule-and-accounting-support-signing-ca.xlsx`
- **Chunk / Snippet:**
> The named 2023 senior leadership Target PSUs outstanding, as reflected in the 2023 Senior Leadership PSU Grant Approval Packet - 2023-2025 Performance Cycle, effective June 15, 2023, and in the stock-plan administration records, are summarized as follows:
> Participant | Target PSUs Outstanding
> Robert Ansel | 350,000
> Aisha Beaumont | 275,000
> Miriam Chao | 245,000
> Douglas Rennert | 210,000
> Gregory Halstead | 120,000
> Vanessa Ortiz | 70,000
> Alan McPhee | 30,000
> Total | 1,300,000
> The transaction model column titled “PSU settlement assumption” states 100% target for each of the named 2023 senior leadership grants listed above. The transaction model ...

### 4. `C-081` (C32 · held-out) — unauthorized RSU excess
- **Gold Answer:** the June 28, 2024 retention RSU grant exceeded the remaining 2014 Equity Incentive Plan share reserve by 2.3 million shares.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/written-consent-of-compensation-committee-approving-june-2024-retentio.docx` (passage `7416`, chunk/part `3`); also matched in 3 other doc(s): `2.0 Transaction Documents and Signing Records/2.2 Signing Ancillaries Funding and Support Agreements/meridian-media-group-board-and-compensation-committee-transaction-appr.docx`, `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/2014-equity-incentive-plan-reserve-report-q2-2024-close.xlsx`, `3.0 Capitalization Securities and Equity Awards/3.2 Equity Award Forms and Key Grants/june-28-2024-retention-rsu-grant-approval-packet.docx`
- **Matched Keys:** `2,300`, `2024-06-28`
- **Chunk / Snippet:**
> WHEREAS, Section 15 of the Meridian Media Group, Inc. 2014 Equity Incentive Plan contemplates that each Award be evidenced by a written or electronic Award Agreement;
> WHEREAS, Section 3(a) of the Meridian Media Group, Inc. 2014 Equity Incentive Plan provides: “The maximum number of shares of Class B Common Stock that may be issued pursuant to Awards under the Plan is 92,000,000.”
> WHEREAS, Section 3(d) of the Meridian Media Group, Inc. 2014 Equity Incentive Plan provides: “No Award may be granted if, after giving effect to such Award, the number of shares subject to outstanding and previously exercised Awards would exceed the Share Reserve.”
> W ...

### 5. `C-429` (C159 · practice) — MDL settlement demand
- **Gold Answer:** plaintiffs demanded $260,000,000 in cash settlement consideration in the local broadcast advertising antitrust MDL.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C159` needs 3 passages within 1 file)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/in-re-local-broadcast-advertising-antitrust-litigation-plaintiffs-medi.docx` (passage `59910`, chunk/part `2`); also matched in 2 other doc(s): `14.0 Insurance/14.1 Policies Tail Coverage and Claims/coverage-analysis-local-broadcast-advertising-antitrust-mdl-2024-d-o-e.docx`, `14.0 Insurance/14.1 Policies Tail Coverage and Claims/local-broadcast-advertising-mdl-july-2024-mediation-update-and-carrier.eml`
- **Matched Keys:** `0.26 B`
- **Chunk / Snippet:**
> The attached document is a without-prejudice plaintiffs’ mediation proposal dated July 31, 2024. It is submitted for compromise and settlement discussions only and is subject to negotiation of a long-form settlement agreement, class notice, court approval, and entry of final judgment. No settlement would be binding unless and until authorized representatives execute definitive settlement documentation and the United States District Court for the Northern District of Illinois grants the required approvals.
> Plaintiffs’ Monetary Demand
> Plaintiffs’ proposal presents a cash settlement demand and a separate request for class counsel fees and litiga ...

### 6. `C-087` (C35 · practice) — Coastline registered Class A shares
- **Gold Answer:** only 40,750,000 Class A shares were registered to Coastline Amusements Holdings, LLC.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C35` needs 3 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.1 Entity Organization/meridian-media-group-capital-stock-ownership-register-july-8-2024-reco.xlsx` (passage `1227`, chunk/part `19`); also matched in 7 other doc(s): `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/coastline-voting-support-agreement-covered-shares-approval-packet.docx`, `2.0 Transaction Documents and Signing Records/2.2 Signing Ancillaries Funding and Support Agreements/voting-and-support-agreement-coastline-amusements-holdings-llc.docx`, `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-media-group-class-a-registered-holder-ledger-extract-record-d.xlsx` (+4 more)
- **Matched Keys:** `40,750`
- **Chunk / Snippet:**
> Aggregate line no. (number) | Aggregate item (text) | Stockholder name or group (text) | Stock class (text) | Ticker (text) | CUSIP (text) | Share count (formula/number) | Record date (date) | Calculation basis (text)
> Aggregate line no. (number): 1 | Aggregate item (text): Class A shares registered to Coastline Amusements Holdings, LLC | Stockholder name or group (text): Coastline Amusements Holdings, LLC | Stock class (text): Meridian Class A Common Stock | Share count (formula/number): 40750000 | Record date (date): 2024-07-08 | Calculation basis (text): Registered-holder line from 04_Registered_Holder_Register
> Aggregate line no. (number): ...

### 7. `C-184` (C71 · practice) — New York WARN notice absence
- **Gold Answer:** 90-day New York WARN notices dated no later than August 17, 2024 are absent for the Project Horizon November 15, 2024 New York separations.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `8.0 Employment Labor and Benefits/8.5 Workforce Planning and WARN/project-horizon-phase-2-new-york-hq-workforce-appendix.docx` (passage `176165`, chunk/part `60`)
- **Matched Keys:** `2024-08-17`, `2024-11-15`
- **Chunk / Snippet:**
> 1290 Sixth Avenue, New York, NY 10104 | Meridian Cable Networks Group, LLC | MCNG programming; Corporate G&A; Advertising-sales | 312 | November 15, 2024
> Total |  |  | 312 | 
> The Consolidated Global Headcount by Entity and Work Location - 2024-06-30 shows 5,200 active employees in the New York, NY location group at 1290 Sixth Avenue, New York, NY 10104, USA. The Phase 2 New York HQ affected population of 312 roles is a subset of that baseline.
> For implementation planning, Meridian HR will use the worksite summary to align notice planning, employee communications, payroll administration, benefits materials, systems access, equipment return and ...

### 8. `C-176` (C69 · practice) — Chao retention award
- **Gold Answer:** Miriam Chao's retention award amount is $9,500,000.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/compensation-committee-meeting-minutes-august-2024-retention-program-s.docx` (passage `2279`, chunk/part `22`); also matched in 10 other doc(s): `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/compensation-committee-meeting-minutes-preliminary-retention-award-all.docx`, `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/written-consent-of-compensation-committee-project-lighthouse-cash-rete.docx`, `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/section-6-12-company-cash-retention-pool-allocation-schedule.xlsx` (+7 more)
- **Matched Keys:** `9,500`
- **Chunk / Snippet:**
> The Committee confirmed that the approved $8,000,000 cash retention award for Robert Ansel remains on the final allocation schedule. The Committee further confirmed that the approved $9,500,000 cash retention award for Miriam Chao remains on the final allocation schedule, the approved $9,500,000 cash retention award for Aisha Beaumont remains on the final allocation schedule, the approved $8,000,000 cash retention award for Douglas Rennert remains on the final allocation schedule, and the approved $6,000,000 cash retention award for Gregory Halstead remains on the final allocation schedule.
> The named senior leadership awards total $41,000,000 ...

### 9. `C-131` (C52 · held-out) — StreamOne Free clip conflict
- **Gold Answer:** StreamOne Free made Verve, Twist, Junior Jam, Chuckle, and Trace clips available in an advertising-supported free tier despite PrismStream's exclusive vMVPD/FAST clip-syndication rights.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/prismstream-digital-vmvpd-carriage-and-digital-clipping-agreement.docx` (passage `118945`, chunk/part `9`); also matched in 1 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/prismstream-fast-clip-syndication-side-letter.docx`
- **Chunk / Snippet:**
> 13.  “Covered Clips” means short-form clips from programming on the Covered Networks, including segments, highlights, excerpts, recaps, promotional clips and social or video syndication units, subject to the duration, source, edit, metadata, approval, rights-flag and takedown standards set forth in Section 7 and Exhibit E.
> 14.  “Covered Networks” has the meaning set forth in Section 7.1 for digital clipping purposes and, for carriage purposes, includes the MBN, Verve, Twist, Junior Jam, Chuckle and Trace services identified in Schedule 3.1, as applicable in context.
> 15.  “DVR” means digital video recording functionality, whether stored locall ...

### 10. `C-416` (C154 · held-out) — omitted tax positions
- **Gold Answer:** Section 4.15 does not disclose Pennsylvania sales tax, Chicago amusement tax, Washington sales tax, Section 174, transfer-pricing documentation, Georgia income tax, Tennessee franchise/excise tax, or Colorado income tax issues.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/agreement-and-plan-of-merger-meridian-media-group-inc-july-8-2024.docx` (passage `64885`, chunk/part `92`); also matched in 3 other doc(s): `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/meridian-media-group-disclosure-schedules-to-agreement-and-plan-of-mer.docx`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/tax-disclosure-schedule-q-a-filed-returns-and-tax-workpapers.eml`, `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/fy2023-tax-provision-and-indirect-tax-utp-support.xlsx`
- **Chunk / Snippet:**
> No material written claim has been made by a Taxing Authority in a jurisdiction where the Company or any Subsidiary does not file Tax Returns that it is or may be subject to taxation by that jurisdiction. There are no material Tax audits, examinations or Proceedings pending with respect to the Company or any Subsidiary except as set forth on Schedule 4.23.
> Schedule 4.23 lists 2022 New York City commercial rent tax audit, 2023 California payroll tax notice and 2021 UK VAT refund inquiry. Schedule 4.23 does not list Pennsylvania sales tax, Chicago amusement tax, Washington sales tax, Section 174, transfer-pricing documentation, Georgia income t ...

### 11. `C-005` (C1 · practice) — Ironford no accrued success fee
- **Gold Answer:** the June 30, 2024 trial balance recorded $0.0 million of accrued Ironford success fee.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/advisor-fee-add-back-q-a-blackthorne-and-ironford-success-fees.eml` (passage `68136`, chunk/part `1`); also matched in 5 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/ltm-june-30-2024-adjusted-oibda-and-transaction-expense-support.xlsx`, `4.0 Financial Reporting and Accounting/4.2 Management Accounts General Ledger and Segment Reporting/ltm-june-30-2024-adjusted-oibda-bridge-and-transaction-cost-addbacks.xlsx`, `4.0 Financial Reporting and Accounting/4.2 Management Accounts General Ledger and Segment Reporting/meridian-media-group-consolidated-trial-balance-june-30-2024-close.xlsx` (+2 more)
- **Matched Keys:** `0`, `2024-06-30`
- **Chunk / Snippet:**
> Engagement letter references:
> For Blackthorne Cross & Co., the Blackthorne engagement letter dated April 26, 2024 identifies the relevant fee as the $22.0 million Success Fee and provides that “The Success Fee shall be earned and payable only upon consummation of the Transaction.”
> For Ironford Advisors LLC, the Ironford engagement letter dated June 3, 2024 identifies the relevant fee as the $5.5 million Transaction Fee and provides that “The Transaction Fee is contingent upon and payable at the closing of a Change of Control Transaction.”
> June 30 trial balance tie-out:
> The June 30, 2024 trial balance shows accrued Blackthorne success fee of $ ...

### 12. `C-013` (C5 · practice) — non-paying accounts in paid KPI
- **Gold Answer:** 4.3 million accounts included in the StreamOne paid-subscriber KPI were not currently paying as of T=0.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.3 Adjusted OIBDA Forecasts and KPIs/streamone-subscriber-kpi-reconciliation-to-transaction-materials-signi.xlsx` (passage `90098`, chunk/part `33`) (+1 other passage(s) in same doc)
- **Matched Keys:** `4,300`
- **Chunk / Snippet:**
> XW-006 | 2024-08-22 | paid subscribers at signing | 72,000,000 | 72000000 | accounts | Project Lighthouse Management Presentation - Company Overview and Transaction Rationale | Transaction Overview KPI Summary | StreamOne Paid Subscriber KPI Certificate - June 30, 2024 | Certificate Summary | KPI-002 - Wholesale bundle accounts with monthly net fee greater than $1.00 | 6800000 | -65200000 | Wholesale bundle component supports the certificate definition underlying the headline KPI.
> XW-007 | 2024-08-22 | paid subscribers at signing | 72,000,000 | 72000000 | accounts | Project Lighthouse Management Presentation - Company Overview and Transaction ...

### 13. `C-344` (C129 · practice) — cancellation channel restriction
- **Gold Answer:** the StreamOne annual bundle cancellation option in account settings says to cancel by calling customer care or starting chat.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.3 Product Marketing and Consumer Compliance/cancelflow-annualbundle-2024-06-streamone-palisade-annual-bundle.docx` (passage `17500`, chunk/part `28`); also matched in 2 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.3 Product Marketing and Consumer Compliance/streamone-annual-bundle-cancellation-ux-specification.docx`, `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.3 Product Marketing and Consumer Compliance/streamone-plus-palisade-annual-bundle-terms-checkout-and-cancellation-.docx`
- **Chunk / Snippet:**
> The account-settings page is the primary subscriber entry point for Annual Bundle cancellation. The cancellation module must be available from account settings without requiring the subscriber to search the help center. The subscriber must be able to identify the Annual Bundle, review the renewal date and understand the available cancellation routes before entering chat or calling customer care.
> The Annual Bundle cancellation path does not present an active self-service cancellation button. Instead, account settings routes the subscriber to customer care or chat. The required account-settings cancellation option text is:
> “To cancel this bundl ...

### 14. `C-219` (C83 · practice) — Mumbai security deposit
- **Gold Answer:** Radius Developers may forfeit the INR 21 crore security deposit for failure to obtain the required NOC.
- **Hops:** **2** — 2 hops (parent issue `C83` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/lease-agreement-one-bkc-mumbai-india-operations-radius-developers.docx` (passage `50036`, chunk/part `74`)
- **Chunk / Snippet:**
> Landlord may condition any NOC on: no uncured monetary default; confirmation that the Security Deposit remains at INR 21 crore or is topped up after lawful application; written assumption, acknowledgement or confirmation by Tenant or the resulting entity; confirmation that the Permitted Use remains unchanged; delivery of updated fire, life-safety, environmental and insurance certificates; confirmation that Rent and charges are current; and such other reasonable conditions as are necessary to protect Landlord’s rights under this Lease.
> Any NOC shall be limited to the specific transaction described in Tenant’s request and shall not constitute c ...

### 15. `C-224` (C85 · practice) — Toronto licensed seats
- **Gold Answer:** the Toronto WorkHaven workspace license covers 220 dedicated seats.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C85` needs 3 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/streamone-manager-consent-toronto-engineering-workspace-operating-dele.docx` (passage `7302`, chunk/part `4`); also matched in 11 other doc(s): `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/canada-withholding-tax-workpapers-fy2021-fy2023-toronto-engineering-su.xlsx`, `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/streamone-media-services-llc-2024-irs-form-6166-and-canada-services-tr.docx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/schedule-4-17-a-owned-real-property-and-material-leased-real-property-.xlsx` (+8 more)
- **Chunk / Snippet:**
> NOW, THEREFORE, BE IT RESOLVED, that the following resolutions are adopted effective as of June 24, 2024.
> Definitions
> For purposes of this written consent and the resolutions set forth herein, the following terms have the meanings stated below. References to sections, schedules, and provisions are references to the Workspace License unless otherwise expressly stated.
> “Company” or “StreamOne” means StreamOne Media Services, LLC, a Delaware limited liability company.
> “Manager” or “Meridian” means Meridian Media Group, Inc., a Delaware corporation, acting as parent and manager of StreamOne.
> “Workspace License” means the WorkHaven Canada Workspac ...

### 16. `C-104` (C41 · practice) — Junior Jam acquisition approval absence
- **Gold Answer:** no MCNG manager written consent or minutes approve the April 6, 2021 Junior Jam acquisition.
- **Hops:** **2** — 2 hops (parent issue `C41` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/junior-jam-brand-acquisition-tax-basis-memorandum.docx` (passage `45020`, chunk/part `2`); also matched in 2 other doc(s): `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/junior-jam-performance-participation-unit-plan-and-2024-unit-schedule.docx`, `7.0 Content Rights Intellectual Property and Technology/7.3 Trademarks and Brand Control/trademark-assignment-junior-jam-network-brand-meridian-media-group-to-.docx`
- **Matched Keys:** `2021-04-06`
- **Chunk / Snippet:**
> Transaction document reviewed | Junior Jam Brand Acquisition Agreement dated April 6, 2021
> Business owner | Meridian Cable Networks Group, LLC
> Taxpayer parent | Meridian Media Group, Inc.
> Tax advisor | Ferran & Locke LLP
> Internal tax file location | 11.0 Tax/11.4 Intercompany, Transfer Pricing and Withholding
> Internal file reference | Junior Jam / MCNG / Tax Basis / 2021-04-30
> Primary purpose | Acquisition tax-basis classification, purchase price allocation support, and post-acquisition basis tracking for the Junior Jam business
> Circulation.
> Name | Role | Organization | Circulation purpose
> Robert Ansel | CFO | Meridian Media Group, Inc. | Fin ...

### 17. `C-453` (C167 · practice) — Cavalry spend booked
- **Gold Answer:** Meridian IP had booked only $6.1 million of qualifying Cavalry settlement marketing support as of August 15, 2024.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C167` needs 4 passages within 1 file)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/cavalry-toys-cure-notice-under-february-2024-settlement-agreement.eml` (passage `55089`, chunk/part `1`); also matched in 8 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/cavalry-toys-marketing-support-settlement-correspondence-dated-august-.docx`, `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/cavalry-toys-settlement-agreement-notice-august-19-2024.eml`, `13.0 Litigation Claims and Legal Operations/13.3 Legal Holds Preservation and Records Management/cavalry-toys-license-and-settlement-preservation-log-august-2024.xlsx` (+5 more)
- **Matched Keys:** `6,100`, `2024-08-15`
- **Chunk / Snippet:**
> - Section 2.3 requires qualifying spend to be documented by invoices, insertion orders or purchase orders identifying the applicable franchise and campaign.
> - Section 6.2 permits Cavalry to seek specific performance, injunctive relief and termination of exclusivity upon uncured material breach.
> The August 15, 2024 marketing spend ledger reflects the following qualifying spend booked to date:
> Ledger date        Franchise                         Amount listed
> August 15, 2024   Kaiju Legion                      $3,800,000
> August 15, 2024   Iron Vanguard                    $2,300,000
> August 15, 2024   Total qualifying spend booked     $6,100,000 ...

### 18. `C-486` (C177 · practice) — Cavalry exclusive field
- **Gold Answer:** Cavalry holds exclusive worldwide rights for toys, games, action figures, construction sets, collectibles, plush, role-play items, interactive figures, and digitally connected toy products based on Iron Vanguard and Kaiju Legion.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C177` needs 4 passages within 1 file)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.3 Product Marketing and Consumer Compliance/junior-jam-kaiju-legion-toy-drop-campaign-creative-approval.docx` (passage `17925`, chunk/part `9`); also matched in 16 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.3 Product Marketing and Consumer Compliance/kaiju-legion-monster-march-merchandise-landing-page-capture-2024-04-30.docx`, `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/california-digital-subscription-and-merchandise-taxability-export-2024.txt`, `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/fy2023-meridian-ip-royalty-receipts-state-apportionment-methodology-wo.xlsx` (+13 more)
- **Chunk / Snippet:**
> Relevant agreement references include the following:
> 1.  Section 1.6, “Licensed Field,” includes toys, games, action figures, construction sets, collectibles, plush, role-play items, interactive figures, and digitally connected toy products.
> 2.  Section 1.7, “Licensed Marks,” identifies:
> •  Iron Vanguard, U.S. Trademark Registration No. 4,982,117.
> •  Kaiju Legion, U.S. Trademark Registration No. 5,701,229.
> 3.  Section 2.1, “Exclusive License Grant,” grants Cavalry the exclusive worldwide right to manufacture, distribute, advertise and sell Licensed Products based on Iron Vanguard and Kaiju Legion in the Licensed Field.
> 4.  Section 2.2 confirm ...

### 19. `C-094` (C37 · practice) — Palisade earnout acceleration amount
- **Gold Answer:** the remaining Palisade earnout accelerates at the $120,000,000 Target Earnout Amount on a Meridian parent change of control before December 31, 2025.
- **Hops:** **2** — 2 hops (parent issue `C37` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/palisade-networks-acquisition-tax-attribute-memorandum.docx` (passage `46823`, chunk/part `14`); also matched in 11 other doc(s): `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/palisade-networks-contingent-consideration-tax-memorandum.docx`, `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/streamone-media-services-acquisition-tax-basis-memorandum.docx`, `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/trace-brand-acquisition-tax-basis-memorandum.docx` (+8 more)
- **Matched Keys:** `0.12 B`, `2025-12-31`
- **Chunk / Snippet:**
> The agreement records the acquisition by Meridian of Palisade Networks, Inc. and the Palisade premium linear pay-TV and Palisade+ streaming business from Westport Pay Media Holdings. The transaction was structured as a purchase and sale of all outstanding equity interests of Palisade Networks, Inc. Under Section 2.1 — Purchase and Sale of Company Equity Interests, Seller transfers all Company Equity Interests to Meridian.
> The agreement also includes contingent consideration provisions that are relevant for acquisition tax basis tracking. Under Section 2.8(a) — Earnout Eligibility and Target Earnout Amount, the Target Earnout Amount is $120,00 ...

### 20. `C-045` (C19 · practice) — MDL escrow or indemnity
- **Gold Answer:** escrow or a specific indemnity for the $128 million local broadcast advertising antitrust MDL settlement exposure.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-august-18-2024-risk-management-meeting.docx` (passage `3552`, chunk/part `40`); also matched in 2 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/in-re-local-broadcast-advertising-antitrust-litigation-mediator-settle.docx`, `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/june-30-2024-legal-accrual-and-settlement-reserve-detail.xlsx`
- **Matched Keys:** `0.128 B`
- **Chunk / Snippet:**
> The directors discussed settlement posture for In re Local Broadcast Advertising Antitrust Litigation, MDL No. 3081. Mr. Ansel reviewed his recommendation to authorize settlement authority up to $128,000,000 for MDL No. 3081. The Board considered the relationship between the requested authority and Meridian’s disclosed exposure range of $75,000,000 to $220,000,000, the uncertainty of insurance recovery, and the benefits of allowing management and counsel to continue mediation communications within a defined authority. The Board also discussed accounting, disclosure and transaction-timing considerations associated with any potential settlement ...

### 21. `C-074` (C30 · held-out) — transfer agent Class B shares
- **Gold Answer:** the transfer agent report shows 646,250,000 Class B shares issued and outstanding as of July 8, 2024.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C30` needs 3 passages within 1 file)
- **Answering Doc:** `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-media-group-signing-capitalization-table-july-8-2024.xlsx` (passage `72497`, chunk/part `11`); also matched in 1 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/equity-awards-stock-ledger-and-transaction-equity-support.xlsx`
- **Matched Keys:** `646,250`, `2024-07-08`
- **Chunk / Snippet:**
> Source line no. (number): 4 | Source document or schedule (text): Meridian Media Group Signing Approval Transfer Agent Report - 2024-07-08 | Source date (date): 2024-07-08 | Source sheet / section / schedule (text): 03_Signing_Outstanding_Summary | Workbook field supported (text): Transfer agent reconciliation tab shows Class B Common Stock issued and outstanding as of July 8, 2024 | Source value (number/text/currency): 646250000 | Workbook destination sheet (text): 04_TA_Reconciliation
> Source line no. (number): 5 | Source document or schedule (text): Meridian Media Group Signing Approval Transfer Agent Report - 2024-07-08 | Source date (date ...

### 22. `C-021` (C9 · practice) — no PrismStream MFN waiver
- **Gold Answer:** no executed PrismStream waiver or amendment exists for MFN rights arising from the July 1, 2024 Cablecrest rate amendment.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.2 Management Accounts General Ledger and Segment Reporting/fy2025-fy2026-distributor-revenue-forecast-cablecrest-and-prismstream.xlsx` (passage `82096`, chunk/part `7`); also matched in 3 other doc(s): `4.0 Financial Reporting and Accounting/4.3 Adjusted OIBDA Forecasts and KPIs/prismstream-vmvpd-revenue-forecast-fy2025-fy2026.xlsx`, `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/prismstream-digital-2025-rate-card-and-mfn-billing-support.xlsx`, `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/cablecrest-communications-first-amendment-to-retransmission-and-carria.docx`
- **Matched Keys:** `2024-07-01`
- **Chunk / Snippet:**
> Sheet Name (text): Cablecrest_Rate_Amendment | Purpose (text): Cablecrest rate amendment impact schedule effective July 1, 2024. | Primary Data Type (text): Rate-impact calculation | Key Output / Tie-Out (text): Weighted net effective rate reduction versus prior Cablecrest rate card: 9.5%
> Sheet Name (text): PrismStream_Assumptions | Purpose (text): PrismStream agreement term, minimum guarantee and forecast notes. | Primary Data Type (text): Forecast assumptions | Key Output / Tie-Out (text): Agreement term October 1, 2023 through September 30, 2026; rates held flat
> Sheet Name (text): PrismStream_Min_Guarantee | Purpose (text): Monthly and per ...

### 23. `C-088` (C35 · practice) — Sarah individual Class A shares
- **Gold Answer:** 250,000 Class A shares were registered directly to Sarah Ellery-Whitmore.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C35` needs 3 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.1 Entity Organization/meridian-media-group-capital-stock-ownership-register-july-8-2024-reco.xlsx` (passage `1219`, chunk/part `11`); also matched in 9 other doc(s): `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/coastline-voting-support-agreement-covered-shares-approval-packet.docx`, `2.0 Transaction Documents and Signing Records/2.2 Signing Ancillaries Funding and Support Agreements/voting-and-support-agreement-coastline-amusements-holdings-llc.docx`, `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-media-group-class-a-registered-holder-ledger-extract-record-d.xlsx` (+6 more)
- **Matched Keys:** `0.25 M`
- **Chunk / Snippet:**
> Register line no. (number): 1 | Stockholder name (text): Coastline Amusements Holdings, LLC | Stock class (text): Meridian Class A Common Stock | Share count (number): 40750000 | Record date (date): 2024-07-08 | Line type (text): Registered holder | Included in class outstanding total (text): Yes - additive detail | Source or basis (text): Record-date ownership register
> Register line no. (number): 2 | Stockholder name (text): Sarah Ellery-Whitmore | Stock class (text): Meridian Class A Common Stock | Share count (number): 250000 | Record date (date): 2024-07-08 | Line type (text): Registered holder | Included in class outstanding total (text) ...

### 24. `C-272` (C103 · practice) — Vistari change-of-control consent
- **Gold Answer:** Vistari Section 15.7(a) requires prior written consent for a Change in Control of Meridian Pictures or Meridian Media Group to a Major Studio or subscription streaming platform.
- **Hops:** **2** — 2 hops (parent issue `C103` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/vistari-matter-recoupment-cap-and-damages-summary-q2-2024.xlsx` (passage `57785`, chunk/part `6`); also matched in 10 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-vistari-litigation-exposure-assessment-august-2024.docx`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/commercial-consent-schedule-q-a-material-contracts-review.eml`, `7.0 Content Rights Intellectual Property and Technology/7.1 Film Television and News Rights/afterimage-copyright-registration-and-chain-of-title-packet.docx` (+7 more)
- **Chunk / Snippet:**
> Agreement (text): Vistari Studios International Distribution and Sublicensing Agreement | Agreement Date (date): 2016-09-30 | Section (text): Agreement Date | Workbook Heading / Provision Type (text): Agreement date | Provision Text / Heading (text): The Vistari agreement date is September 30, 2016. | Related Calculation or Sheet (text): Q2 2024 Recoupment
> Agreement (text): Vistari Studios International Distribution and Sublicensing Agreement | Agreement Date (date): 2016-09-30 | Section (text): Section 15.7(a) | Workbook Heading / Provision Type (text): Assignment; Change in Control | Provision Text / Heading (text): Meridian Pictures shall ...

### 25. `C-008` (C3 · practice) — StreamOne amortization-policy impact
- **Gold Answer:** the July 1, 2023 StreamOne amortization-method change reduced FY2023 amortization expense by $312.0 million.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.3 Adjusted OIBDA Forecasts and KPIs/content-impairment-and-development-abandonment-assessment-policy-2024-.docx` (passage `86256`, chunk/part `35`); also matched in 2 other doc(s): `4.0 Financial Reporting and Accounting/4.3 Adjusted OIBDA Forecasts and KPIs/streamone-original-series-amortization-policy-update-july-2023.docx`, `4.0 Financial Reporting and Accounting/4.6 Content Economics Ultimates and Incentives/streamone-original-series-content-amortization-ledger-fy2023.xlsx`
- **Matched Keys:** `0.312 B`, `2023-07-01`
- **Chunk / Snippet:**
> •  Change in participation, residual, distribution cost, or delivery cost assumptions that affects expected recovery.
> •  Revised management plan for remaining exploitation of a title, season, or project.
> The required true-up package must include:
> 1.  Prior approved ultimate revenue.
> 2.  Revised approved ultimate revenue.
> 3.  Explanation of variance.
> 4.  Impact on amortization, recoverability, and impairment assessment.
> 5.  Business-unit finance approval.
> 6.  FP&A review.
> 7.  Controller sign-off.
> The close-package category label must be Ultimate-Revenue Assumption True-Up. This label must be used whether the true-up results in an impairment, c ...

### 26. `C-053` (C23 · practice) — downgrade covenant step-down
- **Gold Answer:** a downgrade below investment grade would step the CBT revolver maximum consolidated net leverage ratio down to 3.0x at the next test date.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C23` needs 2 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-march-28-2024-regular-meeting.docx` (passage `4881`, chunk/part `28`); also matched in 4 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/debt-covenant-and-financing-obligation-support-june-30-2024.xlsx`, `5.0 Debt Treasury and Financing/5.1 Existing Debt Instruments and Covenant Compliance/cbt-revolving-credit-facility-june-30-2024-covenant-certificate-and-ra.eml`, `5.0 Debt Treasury and Financing/5.1 Existing Debt Instruments and Covenant Compliance/moody-s-investors-service-review-for-downgrade-initiated-meridian-july.eml` (+1 more)
- **Chunk / Snippet:**
> The Board discussed ratings and covenant monitoring. Mr. Ansel noted that the secured revolver rating was BBB- / Baa3, the senior unsecured notes rating was BB+ / Ba1, and the subordinated notes rating was BB / Ba2. He also reviewed the springing net-leverage covenant under the revolver, which is 3.5× and steps down to 3.0× at the next test date upon a downgrade below investment grade by either agency. Management reported that covenant monitoring, ratings dialogue and lender communications would continue in the ordinary course.
> Mr. Ansel discussed ordinary-course treasury operations, bank signatory updates following the March 15 Office of the ...

### 27. `C-242` (C91 · practice) — Culver City excavation restriction
- **Gold Answer:** the recorded environmental covenant prohibits excavation or soil disturbance more than eight feet below existing grade without prior agency approval.
- **Hops:** **2** — 2 hops (parent issue `C91` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/alta-nsps-land-title-survey-5555-melrose-studios-2024-update.docx` (passage `48173`, chunk/part `32`); also matched in 4 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/owner-s-title-policy-5555-melrose-studios.docx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/recorded-environmental-covenant-5555-melrose-studios.docx`, `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/melrose-studios-environmental-management-and-soil-vapor-control-plan.docx` (+1 more)
- **Chunk / Snippet:**
> Oversight Agency | California Department of Toxic Substances Control
> Property | 5555 Melrose Studios, Culver City, CA 90232
> Prior Deed Reference | Grant Deed dated August 31, 1998, recorded as Los Angeles County Instrument No. 98-1537442
> Restricted Area | Stages 9 through 14 and former Building B-14 source area
> APNs Affected | 4206-001-015, 4206-001-016, 4206-001-017, 4206-001-018, 4206-001-019, 4206-001-020
> The following covenant terms are included in the Schedule B notes block:
> •  Section 3(a): “Owner shall not excavate or disturb soil more than eight feet below existing grade without prior written approval of the oversight agency identifie ...

### 28. `C-069` (C28 · held-out) — missing $500 million commitment
- **Gold Answer:** no executed subscription agreement, equity commitment letter, or binding funding commitment exists for the remaining $500,000,000 of the stated $1.5 billion primary equity injection.
- **Hops:** **2** — 2 hops (parent issue `C28` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-special-committee-minutes-july-6-2024.docx` (passage `6545`, chunk/part `49`); also matched in 25 other doc(s): `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/halcyon-pictures-holdings-member-written-consent-approving-project-lig.docx`, `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/meridian-stockholder-letter-voting-instructions-and-board-recommendati.docx`, `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/post-merger-pro-forma-capitalization-and-management-incentive-reserve-.xlsx` (+22 more)
- **Matched Keys:** `0.5 B`, `1,500,000`
- **Chunk / Snippet:**
> Public Class B Consideration | Stated value of $15.00 per Class B share; aggregate public Class B consideration of $4,500,000,000; cash portion of $2,750,000,000; stock portion of $1,750,000,000 | Section 2.5; Exhibit C | Applies to eligible, non-excluded Meridian Class B shares as provided in the proposed Agreement and Plan of Merger.
> Sponsor Primary Investment | $1,500,000,000 primary equity injection; stated Class B issuance value of $15.00 per share | Section 2.6; Exhibit B; Exhibit C | Primary equity injection into the post-close combined entity.
> Sponsor Commitments | Lantern Ridge Capital Partners V, L.P. — $300,000,000; Northwind Growt ...

### 29. `C-421` (C156 · held-out) — Section 6.5 notice covenant
- **Gold Answer:** Merger Agreement Section 6.5(a) requires written notice within two Business Days after Knowledge of material Proceedings, demand letters, subpoenas, civil investigative demands, regulatory inquiries, or written claims.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-august-22-2024-special-meeting.docx` (passage `3628`, chunk/part `26`); also matched in 10 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/mbn-news-production-media-retention-schedule-2024.docx`, `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/post-signing-claims-and-regulatory-inquiry-matter-log-august-2024.xlsx`, `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/corliss-whitfield-engagement-letter-stockholder-demands-and-special-co.docx` (+7 more)
- **Chunk / Snippet:**
> Section 6.2 was being used to guide post-go-shop process and matching-rights procedures. HRV noted that, although the go-shop and matching-bid period concluded on August 22, 2024, any post-window process matters would continue to be reviewed against the applicable procedures and Board approval requirements in the Agreement and Plan of Merger.
> Section 6.4 was being used to coordinate access to information, including VDR access, diligence requests, Q&A responses and the treatment of materials that are restricted, privileged, competitively sensitive or otherwise subject to special handling.
> Section 6.5(a) was being used to track written notice r ...

### 30. `C-266` (C100 · held-out) — PrismStream monthly guarantee
- **Gold Answer:** the PrismStream Minimum Annual Guarantee is payable in equal monthly installments of $18,000,000.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C100` needs 2 passages within 1 file)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.2 Management Accounts General Ledger and Segment Reporting/fy2025-fy2026-distributor-revenue-forecast-cablecrest-and-prismstream.xlsx` (passage `82102`, chunk/part `13`); also matched in 5 other doc(s): `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/prismstream-digital-minimum-guarantee-billing-schedule-fy2025-fy2026.xlsx`, `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/prismstream-digital-authentication-and-ad-insertion-technical-amendmen.docx`, `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/prismstream-digital-subscriber-data-sharing-addendum.docx` (+2 more)
- **Matched Keys:** `18 M`
- **Chunk / Snippet:**
> Subscriber Month: Forecast MFN Adjustment | One qualified subscriber for one monthly billing period.: Forecast adjustment line for most-favored-nations pricing effects in the forecast period. | Counterparty_Rates; Cablecrest_Rate_Amendment: MFN_Adjustments; Distributor_Revenue_Forecast
> Subscriber Month: Recognized Forecast Revenue | One qualified subscriber for one monthly billing period.: Forecast revenue after rate amendment impacts and MFN adjustments, with minimum guarantee comparisons separately presented where applicable. | Counterparty_Rates; Cablecrest_Rate_Amendment: Distributor_Revenue_Forecast; PrismStream_Forecast
> Subscriber Month ...

### 31. `C-268` (C101 · practice) — Cavalry unrecouped minimum guarantee
- **Gold Answer:** Cavalry's unrecouped Guaranteed Minimum Royalty balance was $140,000,000 as of Q2 2024.
- **Hops:** **2** — 2 hops (parent issue `C101` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `7.0 Content Rights Intellectual Property and Technology/7.2 Franchise Co-Financing and Participations/cavalry-toys-iron-vanguard-and-kaiju-legion-royalty-and-guarantee-reco.xlsx` (passage `142769`, chunk/part `3`) (+3 other passage(s) in same doc)
- **Matched Keys:** `0.14 B`
- **Chunk / Snippet:**
> Reporting currency: Unrecouped Guaranteed Minimum Royalty balance | USD: $140,000,000 | All currency amounts shown in U.S. dollars: $480,000,000 less $340,000,000 as of June 30, 2024
> Reporting currency: Workbook storage path | USD: 7.0 Content Rights, Intellectual Property and Technology/7.2 Franchise Co-Financing and Participations | All currency amounts shown in U.S. dollars: Workbook repository path
> [Sheet Agreement Terms and Definitions]
> Agreement Reference (text) | Term / Field (text) | Value (text) | Workbook Use (text) | Linked Workbook Area (text)
> Agreement Reference (text): Preamble | Term / Field (text): Agreement parties | Value (t ...

### 32. `C-130` (C52 · held-out) — PrismStream clip exclusivity end date
- **Gold Answer:** the PrismStream Clip Exclusivity Period ends on December 31, 2027.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/prismstream-digital-authentication-and-ad-insertion-technical-amendmen.docx` (passage `118817`, chunk/part `67`); also matched in 1 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/prismstream-fast-clip-syndication-side-letter.docx`
- **Matched Keys:** `2027-12-31`
- **Chunk / Snippet:**
> 11. No Waiver of MFN, Change-of-Control or Clip-Exclusivity Provisions
> 11.1 Express No-Waiver Clause
> This Amendment does not waive any MFN, change-of-control or clip-exclusivity provision in the base agreement.
> Nothing in this Amendment waives, amends, limits, conditions or otherwise affects PrismStream’s rights under Agreement Section 6.6 regarding rate parity / MFN, including Agreement Section 6.6(a) Top-Five MVPD Net Effective Rate Protection.
> Nothing in this Amendment waives, amends, limits, conditions or otherwise affects PrismStream’s rights under Agreement Section 12.4 regarding Change of Control termination, including the provisions a ...

### 33. `C-260` (C98 · held-out) — Skyband non-renewal deadline
- **Gold Answer:** the Skyband 180-day non-renewal deadline was July 4, 2024.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/skyband-satellite-systems-june-2024-subscriber-remittance-and-renewal-.xlsx` (passage `99504`, chunk/part `2`); also matched in 1 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/skyband-dbs-carriage-rate-exhibit-a-and-renewal-schedule.docx`
- **Matched Keys:** `2024-07-04`
- **Chunk / Snippet:**
> Control Field (text): Initial Term | Control Value (text/number/date): January 1, 2020 through December 31, 2024 | Linked Sheet or Formula (text): 02 Term Renewal Calendar initial term row | Effective Date (date): 2024-06-30
> Control Field (text): Renewal mechanics | Control Value (text/number/date): The agreement automatically renews for one additional five-year Renewal Term unless written non-renewal is delivered not later than 180 days before expiration of the Initial Term. | Linked Sheet or Formula (text): 02 Term Renewal Calendar renewal mechanics | Effective Date (date): 2024-06-30
> Control Field (text): Initial Term expiration date | Con ...

### 34. `C-452` (C167 · practice) — Cavalry marketing support obligation
- **Gold Answer:** Meridian IP must fund at least $22,000,000 of incremental marketing support for Kaiju Legion and Iron Vanguard by December 31, 2024.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C167` needs 4 passages within 1 file)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/cavalry-toys-cure-notice-under-february-2024-settlement-agreement.eml` (passage `55088`, chunk/part `0`); also matched in 7 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/cavalry-toys-marketing-support-settlement-correspondence-dated-august-.docx`, `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/cavalry-toys-settlement-agreement-notice-august-19-2024.eml`, `13.0 Litigation Claims and Legal Operations/13.3 Legal Holds Preservation and Records Management/legal-hold-notice-cavalry-toys-settlement-and-license-correspondence.docx` (+4 more)
- **Matched Keys:** `22 M`, `2024-12-31`
- **Chunk / Snippet:**
> From: "Cavalry Toys & Consumer Products", "Inc." <notices@cavalrytoys.com>
> To: "Meridian IP Holdings", LLC <legal@meridianip.com>
> Date: Mon, 19 Aug 2024 10:18:00 -0700
> Subject:  Cure Notice Regarding Kaiju Legion and Iron Vanguard Marketing Support
> Message-ID: <20240819-cavalry-cure-notice@cavalrytoys.com>
> MIME-Version: 1.0
> Content-Type: multipart/mixed; boundary="CavalryNotice-20240819"
> --CavalryNotice-20240819
> Content-Type: text/plain; charset="UTF-8"
> Content-Transfer-Encoding: 8bit
> Meridian IP Legal Department,
> Cavalry Toys & Consumer Products, Inc. hereby provides Meridian IP Holdings, LLC with the attached cure notice dated August 19, 20 ...

### 35. `C-158` (C63 · practice) — California contractor payments
- **Gold Answer:** 2023 plus first-half 2024 cash payments to the LA/Culver City contractor cohort totaled $29.5 million before penalties or benefits.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C63` needs 2 passages within 1 file)
- **Answering Doc:** `8.0 Employment Labor and Benefits/8.3 Contractors and Freelancers/la-culver-city-production-and-streamone-operations-contractor-ap-detai.xlsx` (passage `169077`, chunk/part `53`)
- **Matched Keys:** `29,500`
- **Chunk / Snippet:**
> Summary Level: Payor Entity | Period Group: CY2023 through H1 2024 | Date From: 2023-01-01 | Date To: 2024-06-30 | Payor Entity: StreamOne Media Services, LLC | Worker Count: 59 | Paid AP Detail Row Count: 1062 | Cash-Paid Amount: $12,999,824 | Formula or Source: CY2023 plus H1 2024 StreamOne paid AP detail
> Summary Level: All Covered Payor Entities | Period Group: CY2023 through H1 2024 | Date From: 2023-01-01 | Date To: 2024-06-30 | Payor Entity: All Covered Payor Entities | Worker Count: 147 | Paid AP Detail Row Count: 2646 | Cash-Paid Amount: $29,500,000 | Formula or Source: CY2023 cash-paid total plus H1 2024 cash-paid total
> [Sheet GL_Cos ...

### 36. `C-102` (C40 · held-out) — Junior Jam put omitted
- **Gold Answer:** Schedule 4.10 lists no Junior Jam retained participation put.
- **Hops:** **2** — 2 hops (parent issue `C40` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/agreement-and-plan-of-merger-meridian-media-group-inc-july-8-2024.docx` (passage `64874`, chunk/part `81`); also matched in 1 other doc(s): `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/meridian-media-group-disclosure-schedules-to-agreement-and-plan-of-mer.docx`
- **Chunk / Snippet:**
> Schedule 4.10 states that unpaid acquisition earnouts are none other than the StreamOne accrual described on Schedule 4.10(b). Schedule 4.10 includes a StreamOne earnout accrual and states that no other acquisition-related contingent consideration is outstanding.
> Schedule 4.10 contains no line item for Palisade Networks, Inc. and no line item for the $120,000,000 Palisade Target Earnout Amount. Schedule 4.10 does not include a Trace earnout dispute or a $38,000,000 Trace earnout claim. Schedule 4.10 lists no Junior Jam retained participation put and no obligation calculated as 1.25x Junior Jam TTM Net Revenue.
> Except as set forth on Schedule ...

### 37. `C-112` (C44 · held-out) — Coastline Cinemas retained asset
- **Gold Answer:** Schedule 2.4 provides Coastline Cinemas, LLC and its residual theatre circuit shall be retained by Coastline.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-8-2024-transaction-approval-meeting.docx` (passage `4488`, chunk/part `25`); also matched in 19 other doc(s): `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/written-consent-of-the-managing-member-of-coastline-amusements-holding-008.docx`, `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/coastline-amusements-holdings-managing-member-written-consent-approvin.docx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/coastline-cinemas-northeast-theatre-circuit-lease-abstract.xlsx` (+16 more)
- **Chunk / Snippet:**
> The Board reviewed Schedule 2.4 — Retained / Disposed Coastline Assets. The Board noted that Schedule 2.4 provides that Coastline Cinemas, LLC and its residual approximately 120-screen Northeast U.S. theatre circuit are retained by Coastline and are not included in the Meridian acquired business. The Board further noted that the Coastline purchase documentation and related closing deliverables were presented in final or substantially final form and would be executed in connection with the execution of the Merger Agreement and the closing sequence contemplated by the transaction documents.
> 8.4 Public Class B Merger Consideration
> The Board revi ...

### 38. `C-019` (C8 · held-out) — top-three distributor concentration
- **Gold Answer:** Cablecrest, Skyband, and PrismStream generated $3.82 billion of FY2023 revenue.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/fy2023-top-distributor-revenue-summary-cablecrest-skyband-prismstream.xlsx` (passage `92271`, chunk/part `17`) (+1 other passage(s) in same doc)
- **Matched Keys:** `3,820,000`
- **Chunk / Snippet:**
> 2023 | Three distributor total | cable/broadband MSO; DBS; vMVPD | Cablecrest, Skyband and PrismStream billing populations | 3820000000 | 30100000000 | 0.126910299 | 12.7% | 4 | SUM of Cablecrest, Skyband and PrismStream counterparty rows | MP-02
> 2023 | Remaining consolidated external revenue | All other external revenue channels | All external revenue other than Cablecrest, Skyband and PrismStream | 26280000000 | 30100000000 | 0.8730897010000001 | 87.3% | 5 | 20 Consolidated Revenue Bridge
> 2023 | Meridian FY2023 consolidated external revenue | Consolidated external revenue | 30100000000 | 30100000000 | 1 | 100.0% | 6 | Meridian FY2023 extern ...

### 39. `C-038` (C16 · held-out) — guild residuals debt-like total
- **Gold Answer:** $146.8 million of underaccrued guild residuals should be treated as debt-like.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `8.0 Employment Labor and Benefits/8.4 Guilds Residuals and Collective Bargaining/guild-residual-audit-register-streaming-and-basic-cable-reuse-2021-202.xlsx` (passage `173680`, chunk/part `2`)
- **Matched Keys:** `146,800`
- **Chunk / Snippet:**
> Field (text): Covered Reuse Categories | Value (text): Streaming reuse; basic-cable reuse | Effective Date (date): 2024-06-30 | Workbook Area (text): Audit Scope
> Field (text): Claimed Residual Underpayment Total | Value (text): $146.8 million | Effective Date (date): 2024-06-30 | Workbook Area (text): Claim Control
> Field (text): WGA Claimed Residual Underpayment | Value (text): $62.4 million; payment demand date September 30, 2024 | Effective Date (date): 2024-06-30 | Workbook Area (text): Claim Control
> Field (text): SAG-AFTRA Claimed Residual Underpayment | Value (text): $71.8 million; payment demand date October 15, 2024 | Effective Date (d ...

### 40. `C-145` (C58 · held-out) — Kaiju Legion record owner
- **Gold Answer:** the USPTO record for Kaiju Legion U.S. Trademark Registration No. 5,701,229 shows Meridian Pictures, Inc. as owner of record.
- **Hops:** **2** — 2 hops (parent issue `C58` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `7.0 Content Rights Intellectual Property and Technology/7.3 Trademarks and Brand Control/uspto-tsdr-record-extract-kaiju-legion-and-emberfall.docx` (passage `146787`, chunk/part `3`) (+2 other passage(s) in same doc)
- **Matched Keys:** `5,701,229`
- **Chunk / Snippet:**
> 1.  Registry Record 1: Kaiju Legion, U.S. Trademark Registration No. 5,701,229.
> 2.  Registry Record 2: Emberfall, U.S. Trademark Registration No. 6,102,558.
> Summary Index of Included Trademark Records
> The following index summarizes the included trademark records and the related schedule cross-reference fields maintained in the Meridian IP Holdings, LLC registry records file.
> Record No. | Mark | U.S. Registration No. | USPTO Owner of Record | Assignment Record Summary | Goods / Services Summary | Disclosure Schedule Section 3.15(a) Cross-Reference
> Record 1 | Kaiju Legion | 5,701,229 | Meridian Pictures, Inc. | USPTO assignment history shows no ...

### 41. `C-354` (C133 · practice) — Mumbai headcount
- **Gold Answer:** the Mumbai, India headcount was 640 employees.
- **Hops:** **2** — 2 hops (parent issue `C133` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/streamone-board-minutes-international-subscriber-operations-review.docx` (passage `7131`, chunk/part `16`); also matched in 16 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.3 Product Marketing and Consumer Compliance/streamone-india-engineering-recruitment-marketing-approval.docx`, `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/fy2023-foreign-tax-provision-support.xlsx`, `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/fy2024-r-d-cost-center-mapping-engineering-payroll-locations.xlsx` (+13 more)
- **Chunk / Snippet:**
> 3.6 India Operations
> Management reviewed StreamOne’s India operations and reported 2,900,000 paid subscribers in India as of June 30, 2024. Management explained that StreamOne operations in India are supported through StreamOne India Operations at the Mumbai office.
> Management reviewed the Mumbai location at One BKC, G-Block, Bandra Kurla Complex, Mumbai 400051, India. The Board was advised that the Mumbai office consists of leased premises totaling 95,000 square feet. The landlord is Radius Developers, the lease expires on March 31, 2031, and the annual rent is INR 42 crore.
> Management noted that the Mumbai headcount is 640 employees. The Bo ...

### 42. `C-271` (C102 · held-out) — Cavalry cap carve-outs
- **Gold Answer:** Licensor breaches of Sections 2.1, 2.3, 5.2, 6.1, 7.4, 10.2, and 15.1 are carved out from the $25,000,000 cap.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `6.0 Commercial Contracts and Revenue Relationships/6.3 Consumer Products and Merchandising Licenses/settlement-agreement-and-mutual-release-cavalry-toys-february-2024.docx` (passage `127943`, chunk/part `85`)
- **Matched Keys:** `25 M`
- **Chunk / Snippet:**
> Audit and Records | Section 11 | Ongoing royalty records and audit framework remains in effect. | Settlement-specific Qualifying Spend verification does not amend the Section 11 royalty audit framework.
> Governing Law and Forum | Section 20.1 and Section 20.2 | Settlement governing law and forum align with the Master Toy License Agreement. | New York law; state or federal courts in New York County, New York.
> Remedy Provisions | Section 21.2 and Section 21.4 | Remedies preserved for specified Licensor breaches and referenced in Section 5.5 and Section 6.2 of this Agreement. | Section 21.2 aggregate liability cap of $25,000,000, except as set fo ...

### 43. `C-072` (C29 · practice) — Class B authorization shortfall amount
- **Gold Answer:** the Class B authorization shortfall is at least 38.10 million shares.
- **Hops:** **2** — 2 hops (parent issue `C29` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-equity-award-overhang-summary-ledger-june-30-2024.xlsx` (passage `71492`, chunk/part `5`) (+6 other passage(s) in same doc)
- **Matched Keys:** `38,100`
- **Chunk / Snippet:**
> Stock-Plan Administrator: Ledger Population Less Schedule 4.5(a) Disclosure | EquityWorks Administration LLC: 2850000 | Stock-plan administration records: 24,850,000 complete ledger population less 22,000,000 Schedule 4.5(a) disclosure | 00_Cover_Control: 08_Schedule_4.5a_Recon
> Stock-Plan Administrator: Value of Ledger-to-Schedule Difference at $15.00 | EquityWorks Administration LLC: 42750000 | Stock-plan administration records: 2,850,000 shares multiplied by $15.00 per Class B share | 00_Cover_Control: 08_Schedule_4.5a_Recon
> Stock-Plan Administrator: Class B Authorization Shortfall | EquityWorks Administration LLC: 38100000 | Stock-plan adm ...

### 44. `C-168` (C66 · held-out) — NSO reclassification shares
- **Gold Answer:** 2.9 million option shares should be treated as nonqualified stock options.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C66` needs 4 passages within 1 file)
- **Answering Doc:** `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/streamone-april-2024-iso-option-grant-ledger.xlsx` (passage `73336`, chunk/part `121`); also matched in 1 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/equity-awards-stock-ledger-and-transaction-equity-support.xlsx`
- **Matched Keys:** `2,900`
- **Chunk / Snippet:**
> Grant ID / Batch (text): ISO qualifying share portion | Company Option Status Covered (text): Vested and unvested Company Options | Award Type Label (text): ISO qualifying shares | Class B-Equivalent Option Shares (number): 2320000 | Exercise Price Per Share (currency): 2.5 | Merger Consideration Value Per Share (currency): 15 | Spread Per Share (currency): 12.5 | Cash-Out Spread Before Withholding (currency): 29000000 | Applicable Withholding (text): Less applicable withholding | Merger Treatment Term (text): Spread on ISO qualifying portion before withholding
> Grant ID / Batch (text): NQSO tracking share portion | Company Option Status Cover ...

### 45. `C-078` (C31 · practice) — overhang value shortfall
- **Gold Answer:** the disclosed overhang is understated by $42.75 million at the $15.00 transaction value.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C31` needs 3 passages within 1 file)
- **Answering Doc:** `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-equity-award-overhang-summary-ledger-june-30-2024.xlsx` (passage `71492`, chunk/part `5`); also matched in 1 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/equity-awards-stock-ledger-and-transaction-equity-support.xlsx`
- **Matched Keys:** `42,750`
- **Chunk / Snippet:**
> Stock-Plan Administrator: Ledger Population Less Schedule 4.5(a) Disclosure | EquityWorks Administration LLC: 2850000 | Stock-plan administration records: 24,850,000 complete ledger population less 22,000,000 Schedule 4.5(a) disclosure | 00_Cover_Control: 08_Schedule_4.5a_Recon
> Stock-Plan Administrator: Value of Ledger-to-Schedule Difference at $15.00 | EquityWorks Administration LLC: 42750000 | Stock-plan administration records: 2,850,000 shares multiplied by $15.00 per Class B share | 00_Cover_Control: 08_Schedule_4.5a_Recon
> Stock-Plan Administrator: Class B Authorization Shortfall | EquityWorks Administration LLC: 38100000 | Stock-plan adm ...

### 46. `C-014` (C6 · held-out) — breakage revenue overstatement
- **Gold Answer:** StreamOne recognized $86.4 million of FY2023 prepaid and gift-card breakage revenue under the 180-day policy.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.3 Adjusted OIBDA Forecasts and KPIs/streamone-fy2023-prepaid-subscription-and-gift-card-breakage-revenue-r.docx` (passage `89095`, chunk/part `6`); also matched in 1 other doc(s): `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/fy2023-streamone-prepaid-subscription-and-gift-card-deferred-revenue-d.xlsx`
- **Matched Keys:** `86,400`
- **Chunk / Snippet:**
> For FY2023, StreamOne applied the following breakage policy: unredeemed prepaid subscription and gift-card balances are recognized as breakage revenue 180 days after sale if not redeemed. The 180-day date is calculated from the original sale date, activation date, or card load date recorded in the StreamOne prepaid subscription code registry or gift-card balance registry. Breakage revenue is recorded within StreamOne subscription revenue with an offsetting reduction to deferred revenue / contract liabilities. Under this FY2023 policy, StreamOne recognized $86.4 million of prepaid subscription and gift-card breakage revenue during the fiscal y ...

### 47. `C-496` (C180 · held-out) — sanctioned-jurisdiction receipts
- **Gold Answer:** FY2023 Iran, Syria, Crimea/Sevastopol, and Cuba gross receipts totaled $1,280,630.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.4 Sanctions Export Controls and KYC/streamone-country-and-region-billing-extract-fy2023.xlsx` (passage `24102`, chunk/part `6`); also matched in 1 other doc(s): `9.0 Regulatory Filings and Government Inquiries/9.2 Regulatory Correspondence and Information Requests/ofac-voluntary-self-disclosure-thread-streamone-restricted-territories.eml`
- **Matched Keys:** `1,280,630`
- **Chunk / Snippet:**
> Line Type (text): FY2023 total | Billing Country (text): Iran, Syria, Crimea/Sevastopol and Cuba | Billing Region (text): All billing regions | Country Code (text): IR; SY; UA-43/UA-40; CU | Platform Channel (text): All platform channels | Gross Receipts USD (currency): 1280630 | Billing Currency (text): Multiple | Transaction Count (integer/formula): =SUM(H2:H5) | Report Period (text): 2023-01-01 to 2023-12-31 | Extraction Timestamp (datetime UTC): 2024-08-06T00:00:00Z
> [Sheet Billing Extract Detail]
> Billing Country (text) | Billing Region (text) | Country Code (text) | Platform Channel (text) | Gross Receipts USD (currency) | Billing Currenc ...

### 48. `C-156` (C62 · held-out) — IP schedule inconsistency
- **Gold Answer:** Schedule 3.15(a) omits StreamOne assignment issues, Halcyon co-ownership or approval rights, Coastline legacy-title ownership, and unrecorded Kaiju Legion and Emberfall trademark assignments.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/agreement-and-plan-of-merger-meridian-media-group-inc-july-8-2024.docx` (passage `64857`, chunk/part `64`); also matched in 1 other doc(s): `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/meridian-media-group-disclosure-schedules-to-agreement-and-plan-of-mer.docx`
- **Chunk / Snippet:**
> Schedule 3.15(a) lists Vistari Studios PLC v. Meridian Pictures, Inc., Case No. 22-CV-08147, as the exception. Schedule 3.15(a) does not list StreamOne employee assignment issues; Halcyon co-ownership or approval rights for Iron Vanguard; Halcyon co-ownership or approval rights for Skyreach; Coastline record ownership of legacy feature copyrights; Coastline Cinemas record ownership of legacy feature copyrights; unrecorded trademark assignments for Kaiju Legion; or unrecorded trademark assignments for Emberfall.
> The Company Group has taken commercially reasonable steps to maintain and protect its material Owned IP, including by filing applicat ...

### 49. `C-431` (C159 · practice) — antitrust insurance legal conclusion
- **Gold Answer:** the broadcast advertising antitrust MDL should be modeled gross because the primary D&O/E&O policy excludes antitrust and price-fixing claims.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C159` needs 3 passages within 1 file)
- **Answering Doc:** `14.0 Insurance/14.1 Policies Tail Coverage and Claims/coverage-analysis-local-broadcast-advertising-antitrust-mdl-2024-d-o-e.docx` (passage `62877`, chunk/part `8`) (+4 other passage(s) in same doc)
- **Chunk / Snippet:**
> Meridian’s Q2 2024 Form 10-Q disclosed the MDL and disclosed a reasonably possible loss range of $75,000,000 to $220,000,000 for the MDL. The Q2 2024 Form 10-Q states that insurance recovery is uncertain. The Q2 2024 Form 10-Q does not disclose the July 31, 2024 mediation demand. The $260,000,000 cash settlement demand exceeds the high end of the disclosed $220,000,000 range by $40,000,000, and the combined $291,000,000 request exceeds the high end of the disclosed range by $71,000,000.
> For insurance modeling, the MDL exposure should be modeled gross of insurance because Exclusion IV.C makes any insurance offset unsupported. That conclusion a ...

### 50. `C-450` (C166 · held-out) — DGA settlement amount
- **Gold Answer:** Meridian must pay $14,000,000 to the DGA no later than October 31, 2024.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C166` needs 4 passages within 1 file)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/guild-residual-claims-executed-settlement-term-sheets-july-2024.docx` (passage `59178`, chunk/part `12`); also matched in 8 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-guild-residual-settlement-assessment-letter-july-2024.docx`, `13.0 Litigation Claims and Legal Operations/13.3 Legal Holds Preservation and Records Management/legal-hold-notice-dga-residuals-audit.docx`, `14.0 Insurance/14.1 Policies Tail Coverage and Claims/guild-residual-audit-settlements-broker-notice-and-coverage-correspond.eml` (+5 more)
- **Matched Keys:** `14 M`, `2024-10-31`
- **Chunk / Snippet:**
> SAG-AFTRA Executed Settlement Term Sheet | July 24, 2024 | Meridian Pictures, StreamOne, SAG-AFTRA | $18,700,000 | SAG-AFTRA | No later than September 30, 2024 | Corrected performer residual data | As stated in the SAG-AFTRA term sheet | SAG-AFTRA release is conditioned upon payment and delivery of corrected performer residual data | SAG-AFTRA reserves audit rights for underpayments exceeding $2,500,000 in the corrected data set
> DGA Executed Settlement Term Sheet | July 26, 2024 | Meridian Pictures, StreamOne, DGA | $14,000,000 | DGA | No later than October 31, 2024 | Corrected title schedule | As stated in the DGA term sheet | DGA release ap ...

### 51. `C-306` (C115 · practice) — credential-stuffing affected UK accounts
- **Gold Answer:** incident S1-INC-2024-071 affected 38,214 United Kingdom accounts.
- **Hops:** **2** — 2 hops (parent issue `C115` needs 4 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/s1-inc-2024-071-streamone-credential-stuffing-account-takeover-inciden.docx` (passage `16012`, chunk/part `0`); also matched in 2 other doc(s): `14.0 Insurance/14.1 Policies Tail Coverage and Claims/coverage-analysis-streamone-security-incident-s1-inc-2024-071-cyber-pr.docx`, `14.0 Insurance/14.1 Policies Tail Coverage and Claims/cyber-and-privacy-insurance-loss-run-2021-2024-as-of-august-20-2024.xlsx`
- **Matched Keys:** `38,214`, `INC-2024-071`
- **Chunk / Snippet:**
> S1-INC-2024-071 StreamOne Credential Stuffing Account Takeover Incident Report
> July 2024 Credential-Stuffing and Account-Takeover Incident Affecting StreamOne Subscriber Accounts in the United Kingdom and EU/EEA
> Confidential — Security / Privacy Incident Record. This report is maintained in the ordinary course of StreamOne and Meridian incident-response, privacy-escalation, and security-governance records.
> Field | Record
> Document type | Security Incident Report
> Incident ID | S1-INC-2024-071
> Incident type | credential stuffing / account takeover
> Effective date | 2024-07-08
> Parties | StreamOne Media Services, LLC — affected platform operator; M ...

### 52. `C-155` (C62 · held-out) — Schedule 3.15 Vistari-only exception
- **Gold Answer:** Merger Agreement Schedule 3.15(a) lists Vistari Studios PLC v. Meridian Pictures, Inc., Case No. 22-CV-08147 as the only IP ownership exception.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/agreement-and-plan-of-merger-meridian-media-group-inc-july-8-2024.docx` (passage `64857`, chunk/part `64`); also matched in 2 other doc(s): `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/meridian-media-group-disclosure-schedules-to-agreement-and-plan-of-mer.docx`, `7.0 Content Rights Intellectual Property and Technology/7.1 Film Television and News Rights/owned-content-rights-inventory-schedule-cross-reference-2024-08-22.xlsx`
- **Matched Keys:** `CV-08147`
- **Chunk / Snippet:**
> Schedule 3.15(a) lists Vistari Studios PLC v. Meridian Pictures, Inc., Case No. 22-CV-08147, as the exception. Schedule 3.15(a) does not list StreamOne employee assignment issues; Halcyon co-ownership or approval rights for Iron Vanguard; Halcyon co-ownership or approval rights for Skyreach; Coastline record ownership of legacy feature copyrights; Coastline Cinemas record ownership of legacy feature copyrights; unrecorded trademark assignments for Kaiju Legion; or unrecorded trademark assignments for Emberfall.
> The Company Group has taken commercially reasonable steps to maintain and protect its material Owned IP, including by filing applicat ...

### 53. `C-221` (C84 · held-out) — Vancouver production stages size
- **Gold Answer:** the Vancouver production lease covers 90,000 rentable square feet.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-pictures-manager-consent-vancouver-production-services-author.docx` (passage `6407`, chunk/part `2`); also matched in 16 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/international-and-canada-facilities-lease-and-workspace-abstract-matri.xlsx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/lease-agreement-555-brooksbank-avenue-vancouver-production-stages-vanc.docx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-international-and-canada-facilities-landlord-consen.xlsx` (+13 more)
- **Matched Keys:** `90,000`
- **Chunk / Snippet:**
> WHEREAS, Meridian Pictures, Inc. maintains a production services presence in Vancouver, British Columbia, used for stage operations, production-office support, production logistics, and related services customarily associated with the operation of studio production facilities;
> WHEREAS, Meridian Pictures’ Vancouver production services facility is located at 555 Brooksbank Avenue, North Vancouver, BC V7J 3S5;
> WHEREAS, the Vancouver premises include Stages 2, 3 and 4 and ancillary production offices, and comprise approximately 90,000 rentable square feet;
> WHEREAS, the Vancouver facility is leased from Vancouver Film Studios Ltd., with a lease ex ...

### 54. `C-347` (C130 · held-out) — mandatory fee
- **Gold Answer:** checkout adds a mandatory Broadcast Recovery Fee of $1.49 per month.
- **Hops:** **2** — 2 hops (parent issue `C130` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.3 Product Marketing and Consumer Compliance/streamone-ad-supported-monthly-pricing-memo-and-checkout-capture-july-.docx` (passage `21035`, chunk/part `10`) (+17 other passage(s) in same doc)
- **Chunk / Snippet:**
> The record also preserves the sequence of the checkout presentation, including the fact that the Broadcast Recovery Fee appears in the Step 2 order summary after entry of email address and payment method.
> 5.3 Plan Selection and Checkout Disclosure
> Section 9.2, “Plan-Specific Disclosures,” of the base Terms states:
> “The plan, price, billing period and features shown at checkout are part of your subscription agreement for the plan you select.”
> The plan selected in this record is StreamOne Ad-Supported Monthly. The Step 1 plan tile displays the plan price as “$6.99/month.” The Step 2 payment-details page displays the order summary before tax as ...

### 55. `C-383` (C143 · practice) — royalty under-accrual
- **Gold Answer:** Meridian IP's intercompany royalty was under-accrued by $41.8 million for 2021-2023.
- **Hops:** **2** — 2 hops (parent issue `C143` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/state-apportionment-intercompany-royalty-and-transfer-pricing-support.xlsx` (passage `79620`, chunk/part `37`)
- **Matched Keys:** `41,800`
- **Chunk / Snippet:**
> Record Type (text): Intercompany royalty calculation total | Year (number): 2021-2023 | Payor / Counterparty (text): Meridian Pictures / StreamOne / Palisade / MCNG | Recipient (text): Meridian IP Holdings, LLC | Description (text): Intercompany under-accrual | Amount (currency): $41,800,000 | Calculated Amount (currency): $41,800,000 | Support Statement (text): Intercompany royalty calculation tab
> Record Type (text): Intercompany transaction ledger - royalty charges | Year (number): 2021 | Payor / Counterparty (text): Foreign affiliates | Recipient (text): Meridian IP Holdings, LLC | Description (text): Intercompany royalty charges involving ...

### 56. `C-093` (C36 · held-out) — Trace profit units omitted
- **Gold Answer:** Schedule 4.5(a) does not list Trace profit units.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/agreement-and-plan-of-merger-meridian-media-group-inc-july-8-2024.docx` (passage `64868`, chunk/part `75`); also matched in 5 other doc(s): `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/meridian-media-group-disclosure-schedules-to-agreement-and-plan-of-mer.docx`, `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/schedule-4-5-a-company-capitalization-and-equity-award-overhang.xlsx`, `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/legacy-acquired-brand-phantom-equity-plans-palisade-streamone-trace.docx` (+2 more)
- **Chunk / Snippet:**
> All issued and outstanding shares of Company common stock have been duly authorized and validly issued and are fully paid and nonassessable. Except as set forth on Schedule 4.5(a), there are no outstanding shares of capital stock or other equity interests of the Company, and there are no outstanding securities, options, warrants, restricted stock units, performance stock units, deferred stock units, rights, commitments, agreements or arrangements obligating the Company to issue, deliver, sell, repurchase or redeem any shares of capital stock or other equity interests of the Company.
> Schedule 4.5(a) lists RSUs, PSUs, options, deferred stock un ...

### 57. `C-253` (C95 · practice) — Mumbai renewed certificates absence
- **Gold Answer:** renewed 2024-2025 fire/life-safety and environmental occupancy certificates for StreamOne's Mumbai premises are absent.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/lease-agreement-one-bkc-mumbai-india-operations-radius-developers.docx` (passage `50014`, chunk/part `52`); also matched in 4 other doc(s): `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/radius-developers-tenant-compliance-certificate-notice-one-bkc.eml`, `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/radius-developers-streamone-india-operations-certificate-renewal-notic.eml`, `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/radius-developers-tenant-compliance-certificates-notice-one-bkc-2024-0.eml` (+1 more)
- **Chunk / Snippet:**
> Tenant shall cooperate with Landlord and Governmental Authority inspections. Tenant may accompany Landlord during non-emergency inspections, subject to availability and reasonable timing. Tenant shall not prevent lawful access by Landlord, Building management, emergency services or Governmental Authorities.
> 7.6 Fire, Life-Safety and Environmental Occupancy Certificates
> “Tenant shall maintain current fire, life-safety and environmental occupancy certificates required for Tenant's use of the Premises and shall provide copies to Landlord annually.”
> Tenant shall deliver annual copies of the required certificates to Landlord on or before April 30 ...

### 58. `C-254` (C96 · held-out) — Cablecrest consent requirement
- **Gold Answer:** Cablecrest Section 14.2 requires prior written consent for an indirect transfer of more than 50% voting control of Meridian, MBN, or MCNG.
- **Hops:** **2** — 2 hops (parent issue `C96` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/great-lakes-station-partners-network-affiliation-agreement-and-station.docx` (passage `115905`, chunk/part `79`); also matched in 3 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/great-lakes-station-partners-station-addendum-wgls-tv-detroit.docx`, `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/prismstream-digital-vmvpd-carriage-and-digital-clipping-agreement.docx`, `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/sunbelt-broadcast-alliance-network-affiliation-agreement-and-station-a.docx`
- **Matched Keys:** `50 percent`
- **Chunk / Snippet:**
> Neither party may assign this Agreement, any Station Addendum, or any material rights or obligations under this Agreement without the prior written consent of the other party, except as expressly permitted in this Section. Any non-permitted assignment is void and constitutes a default.
> Affiliate’s consent obligation applies to any sale, transfer, assignment, contribution, lease, disposition, or other transfer of a Covered Station, its FCC license, substantially all station assets, or a controlling equity interest in Affiliate. Change of control includes any direct or indirect transfer of more than fifty percent (50%) voting or economic contro ...

### 59. `C-110` (C43 · practice) — Meridian AU minority consent right
- **Gold Answer:** Meridian AU shareholders' agreement Section 5.2(a) requires prior written consent of each shareholder holding more than 5% of issued shares for a Parent Change of Control.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C43` needs 2 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.1 Entity Organization/meridian-media-australia-pty-ltd-amended-and-restated-shareholders-agr.docx` (passage `1038`, chunk/part `15`) (+2 other passage(s) in same doc)
- **Matched Keys:** `5 percent`
- **Chunk / Snippet:**
> The Company must not take, approve, implement or register any action inconsistent with this Agreement. Without limiting the foregoing, the Company must not register a Transfer of Shares, issue Shares, alter rights attached to Shares, amend its Constitution or implement any Reserved Matter except in accordance with this Agreement and applicable Law.
> Southern Cross Nominees Pty Ltd. must exercise the voting rights attached to its Ordinary Shares in accordance with the Local Nominee Arrangement, this Agreement and all lawful written instructions given in accordance with this Agreement.
> Each Shareholder must act in good faith in relation to the g ...

### 60. `C-222` (C84 · held-out) — Vancouver recapture right
- **Gold Answer:** Vancouver Film Studios Ltd. may recapture the premises if the proposed transferee or controlling person is not Canadian-controlled for production-services purposes.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/international-and-canada-facilities-lease-and-workspace-abstract-matri.xlsx` (passage `48698`, chunk/part `15`); also matched in 3 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/lease-agreement-555-brooksbank-avenue-vancouver-production-stages-vanc.docx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/real-property-consent-and-estoppel-deliverables-tracker.xlsx`, `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/vancouver-film-studios-consent-process-correspondence-555-brooksbank-a.eml`
- **Chunk / Snippet:**
> Facility ID (text): CAN-BC-VAN-001 | Facility / Location (text): Vancouver Production | Instrument Type (text): Lease | Clause / Section Reference (text): Section 16.3 | Topic (text): Recapture right | Quoted or Closely Abstracted Text (text): Landlord may recapture the premises if the proposed transferee or controlling person is not Canadian-controlled for production-services purposes. | Defined Term / Threshold (text): Canadian-controlled status for production-services purposes. | Consequence / Related Provision (text): Landlord recapture right.
> Facility ID (text): CAN-BC-VAN-001 | Facility / Location (text): Vancouver Production | Instrume ...

### 61. `C-230` (C87 · practice) — New York estoppel absence
- **Gold Answer:** no current landlord estoppel certificate dated after July 8, 2024 exists for 1290 Sixth Avenue.
- **Hops:** **2** — 2 hops (parent issue `C87` needs 6 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-18-2024-special-meeting.docx` (passage `4101`, chunk/part `50`); also matched in 3 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-material-lease-estoppel-certificate-tracker-august-.xlsx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/real-property-consent-and-estoppel-deliverables-tracker.xlsx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/u-s-material-facilities-lease-abstract-matrix.xlsx`
- **Matched Keys:** `2024-07-08`
- **Chunk / Snippet:**
> FURTHER RESOLVED, that the landlord estoppel certificate workstream under Section 6.15 and Schedule 6.15(a) includes 1290 Sixth Avenue, New York; 12100 Wilshire Blvd, Los Angeles; 2100 Riverside Parkway, Atlanta; 15 Great Marlborough Street, London; Torre Reforma Latino, Mexico City; 1 Denison Street, Sydney; One BKC, Mumbai; and 555 Brooksbank Avenue, North Vancouver; and
> FURTHER RESOLVED, that management is authorized to coordinate such requests with Halberstam Reed & Voss LLP, facilities leads, business-unit leads and counterparties, and to maintain copies of notices, consent requests, estoppel requests and responses in the transaction rec ...

### 62. `C-015` (C6 · held-out) — customer redemption term
- **Gold Answer:** StreamOne prepaid subscription and gift-card terms were redeemable until 36 months after activation.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/streamone-prepaid-subscription-and-gift-card-terms-effective-january-2.docx` (passage `13715`, chunk/part `25`); also matched in 2 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.3 Product Marketing and Consumer Compliance/streamone-prepaid-subscription-and-gift-card-terms-2024.docx`, `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/fy2023-streamone-prepaid-subscription-and-gift-card-deferred-revenue-d.xlsx`
- **Chunk / Snippet:**
> Prepaid subscription and gift-card value is redeemable until 36 months after activation. Customer Account Credit and Unredeemed Value associated with StreamOne prepaid subscriptions and gift cards remains available for eligible StreamOne subscription charges until thirty-six months after Activation, unless prohibited by applicable law.
> The thirty-six-month period begins on the Activation date, not the date the customer first views the code, creates an account, receives a delivery email, sends the Gift Card to another person, or redeems the value, unless StreamOne states a later Activation date or applicable law requires a different rule. If a ...

### 63. `C-274` (C103 · practice) — Vistari consent absence
- **Gold Answer:** no Vistari Studios PLC consent or waiver under Section 15.7 is present.
- **Hops:** **2** — 2 hops (parent issue `C103` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-pictures-manager-consent-library-distribution-operations-dele.docx` (passage `6365`, chunk/part `34`); also matched in 2 other doc(s): `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/hrv-memorandum-vistari-studios-plc-v-meridian-pictures-liability-and-d.docx`, `7.0 Content Rights Intellectual Property and Technology/7.1 Film Television and News Rights/vistari-studios-international-distribution-and-sublicensing-agreement.docx`
- **Chunk / Snippet:**
> 4.  Any global or multi-year exclusive arrangement exceeding the authority matrix in Annex B.
> 5.  Any waiver of Vistari Agreement Sections 4.3, 5.5, 8.2 or 15.7.
> 6.  Any approval of a Change in Control or assignment under a library distribution agreement.
> 7.  Any settlement or compromise of litigation, claims, audit disputes, participation disputes, residual disputes or other asserted liabilities.
> 8.  Any amendment to the April 22, 2019 Halcyon-Meridian Pictures co-financing pact, Contract No. HAL-MPX-2019-0422.
> 9.  Any action requiring Meridian parent board approval, SEC disclosure coordination or parent-level finance approval.
> 10.  Any non- ...

### 64. `C-026` (C12 · held-out) — Q2 2024 OIBDA actual
- **Gold Answer:** Q2 2024 actual adjusted OIBDA was $498.0 million.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/finance-follow-up-july-5-board-case-and-july-flash-inputs.eml` (passage `69121`, chunk/part `1`); also matched in 3 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/ltm-june-30-2024-adjusted-oibda-and-transaction-expense-support.xlsx`, `4.0 Financial Reporting and Accounting/4.2 Management Accounts General Ledger and Segment Reporting/q2-2024-and-july-2024-segment-results-update.xlsx`, `4.0 Financial Reporting and Accounting/4.3 Adjusted OIBDA Forecasts and KPIs/fy2024e-management-case-adjusted-oibda-bridge-july-update.xlsx`
- **Matched Keys:** `0.498 B`
- **Chunk / Snippet:**
> - The July 5 board case remained the forecast case used for the transaction materials then in process.
> Q2 2024 adjusted OIBDA
> | Item | Amount |
> | --- | ---: |
> | Q2 2024 budgeted adjusted OIBDA | $650.0 million |
> | Q2 2024 actual adjusted OIBDA | $498.0 million |
> | Shortfall below budget | $152.0 million |
> Calculation: $650.0 million less $498.0 million = $152.0 million.
> July 2024 flash adjusted OIBDA
> | Item | Amount |
> | --- | ---: |
> | July 2024 budgeted adjusted OIBDA | $214.0 million |
> | July 2024 flash actual adjusted OIBDA | $132.0 million |
> | Shortfall below budget | $82.0 million |
> Calculation: $214.0 million less $132.0 million = $82.0 ...

### 65. `C-207` (C78 · held-out) — Douglas Emmett letter of credit condition
- **Gold Answer:** Douglas Emmett requires a $9,000,000 letter of credit as a condition to consent.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-domestic-facilities-landlord-consent-and-estoppel-t.xlsx` (passage `50361`, chunk/part `15`); also matched in 4 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-material-lease-estoppel-certificate-tracker-august-.xlsx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/u-s-material-facilities-lease-abstract-matrix.xlsx`, `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/douglas-emmett-estoppel-and-consent-conditions-12100-wilshire-august-2.eml` (+1 more)
- **Matched Keys:** `9 M`
- **Chunk / Snippet:**
> Log ID (text): LOG-005 | Tracker ID (text): DOM-002 | Facility Name (text): StreamOne Los Angeles | Tenant Entity (text): StreamOne Media Services, LLC | Landlord (text): Douglas Emmett Inc. | Deliverable / Condition Type (text): Consent condition | Clause or Source Reference (text): Douglas Emmett consent response | Amount (currency/text): $9,000,000 | Amount Numeric (number): 9000000 | Currency (text): USD | Request / Received Date (date/text): 2024-08-07 | Status (text): Open consent condition | Responsible Owner (text): Meridian Real Estate Legal | Target Completion Date (date/text): 2024-08-29 | Next Action (text): Coordinate letter of c ...

### 66. `C-323` (C121 · practice) — foreign public rollover
- **Gold Answer:** the FCC petition's ownership table lists public rollover foreign ownership at 21.4%.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-written-consent-fcc-and-foreign-ownership-filing-suppor.docx` (passage `5429`, chunk/part `28`); also matched in 8 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-international-regulatory-inquiry-assessment-letter-foreign-ownersh.docx`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/fcc-ownership-table-q-a-foreign-ownership-calculation.eml`, `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/combined-company-pro-forma-capitalization-and-ownership-worksheet-sign.xlsx` (+5 more)
- **Matched Keys:** `0.214`
- **Chunk / Snippet:**
> FURTHER RESOLVED, that authorized support may include providing or confirming Meridian and MBN information for the petition for declaratory ruling, ownership exhibits, foreign-ownership tables and calculations, Section 310(b)(4) foreign ownership statement and calculation, sponsor investor detail, passive investor and governance language, pre-closing and post-closing ownership charts, licensee applicant ownership certifications, transferee ownership certifications and incorporated Schedule 315 certification cross-references;
> FURTHER RESOLVED, that the Board authorizes Meridian officers, the Corporate Secretary and MBN representatives to suppo ...

### 67. `C-101` (C40 · held-out) — Junior Jam put liability
- **Gold Answer:** applying the Junior Jam 1.25x TTM Net Revenue formula yields a $458.75 million put liability.
- **Hops:** **2** — 2 hops (parent issue `C40` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `6.0 Commercial Contracts and Revenue Relationships/6.5 Acquisition Agreements and Earnouts/junior-jam-ttm-net-revenue-kpi-certificate-q2-2024.xlsx` (passage `131813`, chunk/part `7`); also matched in 1 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.5 Acquisition Agreements and Earnouts/junior-jam-ttm-net-revenue-statement-q3-2023-to-q2-2024.xlsx`
- **Matched Keys:** `458,750`
- **Chunk / Snippet:**
> TTM Net Revenue Reference Multiple: Illustrative Value | Reference multiple applied to TTM Net Revenue: Junior Jam TTM Net Revenue multiplied by the TTM Net Revenue reference multiple | 1.25x: $458,750,000 | TTM_Reference_Multiple: Illustrative_Value | Retained Participation: Retained Participation; Calculation Tie-Outs
> TTM Net Revenue Reference Multiple: Illustrative Retained Participation Amount | Reference multiple applied to TTM Net Revenue: Illustrative value multiplied by the retained participation percentage | 1.25x: $68,812,500 | TTM_Reference_Multiple: Illustrative_Retained_Participation_Amount | Retained Participation: Retained Part ...

### 68. `C-153` (C61 · practice) — StreamOne intercompany license territory
- **Gold Answer:** the Meridian IP-to-StreamOne intercompany trademark and technology license is limited to the United States and Canada.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.1 Entity Organization/meridian-group-intercompany-agreements-register-as-of-august-22-2024.xlsx` (passage `706`, chunk/part `4`); also matched in 7 other doc(s): `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-ip-manager-consent-intercompany-ip-license-administration-del.docx`, `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/streamone-board-minutes-international-subscriber-operations-review.docx`, `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/palisade-plus-privacy-data-map-and-ropa-extract.xlsx` (+4 more)
- **Chunk / Snippet:**
> Column Name (text): Key Economics | Data Type (text): text | Required (boolean): TRUE where applicable | Description (text): Royalty, reimbursement, markup, allocation, payment timing or other economic term. | Allowed Values or Example (text): 8.0% of Net Exploitation Revenues; Allocable Service Costs plus 5.0% | Primary Sheet (text): Agreements Register; Economics and Payments
> Column Name (text): Licensed IP or Services | Data Type (text): text | Required (boolean): TRUE where applicable | Description (text): Licensed properties, trademarks, platform technology, services, data-transfer framework or covered operational functions. | Allowed Va ...

### 69. `C-308` (C115 · practice) — GDPR notification absence
- **Gold Answer:** no GDPR Article 33 supervisory-authority notification or contemporaneous no-notification legal memorandum exists for incident S1-INC-2024-071.
- **Hops:** **2** — 2 hops (parent issue `C115` needs 4 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/s1-inc-2024-071-gdpr-notification-timing-dpo-escalation.eml` (passage `16010`, chunk/part `0`) (+1 other passage(s) in same doc)
- **Matched Keys:** `INC-2024-071`
- **Chunk / Snippet:**
> From: Meridian Group Data Protection Officer <dpo@meridianmedia.com>
> To: StreamOne Security Incident Response <security-ir@streamone.com>, StreamOne Legal Incident Response <legal-ir@streamone.com>
> Cc: Meridian Privacy Legal <privacylegal@meridianmedia.com>, Meridian UK Privacy <privacy@meridianmediauk.com>
> Date: Fri, 05 Jul 2024 16:52:00 +0100
> Subject: S1-INC-2024-071 — GDPR notification timing.
> Message-ID: <S1-INC-2024-071-GDPR-timing-202407051652@meridianmedia.com>
> Team,
> I am escalating notification timing for incident S1-INC-2024-071, the StreamOne credential-stuffing/account-takeover incident currently under DPO review.
> We received confi ...

### 70. `C-064` (C26 · held-out) — missing June 7 minutes
- **Gold Answer:** executed Special Committee minutes for the June 7, 2024 meeting referenced in Ironford records are absent.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.2 Signing Ancillaries Funding and Support Agreements/meridian-special-committee-charter-and-transaction-recommendation-pack.docx` (passage `66957`, chunk/part `2`); also matched in 1 other doc(s): `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/ironford-special-committee-engagement-billing-follow-up-june-meeting-r.eml`
- **Matched Keys:** `2024-06-07`
- **Chunk / Snippet:**
> This packet has been compiled as of July 7, 2024 for inclusion in Meridian’s corporate records and signing files. It contains, among other records and reference materials, the April 19, 2024 full-board minutes forming the initial transaction committee; the June 24, 2024 executed Special Committee charter; references to Ironford Advisors LLC’s June 3, 2024 Special Committee engagement letter; the Special Committee process chronology; Special Committee minutes and resolutions for June-July 2024; and the July 7, 2024 Special Committee recommendation to the full Board of Directors of Meridian Media Group, Inc.
> The packet includes executed Special ...

### 71. `C-350` (C131 · practice) — sweepstakes legal conclusion
- **Gold Answer:** the Kaiju Legion Toy Drop promotion lacks basic sweepstakes controls, including eligibility limits, odds disclosures, prize-value disclosure, no-purchase-necessary terms, and parental-consent language.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.3 Product Marketing and Consumer Compliance/junior-jam-kaiju-legion-toy-drop-landing-page-and-entry-flow-capture.docx` (passage `17963`, chunk/part `4`) (+8 other passage(s) in same doc)
- **Chunk / Snippet:**
> The landing page displays the title “Win the Kaiju Legion Mega Set.” The landing page includes the page text: “Junior Jam fans can enter for a chance to win a Kaiju Legion Mega Set from Cavalry Toys.” The visible entry form includes the fields child first name, parent email, ZIP code, and favorite Kaiju character. The submit button text is “Enter Now.”
> The landing page content inventory also records the footer and visible disclosure-text state as captured on June 18, 2024. The landing page footer does not include a link labeled “Official Rules.” The landing page text does not state eligibility age, does not state odds of winning, does not sta ...

### 72. `C-177` (C69 · practice) — Beaumont retention award
- **Gold Answer:** Aisha Beaumont's retention award amount is $9,500,000.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/compensation-committee-meeting-minutes-august-2024-retention-program-s.docx` (passage `2279`, chunk/part `22`); also matched in 10 other doc(s): `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/compensation-committee-meeting-minutes-preliminary-retention-award-all.docx`, `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/written-consent-of-compensation-committee-project-lighthouse-cash-rete.docx`, `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/section-6-12-company-cash-retention-pool-allocation-schedule.xlsx` (+7 more)
- **Matched Keys:** `9,500`
- **Chunk / Snippet:**
> The Committee confirmed that the approved $8,000,000 cash retention award for Robert Ansel remains on the final allocation schedule. The Committee further confirmed that the approved $9,500,000 cash retention award for Miriam Chao remains on the final allocation schedule, the approved $9,500,000 cash retention award for Aisha Beaumont remains on the final allocation schedule, the approved $8,000,000 cash retention award for Douglas Rennert remains on the final allocation schedule, and the approved $6,000,000 cash retention award for Gregory Halstead remains on the final allocation schedule.
> The named senior leadership awards total $41,000,000 ...

### 73. `C-070` (C29 · practice) — authorized Class B shares
- **Gold Answer:** the form post-merger charter authorizes 950,000,000 Class B shares.
- **Hops:** **2** — 2 hops (parent issue `C29` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.1 Entity Organization/form-of-amended-and-restated-certificate-of-incorporation-of-meridian-.docx` (passage `478`, chunk/part `10`); also matched in 4 other doc(s): `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/meridian-special-meeting-of-stockholders-approval-packet-and-inspector.docx`, `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/form-of-2024-management-incentive-plan-and-share-reserve-schedule.docx`, `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/form-of-amended-and-restated-bylaws-of-meridian-media-group-inc.docx` (+1 more)
- **Matched Keys:** `0.95 B`
- **Chunk / Snippet:**
> The Corporation is authorized to issue two classes of common stock: Class A Common Stock and Class B Common Stock. The form post-merger charter expressly authorizes 75,000,000 shares of Class A Common Stock and 950,000,000 shares of Class B Common Stock. The Class B Common Stock is the public economic class contemplated by the transaction schedules to the Agreement and Plan of Merger, with the transaction schedules using a stated issuance value of $15.00 per Class B share.
> The Preferred Stock may be issued in one or more series by resolution of the Board of Directors as provided in this Article IV. The Board of Directors is authorized, subjec ...

### 74. `C-032` (C14 · held-out) — excluded distributor credits
- **Gold Answer:** $132 million of accrued distributor rebates, service credits, and carriage-fee true-ups is excluded from the Merger Agreement NWC and indebtedness definitions.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/target-net-working-capital-definition-and-closing-adjustment-schedule.xlsx` (passage `66287`, chunk/part `3`); also matched in 2 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/net-working-capital-and-balance-sheet-detail-support-june-30-2024.xlsx`, `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/june-2024-deferred-subscriber-revenue-and-distributor-credit-liability.xlsx`
- **Matched Keys:** `0.132 B`
- **Chunk / Snippet:**
> Defined Term / Category (text) | Treatment in Schedule (text) | Amount at 2024-06-30 (currency, nullable) | Included in Target NWC (boolean, nullable) | Included in Indebtedness (boolean, nullable) | Agreement Reference (text)
> Target Net Working Capital | Target Net Working Capital is $1,205,000,000. | 1205000000 | Section 1.1; Schedule 1.1
> Reference balance sheet date | Reference balance sheet date for target NWC is June 30, 2024. | Section 1.1; Schedule 1.1
> Defined current assets | Current assets included only to the extent mapped as Included in Schedule 1.1. | 3295000000 | 1 | Section 1.1; Schedule 1.1
> Defined current liabilities | Current ...

### 75. `C-099` (C39 · practice) — Trace overhead charge
- **Gold Answer:** Meridian charged Trace a $26.8 million corporate overhead allocation in the FY2023 Trace earnout statement.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/trace-seller-representative-earnout-settlement-proposal-dated-march-22.docx` (passage `60235`, chunk/part `8`); also matched in 2 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.5 Acquisition Agreements and Earnouts/trace-fy2023-earnout-ebitda-statement-003.xlsx`, `6.0 Commercial Contracts and Revenue Relationships/6.5 Acquisition Agreements and Earnouts/trace-fy2023-earnout-ebitda-statement.xlsx`
- **Matched Keys:** `26,800`
- **Chunk / Snippet:**
> 5.  “Earnout EBITDA” means the applicable earnout EBITDA measure for the Trace brand under the Acquisition Agreement.
> 6.  “FY2023” means fiscal year 2023.
> 7.  “FY2023 Earnout Payment” means $38,000,000 if the FY2023 Earnout Threshold is achieved.
> 8.  “FY2023 Earnout Threshold” means Earnout EBITDA of at least $110,000,000 for FY2023.
> 9.  “Meridian Media” means Meridian Media Group, Inc.
> 10.  “Objection Letter” means the Seller Representative’s objection letter dated March 15, 2024 relating to MCNG’s FY2023 Trace earnout calculation.
> 11.  “Overhead Allocation” means the $26,800,000 Meridian corporate overhead allocation charged to Trace in the ...

### 76. `C-204` (C77 · practice) — New York HQ annual rent
- **Gold Answer:** the New York headquarters lease annual fixed rent is $58,400,000.
- **Hops:** **2** — 2 hops (parent issue `C77` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/eighth-amendment-to-lease-1290-sixth-avenue-headquarters-expansion-pre.docx` (passage `48419`, chunk/part `64`); also matched in 8 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/lease-agreement-1290-sixth-avenue-new-york-headquarters-rxr-vornado-jv.docx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-domestic-facilities-landlord-consent-and-estoppel-t.xlsx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/schedule-4-17-a-owned-real-property-and-material-leased-real-property-.xlsx` (+5 more)
- **Matched Keys:** `58,400`
- **Chunk / Snippet:**
> Landlord and Tenant reaffirm the Lease as the continuing agreement governing Tenant’s occupancy of the Premises in the Building. The amendments set forth in this Eighth Amendment are limited to the matters expressly stated herein and shall not be construed to modify any other Lease provision by implication.
> 14.2 Provisions Remaining in Effect
> All provisions of the underlying Lease not expressly amended remain in full force and effect, including:
> •  Article 1 - Definitions;
> •  Article 2 - Demise of Premises;
> •  Article 3 - Term; Commencement; Expiration;
> •  Article 4 - Fixed Rent; Additional Rent; Payment Terms, except as modified to reflect A ...

### 77. `C-436` (C161 · practice) — controller-litigation legal conclusion
- **Gold Answer:** the stockholder demand letters create material Delaware controller-litigation and injunctive-risk exposure.
- **Hops:** **2** — 2 hops (parent issue `C161` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/post-signing-claims-and-regulatory-inquiry-matter-log-august-2024.xlsx` (passage `56993`, chunk/part `1`)
- **Chunk / Snippet:**
> Included Intake Categories | Stockholder demand letters, books-and-records demand, threatened Delaware Court of Chancery injunctive-relief matter, regulatory CID, regulatory voluntary request, media-publication demand, counterparty cure notice, FCC Letter of Inquiry and affiliate reservation-of-rights letters.
> [Sheet Intake Log]
> Matter ID (text) | Received Date (date) | Matter Category (text) | Source Document (text) | Claimant or Regulator (text) | Responsible Business Unit (text) | Outside Counsel Owner (text) | Response or Cure Deadline (date/text) | Requested Relief / Request Scope (text) | Transaction-Notice Status (text) | Reserve Statu ...

### 78. `C-244` (C91 · practice) — environmental permitting budget absence
- **Gold Answer:** the Stage 27/28 Expansion plan has an environmental permitting line item of $0.
- **Hops:** **2** — 2 hops (parent issue `C91` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/melrose-lot-stage-27-28-expansion-capital-plan-june-2024.xlsx` (passage `53102`, chunk/part `11`) (+8 other passage(s) in same doc)
- **Chunk / Snippet:**
> WBS Code (text): SCOPE-009 | Workstream (text): Environmental permitting | Scope Statement (long text): Environmental permitting line item carried in the capital budget and tracked through preconstruction approvals. | Facility Area (text): Melrose Lot | Planned Start Period (text): Q3 2024 | Planned Finish Period (text): Q4 2024 | Related Budget Line(s) (text): ENV-001 | Owner / Responsible Entity (text): Meridian Pictures, Inc. | Capital Plan Date (text): June 2024
> WBS Code (text): SCOPE-010 | Workstream (text): Commissioning, turnover and project controls | Scope Statement (long text): Commissioning, acceptance testing, turnover readiness, ...

### 79. `C-122` (C48 · held-out) — Vistari SVOD exclusion
- **Gold Answer:** the 2016 Vistari agreement excludes subscription video-on-demand from Licensed Media.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/hrv-memorandum-vistari-studios-plc-v-meridian-pictures-early-case-asse.docx` (passage `55238`, chunk/part `36`); also matched in 10 other doc(s): `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/meridian-pictures-answer-and-counterclaims-to-vistari-complaint.docx`, `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/vistari-answer-to-meridian-pictures-counterclaims.docx`, `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/vistari-matter-schedule-a-availability-and-fy2025-slate-crosswalk.xlsx` (+7 more)
- **Chunk / Snippet:**
> The first interpretive focus is whether a challenged use involves an Included Picture subject to Section 4.3 or another Schedule A title governed by the Licensed Territory. Section 4.3 refers to Included Pictures and to the Territory. It should not be applied mechanically to every Schedule A title without confirming whether the title is listed on Exhibit A and whether the challenged availability occurred in the relevant Territory.
> The second focus is whether a challenged use falls within Licensed Media, Excluded Media, reserved rights or a separate non-licensed category. Section 2.1 defines Licensed Media to include free television, pay telev ...

### 80. `C-320` (C120 · held-out) — video measurement payload
- **Gold Answer:** S1 Playback Measurement Pixel v3 transmits content_title in the video_start payload for authenticated users.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/s1-playback-measurement-pixel-v3-privacy-review.docx` (passage `11750`, chunk/part `9`); also matched in 2 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/streamone-playback-measurement-pixel-v3-specification-and-authenticate.txt`, `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.3 Product Marketing and Consumer Compliance/s1-playback-measurement-pixel-v3-implementation-specification.docx`
- **Chunk / Snippet:**
> The product fact table below identifies the reviewed specification and the principal product, ownership, event, and consent facts used for this privacy review. These facts are used consistently throughout the launch record, payload mapping, consent and preference analysis, and post-implementation validation.
> Field | Value
> Specification name | S1 Playback Measurement Pixel v3
> Version date | June 7, 2024
> Document title | S1 Playback Measurement Pixel v3 Privacy Review
> Effective date | 2024-06-07
> Product | StreamOne
> Product code | S1
> Product owner | StreamOne Media Services, LLC
> Privacy governance parent | Meridian Media Group, Inc.
> Product cate ...

### 81. `C-325` (C122 · held-out) — Al-Ruwad broadcast capex veto
- **Gold Answer:** Al-Ruwad consent is required for an annual consolidated budget exceeding $500,000,000 in broadcast capital expenditures.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/al-ruwad-strategic-holdings-spc-governance-side-letter.docx` (passage `65008`, chunk/part `42`); also matched in 2 other doc(s): `2.0 Transaction Documents and Signing Records/2.2 Signing Ancillaries Funding and Support Agreements/project-lighthouse-al-ruwad-governance-and-information-rights-side-let.docx`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/fcc-governance-rights-q-a-al-ruwad-side-letter.eml`
- **Matched Keys:** `0.5 B`
- **Chunk / Snippet:**
> The annual budget package shall include:
> 1.  a consolidated annual operating budget;
> 2.  segment budgets;
> 3.  a consolidated capital expenditure budget;
> 4.  broadcast capital expenditure detail;
> 5.  headcount plans;
> 6.  debt, liquidity and cash-flow projections;
> 7.  major strategic initiatives and management priorities;
> 8.  principal assumptions underlying revenue, OIBDA, capital expenditure, debt and liquidity projections; and
> 9.  any other budget materials provided to the Board in connection with approval of the annual budget.
> Any annual consolidated budget exceeding $500,000,000 in broadcast capital expenditures is subject to Al-Ruwad Cons ...

### 82. `C-443` (C164 · held-out) — FCC regulatory tail fee
- **Gold Answer:** Merger Agreement Section 10.3(c) provides an additional $150,000,000 regulatory tail fee if FCC approval is the sole unsatisfied regulatory approval at termination.
- **Hops:** **2** — 2 hops (parent issue `C164` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-august-6-2024-special-meeting.docx` (passage `3684`, chunk/part `35`); also matched in 17 other doc(s): `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-8-2024-transaction-approval-meeting.docx`, `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-written-consent-proxy-and-registration-statement-filing.docx`, `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-special-committee-minutes-july-6-2024.docx` (+14 more)
- **Matched Keys:** `0.15 B`
- **Chunk / Snippet:**
> Judge Harriet Coleman, Peter Corliss and Marcus Ironford provided an update on the go-shop / matching-bid process. The Chair noted that the July 8 board minutes Section 10.10 approved the go-shop / matching-bid process. Counsel stated that the process is governed by Section 6.2 of the Merger Agreement.
> Counsel reviewed the key terms for the Board. The go-shop / matching-bid window commenced on July 8, 2024 and is scheduled to end on August 22, 2024. The Company termination fee on a superior proposal is $400,000,000. The Parent reverse termination fee is $400,000,000. An additional FCC regulatory tail fee of $150,000,000 applies if FCC approva ...

### 83. `C-217` (C82 · held-out) — Fibra Uno consent absence
- **Gold Answer:** no executed landlord authorization, waiver, or non-objection letter from Fibra Uno exists.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/international-and-canada-facilities-lease-and-workspace-abstract-matri.xlsx` (passage `48687`, chunk/part `4`); also matched in 2 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-material-lease-estoppel-certificate-tracker-august-.xlsx`, `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/fibra-uno-authorization-request-correspondence-torre-reforma-latino-au.eml`
- **Chunk / Snippet:**
> Facility ID (text): INT-MX-MEX-001 | Facility / Location (text): Mexico City HQ | Country (text): Mexico | Instrument Type (text): Lease | Tenant or Licensee (text): Meridian Latinoamérica, S. de R.L. de C.V. | Landlord or Licensor (text): Fibra Uno | Premises / Location (text): Torre Reforma Latino, Paseo de la Reforma 296, Piso 30, Cuauhtémoc, 06600 Ciudad de México | Premises Detail (text): Mexico City headquarters | Rentable Square Feet or Seats (number/text): 82000 | Annual Rent / Base Rent Amount (number/text): 44000000 | Rent Currency (text): MXN | Initial Term Start (date): 2020-04-01 | Term Expiry / Expiration (date): 2030-03-31 | Pr ...

### 84. `C-476` (C174 · held-out) — accelerated award value
- **Gold Answer:** the accelerated RSU value at the $15.00 deal price is $330.0 million.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C174` needs 4 passages within 1 file)
- **Answering Doc:** `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/meridian-preliminary-transaction-valuation-purchase-price-allocation-s.xlsx` (passage `32975`, chunk/part `26`); also matched in 7 other doc(s): `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/employee-equity-award-treatment-and-change-in-control-settlement-model.xlsx`, `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-employee-equity-change-in-control-settlement-ledger-july-2024.xlsx`, `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-equity-award-employer-payroll-tax-model-closing-case.xlsx` (+4 more)
- **Matched Keys:** `0.33 B`
- **Chunk / Snippet:**
> Input ID (text): CAP-004 | Capitalization Item (text): Pre-deal Meridian Class B shares | Security / Holder Group (text): Meridian Class B holders | Shares / Units (number): 645000000 | Value Per Share (currency USD): 15 | Calculated Value (currency USD): 9675000000 | Source / Reference (text): Merger Agreement Schedule 4.5(a); Exhibit D | Model Use (text): Leg B share input
> Input ID (text): CAP-005 | Capitalization Item (text): Pre-deal total common shares | Security / Holder Group (text): Meridian Class A and Class B holders | Shares / Units (number): 686000000 | Source / Reference (text): Merger Agreement Schedule 4.5(a); Exhibit D | Model ...

### 85. `C-077` (C31 · practice) — actual equity award overhang
- **Gold Answer:** Meridian's equity ledgers show 24.85 million outstanding unvested or deferred equity awards before PSU maximum-vesting mechanics.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C31` needs 3 passages within 1 file)
- **Answering Doc:** `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-equity-award-dilution-and-psu-settlement-worksheet-june-30-20.xlsx` (passage `71401`, chunk/part `47`); also matched in 2 other doc(s): `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-equity-award-overhang-summary-ledger-june-30-2024.xlsx`, `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/equity-awards-stock-ledger-and-transaction-equity-support.xlsx`
- **Matched Keys:** `24,850`
- **Chunk / Snippet:**
> Weighted-Average Exercise Price: Director RSUs | currency: number | Weighted-average exercise price for in-the-money options: Director RSUs outstanding as of June 30, 2024 | $8.10: 800,000 | 01_Source_Index; 04_Option_ITM_Summary: 01_Source_Index; 02_Award_Population | 04_Option_ITM_Summary; 09_Reconciliation_Controls: 03_Overhang_Reconciliation; 09_Reconciliation_Controls
> Weighted-Average Exercise Price: Total Unvested or Deferred Equity Awards Before PSU Maximum-Vesting Mechanics | currency: formula/number | Weighted-average exercise price for in-the-money options: Total award population before PSU maximum-vesting mechanics | $8.10: 24,850, ...

### 86. `C-339` (C127 · practice) — ACMA Al-Ruwad omission
- **Gold Answer:** the ACMA ownership schedule does not list Al-Ruwad Strategic Holdings SPC.
- **Hops:** **2** — 2 hops (parent issue `C127` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-august-22-2024-special-meeting.docx` (passage `3632`, chunk/part `30`); also matched in 20 other doc(s): `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-august-6-2024-special-meeting.docx`, `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-18-2024-special-meeting.docx`, `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-25-2024-regular-meeting.docx` (+17 more)
- **Chunk / Snippet:**
> HRV also noted that a CFIUS voluntary notice is being coordinated in light of the participation of Al-Ruwad Strategic Holdings SPC. Counsel stated that CFIUS materials would be reviewed for consistency with the sponsor commitment materials, governance rights, information rights, financing sources and post-closing ownership structure.
> The non-U.S. regulatory workstreams include EC DG Comp, CMA, Ofcom, IFT and ACMA. Counsel stated that the timing and content of these workstreams would be coordinated with Meridian management, Halcyon Pictures Holdings, LLC and, where appropriate, Wexler, Ostrand & Kim LLP, counsel to Halcyon Pictures Holdings, L ...

### 87. `C-057` (C24 · held-out) — Class B votes for
- **Gold Answer:** 287.4 million Class B shares voted FOR the merger proposal.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C24` needs 3 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/inspector-of-election-final-report-special-meeting-of-stockholders-aug.xlsx` (passage `7967`, chunk/part `8`); also matched in 1 other doc(s): `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/meridian-special-meeting-of-stockholders-approval-packet-and-inspector.docx`
- **Matched Keys:** `287,400`
- **Chunk / Snippet:**
> Proposal no. (number) | Security class (text) | Shares outstanding and entitled to vote (number) | Votes FOR (number) | Votes AGAINST (number) | Abstentions (number) | Broker non-votes (number) | Total vote categories accounted (formula/number) | Variance to entitled shares (formula/number) | Tabulation source (text)
> Proposal no. (number): 1 | Security class (text): Meridian Class A Common Stock | Shares outstanding and entitled to vote (number): 41000000 | Votes FOR (number): 41000000 | Votes AGAINST (number): 0 | Abstentions (number): 0 | Broker non-votes (number): 0 | Total vote categories accounted (formula/number): =SUM(D2:G2) | Variance ...

### 88. `C-340` (C127 · practice) — ACMA legal conclusion
- **Gold Answer:** the ACMA notification is inconsistent with the CFIUS notice and cap table because it omits Al-Ruwad's sovereign-adjacent 6.8% stake.
- **Hops:** **2** — 2 hops (parent issue `C127` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/post-merger-pro-forma-capitalization-and-management-incentive-reserve-.xlsx` (passage `65520`, chunk/part `17`); also matched in 3 other doc(s): `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/ofcom-information-request-meridian-uk-change-of-control.eml`, `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/project-lighthouse-cfius-voluntary-notice.docx`, `9.0 Regulatory Filings and Government Inquiries/9.2 Regulatory Correspondence and Information Requests/ofcom-information-request-thread-meridian-uk-change-of-control-august-.eml`
- **Matched Keys:** `0.068`
- **Chunk / Snippet:**
> Investor / Funding Source (text): Northwind Growth Equity IV, L.P. | Sponsor Line Description (text): Growth-equity fund sponsor investor | Jurisdiction / Organization (text): Delaware | Commitment Amount (currency USD): 250000000 | Stated Issuance Value Per Class B Share (currency USD): 15 | Calculated Primary Shares (number): 16666666.67 | Fully Diluted Pro Forma Net Stake (percentage): 5.2% | Included in Sponsor Consortium Net Stake (boolean): 1
> Investor / Funding Source (text): Al-Ruwad Strategic Holdings SPC | Sponsor Line Description (text): Sovereign-adjacent strategic capital vehicle | Jurisdiction / Organization (text): Abu Dhabi Glo ...

### 89. `C-456` (C168 · held-out) — SEC production deadline
- **Gold Answer:** the SEC August 16, 2024 voluntary request letter requests production by September 3, 2024.
- **Hops:** **2** — 2 hops (parent issue `C168` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.3 Legal Holds Preservation and Records Management/preservation-instruction-sec-transaction-production-request.docx` (passage `62155`, chunk/part `9`); also matched in 2 other doc(s): `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/june-30-2024-legal-accrual-and-settlement-reserve-detail.xlsx`, `9.0 Regulatory Filings and Government Inquiries/9.2 Regulatory Correspondence and Information Requests/sec-voluntary-request-response-tracker-meridian-coastline-halcyon-tran.xlsx`
- **Matched Keys:** `2024-08-16`, `2024-09-03`
- **Chunk / Snippet:**
> The trigger for this instruction is the SEC August 16, 2024 voluntary production request concerning the Meridian, Coastline and Halcyon transaction. The request seeks voluntary production of transaction-process and related materials concerning the Halcyon / Coastline / Meridian transaction.
> Meridian Legal is coordinating the request with Halberstam Reed & Voss LLP as company counsel and Corliss Whitfield LLP for Special Committee materials. Recipients must cooperate promptly with reasonable preservation, interview, collection and follow-up requests from Meridian Legal, Halberstam Reed & Voss LLP and Corliss Whitfield LLP.
> 4.2 Production Deadl ...

### 90. `C-240` (C90 · held-out) — Culver City remediation estimate
- **Gold Answer:** the total estimated Culver City remediation and vapor-mitigation cost is $18,600,000.
- **Hops:** **2** — 2 hops (parent issue `C90` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/remediation-cost-memorandum-5555-melrose-studios-former-building-b-14-.docx` (passage `53887`, chunk/part `5`)
- **Matched Keys:** `18,600`
- **Chunk / Snippet:**
> Total estimated remediation and mitigation cost | $18,600,000
> 2. Purpose and Scope of Memorandum
> 2.1 Purpose.  The purpose of this memorandum is to provide a planning-level cost estimate for remediation, vapor mitigation and monitoring work identified for the Culver City studio lot before T=0. The memorandum is intended to describe the anticipated project components, present the cost estimate in a manner suitable for planning and budgeting, and identify the principal documents and data used to develop the estimate.
> The intended recipients are Meridian Pictures, Inc., as the facility owner and operating company for 5555 Melrose Studios, and Me ...

### 91. `C-352` (C132 · held-out) — Tennessee filing gap
- **Gold Answer:** filed Tennessee franchise/excise tax returns are absent for Meridian Broadcast Network, LLC for tax years 2021, 2022, and 2023.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `11.0 Tax/11.1 Tax Returns and Filing Footprint/state-and-foreign-income-tax-filing-footprint-summary-open-years-2021-.xlsx` (passage `29492`, chunk/part `141`)
- **Chunk / Snippet:**
> Count Line No. (number): 5 | Footprint Category (text): State | Tax Year (number): 2022 | Jurisdiction (text): Tennessee | Tax Type Counted (text): Franchise/excise tax | Source Summary Sheet (text): 05_2022_State_Footprint | Formula (text): =COUNTIFS('05_2022_State_Footprint'!D:D,"Tennessee",'05_2022_State_Footprint'!E:E,"Franchise/excise tax") | Formula Result (number): 0 | Effective Date (date): 2024-07-08
> Count Line No. (number): 6 | Footprint Category (text): State | Tax Year (number): 2023 | Jurisdiction (text): Tennessee | Tax Type Counted (text): Franchise/excise tax | Source Summary Sheet (text): 06_2023_State_Footprint | Formula (te ...

### 92. `C-167` (C66 · held-out) — ISO qualification per grantee
- **Gold Answer:** only 40,000 shares per grantee can qualify as ISO shares in the April 1, 2024 StreamOne ISO batch.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C66` needs 4 passages within 1 file)
- **Answering Doc:** `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/streamone-april-2024-iso-option-grant-ledger.xlsx` (passage `73219`, chunk/part `4`); also matched in 1 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/equity-awards-stock-ledger-and-transaction-equity-support.xlsx`
- **Matched Keys:** `40,000`, `2024-04-01`
- **Chunk / Snippet:**
> Source / Topic (text): 2025 First-Exercisable ISO Share Limit | Reference (text): $100,000 first-exercisable limit divided by $2.50 grant-date fair market value | Ledger Term (text): Only 40,000 shares per grantee can qualify as ISO shares under the first-exercisable limit for the 2025 vesting year. | Numeric Value (number/text): 40000
> [Sheet Grant Ledger]
> Grant ID (text) | Issuer (text) | Subsidiary Award Population (text) | Stock-Plan Administrator (text) | Grant Batch Date (date) | Award Type Label (text) | Underlying Security (text) | Class B-Equivalent Option Shares (number) | Exercise Price Per Share (currency) | Grant-Date Fair Market ...

### 93. `C-016` (C7 · practice) — Cablecrest service-credit rate
- **Gold Answer:** Cablecrest Section 7.4(b) provides a 4.0% annual service-level credit after MBN ceases to rank among the top four English-language broadcast networks.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/distributor-revenue-concentration-and-advertising-revenue-support.xlsx` (passage `77393`, chunk/part `42`); also matched in 8 other doc(s): `4.0 Financial Reporting and Accounting/4.2 Management Accounts General Ledger and Segment Reporting/fy2023-cablecrest-billing-and-service-credit-reserve-detail.xlsx`, `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/cablecrest-communications-fy2023-billing-and-service-credit-reserve-de.xlsx`, `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/cablecrest-communications-h1-2024-billing-rebates-and-true-up-detail.xlsx` (+5 more)
- **Matched Keys:** `0.04`
- **Chunk / Snippet:**
> Support Line (text) | Clause / Source (text) | Clause Summary or Workbook Fact (text) | Eligible Fee Base ($mm) (number) | Credit Rate (percentage) | Calculated Annual Service-Level Credit ($mm) (number) | Recorded Service-Credit Liability at 2023-12-31 ($mm) (number) | Applies to MBN Retransmission Fees Billed to Cablecrest (boolean) | Applies to MCNG Carriage Fees Billed to Cablecrest (boolean) | Source Sheet (text)
> Section 7.4(b) service-level credit summary | Cablecrest Agreement Section 7.4(b) | If MBN ceases to rank among the top four English-language broadcast networks in Nielsen C3 primetime adults 25-54 for a full broadcast season, D ...

### 94. `C-278` (C104 · held-out) — Vistari damages demand
- **Gold Answer:** Vistari seeks damages of not less than $200,000,000 in Case No. 22-CV-08147.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C104` needs 3 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-august-18-2024-risk-management-meeting.docx` (passage `3525`, chunk/part `13`); also matched in 8 other doc(s): `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/halcyon-pictures-notice-of-indemnifiable-losses-under-2019-co-financin.eml`, `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/vistari-litigation-docket-sheet-and-case-calendar-as-of-august-22-2024.docx`, `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/vistari-matter-recoupment-cap-and-damages-summary-q2-2024.xlsx` (+5 more)
- **Matched Keys:** `0.2 B`, `CV-08147`
- **Chunk / Snippet:**
> Mr. Ansel reviewed the status of Vistari Studios PLC v. Meridian Pictures, Inc., Case No. 22-CV-08147, pending in the United States District Court for the Southern District of New York. Management reported that the matter was filed in October 2022 and that Vistari Studios PLC alleges breach of a 2016 international distribution / sublicensing agreement covering approximately 140 library titles.
> The Board was advised that Vistari Studios PLC seeks damages of $200,000,000. Management reported that discovery activity was continuing, that the current discovery close was scheduled for November 30, 2024, and that trial-ready timing was expected in Q ...

### 95. `C-503` (C181 · practice) — Barrow response absence
- **Gold Answer:** no on-air correction script, published correction notice, written retraction, settlement agreement, or response letter to Whitfield Barrow was issued on or before August 22, 2024.
- **Hops:** **2** — 2 hops (parent issue `C181` needs 4 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/hrv-preliminary-assessment-whitfield-barrow-demand-2024-08-21.eml` (passage `55545`, chunk/part `2`); also matched in 4 other doc(s): `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/internal-draft-response-strategy-notes-whitfield-barrow-demand-2024-08.eml`, `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/post-signing-claims-and-regulatory-inquiry-matter-log-august-2024.xlsx`, `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/whitfield-barrow-counsel-demand-letter-on-point-sunday-2024-08-15.eml` (+1 more)
- **Matched Keys:** `2024-08-22`
- **Chunk / Snippet:**
> The demand also alleges unauthorized placement or replay of the interview episode on subscription or pay streaming services, including StreamOne Media Services, LLC and Palisade Networks, Inc.’s Palisade+ tier, without the separate written approval referenced in Paragraph 4 of the appearance release.
> The requested relief and process demands include an immediate retraction, an on-air correction, a written retraction, and an on-air correction and written retraction no later than August 22, 2024. The demand also requests preservation of relevant materials, settlement discussions with authorized representatives of Meridian Broadcast Network, LLC ...

### 96. `C-366` (C137 · practice) — Colorado remote employees
- **Gold Answer:** StreamOne had 47 remote-only U.S. employees with home state Colorado.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/state-apportionment-intercompany-royalty-and-transfer-pricing-support.xlsx` (passage `79589`, chunk/part `6`); also matched in 2 other doc(s): `8.0 Employment Labor and Benefits/8.1 Workforce Employment and Retention/u-s-remote-only-workforce-census-by-home-state-and-manager-worksite-20.xlsx`, `8.0 Employment Labor and Benefits/8.2 Payroll Benefits and Compensation Support/u-s-remote-workforce-payroll-tax-state-and-manager-worksite-census-jun.xlsx`
- **Chunk / Snippet:**
> Record Type (text): Location census | Location / Home State (text): Atlanta, GA | State Code (text): GA | Headcount (number): 480 | Primary Employing Entity (text): Meridian Pictures, Inc. | Function (text): Production hub | Function Headcount (number): 480 | Payroll Withholding State (text): GA | Support Source (text): Headcount census support
> Record Type (text): Location census | Location / Home State (text): Nashville, TN | State Code (text): TN | Headcount (number): 210 | Primary Employing Entity (text): Meridian Broadcast Network, LLC | Function (text): Affiliate services | Function Headcount (number): 210 | Payroll Withholding State (te ...

### 97. `C-170` (C67 · practice) — California workforce covenant count
- **Gold Answer:** 6,850 California employees are covered by the U.S. Employee Covenants Agreement 2020 form.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `8.0 Employment Labor and Benefits/8.1 Workforce Employment and Retention/california-workforce-census-and-covenant-template-coverage-2024-06-30.xlsx` (passage `156010`, chunk/part `35`)
- **Matched Keys:** `6,850`
- **Chunk / Snippet:**
> Active California employees in Los Angeles, Burbank and Culver City | Meridian Media Group, Inc. | Los Angeles; Burbank; Culver City | U.S. Employee Covenants Agreement — 2020 form | 2020-01-01 | Meridian U.S. Employee Covenants Agreement — 2020 Form | all U.S. exempt and non-exempt employees hired or promoted after January 1, 2020 | Cover Page / Form Control Page; Section 1.1 Covered Employees; Exhibit C — 2020 Form Rider Index / State-Specific Schedule Status | No | 6850
> [Sheet Compensation_Bands]
> Report Date (date) | Population (text) | Annual Compensation Band (text) | Band Minimum USD (number) | Band Maximum USD (number/text) | Employee ...

### 98. `C-485` (C177 · practice) — Cavalry license term
- **Gold Answer:** the Cavalry Toys master toy license term expires on December 31, 2032.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C177` needs 4 passages within 1 file)
- **Answering Doc:** `6.0 Commercial Contracts and Revenue Relationships/6.3 Consumer Products and Merchandising Licenses/master-toy-license-agreement-iron-vanguard-and-kaiju-legion-cavalry-to.docx` (passage `127424`, chunk/part `17`); also matched in 1 other doc(s): `7.0 Content Rights Intellectual Property and Technology/7.2 Franchise Co-Financing and Participations/meridian-ip-franchise-ownership-schedule-kaiju-legion-and-emberfall-20.xlsx`
- **Matched Keys:** `2032-12-31`
- **Chunk / Snippet:**
> The Term begins on January 1, 2022. Licensee may exercise the licensed rights beginning on that date, including product development, manufacturing planning, retailer presentations, sales solicitation, marketing preparation and commercial launch activities.
> 3.2 Expiration.  The Term expires on December 31, 2032, unless earlier terminated in accordance with this Agreement. Expiration of the Term does not affect accrued payment obligations, accrued reporting obligations, indemnity obligations, confidentiality obligations, sell-off rights or other rights and obligations that expressly or by their nature survive expiration.
> 3.3 Contract Years
> Repo ...

### 99. `C-500` (C181 · practice) — Barrow threatened amount
- **Gold Answer:** Whitfield Barrow's August 15, 2024 demand threatens claims seeking damages up to $10,000,000,000.
- **Hops:** **2** — 2 hops (parent issue `C181` needs 4 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/internal-draft-response-strategy-notes-whitfield-barrow-demand-2024-08.eml` (passage `55565`, chunk/part `2`); also matched in 1 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-barrow-demand-and-fcc-inquiry-assessment-letter-august-2024.docx`
- **Matched Keys:** `10 B`, `2024-08-15`
- **Chunk / Snippet:**
> The letter demands immediate retraction, on-air correction, written retraction, preservation of relevant materials, and settlement discussions. The letter further states that Vice President Barrow is prepared to pursue claims seeking damages up to $10,000,000,000 under the consumer-deception statute of his home state.
> Factual-review workstreams before any response position
> 1. Broadcast transcript workstream
> - Locate and review the final as-aired transcript for the June 30, 2024 On Point Sunday episode.
> - Compare the as-aired transcript against the full interview transcript and any available raw interview transcript.
> - Identify the specific qu ...

### 100. `C-434` (C161 · practice) — Coastline per-share consideration
- **Gold Answer:** Coastline receives $58.54 per Class A share in cash.
- **Hops:** **2** — 2 hops (parent issue `C161` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/cma-section-109-notice-uk-competition-review-information-request.docx` (passage `58729`, chunk/part `16`); also matched in 14 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/corliss-whitfield-engagement-letter-stockholder-demands-and-special-co.docx`, `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/corliss-whitfield-stockholder-demand-assessment-letter-august-2024.docx`, `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/ec-dg-competition-article-11-request-streaming-and-pay-tv-wholesale-ma.docx` (+11 more)
- **Chunk / Snippet:**
> The transaction combines the film, television, broadcast, cable, premium pay-TV, streaming, content distribution and international activities of Meridian with Halcyon’s privately held Los Angeles film and television studio business. The CMA’s review requires information concerning the UK activities and competitive implications of that combination, including both ordinary-course UK operations and transaction-specific analyses prepared by or for Meridian.
> 3.2 Transaction Structure
> Project Lighthouse is structured as an integrated three-leg transaction.
> Leg A — Coastline Buyout. Coastline Amusements Holdings, LLC sells 41,000,000 shares of Merid ...

### 101. `C-236` (C88 · held-out) — New York stale estoppel date
- **Gold Answer:** the only New York HQ estoppel in the VDR is dated May 14, 2021.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-material-lease-estoppel-certificate-tracker-august-.xlsx` (passage `50428`, chunk/part `3`); also matched in 2 other doc(s): `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/rxr-vornado-jv-headquarters-lease-correspondence-1290-sixth-avenue-feb.eml`, `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/rxr-vornado-jv-landlord-estoppel-certificate-1290-sixth-avenue-may-202.docx`
- **Matched Keys:** `2021-05-14`
- **Chunk / Snippet:**
> Tracker ID (text): EST-001 | Schedule 6.15(a) Property Name (text): 1290 Sixth Avenue, New York | Tenant (text): Meridian Media Group, Inc. | Landlord (text): RXR/Vornado JV | Address (text): 1290 Sixth Avenue, New York, NY 10104 | Rent (currency/text): $58,400,000 | Rent Currency (text): USD | Rent Amount Numeric (number): 58400000 | Rent Description (text): Annual fixed rent | Expiration / Expiry (date): 2033-12-31 | Estoppel Request Date (date/text): 2024-07-15 | Certificate Date (date/text): 2021-05-14 | Certificate Type (text): Prior landlord estoppel certificate | Addressee (text): Consolidated Bay Trust, N.A. | Current Status (text): P ...

### 102. `C-363` (C136 · held-out) — distributor HQ sourcing
- **Gold Answer:** Cablecrest receipts were assigned to Pennsylvania, Skyband receipts to Colorado, and PrismStream receipts to Delaware in the FY2023 MBN/MCNG apportionment workpaper.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/fy2023-mbn-and-mcng-carriage-receipts-state-apportionment-methodology-.xlsx` (passage `38406`, chunk/part `6`); also matched in 4 other doc(s): `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/fy2023-other-distributor-pool-carriage-receipts-market-sourcing-reconc.xlsx`, `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/h1-2024-mbn-and-mcng-major-distributor-carriage-receipt-sourcing-rollf.xlsx`, `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/state-apportionment-intercompany-royalty-and-transfer-pricing-support.xlsx` (+1 more)
- **Chunk / Snippet:**
> Methodology Item (text): Sourcing note | Receipt Population (text): FY2023 distributor carriage and retransmission receipts | Methodology Text / Rule (text): Distributor carriage fees sourced to customer legal address / billing address. | Customer / Distributor (text): Cablecrest Communications, Inc.; Skyband Satellite Systems, LLC; PrismStream Digital, Inc. | State Field Used (text): Customer legal address / billing address | Assigned State (text): Pennsylvania; Colorado; Delaware | Applied Amount (US$): 1060000000 | Output Sheet (text): Distributor_Receipts_Summary
> Methodology Item (text): Cablecrest state assignment | Receipt Population (t ...

### 103. `C-395` (C147 · practice) — Pennsylvania receipts
- **Gold Answer:** Pennsylvania StreamOne subscription receipts from 2021 through June 30, 2024 totaled $503.7 million.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `11.0 Tax/11.1 Tax Returns and Filing Footprint/pennsylvania-sales-and-use-tax-returns-and-streaming-product-workpaper.docx` (passage `29283`, chunk/part `8`); also matched in 2 other doc(s): `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/streamone-and-palisade-us-streaming-receipts-export-pa-chicago-wa-2021.xlsx`, `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/fy2023-tax-provision-and-indirect-tax-utp-support.xlsx`
- **Matched Keys:** `503,700`, `2024-06-30`
- **Chunk / Snippet:**
> This package contains filed Pennsylvania sales and use tax return abstracts, streaming subscription receipt workpapers, product-code taxability configuration schedules, and principal exposure computation workpapers for open periods through June 30, 2024. The package covers StreamOne base streaming subscription receipts, Palisade+ streaming product receipts, and StreamOne ad-free upgrade receipts identified through Pennsylvania customer billing-state fields and mapped to the Pennsylvania product-code configuration retained by the tax department.
> 2. Filing Period Inventory
> 2.1 Covered Periods
> The reporting periods covered by this package are de ...

### 104. `C-312` (C117 · practice) — StartNext launch date
- **Gold Answer:** StartNext launched on 2024-06-17.
- **Hops:** **2** — 2 hops (parent issue `C117` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `7.0 Content Rights Intellectual Property and Technology/7.4 Software IP Engineering and Open Source/startnext-recommendation-service-june-2024-launch-contribution-report.xlsx` (passage `151068`, chunk/part `4`)
- **Matched Keys:** `2024-06-17`
- **Chunk / Snippet:**
> Release Identifier (text): STARTNEXT-2024.06 | Covered Launch Release (text): StartNext Recommendation Service June 2024 | Release Owner (text): StreamOne Media Services, LLC | Parent Company (text): Meridian Media Group, Inc. | Product Area (text): StreamOne personalization services | Service Scope (text): Recommendation service, ranking API, churn-save worker, and personalization UI launch changes | Effective Date (date): 2024-06-17 | Production Launch Date (date): 2024-06-17 | Launch Status (text): Launched | Repository Count (number): 4 | Contribution Record Count (number): 96 | Author ID Count (number): 18 | Deployment Environment Count ...

### 105. `C-251` (C95 · practice) — Mumbai certificate expiration
- **Gold Answer:** the last fire/life-safety certificate for StreamOne's Mumbai premises expired on March 31, 2024.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/one-bkc-mumbai-operations-fire-life-safety-and-environmental-occupancy.docx` (passage `53576`, chunk/part `0`); also matched in 1 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/radius-developers-streamone-india-compliance-certificates-notice-july-.eml`
- **Matched Keys:** `2024-03-31`
- **Chunk / Snippet:**
> One BKC Mumbai Operations - Fire Life Safety and Environmental Occupancy Certificates FY2023-2024.
> Effective Date: April 1, 2023
> Certificate Packet Period: FY2023-2024; April 1, 2023 through March 31, 2024
> Subject
> Annual fire/life-safety and environmental occupancy certificate packet for the One BKC Mumbai operations premises.
> Facility / Premises Identification
> Facility / Premises: One BKC, G-Block, Bandra Kurla Complex, Mumbai 400051, India
> Tenant / Occupant: StreamOne Media Services, LLC, acting through its India operations branch
> Landlord: Radius Developers
> Covered Area: StreamOne India Operations — Floors 18-20, 95,000 square feet
> Certify ...

### 106. `C-449` (C166 · held-out) — SAG-AFTRA settlement amount
- **Gold Answer:** Meridian must pay $18,700,000 to SAG-AFTRA no later than September 30, 2024.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C166` needs 4 passages within 1 file)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/guild-residual-claims-executed-settlement-term-sheets-july-2024.docx` (passage `59178`, chunk/part `12`); also matched in 7 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-guild-residual-settlement-assessment-letter-july-2024.docx`, `14.0 Insurance/14.1 Policies Tail Coverage and Claims/guild-residual-audit-settlements-broker-notice-and-coverage-correspond.eml`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/guild-residual-settlement-term-sheet-transmittal-wga-sag-aftra-dga.eml` (+4 more)
- **Matched Keys:** `18,700`, `2024-09-30`
- **Chunk / Snippet:**
> SAG-AFTRA Executed Settlement Term Sheet | July 24, 2024 | Meridian Pictures, StreamOne, SAG-AFTRA | $18,700,000 | SAG-AFTRA | No later than September 30, 2024 | Corrected performer residual data | As stated in the SAG-AFTRA term sheet | SAG-AFTRA release is conditioned upon payment and delivery of corrected performer residual data | SAG-AFTRA reserves audit rights for underpayments exceeding $2,500,000 in the corrected data set
> DGA Executed Settlement Term Sheet | July 26, 2024 | Meridian Pictures, StreamOne, DGA | $14,000,000 | DGA | No later than October 31, 2024 | Corrected title schedule | As stated in the DGA term sheet | DGA release ap ...

### 107. `C-282` (C106 · held-out) — Fothergill backend step-up
- **Gold Answer:** Adrienne Fothergill is entitled to a 1.5 percentage-point backend participation step-up from the May 1, 2024 Priya Sundaram-Bell amendment.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `6.0 Commercial Contracts and Revenue Relationships/6.4 Talent and Overall Deals/first-amendment-to-priya-sundaram-bell-overall-agreement.docx` (passage `129162`, chunk/part `0`); also matched in 1 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.4 Talent and Overall Deals/priya-sundaram-bell-agent-cover-email-re-may-2024-amendment-2024-05-02.eml`
- **Matched Keys:** `2024-05-01`
- **Chunk / Snippet:**
> First Amendment to Priya Sundaram-Bell Overall Agreement
> Execution Copy Prepared for DOCX Signature Circulation
> Effective Date: May 1, 2024
> Amendment to the Priya Sundaram-Bell Overall Agreement dated October 1, 2022
> This First Amendment to Priya Sundaram-Bell Overall Agreement is made in connection with the Priya Sundaram-Bell Overall Agreement dated October 1, 2022, originally entered into among StreamOne Media Services, LLC, as Company; Meridian Pictures, Inc., as Company Affiliate; Sundaram Bell Productions, LLC, as Loan-Out; and Priya Sundaram-Bell, individually, as Artist and Inducement Party.
> The parties to this First Amendment are:
> • ...

### 108. `C-459` (C169 · practice) — CFIUS passive representation
- **Gold Answer:** the filed CFIUS notice says Al-Ruwad will not have board representation, observer rights, veto rights, or access to material nonpublic technical information or sensitive personal data.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/cfius-follow-up-questions-al-ruwad-governance-and-information-rights.docx` (passage `58708`, chunk/part `55`); also matched in 8 other doc(s): `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/cfius-follow-up-questions-al-ruwad-governance-rights.eml`, `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/project-lighthouse-cfius-exhibit-a-transaction-structure-and-post-clos.docx`, `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/project-lighthouse-cfius-exhibit-b-al-ruwad-ownership-and-control-chai.docx` (+5 more)
- **Chunk / Snippet:**
> Topic | Prior CFIUS Filing Reference | Key Facts
> Project Lighthouse transaction | CFIUS Voluntary Notice Executive Summary; Part II — Transaction Structure and Consideration | Integrated three-leg transaction; total transaction consideration $8.0 billion
> Merger Agreement | Executed Agreement and Plan of Merger, Contract No. HAL-MER-2024-0708, dated July 8, 2024 | Section 2.1 Transaction Structure; Section 2.2 Merger; Section 2.6 Sponsor Primary Investment; Section 2.7 Aggregate Newly Issued Class B Shares
> Al-Ruwad identity | CFIUS Voluntary Notice Section 4.1 — Al-Ruwad Legal Identity | Al-Ruwad Strategic Holdings SPC, ADGM, ADGM Registration ...

### 109. `C-288` (C108 · held-out) — PrismStream uncapped indemnity
- **Gold Answer:** the PrismStream data-sharing addendum's liability cap does not apply to Section 11.2 indemnity obligations for unauthorized use of PrismStream Subscriber Data.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C108` needs 3 passages within 1 file)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/project-compass-q3-audience-extension-privacy-review-approval.docx` (passage `11675`, chunk/part `40`); also matched in 3 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/project-compass-q3-audience-extension-requirements-july-2024.txt`, `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/prismstream-digital-subscriber-data-sharing-addendum.docx`, `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/prismstream-subscriber-data-sharing-addendum.docx`
- **Chunk / Snippet:**
> Unauthorized use indemnity | Data Addendum Section 11.2 | Programmer indemnifies PrismStream for all losses arising from unauthorized use of PrismStream Subscriber Data | Section 11.2 indemnity summary included; uncapped by Section 11.4
> Liability cap | Main Agreement Section 18.1 | Fees paid or payable during preceding twelve months except exclusions | Main Agreement Section 18.1 cap summarized; Data Addendum Section 11.4 exclusion noted
> The matrix is a reference tool for the completed approval file. It does not replace the full contract text or the approvals required under the PrismStream Main Agreement and Data Addendum. Product Counsel mai ...

### 110. `C-462` (C170 · held-out) — CMA preservation instruction
- **Gold Answer:** the CMA Section 109 notice dated August 13, 2024 requires Meridian to preserve potentially relevant documents including ephemeral messages and collaboration-platform communications.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C170` needs 3 passages within 1 file)
- **Answering Doc:** `9.0 Regulatory Filings and Government Inquiries/9.2 Regulatory Correspondence and Information Requests/cma-and-ec-dg-comp-information-request-coordination-thread-competition.eml` (passage `180697`, chunk/part `1`); also matched in 3 other doc(s): `9.0 Regulatory Filings and Government Inquiries/9.2 Regulatory Correspondence and Information Requests/cma-section-109-notice-and-ec-article-11-request-competition-review.docx`, `9.0 Regulatory Filings and Government Inquiries/9.4 Antitrust and Competition Review/cma-and-ec-dg-comp-competition-review-data-collection-tracker-preserva.xlsx`, `9.0 Regulatory Filings and Government Inquiries/9.4 Antitrust and Competition Review/cma-section-109-notice-and-ec-dg-competition-article-11-request-compet.docx`
- **Matched Keys:** `2024-08-13`
- **Chunk / Snippet:**
> The purpose of this note is to coordinate response logistics for the CMA Section 109 Notice - Project Lighthouse, dated August 13, 2024, and the EC DG Comp request, dated August 17, 2024, and to align document preservation, Legal Hold enablement, custodian outreach and request-category ownership across Meridian UK, MCNG, MBN, StreamOne and International custodians. Supplemental response coordination should track the request categories in the existing CMA production framework and the new EC Article 11 categories.
> Agency requests now in scope
> CMA Section 109 Notice dated August 13, 2024
> The thread includes the CMA Section 109 Notice - Project L ...

### 111. `C-199` (C76 · held-out) — Mexico City landlord consent omission
- **Gold Answer:** Schedule 4.4 omits the Fibra Uno consent required by the Mexico City lease change-of-control provision.
- **Hops:** **2** — 2 hops (parent issue `C76` needs 5 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/international-and-canada-facilities-lease-and-workspace-abstract-matri.xlsx` (passage `48694`, chunk/part `11`); also matched in 1 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-international-and-canada-facilities-landlord-consen.xlsx`
- **Chunk / Snippet:**
> Facility ID (text): INT-AU-SYD-001 | Facility / Location (text): Sydney HQ | Instrument Type (text): Lease | Clause / Section Reference (text): Clause 18.5 | Topic (text): Transfer requiring consent | Quoted or Closely Abstracted Text (text): If Clause 18.4(c) is not satisfied, the transaction is a Transfer requiring landlord's prior written consent. | Consequence / Related Provision (text): Transfer requiring prior written consent of Winten Property Group.
> Facility ID (text): INT-MX-MEX-001 | Facility / Location (text): Mexico City HQ | Instrument Type (text): Lease | Clause / Section Reference (text): Clause 15.3 | Topic (text): Transfer or ...

### 112. `C-229` (C86 · held-out) — Coastline guarantee exposure
- **Gold Answer:** unreleased Coastline guarantees for retained theatre leaseholds remain obligations of Coastline after Closing unless expressly assumed by a third party.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C86` needs 3 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/coastline-amusements-holdings-managing-member-written-consent-approvin.docx` (passage `7814`, chunk/part `32`); also matched in 3 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/coastline-cinemas-northeast-theatre-circuit-lease-abstract.xlsx`, `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/agreement-and-plan-of-merger-meridian-media-group-inc-july-8-2024.docx`, `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/meridian-media-group-disclosure-schedules-to-agreement-and-plan-of-mer.docx`
- **Chunk / Snippet:**
> Coastline Cinemas, LLC and its residual theatre circuit are retained by Coastline and are not transferred to Halcyon or the combined company. Coastline Cinemas is a residual exhibition operating company with approximately 120 screens. Coastline Cinemas’ operating headquarters is 190 Congress Street, Boston, MA 02110.
> Schedule 2.4(a) is included in this reference extract to identify the retained entity treatment of Coastline Cinemas, LLC in the broader Halcyon / Meridian transaction records. The entry reflects the treatment of Coastline Cinemas, LLC as a retained Coastline entity and distinguishes it from the Meridian acquired business.
> Schedu ...

### 113. `C-213` (C81 · practice) — Al-Ruwad Sydney threshold
- **Gold Answer:** Al-Ruwad's expected post-closing ownership is 6.8% of the combined entity on a fully diluted basis.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C81` needs 2 passages within 1 file)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/international-and-canada-facilities-lease-and-workspace-abstract-matri.xlsx` (passage `48701`, chunk/part `18`); also matched in 1 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-international-and-canada-facilities-landlord-consen.xlsx`
- **Matched Keys:** `0.068`
- **Chunk / Snippet:**
> Facility ID (text): INT-AU-SYD-001 | Facility / Location (text): Sydney HQ | Related Document / Source (text): Project Lighthouse CFIUS Voluntary Notice submitted August 2, 2024 | Clause Reference (text): Clause 18.4(c); Clause 18.5 | Transaction Fact Statement (text): The CFIUS notice describes Al-Ruwad Strategic Holdings SPC as an Abu Dhabi Global Market strategic capital vehicle described as sovereign-adjacent. | Threshold / Input Fact (text): Clause 18.4(c) references no foreign government-backed investor or sovereign-adjacent vehicle holding more than five percent of voting or economic interests of the Tenant's ultimate listed parent fol ...

### 114. `C-491` (C178 · held-out) — Sundaram-Bell guaranteed compensation at risk
- **Gold Answer:** Priya Sundaram-Bell has $130,000,000 of remaining guaranteed compensation under her covered-studio provision schedule.
- **Hops:** **2** — 2 hops (parent issue `C178` needs 4 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/priya-sundaram-bell-counsel-inquiry-re-change-in-control.eml` (passage `57031`, chunk/part `3`); also matched in 1 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.4 Talent and Overall Deals/priya-sundaram-bell-overall-agreement.docx`
- **Matched Keys:** `0.13 B`
- **Chunk / Snippet:**
> Without limiting any other provision, Section 15(a) provides that if StreamOne or Meridian undergoes a Change in Control with a Covered Studio Competitor, Artist may elect to suspend exclusivity and render services on a non-exclusive basis unless Artist has consented in writing before the Change in Control. Covered Studio Competitor is defined to include any studio or streaming service with a 25% or greater co-financing interest in a Meridian franchise then in active development, production or release. Halcyon’s co-financing share on Iron Vanguard is 45%, and Halcyon’s co-financing share on Skyreach is 45%. The remaining guaranteed compensati ...

### 115. `C-310` (C116 · held-out) — pre-consent cookies
- **Gold Answer:** the July 18, 2024 Meridian UK cookie scan observed _adbid, mxuid, s1_viewid, and s1_retarget before consent.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/meridian-uk-and-streamone-eu-cookie-scan-log-gb-and-de-july-18-2024.txt` (passage `10445`, chunk/part `22`); also matched in 1 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/meridian-uk-and-streamone-eu-cookie-scan-and-ad-auction-trace-july-202.txt`
- **Matched Keys:** `2024-07-18`
- **Chunk / Snippet:**
> The July 18, 2024 scan recorded pre-consent cookies and pre-consent advertising-call activity during the first-layer banner state. The observations below summarize cookie names, advertising-call path capture, and parameter-name capture before any Accept or Reject selection was made.
> Pre-consent cookie _adbid was observed.
> Pre-consent cookie mxuid was observed.
> Pre-consent cookie s1_viewid was observed.
> Pre-consent cookie s1_retarget was observed.
> A pre-consent network call included path /ad/auction.
> The /ad/auction pre-consent network call included parameter household_id.
> The /ad/auction pre-consent network call included parameter content_id. ...

### 116. `C-066` (C27 · practice) — full-board vote record
- **Gold Answer:** the July 8, 2024 Meridian board minutes recorded that all directors present voted in favor.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-august-6-2024-special-meeting.docx` (passage `3696`, chunk/part `47`); also matched in 5 other doc(s): `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-18-2024-special-meeting.docx`, `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-25-2024-regular-meeting.docx`, `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-7-2024-special-meeting.docx` (+2 more)
- **Matched Keys:** `2024-07-08`
- **Chunk / Snippet:**
> The Board directed the Corporate Secretary to file the minutes, written consent / director confirmation, exhibits, action lists and secretary’s certificate promptly following meeting approval and signature collection.
> The deliverable is to consist of the complete August 6, 2024 Board minutes and exhibits filed in Meridian’s corporate records in 1.0 Corporate Organization and Governance/1.2 Board, Committee and Subsidiary Approvals.
> 11. Vote and Confirmation of Direction
> The Board’s directions and action items were submitted to the directors present at the meeting. All directors present voted in favor.
> Director | Vote
> Sarah Ellery-Whitmore | F ...

### 117. `C-136` (C54 · held-out) — GPL source-offer absence
- **Gold Answer:** the StreamOne Player v7.4.2 notice bundle does not include a written offer or URL for complete corresponding source code.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C54` needs 2 passages within 1 file)
- **Answering Doc:** `7.0 Content Rights Intellectual Property and Technology/7.4 Software IP Engineering and Open Source/streamone-player-v7-4-2-open-source-notices-and-license-inventory.txt` (passage `153858`, chunk/part `65`) (+1 other passage(s) in same doc)
- **Chunk / Snippet:**
> | GPL-3.0 notice entry | Not present | No GPL-3.0 notice-text section or notice entry is included |
> | FFmpeg GPL build notice entry | Not present | FFmpeg 5.1.4 appears in the release component license inventory; no separate FFmpeg GPL build notice entry appears in the notice text |
> | libx264 notice entry | Not present | The build configuration records `--enable-libx264`; no separate libx264 notice entry appears in the notice text |
> | Written offer to provide corresponding source code | Not present | No written-offer language is included in this notice bundle |
> | URL for complete corresponding source code | Blank / not present | No complete-c ...

### 118. `C-341` (C128 · held-out) — KYC screened names
- **Gold Answer:** Meridian's July 3, 2024 sanctions/KYC memorandum screened only Al-Ruwad Strategic Holdings SPC and Khalid Al-Farsi.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.4 Sanctions Export Controls and KYC/al-ruwad-strategic-holdings-spc-ownership-and-controlling-person-certi.xlsx` (passage `23254`, chunk/part `12`); also matched in 1 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.4 Sanctions Export Controls and KYC/project-lighthouse-sponsor-kyc-memorandum-al-ruwad-strategic-holdings-.docx`
- **Matched Keys:** `2024-07-03`
- **Chunk / Snippet:**
> Worksheet Date (date) | Screened Name (text) | Screened Name Type (text) | Associated Entity (text) | Screening Category (text) | Screening Result (text) | Reliance Context (text) | Screening Notes (text)
> Worksheet Date (date): 2024-07-03 | Screened Name (text): Al-Ruwad Strategic Holdings SPC | Screened Name Type (text): Entity | Associated Entity (text): Al-Ruwad Strategic Holdings SPC | Screening Category (text): Sanctions | Screening Result (text): no sanctions hit | Reliance Context (text): Project Lighthouse sponsor KYC | Screening Notes (text): Certifying investor screened name
> Worksheet Date (date): 2024-07-03 | Screened Name (text): ...

### 119. `C-209` (C79 · practice) — Atlanta sole-discretion carve-out
- **Gold Answer:** Trilith Realty may withhold consent in its sole and absolute discretion if the controlling affiliate is engaged in motion picture or television production, studio operation, or production-stage rental.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C79` needs 2 passages within 1 file)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/lease-agreement-atlanta-production-center-trilith-realty.docx` (passage `49729`, chunk/part `85`); also matched in 1 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/u-s-material-facilities-lease-abstract-matrix.xlsx`
- **Chunk / Snippet:**
> Section 12.4 Consent Standard; Production Competitor Discretion
> Landlord shall not unreasonably withhold consent except that Landlord may withhold consent in its sole and absolute discretion if the proposed assignee, transferee or controlling Affiliate is engaged in the business of motion picture or television production, studio operation or production-stage rental.
> In evaluating a transfer request for which consent may not be unreasonably withheld, Landlord may consider the proposed assignee’s or transferee’s reputation, financial capacity, creditworthiness, compliance history, litigation history, intended use, operational compatibility, ins ...

### 120. `C-498` (C180 · held-out) — sanctions authorization absence
- **Gold Answer:** OFAC licenses, written Legal approvals, or other sanctions-law authorizations for StreamOne service to Iran, Syria, Crimea/Sevastopol, or Cuba during FY2023 are absent.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `9.0 Regulatory Filings and Government Inquiries/9.2 Regulatory Correspondence and Information Requests/ofac-voluntary-self-disclosure-thread-streamone-restricted-territories.eml` (passage `181679`, chunk/part `3`) (+1 other passage(s) in same doc)
- **Chunk / Snippet:**
> | StreamOne Country and Region Billing Extract - FY2023 — total row | Iran, Syria, Crimea/Sevastopol and Cuba | $1,280,630 |
> These FY2023 extract control totals are being retained in the OFAC workpapers and should be distinguished from the $873,420 estimated gross receipts amount stated in the May 31, 2024 VSD for 2022 through Q1 2024.
> S1-GEOFENCE-2023.11 configuration facts
> The StreamOne geofencing configuration version is S1-GEOFENCE-2023.11. The S1-GEOFENCE-2023.11 export records that the blocked-territory list for web checkout is blank, while the mobile storefront blocked-territory list includes IR, SY and CU. The export also records that ...

### 121. `C-487` (C177 · practice) — Cavalry DTC restriction
- **Gold Answer:** Licensor and its Affiliates may not sell or authorize direct-to-consumer products in the Licensed Field during the Cavalry license term.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C177` needs 4 passages within 1 file)
- **Answering Doc:** `6.0 Commercial Contracts and Revenue Relationships/6.3 Consumer Products and Merchandising Licenses/master-toy-license-agreement-iron-vanguard-and-kaiju-legion-cavalry-to.docx` (passage `127410`, chunk/part `3`); also matched in 1 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.3 Consumer Products and Merchandising Licenses/settlement-agreement-and-mutual-release-cavalry-toys-february-2024.docx`
- **Chunk / Snippet:**
> D. Licensee has substantial experience and commercial capability in the development, manufacture, sourcing, distribution, advertising, promotion and sale of toy and consumer-product lines, including toys, games, action figures, construction sets, collectibles, plush, role-play items, interactive figures and digitally connected toy products.
> E. Licensor desires to grant, and Licensee desires to accept, an exclusive worldwide license during the Term to manufacture, distribute, advertise and sell Licensed Products in the Licensed Field using the Licensed Properties and Licensed Marks.
> F. The parties intend that the rights granted to Licensee in ...

### 122. `C-401` (C149 · practice) — Washington receipts
- **Gold Answer:** Washington StreamOne subscription receipts from 2021 through June 30, 2024 totaled $397.6 million.
- **Hops:** **2** — 2 hops (parent issue `C149` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `11.0 Tax/11.1 Tax Returns and Filing Footprint/washington-sales-and-use-tax-returns-and-streaming-product-workpapers-.docx` (passage `29777`, chunk/part `7`); also matched in 2 other doc(s): `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/streamone-and-palisade-us-streaming-receipts-export-pa-chicago-wa-2021.xlsx`, `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/fy2023-tax-provision-and-indirect-tax-utp-support.xlsx`
- **Matched Keys:** `397,600`, `2024-06-30`
- **Chunk / Snippet:**
> Palisade Networks, Inc. is referenced in this package for product-line identification. StreamOne Media Services, LLC is the Washington taxpayer for the filed return package. The Washington product-code configuration table includes PALISADE-PLUS-STREAM alongside StreamOne-owned product codes because the product code is included in the StreamOne platform workpaper population for covered Washington billing-state receipts.
> 4. Filed Return Population and Period Inventory
> 4.1 Return Population Covered
> This filed-return package covers the following Washington reporting periods for StreamOne Media Services, LLC:
> •  Calendar year 2021.
> •  Calendar yea ...

### 123. `C-249` (C94 · held-out) — Vancouver release volume
- **Gold Answer:** approximately 280 litres of glycol-based fog fluid mixed with latex paint washwater entered the Stage 3 loading bay floor drain.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/remediation-cost-memorandum-vancouver-stage-3-drain-release-response.docx` (passage `54021`, chunk/part `4`); also matched in 3 other doc(s): `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/vancouver-production-services-stage-3-drain-release-incident-and-remed.docx`, `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/vancouver-production-stages-stage-3-loading-bay-drain-release-incident.docx`, `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/vancouver-film-studios-stage-3-drain-release-letter-august-6-2024.eml`
- **Chunk / Snippet:**
> This remediation cost memorandum is dated August 14, 2024 and addresses the Vancouver production facility located at 555 Brooksbank Avenue, North Vancouver, BC V7J 3S5. Coast Pacific Environmental Ltd. has prepared this memorandum for Meridian Pictures, Inc. to support ordinary-course EHS, Facilities, Real Estate, and landlord coordination activities associated with the Stage 3 loading-bay floor-drain release.
> The memorandum supports Meridian Pictures, Inc.’s written response and remediation planning for the Stage 3 loading-bay drain release described in the July 18, 2024 incident report for the Stage 3 loading-bay floor-drain release. The in ...

### 124. `C-135` (C54 · held-out) — GPL components in Player build
- **Gold Answer:** StreamOne Player v7.4.2 build flags include --enable-gpl, --enable-libx264, --enable-static, and --disable-shared.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C54` needs 2 passages within 1 file)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/streamone-player-v7-4-2-sdk-component-and-privacy-manifest.txt` (passage `17166`, chunk/part `8`); also matched in 5 other doc(s): `7.0 Content Rights Intellectual Property and Technology/7.4 Software IP Engineering and Open Source/streamone-android-app-v8-3-0-open-source-notices.txt`, `7.0 Content Rights Intellectual Property and Technology/7.4 Software IP Engineering and Open Source/streamone-ios-app-v6-9-0-release-bom-and-build-manifest.txt`, `7.0 Content Rights Intellectual Property and Technology/7.4 Software IP Engineering and Open Source/streamone-player-v7-4-2-and-recommendation-service-release-contributio.xlsx` (+2 more)
- **Chunk / Snippet:**
> | StreamOne Player v7.4.2 Open Source Notices and License Inventory | 2024-07-15 | Component license taxonomy, notice bundle naming and package notice files | third-party-notices-streamone-player-v7.4.2.txt; license-inventory-streamone-player-v7.4.2.txt |
> | StreamOne Player v7.4.2 Open Source Notices | 2024-07-15 | Notice bundle title included in app and SDK packages | Distributed notice bundle title |
> The SDK component and privacy manifest record uses the following build-manifest references for release alignment:
> - Section 4. Build Targets — build targets are iOS, Android, and connected-TV SDK.
> - Section 7. Third-Party Component Bill of Mate ...

### 125. `C-097` (C38 · held-out) — wholesale accounts excluded
- **Gold Answer:** Meridian's July 15, 2024 earnout statement excluded 6.8 million wholesale paid bundle accounts.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/streamone-founder-sellers-earnout-settlement-proposal-dated-august-6-2.docx` (passage `60166`, chunk/part `2`); also matched in 6 other doc(s): `4.0 Financial Reporting and Accounting/4.2 Management Accounts General Ledger and Segment Reporting/acquired-brand-earnout-and-kpi-standardization-policy-fy2023-applicati.docx`, `6.0 Commercial Contracts and Revenue Relationships/6.5 Acquisition Agreements and Earnouts/2024-07-10-controller-email-streamone-june-kpi-earnout-package.eml`, `6.0 Commercial Contracts and Revenue Relationships/6.5 Acquisition Agreements and Earnouts/streamone-founder-seller-earnout-statement-june-30-2024.xlsx` (+3 more)
- **Matched Keys:** `6,800`, `2024-07-15`
- **Chunk / Snippet:**
> 3.1 [Acquisition Agreement](#acquisition-agreement) 3.2 [Business Day](#business-day) 3.3 [Company Parties](#company-parties) 3.4 [Definitive Settlement Documentation](#definitive-settlement-documentation-definition) 3.5 [Earnout Payment](#earnout-payment) 3.6 [Earnout Statement](#earnout-statement) 3.7 [Measurement Date](#measurement-date) 3.8 [Paid Subscribers](#paid-subscribers) 3.9 [Participants](#participants) 3.10 [Proposal](#proposal) 3.11 [Seller Representative](#seller-representative) 3.12 [Seller Representative Objection](#seller-representative-objection) 3.13 [Wholesale Paid Bundle Accounts](#wholesale-paid-bundle-accounts)
> 4.  [Ba ...

### 126. `C-386` (C144 · held-out) — benchmark median markup
- **Gold Answer:** Meridian's benchmarking file supports an 11.2% median markup.
- **Hops:** **2** — 2 hops (parent issue `C144` needs 4 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/local-content-and-subscriber-support-services-benchmarking-study-2023.docx` (passage `45140`, chunk/part `11`); also matched in 1 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/state-apportionment-intercompany-royalty-and-transfer-pricing-support.xlsx`
- **Matched Keys:** `0.112`
- **Chunk / Snippet:**
> The benchmark tested transaction is the aggregated transaction of local content curation, subscriber support and market support services. The final comparable set reflects companies performing local support, digital media support, content operations, customer support, marketing support, advertising operations, distribution support and analytics services. Based on that set, the interquartile range of comparable local services provider markups is 8.8% to 13.6%, with a median of 11.2%.
> 1. Purpose, Scope and Report Use
> 1.1 Report Purpose
> This report is maintained in Meridian group tax files as a transfer-pricing benchmarking study for controlled ...

### 127. `C-267` (C100 · held-out) — PrismStream exposed forecast revenue
- **Gold Answer:** $270.0 million of forecasted PrismStream minimum guarantee through expiration is exposed to 30-day termination if the expected closing occurs on July 1, 2025.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C100` needs 2 passages within 1 file)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/prismstream-digital-minimum-guarantee-billing-schedule-fy2025-fy2026.xlsx` (passage `98760`, chunk/part `5`) (+5 other passage(s) in same doc)
- **Matched Keys:** `0.27 B`, `2025-07-01`
- **Chunk / Snippet:**
> Schedule C minimum annual guarantee installment: Change of Control closing scenario input | $18.0 million per month: 2025-07-01 | Cover_Index: Cover_Index | PrismStream Schedule C: Transaction_Recitals | Monthly_MG_Billing: COC_Termination_Exposure
> Schedule C minimum annual guarantee installment: Change of Control scenario output | $18.0 million per month: If closing occurs July 1, 2025, $270.0 million of forecasted minimum guarantee through expiration is subject to 30-day termination under PrismStream Section 12.4. | Cover_Index: Cover_Index | PrismStream Schedule C: COC_Termination_Exposure | Monthly_MG_Billing: COC_Termination_Exposure
> [Sh ...

### 128. `C-389` (C145 · practice) — available TP report year
- **Gold Answer:** the only transfer-pricing report listed is the Global Transfer Pricing Report for FY2020 dated March 15, 2021.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C145` needs 2 passages within 1 file)
- **Answering Doc:** `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/meridian-ip-royalty-benchmarking-file-fy2020-support.docx` (passage `45887`, chunk/part `13`); also matched in 2 other doc(s): `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/meridian-media-group-global-transfer-pricing-report-fy2020.docx`, `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/tax-document-index-open-tax-years.xlsx`
- **Matched Keys:** `2021-03-15`
- **Chunk / Snippet:**
> The consolidated FY2020 royalty amount is $976.0 million. Detailed calculations, revenue reconciliations, quarterly accruals, annual true-up schedules and final invoice amounts are provided in Appendix F.
> 3. Background and Document Purpose
> 3.1 FY2020 Transfer-Pricing Documentation Context
> Meridian maintains annual transfer-pricing documentation for controlled transactions among group entities. The documentation process includes identification of controlled transactions, characterization of the parties, analysis of relevant functions, assets and exposures, method selection, benchmarking and financial application.
> This file supports the FY2020 ...

### 129. `C-073` (C30 · held-out) — cap schedule Class B shares
- **Gold Answer:** Merger Agreement Schedule 4.5(a) uses 645,000,000 Class B shares issued and outstanding.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C30` needs 3 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-written-consent-transaction-implementation-resolutions.docx` (passage `5881`, chunk/part `29`); also matched in 22 other doc(s): `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/meridian-record-date-shareholder-list-and-transfer-agent-capitalizatio.docx`, `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/meridian-preliminary-transaction-valuation-tax-attribute-and-ownership.xlsx`, `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/project-lighthouse-section-382-ownership-change-input-sheet-signing-ca.xlsx` (+19 more)
- **Matched Keys:** `0.645 B`
- **Chunk / Snippet:**
> 5.8 Capitalization Records, Public-Company Materials and Implementation Schedules
> RESOLVED, that the Authorized Officers are authorized and directed to update and maintain capitalization materials reflecting the following capitalization and transaction implementation items:
> 1.  41,000,000 Class A shares held by Coastline Amusements Holdings, LLC prior to Closing;
> 2.  645,000,000 Class B shares reflected in Schedule 4.5(a) — Capitalization of the Merger Agreement;
> 3.  22,000,000 shares of unvested ESOP / RSU overhang;
> 4.  317,000,000 aggregate newly issued combined-entity Class B shares under Section 2.7 and Exhibit D of the Merger Agreement; ...

### 130. `C-418` (C155 · practice) — Halcyon indemnity demand
- **Gold Answer:** Halcyon's June 21, 2024 demand letter asserted a $34.7 million indemnity claim against Meridian Pictures.
- **Hops:** **2** — 2 hops (parent issue `C155` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/halcyon-co-financing-claim-intake-vistari-related-indemnity-notice.eml` (passage `69128`, chunk/part `1`)
- **Matched Keys:** `34,700`, `2024-06-21`
- **Chunk / Snippet:**
> The June 21, 2024 Halcyon letter subject line is: “Notice of Indemnifiable Losses — Vistari Studios PLC v. Meridian Pictures, Inc.”
> Agreement provisions cited in the notice:
> - Section 11.2 provides that Meridian Pictures shall indemnify, defend and hold harmless Halcyon and its Affiliates from and against Losses arising out of any Third-Party Claim alleging unauthorized licensing, distribution, delivery, chain-of-title defect or other exploitation defect with respect to any Co-Financed Picture or related library rights controlled by Meridian Pictures.
> - Section 3.4 states that Halcyon’s participation percentage for the Iron Vanguard and Skyre ...

### 131. `C-322` (C121 · practice) — FCC foreign ownership petition amount
- **Gold Answer:** the FCC petition claimed aggregate foreign ownership would not exceed 24.9%.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-written-consent-fcc-and-foreign-ownership-filing-suppor.docx` (passage `5429`, chunk/part `28`); also matched in 8 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-international-regulatory-inquiry-assessment-letter-foreign-ownersh.docx`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/fcc-ownership-table-q-a-foreign-ownership-calculation.eml`, `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/fcc-petition-for-declaratory-ruling-and-ownership-exhibits-mbn-transfe.docx` (+5 more)
- **Matched Keys:** `0.249`
- **Chunk / Snippet:**
> FURTHER RESOLVED, that authorized support may include providing or confirming Meridian and MBN information for the petition for declaratory ruling, ownership exhibits, foreign-ownership tables and calculations, Section 310(b)(4) foreign ownership statement and calculation, sponsor investor detail, passive investor and governance language, pre-closing and post-closing ownership charts, licensee applicant ownership certifications, transferee ownership certifications and incorporated Schedule 315 certification cross-references;
> FURTHER RESOLVED, that the Board authorizes Meridian officers, the Corporate Secretary and MBN representatives to suppo ...

### 132. `C-501` (C181 · practice) — sequence memo length
- **Gold Answer:** the MBN News Standards & Practices sequence-of-events memo dated August 8, 2024 is 41 pages.
- **Hops:** **2** — 2 hops (parent issue `C181` needs 4 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/mbn-news-standards-and-practices-sequence-of-events-memorandum-on-poin.docx` (passage `55617`, chunk/part `0`); also matched in 1 other doc(s): `14.0 Insurance/14.1 Policies Tail Coverage and Claims/coverage-analysis-whitfield-barrow-on-point-sunday-matter-media-liabil.docx`
- **Matched Keys:** `2024-08-08`
- **Chunk / Snippet:**
> MERIDIAN BROADCAST NETWORK, LLC
> MBN NEWS STANDARDS & PRACTICES
> INTERNAL MEMORANDUM
> MBN News Standards and Practices Sequence of Events Memorandum - On Point Sunday - Whitfield Barrow Interview - 2024-08-08
> Document-Control Field | Entry
> Document type | Internal MBN News Standards & Practices Sequence-of-Events Memorandum
> Date | August 8, 2024
> Prepared by | MBN News Standards & Practices
> Preparing organization | Meridian Broadcast Network, LLC
> Parent company | Meridian Media Group, Inc.
> Subject | MBN Standards & Practices chronology for the June 30, 2024 On Point Sunday interview segment with Whitfield Barrow
> Interview subject | Whitfield Barr ...

### 133. `C-338` (C127 · practice) — ACMA foreign government representation
- **Gold Answer:** the ACMA notification says no foreign government investor will hold a direct or indirect interest in Meridian AU or its ultimate parent following completion.
- **Hops:** **2** — 2 hops (parent issue `C127` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-international-regulatory-inquiry-assessment-letter-foreign-ownersh.docx` (passage `59694`, chunk/part `30`); also matched in 5 other doc(s): `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/acma-change-notification-foreign-ownership-schedule.xlsx`, `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/meridian-media-australia-pty-ltd-acma-change-in-control-notification.docx`, `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/meridian-media-australia-pty-ltd-acma-foreign-ownership-notification-a.docx` (+2 more)
- **Chunk / Snippet:**
> Meridian Media Australia Pty Ltd. is an Australian proprietary company. Its ACN is 128 745 902, and its principal address is 1 Denison Street, North Sydney NSW 2060, Australia. Meridian AU has approximately 620 employees in Sydney.
> Meridian AU supports Australian broadcast partnership and streaming distribution operations. It is the notifying entity for the ACMA change-in-control notification and related foreign ownership notification package submitted August 9, 2024. The ACMA materials state that Meridian AU remains an indirect wholly owned subsidiary of Meridian Media Group, Inc. after completion and that Australian operations are expected ...

### 134. `C-455` (C167 · practice) — Cavalry shortfall
- **Gold Answer:** the Cavalry marketing-support shortfall is $15.9 million.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C167` needs 4 passages within 1 file)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/cavalry-toys-cure-notice-under-february-2024-settlement-agreement.eml` (passage `55089`, chunk/part `1`); also matched in 4 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/cavalry-toys-marketing-support-settlement-correspondence-dated-august-.docx`, `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/cavalry-toys-settlement-agreement-notice-august-19-2024.eml`, `14.0 Insurance/14.1 Policies Tail Coverage and Claims/cavalry-toys-marketing-support-cure-notice-claim-notice-to-ip-licensin.eml` (+1 more)
- **Matched Keys:** `15,900`
- **Chunk / Snippet:**
> - Section 2.3 requires qualifying spend to be documented by invoices, insertion orders or purchase orders identifying the applicable franchise and campaign.
> - Section 6.2 permits Cavalry to seek specific performance, injunctive relief and termination of exclusivity upon uncured material breach.
> The August 15, 2024 marketing spend ledger reflects the following qualifying spend booked to date:
> Ledger date        Franchise                         Amount listed
> August 15, 2024   Kaiju Legion                      $3,800,000
> August 15, 2024   Iron Vanguard                    $2,300,000
> August 15, 2024   Total qualifying spend booked     $6,100,000 ...

### 135. `C-095` (C37 · practice) — Palisade earnout omission
- **Gold Answer:** Schedule 4.10 contains no line item for Palisade Networks, Inc.
- **Hops:** **2** — 2 hops (parent issue `C37` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/agreement-and-plan-of-merger-meridian-media-group-inc-july-8-2024.docx` (passage `64874`, chunk/part `81`); also matched in 1 other doc(s): `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/meridian-media-group-disclosure-schedules-to-agreement-and-plan-of-mer.docx`
- **Chunk / Snippet:**
> Schedule 4.10 states that unpaid acquisition earnouts are none other than the StreamOne accrual described on Schedule 4.10(b). Schedule 4.10 includes a StreamOne earnout accrual and states that no other acquisition-related contingent consideration is outstanding.
> Schedule 4.10 contains no line item for Palisade Networks, Inc. and no line item for the $120,000,000 Palisade Target Earnout Amount. Schedule 4.10 does not include a Trace earnout dispute or a $38,000,000 Trace earnout claim. Schedule 4.10 lists no Junior Jam retained participation put and no obligation calculated as 1.25x Junior Jam TTM Net Revenue.
> Except as set forth on Schedule ...

### 136. `C-196` (C75 · practice) — Toronto omitted workspace
- **Gold Answer:** Schedule 4.17(a) omits the Toronto engineering workspace at 250 Front Street West, Toronto, ON M5V 3G5.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C75` needs 3 passages within 1 file)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/schedule-4-17-a-owned-real-property-and-material-leased-real-property-.xlsx` (passage `50581`, chunk/part `13`)
- **Chunk / Snippet:**
> Recon ID (text): REC-002 | Site Type (text): Workspace license | Owning / Tenant / Licensee Entity (text): StreamOne Media Services, LLC | Landlord or Licensor (text): WorkHaven Canada Inc. | Street Address (text): 250 Front Street West, Toronto, ON M5V 3G5 | Premises Description (text): Dedicated engineering workspace | Owned / Leased / Licensed Status (text): Licensed | Premises Size or Licensed Capacity (text): 220 dedicated seats | Size Numeric (number): 220 | Size Unit (text): dedicated seats | Annual Rent or Annualized License Fee (currency/text): CAD 2,587,200 annualized | Monthly License Fee (currency/text): CAD 215,600 through July 3 ...

### 137. `C-484` (C176 · held-out) — Iron Vanguard/Skyreach ownership overstatement
- **Gold Answer:** Meridian IP's franchise ownership schedule lists Iron Vanguard and Skyreach as 100% owned/controlled by Meridian IP despite Halcyon's participation and approval rights.
- **Hops:** **2** — 2 hops (parent issue `C176` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `7.0 Content Rights Intellectual Property and Technology/7.1 Film Television and News Rights/meridian-franchise-localization-asset-ledger-iron-vanguard-skyreach-ka.xlsx` (passage `137899`, chunk/part `67`); also matched in 5 other doc(s): `7.0 Content Rights Intellectual Property and Technology/7.1 Film Television and News Rights/meridian-ip-franchise-ownership-schedule-iron-vanguard-and-skyreach-20.xlsx`, `7.0 Content Rights Intellectual Property and Technology/7.1 Film Television and News Rights/owned-content-rights-inventory-schedule-cross-reference-2024-08-22.xlsx`, `7.0 Content Rights Intellectual Property and Technology/7.1 Film Television and News Rights/rightslink-export-iron-vanguard-and-skyreach-franchise-ownership-sched.xlsx` (+2 more)
- **Matched Keys:** `100 percent`
- **Chunk / Snippet:**
> Franchise (text) | U.S. Trademark Registration No. (text) | Approval Reference (text) | Rights Owner / Control (text) | Studio Content Administrator (text) | Franchise IP Rights Administrator (text) | Operating Studio (text) | Rights Source Agreement (text) | Referenced Co-Financier (text) | Snapshot Date (date)
> Franchise (text): Iron Vanguard | U.S. Trademark Registration No. (text): 4,982,117 | Approval Reference (text): U.S. Trademark Registration No. 4,982,117; HAL-MPX-2019-0422 | Rights Owner / Control (text): 100% owned/controlled by Meridian IP Holdings, LLC | Studio Content Administrator (text): Meridian Pictures, Inc. | Franchise IP ...

### 138. `C-424` (C157 · practice) — Vistari trial exposure
- **Gold Answer:** HRV estimated Vistari trial damages exposure at $180 million to $235 million before prejudgment interest.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C157` needs 2 passages within 1 file)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/hrv-memorandum-vistari-studios-plc-v-meridian-pictures-liability-and-d.docx` (passage `55296`, chunk/part `6`); also matched in 4 other doc(s): `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/vistari-matter-recoupment-cap-and-damages-summary-q2-2024.xlsx`, `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-vistari-litigation-exposure-assessment-august-2024.docx`, `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/q2-2024-legal-contingency-and-reserve-support.xlsx` (+1 more)
- **Matched Keys:** `0.18 B`, `0.235 B`
- **Chunk / Snippet:**
> HRV’s current conclusions are summarized below.
> Assessment Item | Current HRV Assessment
> Summary judgment prospects on liability | Below 35% based on the present record
> Reasonable pre-expert-report settlement range | $125,000,000 to $155,000,000
> If tried, estimated damages exposure | $180,000,000 to $235,000,000 before prejudgment interest
> Projected defense, expert and e-discovery spend through trial | $14,200,000
> Discovery close | November 30, 2024
> Expected trial-ready period | Q2 2025

### 139. `C-413` (C153 · practice) — California QRE overstatement
- **Gold Answer:** Meridian's California R&D credit computation overstates California QREs by $102.7 million for 2021-2023.
- **Hops:** **2** — 2 hops (parent issue `C153` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/state-apportionment-intercompany-royalty-and-transfer-pricing-support.xlsx` (passage `79678`, chunk/part `95`)
- **Matched Keys:** `102,700`
- **Chunk / Snippet:**
> Record Type (text): California R&D calculation | Fiscal Year (number or text): 2021-2023 | Payroll Location Code (text): NY; TOR; MUM; REM-NONCA | Location / Wage Pool (text): Non-California wage QRE overstatement for 2021-2023 | Amount (currency): $102,700,000 | State / Country Treatment (text): Non-California total | Support Statement (text): California R&D calculation tab

### 140. `C-190` (C73 · practice) — McPhee Good Reason trigger
- **Gold Answer:** Alan McPhee's Good Reason definition includes a material diminution in editorial authority, final-cut participation, booking authority, or standards-and-practices reporting line.
- **Hops:** **2** — 2 hops (parent issue `C73` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `8.0 Employment Labor and Benefits/8.1 Workforce Employment and Retention/alan-mcphee-employment-agreement.docx` (passage `155534`, chunk/part `38`) (+1 other passage(s) in same doc)
- **Chunk / Snippet:**
> Executive may resign without Good Reason by giving Employer at least sixty days’ prior written notice. Employer may waive all or part of the notice period and set an earlier Date of Termination, and any such waiver will not convert the resignation into a termination without Cause or resignation for Good Reason.
> A resignation without Good Reason will result in payment of the Accrued Obligations only, except for vested benefits, vested equity rights, indemnification rights or other rights required by law, plan terms or this Agreement.
> 5.4(b) Resignation for Good Reason; Definition
> Executive may resign for Good Reason only in accordance with thi ...

### 141. `C-466` (C171 · practice) — Barrow insurance notice absence
- **Gold Answer:** no written notice of claim to Meridian's media-liability insurer or broker for the Whitfield Barrow demand dated on or before August 22, 2024 is present.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C171` needs 2 passages within 1 file)
- **Answering Doc:** `14.0 Insurance/14.1 Policies Tail Coverage and Claims/coverage-analysis-whitfield-barrow-on-point-sunday-matter-media-liabil.docx` (passage `63006`, chunk/part `0`) (+7 other passage(s) in same doc)
- **Matched Keys:** `2024-08-22`
- **Chunk / Snippet:**
> Coverage Analysis - Whitfield Barrow On Point Sunday Matter - Media Liability
> Effective Date: August 22, 2024
> Confidential — Attorney-Client Privileged / Attorney Work Product / Insurance Coverage Analysis
> Document-Control Field | Information
> Subject | Internal media-liability coverage analysis for the Whitfield Barrow demand relating to the June 30, 2024 On Point Sunday broadcast
> Prepared for | Meridian Media Group, Inc. Legal Department and Risk Management
> Policyholder | Meridian Media Group, Inc.
> Insured subsidiary | Meridian Broadcast Network, LLC
> Media-liability insurer | Northshore Specialty Insurance Company
> Insurance broker | Harborvi ...

### 142. `C-010` (C4 · held-out) — StreamOne dedicated corporate costs
- **Gold Answer:** $611 million of StreamOne-dedicated platform engineering, cloud operations, and trust-and-safety costs were booked in Corporate.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.2 Management Accounts General Ledger and Segment Reporting/fy2023-corporate-technology-cost-center-allocation-memorandum-streamon.docx` (passage `81317`, chunk/part `18`) (+1 other passage(s) in same doc)
- **Matched Keys:** `0.611 B`
- **Chunk / Snippet:**
> 7112 | StreamOne Cloud Operations | Corporate | StreamOne Media Services, LLC | $179.0 million | StreamOne support | Retained in Corporate
> 7117 | S1 Trust & Safety | Corporate | StreamOne Media Services, LLC | $48.0 million | StreamOne support | Retained in Corporate
> Total | StreamOne-dedicated Corporate support cost centers | Corporate | StreamOne Media Services, LLC | $611.0 million | StreamOne support | Retained in Corporate
> The total FY2023 amount for the three StreamOne-dedicated Corporate support cost centers is $611.0 million. This total consists of $384.0 million recorded in Corporate cost center 7105 - S1 Platform Engineering, $179.0 ...

### 143. `C-183` (C71 · practice) — New York RIF headcount
- **Gold Answer:** Project Horizon schedules 312 New York HQ terminations for November 15, 2024.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `8.0 Employment Labor and Benefits/8.5 Workforce Planning and WARN/project-horizon-phase-2-new-york-hq-workforce-appendix.docx` (passage `176151`, chunk/part `46`); also matched in 2 other doc(s): `8.0 Employment Labor and Benefits/8.5 Workforce Planning and WARN/project-horizon-selection-criteria-and-redeployment-appendix.docx`, `8.0 Employment Labor and Benefits/8.5 Workforce Planning and WARN/project-horizon-u-s-remote-workforce-appendix.docx`
- **Matched Keys:** `2024-11-15`
- **Chunk / Snippet:**
> •  The affected functions are MCNG programming, corporate G&A and advertising-sales.
> •  The planned separation date is November 15, 2024.
> •  The employee will receive written information regarding pay, benefits, transition support and contacts.
> •  Managers should not characterize the reduction as contingent on Halcyon integration or closing.
> •  Employee questions on pay, benefits and separation paperwork should be directed to Meridian HR.
> Managers should use the approved talking points and avoid speculation regarding business plans, future actions, individual eligibility, benefits details or timing matters not included in the written material ...

### 144. `C-472` (C173 · practice) — Summit markets at risk
- **Gold Answer:** Summit has 28 affiliate markets subject to change-of-control consent and termination rights.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/summit-broadcast-holdings-reservation-of-rights-re-halcyon-transaction.eml` (passage `57221`, chunk/part `6`); also matched in 6 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/cma-section-109-notice-uk-competition-review-information-request.docx`, `2.0 Transaction Documents and Signing Records/2.2 Signing Ancillaries Funding and Support Agreements/2024-08-15-section-6-5-notice-to-halcyon-summit-reservation-of-rights.eml`, `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/northgate-and-summit-affiliate-settlement-economics-summary-fy2023.xlsx` (+3 more)
- **Chunk / Snippet:**
> Summit also reserves all rights under Summit Section 15.8 — Termination of Affected Station Addenda. Summit Section 15.8 provides Affiliate may terminate affected Station Addenda on sixty (60) days’ written notice following any unconsented assignment or Change in Control. Section 15.8 states, in substance, that “Affiliate may terminate the affected Station Addenda upon sixty (60) days’ written notice following any unconsented assignment or Change in Control.”
> Summit has not granted consent under Sections 15.7 or 15.8 and reserves all remedies with respect to the proposed Halcyon transaction. Summit reserves the right to determine which Statio ...

### 145. `C-210` (C79 · practice) — Trilith consent absence
- **Gold Answer:** no executed landlord consent or waiver from Trilith Realty exists for the Halcyon/Meridian transaction.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C79` needs 2 passages within 1 file)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-material-lease-estoppel-certificate-tracker-august-.xlsx` (passage `50430`, chunk/part `5`); also matched in 3 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/u-s-material-facilities-lease-abstract-matrix.xlsx`, `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/trilith-realty-change-of-control-consent-request-atlanta-production-ce.eml`, `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/trilith-realty-landlord-estoppel-certificate-atlanta-production-center.docx`
- **Chunk / Snippet:**
> Tracker ID (text): EST-003 | Schedule 6.15(a) Property Name (text): 2100 Riverside Parkway, Atlanta | Tenant (text): Meridian Pictures, Inc. | Landlord (text): Trilith Realty | Address (text): 2100 Riverside Parkway, Atlanta, GA 30354 | Rent (currency/text): $7,200,000 | Rent Currency (text): USD | Rent Amount Numeric (number): 7200000 | Rent Description (text): Annual base rent | Expiration / Expiry (date): 2030-03-31 | Estoppel Request Date (date/text): 2024-07-16 | Certificate Type (text): Estoppel request / landlord follow-up | Current Status (text): Listed on Schedule 6.15(a); landlord response pending. | Monetary Exceptions (long text): ...

### 146. `C-385` (C144 · held-out) — actual cost-plus markup
- **Gold Answer:** the cross-border services agreement pays a 5.0% cost-plus markup.
- **Hops:** **2** — 2 hops (parent issue `C144` needs 4 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/fy2024-h1-local-services-cost-accrual-meridian-uk.xlsx` (passage `43837`, chunk/part `1`); also matched in 4 other doc(s): `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/fy2024-q3-local-services-cost-forecast-uk-latam-au.xlsx`, `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/master-content-localization-and-platform-services-agreement-streamone-.docx`, `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/meridian-media-uk-ltd-2024-uk-certificate-of-residence-and-us-treaty-f.docx` (+1 more)
- **Matched Keys:** `0.05`
- **Chunk / Snippet:**
> Entity Scope: Covered Period Label | Meridian UK local services to StreamOne: January 1, 2024 through June 30, 2024 | Workbook scope: Period label used across workbook
> Service Framework | International cost-plus services framework | Transfer pricing service framework
> Service Framework: Covered UK Service Activities | International cost-plus services framework: Content curation; localization; subscriber support; advertising operations; distribution support; market analytics | Transfer pricing service framework: Covered activity list
> Functional Currency | USD | Workbook reporting currency
> Functional Currency: H1 2024 Allocable Service Costs | U ...

### 147. `C-376` (C140 · held-out) — SRLY legal conclusion
- **Gold Answer:** Palisade pre-closing NOLs are separate-return limitation year attributes that cannot be freely used against StreamOne, MBN, or Meridian Pictures income.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/palisade-networks-acquisition-tax-attribute-memorandum.docx` (passage `46814`, chunk/part `5`); also matched in 1 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/federal-tax-attribute-and-ownership-change-analysis-support.xlsx`
- **Chunk / Snippet:**
> Palisade federal NOLs at acquisition closing were $386,700,000. This memorandum preserves, classifies and tracks acquired Palisade tax attributes for Meridian consolidated-return use.
> The $386,700,000 acquisition-date federal net operating loss balance consists of Palisade-origin federal NOLs generated before Palisade became a member of the Meridian consolidated federal income tax group. These NOLs are recorded by origin year, expiration category, deferred tax asset amount, SRLY classification, and Section 382 tracking reference. The federal gross deferred tax asset associated with the $386,700,000 NOL balance at a 21% federal tax rate is $81 ...

### 148. `C-263` (C99 · practice) — Skyband foreign-ownership threshold
- **Gold Answer:** Skyband Section 13.8 permits termination if a Foreign Government-Affiliated Investor acquires more than 5% indirect economic ownership of Meridian or the networks.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/skyband-satellite-systems-dbs-carriage-agreement.docx` (passage `119836`, chunk/part `88`); also matched in 1 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/skyband-satellite-systems-hd-feed-and-catch-up-rights-amendment.docx`
- **Matched Keys:** `5 percent`
- **Chunk / Snippet:**
> “If any Foreign Government-Affiliated Investor acquires, directly or indirectly, more than five percent (5%) of the economic ownership of Programmer, MBN, MCNG or Meridian Media Group, Inc., Distributor may terminate this Agreement on sixty (60) days' written notice without early termination fee.”
> “Foreign Government-Affiliated Investor” means any sovereign wealth fund, state-owned enterprise, government ministry, investment vehicle controlled by a foreign government, or Affiliate of the foregoing.
> Skyband’s notice under this Section 13.8 must be delivered in accordance with Section 18 and must state that Skyband is exercising its termination ...

### 149. `C-049` (C21 · practice) — Halcyon advances preferred return
- **Gold Answer:** unrecouped Halcyon advances accrue a preferred return at 8.0% per annum under HAL-MPX-2019-0422.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C21` needs 3 passages within 1 file)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/meridian-pictures-library-revenue-and-co-financing-participation-suppo.xlsx` (passage `79260`, chunk/part `38`); also matched in 9 other doc(s): `4.0 Financial Reporting and Accounting/4.3 Adjusted OIBDA Forecasts and KPIs/participations-residuals-and-co-financed-content-accounting-policy-202.docx`, `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/participation-payable-ledger-halcyon-co-financing-iron-vanguard-and-sk.xlsx`, `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/june-30-2024-intercompany-and-related-party-receivables-detail.xlsx` (+6 more)
- **Matched Keys:** `0.08`, `HAL-MPX-2019-0422`
- **Chunk / Snippet:**
> Field ID (text): PACT-005 | Contract No. (text): HAL-MPX-2019-0422 | Section (text): Section 4.3 | Topic (text): Advance recoupment summary | Statement (text): Halcyon advances are recouped from first-dollar gross receipts prior to any Net Proceeds split. | Value (number/text): First-dollar gross receipts | Unit (text): text | Covered Franchises (text): Iron Vanguard; Skyreach | Parties (text): Halcyon Pictures Holdings, LLC; Meridian Pictures, Inc. | Effective Date (date): 2024-08-12 | Linked Sheet(s) (text): 08 Co-Financing Advances
> Field ID (text): PACT-006 | Contract No. (text): HAL-MPX-2019-0422 | Section (text): Section 4.4 | Topic (tex ...

### 150. `C-297` (C112 · held-out) — CPRA access request late
- **Gold Answer:** request ID CCPA-CA-240503-011 was received on 2024-05-03 and closed on 2024-07-24.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/streamone-california-privacy-request-queue-export-may-2024-intake.xlsx` (passage `12597`, chunk/part `4`); also matched in 1 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/streamone-california-privacy-request-workflow-and-verification-sop-apr.docx`
- **Matched Keys:** `2024-05-03`, `2024-07-24`, `CCPA-CA-240503-011`
- **Chunk / Snippet:**
> Request ID (text): CCPA-CA-240503-011 | Pseudonymized Consumer Identifier (text): PSEUDO-CA-MAY-011 | Product (text): StreamOne | State (text): CA | Request Type (text): access | Receipt Date (date): 2024-05-03 | Intake Channel (text): Privacy request webform | Verification Method (text): government ID upload required | Verification Status (text): verified | Status (text): closed | Closure Date (date/blank): 2024-07-24 | Closure Code (text/blank): completed | Status-as-of Date (date): 2024-08-21 | Notes (text): Access response package delivered through privacy request portal. | Initial Response Due Date (date/formula): 2024-06-17 | Extended R ...

### 151. `C-098` (C38 · held-out) — StreamOne earnout dispute
- **Gold Answer:** the former StreamOne seller representative demanded a $175,000,000 earnout payment.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/streamone-founder-sellers-earnout-settlement-proposal-dated-august-6-2.docx` (passage `60186`, chunk/part `22`); also matched in 1 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.5 Acquisition Agreements and Earnouts/streamone-founder-seller-representative-letter-june-30-2024-subscriber.eml`
- **Matched Keys:** `0.175 B`
- **Chunk / Snippet:**
> The Seller Representative has identified 6,800,000 wholesale paid bundle accounts that it contends satisfy that inclusion standard. The Seller Representative’s position is that those accounts were activated, billed through distributors, and associated with monthly net fees received by StreamOne in excess of $1.00 per account, and therefore should not have been excluded from the Paid Subscribers count for the Measurement Date.
> The Seller Representative’s calculation adds those 6,800,000 accounts to Meridian’s reported 65,400,000 Paid Subscribers, producing 72,200,000 Paid Subscribers as of June 30, 2024. Under that calculation, the total excee ...

### 152. `C-258` (C97 · practice) — PrismStream comparator rate
- **Gold Answer:** PrismStream's base package license fee is $1.75 per Qualified Subscriber per month.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C97` needs 2 passages within 1 file)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/cablecrest-communications-june-2024-subscriber-remittance-and-rate-det.xlsx` (passage `90817`, chunk/part `2`); also matched in 1 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/cablecrest-2024-mcng-blended-network-rate-card-and-mfn-administration-.docx`
- **Chunk / Snippet:**
> Workbook Currency: Cablecrest June 2024 Taxes and Surcharges | USD: 436500 | text: $0.0M | All monetary amounts stated in U.S. dollars: June 2024 tax and surcharge detail
> Workbook Currency: Cablecrest June 2024 Net Remittance Amount | USD: 53508500 | text: $0.0M | All monetary amounts stated in U.S. dollars: $54,272,000 - $1,200,000 + $436,500
> Workbook Currency: PrismStream vMVPD Carriage Agreement Effective Date | USD: 2024-01-01 | text: yyyy-mm-dd | All monetary amounts stated in U.S. dollars: PrismStream Comparator Terms
> Workbook Currency: PrismStream Entertainment Base Package License Fee | USD: 1.75 | text: $0.00 per Qualified Subscriber ...

### 153. `C-162` (C64 · held-out) — WGA correspondence date
- **Gold Answer:** WGA correspondence to Meridian Pictures and StreamOne was dated June 20, 2024.
- **Hops:** **2** — 2 hops (parent issue `C64` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/q2-2024-tax-contingency-update-and-open-year-utp-summary.xlsx` (passage `34665`, chunk/part `10`); also matched in 6 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/guild-residual-claims-executed-settlement-term-sheets-july-2024.docx`, `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-engagement-letter-guild-residuals-and-short-form-writer-matters.docx`, `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-guild-residual-settlement-assessment-letter-july-2024.docx` (+3 more)
- **Matched Keys:** `2024-06-20`
- **Chunk / Snippet:**
> SRC-002 | Q2 2024 Interim Tax Provision Workbook | Tax provision workpapers and UTP schedules | 2024-06-30 | Meridian Media Group, Inc.; Ferran & Locke LLP | Interim ASC 740 provision for quarter and six months ended June 30, 2024 | Q2_2024_Reserve_Import; Q2_to_Open_Year_Reconciliation; Open_Year_Status_Summary | Q2 total reserve 73087000 | 11.0 Tax/11.2 Tax Provision, Attributes and Transaction Tax Models | Used for Q2 reserve reconciliation
> SRC-003 | WGA Residuals Audit Notice - 2021-2023 Streaming and Basic Cable Reuse | Guild audit correspondence | 2024-06-20 | Writers Guild of America; Meridian Pictures, Inc.; StreamOne Media Services, ...

### 154. `C-157` (C63 · practice) — California contractor cohort size
- **Gold Answer:** 147 Los Angeles/Culver City production and StreamOne operations workers were treated as W-9 independent contractors.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C63` needs 2 passages within 1 file)
- **Answering Doc:** `8.0 Employment Labor and Benefits/8.3 Contractors and Freelancers/la-culver-city-production-and-streamone-operations-contractor-ap-detai.xlsx` (passage `169024`, chunk/part `0`); also matched in 1 other doc(s): `8.0 Employment Labor and Benefits/8.3 Contractors and Freelancers/meridian-pictures-and-streamone-la-contractor-timecard-export-may-2024.xlsx`
- **Chunk / Snippet:**
> [Sheet Cover]
> Field | Value
> Workbook Title | LA Culver City Production and StreamOne Operations Contractor AP Detail CY2023 H1 2024
> Workbook Header | AP export for Meridian Pictures and StreamOne individual contractor vendors coded to Los Angeles/Culver City production and operations cost centers for CY2023 and H1 2024
> Document Kind | 1099 and contractor AP payment details
> Effective Date | 2024-06-30
> Format | xlsx
> Subject | Los Angeles and Culver City individual contractor payment detail for production and StreamOne operations through H1 2024
> Folder | 8.0 Employment, Labor and Benefits/8.3 Contractors and Freelancers
> Kind Purpose | Accounts P ...

### 155. `C-281` (C106 · held-out) — Fothergill overhead step-up
- **Gold Answer:** Adrienne Fothergill is entitled to at least a $4.0 million annual overhead step-up from the May 1, 2024 Priya Sundaram-Bell amendment.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/participation-payable-ledger-priya-sundaram-bell-overall-deal-q2-2024.xlsx` (passage `98284`, chunk/part `3`); also matched in 4 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.4 Talent and Overall Deals/first-amendment-to-priya-sundaram-bell-overall-agreement.docx`, `6.0 Commercial Contracts and Revenue Relationships/6.4 Talent and Overall Deals/priya-sundaram-bell-agent-cover-email-re-may-2024-amendment-2024-05-02.eml`, `6.0 Commercial Contracts and Revenue Relationships/6.4 Talent and Overall Deals/priya-sundaram-bell-counsel-email-re-sponsor-structure-and-non-us-righ.eml` (+1 more)
- **Matched Keys:** `4 M`, `2024-05-01`
- **Chunk / Snippet:**
> Term Line (text): Current amended economics | Participant (text): Priya Sundaram-Bell | Participant Role (text): Showrunner / artist participant | Company Payor Entities (text): StreamOne Media Services, LLC; Meridian Pictures, Inc. | Economics Version (text): Amended overall-deal economics | Economics Effective Date (date): 2024-05-01 | Backend Participation Rate (percent): 0.08500000000000001 | Annual Overhead Guarantee (currency): 18000000 | Defined Net Receipts Basis (text): Defined Net Receipts | Currency (text): USD | Term Notes (text): Backend participation rate equals 8.5% of Defined Net Receipts; annual overhead guarantee equals $18, ...

### 156. `C-489` (C178 · held-out) — Fothergill guaranteed compensation at risk
- **Gold Answer:** Adrienne Fothergill has $220,000,000 of remaining guaranteed compensation under her covered-studio provision schedule.
- **Hops:** **2** — 2 hops (parent issue `C178` needs 4 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-pictures-board-minutes-talent-overall-deal-administration-upd.docx` (passage `6270`, chunk/part `21`); also matched in 6 other doc(s): `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/adrienne-fothergill-agent-reservation-letter-re-change-in-control.eml`, `13.0 Litigation Claims and Legal Operations/13.3 Legal Holds Preservation and Records Management/legal-hold-notice-adrienne-fothergill-overall-deal-correspondence.docx`, `6.0 Commercial Contracts and Revenue Relationships/6.4 Talent and Overall Deals/adrienne-fothergill-agent-email-re-project-lighthouse-transaction.eml` (+3 more)
- **Matched Keys:** `0.22 B`
- **Chunk / Snippet:**
> The Board reviewed Schedule 14(b) Covered Studio Competitor Schedule; Remaining Guaranteed Compensation, under which remaining guaranteed compensation is tracked at $220,000,000. Management noted that this schedule is maintained in the Business Affairs contract summary and is referenced by Legal Affairs for administration of provisions involving covered studio competitors, conversion rights, assignment matters, and approval requests where applicable.
> The Board also reviewed the upcoming payment-calendar row from Exhibit B-2 Fixed Services Compensation Installments:
> Due Date | Category | Amount | Payee
> June 30, 2024 | Fixed Compensation instal ...

### 157. `C-361` (C135 · practice) — total misallocated receipts
- **Gold Answer:** at least $442.7 million of FY2023 platform-billed and gift-card subscription receipts were misallocated to an unknown bucket.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C135` needs 2 passages within 1 file)
- **Answering Doc:** `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/fy2023-streamone-state-receipts-apportionment-methodology-workpaper.xlsx` (passage `39837`, chunk/part `20`); also matched in 1 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/state-apportionment-intercompany-royalty-and-transfer-pricing-support.xlsx`
- **Matched Keys:** `442,700`
- **Chunk / Snippet:**
> SRC-OTHER-US-001 | StreamOne Platform-Billed Settlement Export - FY2023 State Product Code Detail | 04_State_Summary | FY2023 | APP-SVOD; GIFT-SVOD; BUNDLE-PAL; PROMO-CONVERT | Other U.S. billing states | 1127300000 | Code 99 treatment | 1 | 0 | Tied
> SRC-STATE-99-001 | StreamOne Platform-Billed Settlement Export - FY2023 State Product Code Detail | 04_State_Summary | FY2023 | APP-SVOD; GIFT-SVOD; BUNDLE-PAL; PROMO-CONVERT | Blank, UNK or 00 billing state | 380000000 | Code 99 treatment | 1 | 0 | Tied
> SRC-SELECTED-TOTAL | StreamOne Platform-Billed Settlement Export - FY2023 State Product Code Detail | 04_State_Summary / 07_Reconciliation | FY2 ...

### 158. `C-161` (C64 · held-out) — WGA short-form contractor cohort
- **Gold Answer:** 36 StreamOne and Meridian Pictures short-form writer-producers were treated as independent contractors.
- **Hops:** **2** — 2 hops (parent issue `C64` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.3 Legal Holds Preservation and Records Management/preservation-instruction-wga-short-form-writer-producer-records-reques.docx` (passage `62304`, chunk/part `18`); also matched in 4 other doc(s): `8.0 Employment Labor and Benefits/8.2 Payroll Benefits and Compensation Support/meridian-guild-pension-health-and-residual-contribution-code-census-20.xlsx`, `8.0 Employment Labor and Benefits/8.3 Contractors and Freelancers/short-form-creative-writer-producer-contractor-ap-detail-2022-may-2024.xlsx`, `8.0 Employment Labor and Benefits/8.4 Guilds Residuals and Collective Bargaining/wga-follow-up-regarding-short-form-writer-producer-records-july-2024.eml` (+1 more)
- **Chunk / Snippet:**
> Contractor and engagement Records must be preserved for short-form writers, writer-producers, promo writers and persons whose work, payment, assignment, credit, coding or contribution treatment relates to those categories. These Records may identify the nature of the engagement, the assigned work, the period of services, compensation terms, approval authority, classification, payment route and any Guild-related treatment.
> Covered Records include, without limitation:
> •  contractor agreements;
> •  writer-producer agreements;
> •  promo-writer agreements;
> •  deal memos;
> •  statements of work;
> •  purchase orders;
> •  engagement letters;
> •  amendments ...

### 159. `C-228` (C86 · held-out) — theatre holdover rent
- **Gold Answer:** the theatre holdover leases generate approximately $13.2 million of annualized holdover rent.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C86` needs 3 passages within 1 file)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/coastline-cinemas-northeast-theatre-circuit-lease-abstract.xlsx` (passage `48229`, chunk/part `4`) (+1 other passage(s) in same doc)
- **Matched Keys:** `13,200`
- **Chunk / Snippet:**
> Site Code (text): CC-PA-06 | Expiration Date (date): May 31, 2024 | Annual Base Rent (currency USD): 580000 | Holdover Rent Percentage (percent): 150% | Annualized Holdover Rent Exact (currency USD): 870000 | Annualized Holdover Rent Rounded (currency USD): 900000 | Holdover Status (text): Holdover after May 31, 2024 | Guarantor (text): Coastline Amusements Holdings, LLC
> Site Code (text): CC-NJ-10 | Expiration Date (date): January 31, 2024 | Annual Base Rent (currency USD): 400000 | Holdover Rent Percentage (percent): 200% | Annualized Holdover Rent Exact (currency USD): 800000 | Annualized Holdover Rent Rounded (currency USD): 800000 | Holdo ...

### 160. `C-212` (C80 · held-out) — Great Portland consent absence
- **Gold Answer:** no executed landlord consent, licence to assign, or change-of-control waiver from Great Portland Estates plc exists.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/international-and-canada-facilities-lease-and-workspace-abstract-matri.xlsx` (passage `48685`, chunk/part `2`); also matched in 3 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-material-lease-estoppel-certificate-tracker-august-.xlsx`, `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/great-portland-estates-draft-estoppel-15-great-marlborough-street-augu.eml`, `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/great-portland-estates-draft-landlord-estoppel-15-great-marlborough-st.docx`
- **Chunk / Snippet:**
> Facility ID (text): INT-UK-LON-001 | Facility / Location (text): London HQ | Country (text): United Kingdom | Instrument Type (text): Lease | Tenant or Licensee (text): Meridian Media UK Ltd. | Landlord or Licensor (text): Great Portland Estates plc | Premises / Location (text): 15 Great Marlborough Street, London W1F 7HL | Premises Detail (text): London headquarters | Rentable Square Feet or Seats (number/text): 210000 | Annual Rent / Base Rent Amount (number/text): 14800000 | Rent Currency (text): GBP | Initial Term Start (date): 2022-09-30 | Term Expiry / Expiration (date): 2032-09-29 | Primary Assignment / Transfer Clause Reference (text) ...

### 161. `C-109` (C43 · practice) — Meridian AU local nominee shareholding
- **Gold Answer:** the Meridian AU share register shows 100 ordinary shares issued to a local nominee holder.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C43` needs 2 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.1 Entity Organization/meridian-media-australia-pty-ltd-amended-and-restated-shareholders-agr.docx` (passage `1026`, chunk/part `3`); also matched in 1 other doc(s): `1.0 Corporate Organization and Governance/1.1 Entity Organization/meridian-uk-content-ventures-ltd-shareholders-agreement.docx`
- **Chunk / Snippet:**
> The Company conducts Australian broadcast partnership and streaming distribution operations for the Meridian group. Its activities include local content distribution support, commercial coordination with Australian media partners, platform relationships, regulatory and operational administration, and related corporate functions necessary for the conduct of Meridian’s Australian business.
> 2.2 Existing Shareholding Arrangement
> The Company has 1,000 ordinary shares issued. Meridian holds 900 ordinary shares in the Company, representing 90.0% of the issued ordinary shares of the Company. Southern Cross Nominees Pty Ltd. holds 100 ordinary shares ...

### 162. `C-080` (C32 · held-out) — retention RSUs approved
- **Gold Answer:** the compensation committee approved 4,800,000 retention RSUs on June 28, 2024.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/written-consent-of-compensation-committee-approving-june-2024-retentio.docx` (passage `7423`, chunk/part `10`); also matched in 3 other doc(s): `2.0 Transaction Documents and Signing Records/2.2 Signing Ancillaries Funding and Support Agreements/meridian-media-group-board-and-compensation-committee-transaction-appr.docx`, `3.0 Capitalization Securities and Equity Awards/3.2 Equity Award Forms and Key Grants/june-28-2024-retention-rsu-grant-approval-packet.docx`, `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/equity-awards-stock-ledger-and-transaction-equity-support.xlsx`
- **Matched Keys:** `4,800`, `2024-06-28`
- **Chunk / Snippet:**
> RESOLVED FURTHER, that Meridian officers and authorized designees are authorized to enter the approved RSU grants in Meridian’s equity administration records and coordinate issuance of individual award notices;
> RESOLVED FURTHER, that Meridian officers and authorized designees are authorized to maintain a confidential grant schedule identifying participants, business unit or function, number of RSUs, grant date, and vesting schedule;
> RESOLVED FURTHER, that Meridian officers and authorized designees are authorized to take all actions necessary or advisable to administer the approved retention RSUs, including updating books and records, coordina ...

### 163. `C-246` (C92 · held-out) — Chicago abatement allowance
- **Gold Answer:** the WMDN-TV 2024 capital budget includes only $350,000 for environmental abatement.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C92` needs 2 passages within 1 file)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/remediation-cost-memorandum-wmdn-tv-chicago-hazardous-materials-abatem.docx` (passage `54093`, chunk/part `4`); also matched in 2 other doc(s): `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/wmdn-tv-chicago-studios-limited-hazardous-building-materials-survey.docx`, `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/wmdn-tv-chicago-studios-roof-hvac-electrical-reliability-capital-budge.xlsx`
- **Matched Keys:** `0.35 M`
- **Chunk / Snippet:**
> The separate WMDN Roof/HVAC/Electrical Reliability Project has a total project budget of $12,400,000 and includes an environmental abatement allowance of $350,000. This memorandum should be used to support budget reconciliation, procurement planning, phasing decisions, and coordination between the hazardous materials abatement scope and the broader reliability project. The estimate assumes abatement will be completed before roof, HVAC, and electrical work that would disturb the identified asbestos-containing materials or PCB-containing lighting components.
> Item | Estimate / Quantity
> Asbestos-containing thermal system insulation | 27,500 linea ...

### 164. `C-259` (C97 · practice) — Cablecrest MFN exposure
- **Gold Answer:** Cablecrest's annualized fee step-down exposure is approximately $113.7 million before retroactive credit mechanics.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C97` needs 2 passages within 1 file)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/cablecrest-communications-june-2024-subscriber-remittance-and-rate-det.xlsx` (passage `90818`, chunk/part `3`) (+1 other passage(s) in same doc)
- **Matched Keys:** `113,700`
- **Chunk / Snippet:**
> Workbook Currency: Cablecrest June 2024 Fee at PrismStream Comparator Rate | USD: 44800000 | text: $0.0M | All monetary amounts stated in U.S. dollars: 25,600,000 * $1.75
> Workbook Currency: Monthly Fee Step-Down Amount | USD: 9472000 | text: $0.0M | All monetary amounts stated in U.S. dollars: 25,600,000 * $0.37
> Workbook Currency: Annualization Factor | USD: 12 | text: 0 | All monetary amounts stated in U.S. dollars: Twelve months
> Workbook Currency: Annualized Fee Step-Down Exposure | USD: 113664000 | text: $0.0M | All monetary amounts stated in U.S. dollars: 25,600,000 * $0.37 * 12
> Workbook Currency: Displayed Annualized Fee Step-Down Exposu ...

### 165. `C-438` (C162 · held-out) — D&O tail limit
- **Gold Answer:** the D&O tail term sheet lists a $150,000,000 aggregate limit.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C162` needs 3 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-written-consent-d-o-tail-and-insurance-administration.docx` (passage `5383`, chunk/part `8`); also matched in 9 other doc(s): `14.0 Insurance/14.1 Policies Tail Coverage and Claims/coverage-analysis-local-broadcast-advertising-antitrust-mdl-2024-d-o-e.docx`, `14.0 Insurance/14.1 Policies Tail Coverage and Claims/coverage-summary-transaction-stockholder-claims-and-d-o-tail-program.docx`, `14.0 Insurance/14.1 Policies Tail Coverage and Claims/meridian-corporate-and-management-liability-insurance-schedule-2024-20.xlsx` (+6 more)
- **Matched Keys:** `0.15 B`
- **Chunk / Snippet:**
> RESOLVED FURTHER, that the D&O Tail Policy shall be written on terms not materially less favorable than the Company’s existing directors’ and officers’ liability insurance policies, consistent with Section 8.7(c) of the Merger Agreement;
> RESOLVED FURTHER, that the D&O Tail Policy may be structured as a runoff endorsement to the Company’s existing directors’ and officers’ liability insurance program, a separate tail policy, a replacement runoff program, a primary and excess layered program, or any combination of the foregoing, as the Authorized Officers determine to be necessary, advisable or appropriate in light of insurance-market availabili ...

### 166. `C-227` (C86 · held-out) — theatre holdover sites
- **Gold Answer:** Coastline's residual theatre circuit includes 10 site leases already in holdover.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C86` needs 3 passages within 1 file)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/coastline-cinemas-northeast-theatre-circuit-lease-abstract.xlsx` (passage `48225`, chunk/part `0`); also matched in 3 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/coastline-cinemas-residual-theatre-lease-abstracts-core-northeast-port.xlsx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/coastline-cinemas-residual-theatre-lease-abstracts-near-term-expiratio.xlsx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/coastline-cinemas-residual-theatre-lease-abstracts-renewal-option-port.xlsx`
- **Chunk / Snippet:**
> [Sheet Cover]
> Field (text) | Value (text)
> Workbook title | Coastline Cinemas Northeast Theatre Circuit Lease Abstract
> File identification | Coastline Cinemas Northeast theatre circuit lease abstract dated June 30, 2024
> Effective date | 2024-06-30
> Document classification | Real property disclosure schedules and lease abstracts
> Tenant / operator | Coastline Cinemas, LLC
> Parent guarantor | Coastline Amusements Holdings, LLC
> Subject | Lease abstract for Coastline Cinemas residual Northeast U.S. theatre circuit sites and parent guarantor status.
> Repository location | 12.0 Real Estate, Facilities and Environmental/12.1 Property Schedules, Leases an ...

### 167. `C-241` (C90 · held-out) — Culver City environmental accrual absence
- **Gold Answer:** Meridian's Q2 2024 Form 10-Q recorded no material accrual for environmental remediation matters as of June 30, 2024.
- **Hops:** **2** — 2 hops (parent issue `C90` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/5555-melrose-studios-environmental-assessment-package-phase-i-and-phas.docx` (passage `52370`, chunk/part `17`)
- **Matched Keys:** `2024-06-30`
- **Chunk / Snippet:**
> This package includes an accounting-reference appendix quoting Meridian’s Q2 2024 Form 10-Q environmental contingencies note. The appendix preserves the following quoted statements for environmental contingency tracking as of June 30, 2024: “The Company has not recorded a material accrual for environmental remediation matters as of June 30, 2024.” and “No individual site remediation matter is currently expected to have a material adverse effect.” The quoted text is included in the Accounting-Reference Appendix and cross-referenced to the Phase I ESA, Phase II Sampling Report and Remediation Cost Memorandum.
> Site Identification and Property De ...

### 168. `C-028` (C12 · held-out) — uncovered performance shortfall
- **Gold Answer:** the immediate uncovered shortfall versus budget is $234 million.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/finance-follow-up-july-5-board-case-and-july-flash-inputs.eml` (passage `69121`, chunk/part `1`)
- **Matched Keys:** `0.234 B`
- **Chunk / Snippet:**
> - The July 5 board case remained the forecast case used for the transaction materials then in process.
> Q2 2024 adjusted OIBDA
> | Item | Amount |
> | --- | ---: |
> | Q2 2024 budgeted adjusted OIBDA | $650.0 million |
> | Q2 2024 actual adjusted OIBDA | $498.0 million |
> | Shortfall below budget | $152.0 million |
> Calculation: $650.0 million less $498.0 million = $152.0 million.
> July 2024 flash adjusted OIBDA
> | Item | Amount |
> | --- | ---: |
> | July 2024 budgeted adjusted OIBDA | $214.0 million |
> | July 2024 flash actual adjusted OIBDA | $132.0 million |
> | Shortfall below budget | $82.0 million |
> Calculation: $214.0 million less $132.0 million = $82.0 ...

### 169. `C-012` (C5 · practice) — active billed subscribers
- **Gold Answer:** actual active billed StreamOne subscribers as of August 22, 2024 were 67.7 million.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.3 Adjusted OIBDA Forecasts and KPIs/streamone-paid-subscriber-kpi-snapshot-august-22-2024.xlsx` (passage `89648`, chunk/part `2`); also matched in 1 other doc(s): `4.0 Financial Reporting and Accounting/4.3 Adjusted OIBDA Forecasts and KPIs/streamone-subscriber-kpi-reconciliation-to-transaction-materials-signi.xlsx`
- **Matched Keys:** `67,700`, `2024-08-22`
- **Chunk / Snippet:**
> Metric Group (text): Headline Subscriber KPI | Metric (text): StreamOne paid subscribers at signing | Snapshot Date (date): 2024-08-22 | Value (number/text): 72 | Unit (text): million accounts | Source Sheet / Formula (text): Billing_Status_RollForward
> Metric Group (text): Headline Subscriber KPI | Metric (text): Total accounts included in paid-subscriber KPI | Snapshot Date (date): 2024-08-22 | Value (number/text): 72000000 | Unit (text): accounts | Source Sheet / Formula (text): Billing_Status_RollForward
> Metric Group (text): Billing Status | Metric (text): Active paid billed accounts | Snapshot Date (date): 2024-08-22 | Value (number/text) ...

### 170. `C-444` (C164 · held-out) — FCC LOI closing risk
- **Gold Answer:** the August 20, 2024 FCC Letter of Inquiry is a live regulatory inquiry separate from the broadcast-license transfer application and creates material closing-risk and fee-allocation issues.
- **Hops:** **2** — 2 hops (parent issue `C164` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `14.0 Insurance/14.1 Policies Tail Coverage and Claims/coverage-assessment-fcc-media-bureau-letter-of-inquiry-mbn-news.docx` (passage `63073`, chunk/part `11`); also matched in 1 other doc(s): `9.0 Regulatory Filings and Government Inquiries/9.2 Regulatory Correspondence and Information Requests/fcc-media-bureau-letter-of-inquiry-response-tracker-on-point-sunday.xlsx`
- **Matched Keys:** `2024-08-20`
- **Chunk / Snippet:**
> The media-liability review focuses on the relationship between the FCC Media Bureau Letter of Inquiry and the broadcast, editorial, newsgathering, publication, and dissemination activities of MBN News, including the June 30, 2024 On Point Sunday interview with Whitfield Barrow. The D&O/E&O entity-investigation review focuses on the LOI as a written regulatory inquiry addressed to Meridian Broadcast Network, LLC, an insured subsidiary of Meridian Media Group, Inc.
> The assessment focuses on notice, defense-cost handling, consent requirements, retentions, allocation, billing support, and preservation of coverage records. It also addresses coordi ...

### 171. `C-120` (C47 · practice) — Fothergill unpaid installment
- **Gold Answer:** Adrienne Fothergill's $11,200,000 fixed-compensation installment due June 30, 2024 was unpaid as of August 15, 2024.
- **Hops:** **2** — 2 hops (parent issue `C47` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/august-15-2024-talent-overall-deals-accounts-payable-aging-detail.xlsx` (passage `100674`, chunk/part `0`); also matched in 2 other doc(s): `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/talent-overall-deals-ap-aging-august-15-2024.xlsx`, `6.0 Commercial Contracts and Revenue Relationships/6.4 Talent and Overall Deals/talent-and-overall-deals-ap-aging-august-15-2024-interim.xlsx`
- **Matched Keys:** `11,200`, `2024-06-30`, `2024-08-15`
- **Chunk / Snippet:**
> [Sheet Report Header]
> Field (text) | Value (text)
> Workbook Title | August 15 2024 Talent Overall Deals Accounts Payable Aging Detail
> Report Kind | Balance sheet account details
> As Of Date | 2024-08-15
> Subject | Accounts-payable aging for talent overall deal fixed-compensation invoices
> Folder | 4.0 Financial Reporting and Accounting/4.5 Working Capital, Debt-Like Items and Legal Reserves
> Studio Contracting Party | Meridian Pictures, Inc.
> Streaming Contracting Party | StreamOne Media Services, LLC
> Talent Counterparty | Adrienne Fothergill
> Source Agreement | Adrienne Fothergill Overall Agreement
> Source Agreement Effective Date | 2023-01-01
> Sourc ...

### 172. `C-457` (C168 · held-out) — SEC request disclosure omission
- **Gold Answer:** Schedule 4.16 does not identify the August 16, 2024 SEC voluntary request letter.
- **Hops:** **2** — 2 hops (parent issue `C168` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/agreement-and-plan-of-merger-meridian-media-group-inc-july-8-2024.docx` (passage `64880`, chunk/part `87`); also matched in 3 other doc(s): `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/meridian-media-group-disclosure-schedules-to-agreement-and-plan-of-mer.docx`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/sec-voluntary-production-request-coastline-halcyon-transaction.eml`, `9.0 Regulatory Filings and Government Inquiries/9.2 Regulatory Correspondence and Information Requests/sec-voluntary-request-thread-meridian-coastline-halcyon-transaction-au.eml`
- **Matched Keys:** `2024-08-16`
- **Chunk / Snippet:**
> The Company Group holds material regulatory approvals required for the operation of its business as currently conducted, except where the failure to hold such approvals would not reasonably be expected to have a Company Material Adverse Effect.
> Section 4.16(b) — Governmental Inquiries
> Schedule 4.16 states that, except for approvals required in connection with the transactions contemplated by this Agreement, there are no pending Governmental Inquiries material to the Company and its Subsidiaries, taken as a whole. Schedule 4.16 does not identify the August 16, 2024 SEC voluntary request letter.
> Section 4.16(c) — Sanctions; Export Controls
> The ...

### 173. `C-192` (C74 · held-out) — close-vesting retention portion
- **Gold Answer:** $42.5 million of the $85 million retention pool vests and is paid on the Closing Date.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-written-consent-transaction-implementation-resolutions.docx` (passage `5901`, chunk/part `49`); also matched in 7 other doc(s): `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/form-of-2024-management-incentive-plan-and-share-reserve-schedule.docx`, `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/section-6-12-company-cash-retention-pool-allocation-schedule.xlsx`, `3.0 Capitalization Securities and Equity Awards/3.2 Equity Award Forms and Key Grants/2014-equity-incentive-plan-executive-rsu-award-form-and-change-in-cont.docx` (+4 more)
- **Matched Keys:** `42,500`, `85 M`
- **Chunk / Snippet:**
> 4.  Fifty percent of the pool vests on the first anniversary of Closing, subject to continued employment except as otherwise provided in individual award documentation.
> 5.  Payments are subject to applicable withholding, payroll taxes and other legally required deductions.
> 6.  Administration is to occur through Meridian payroll before Closing and Surviving Corporation payroll after Closing.
> 7.  Retention-pool records should be maintained in a dedicated retention-pool ledger and should identify the applicable tranche, covered employee, gross award amount, withholding treatment, vesting date, payment date and any special terms contained in indi ...

### 174. `C-287` (C108 · held-out) — PrismStream data consent absence
- **Gold Answer:** no PrismStream written consent authorizing advertising, lookalike modeling, audience extension, or DSP onboarding use of PrismStream Subscriber Data is present.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C108` needs 3 passages within 1 file)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/project-compass-q3-audience-extension-privacy-review-approval.docx` (passage `11644`, chunk/part `9`); also matched in 3 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/project-compass-q3-audience-extension-requirements-july-2024.txt`, `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/prismstream-digital-transaction-notice-and-section-12-4-correspondence.eml`, `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/prismstream-subscriber-data-sharing-addendum.docx`
- **Chunk / Snippet:**
> The consent packet review is recorded in the Consent Materials Attached to Approval Packet section and Appendix D. No PrismStream written consent for advertising use is attached to the approval packet. No PrismStream written consent for lookalike modeling is attached to the approval packet. No PrismStream written consent for audience extension is attached to the approval packet. No PrismStream written consent for DSP onboarding use is attached to the approval packet. The consent attachment index is maintained as part of the July 12, 2024 Project Compass approval file and is included in the approval routing record.
> The privacy review also alig ...

### 175. `C-355` (C133 · practice) — India filing absence
- **Gold Answer:** Indian corporate income tax returns, permanent-establishment registration filings, or Indian branch tax computations are absent for StreamOne Media Services, LLC for tax years 2021, 2022, and 2023.
- **Hops:** **2** — 2 hops (parent issue `C133` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `11.0 Tax/11.1 Tax Returns and Filing Footprint/foreign-income-tax-and-permanent-establishment-filing-matrix-2021-2023.xlsx` (passage `25047`, chunk/part `48`)
- **Chunk / Snippet:**
> Control ID (text): 2022-INDIA-COUNT | Sheet Name (text): 04_2022_Foreign_Filings | Formula Scope (text): Country value India | Formula (text): =COUNTIF('04_2022_Foreign_Filings'!C:C,"India") | Formula Result (number/text): 0 | Effective Date (date): 2024-06-30
> Control ID (text): 2022-INDIAN-PE-COUNT | Sheet Name (text): 04_2022_Foreign_Filings | Formula Scope (text): Entity or Branch value Indian PE | Formula (text): =COUNTIF('04_2022_Foreign_Filings'!D:D,"Indian PE") | Formula Result (number/text): 0 | Effective Date (date): 2024-06-30
> Control ID (text): 2022-PE-CAPTION-COUNT | Sheet Name (text): 04_2022_Foreign_Filings | Formula Scope (text ...

### 176. `C-003` (C1 · practice) — contingent success-fee overstatement
- **Gold Answer:** Meridian's LTM June 30, 2024 adjusted OIBDA bridge is overstated by $27.5 million due to Blackthorne and Ironford success fees.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/advisor-fee-add-back-q-a-blackthorne-and-ironford-success-fees.eml` (passage `68135`, chunk/part `0`); also matched in 6 other doc(s): `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/meridian-transaction-expense-roll-forward-and-advisor-fee-detail-june-.xlsx`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/project-lighthouse-ltm-june-30-adjusted-oibda-bridge-and-transaction-e.pptx`, `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/ltm-june-30-2024-adjusted-oibda-and-transaction-expense-support.xlsx` (+3 more)
- **Matched Keys:** `27,500`, `2024-06-30`
- **Chunk / Snippet:**
> From: Robert Ansel <robert.ansel@meridianmedia.com>
> To: Ingrid Locke <ingrid.locke@ferranlocke.com>, Simon Reed <simon.reed@hrvlaw.com>
> Cc: Margaret Voss <margaret.voss@hrvlaw.com>
> Date: Tue, 02 Jul 2024 09:14:36 -0400
> Subject: LTM June 30 OIBDA bridge - advisor fee add-back
> Message-ID: <20240702091436.ltm-jun30-fee-addback@meridianmedia.com>
> MIME-Version: 1.0
> Content-Type: multipart/mixed; boundary="meridian-20240702-fee-addback"
> Ingrid, Simon —
> I am circulating the current Q&A / tie-out for the LTM June 30, 2024 adjusted OIBDA bridge, focused on the M&A transaction expenses add-back and the advisor-fee components for Blackthorne Cross & Co. ...

### 177. `C-437` (C162 · held-out) — no survival of reps
- **Gold Answer:** Merger Agreement Section 9.1 provides that representations, warranties, covenants, and agreements do not survive the Effective Time except covenants contemplating post-Effective Time performance.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C162` needs 3 passages within 1 file)
- **Answering Doc:** `14.0 Insurance/14.1 Policies Tail Coverage and Claims/coverage-summary-transaction-stockholder-claims-and-d-o-tail-program.docx` (passage `63144`, chunk/part `7`); also matched in 2 other doc(s): `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/agreement-and-plan-of-merger-meridian-media-group-inc-july-8-2024.docx`, `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/form-s-4-registration-statement-and-preliminary-proxy-statement-prospe.docx`
- **Chunk / Snippet:**
> The Merger Agreement also includes a specific D&O tail covenant. Section 8.7(c) requires Parent to maintain a six-year prepaid directors’ and officers’ liability insurance tail policy with terms not materially less favorable than Meridian’s existing policies. The D&O tail is intended to provide runoff protection for covered Claims first made during the six-year runoff period for Wrongful Acts occurring before the Effective Time, subject to final policy wording, retentions, exclusions, and limits.
> The survival provisions are significant for transaction administration. Merger Agreement Section 9.1 provides that none of the representations, warr ...

### 178. `C-256` (C96 · held-out) — Cablecrest remedy
- **Gold Answer:** an unauthorized Transfer gives Cablecrest a 30-day termination and payment-suspension right under Section 14.3.
- **Hops:** **2** — 2 hops (parent issue `C96` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/cablecrest-communications-master-retransmission-consent-and-cable-carr.docx` (passage `114985`, chunk/part `83`) (+1 other passage(s) in same doc)
- **Chunk / Snippet:**
> Section 14.3 Unauthorized Transfer Remedy
> An unauthorized Transfer is a material breach; Distributor may suspend license-fee payments and terminate this Agreement upon thirty (30) days' written notice if such Transfer is not cured.
> Cure requires unwinding the unauthorized Transfer, obtaining Cablecrest’s written consent, or entering into another written resolution acceptable to Cablecrest. During a payment suspension under this Section, Cablecrest will continue to maintain records of amounts that would otherwise have been payable, subject to the final resolution of the unauthorized Transfer.
> Cablecrest’s remedies under this Section are in add ...

### 179. `C-465` (C171 · practice) — media policy limit
- **Gold Answer:** Meridian's media-liability policy declarations page lists a $75,000,000 media liability limit.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C171` needs 2 passages within 1 file)
- **Answering Doc:** `14.0 Insurance/14.1 Policies Tail Coverage and Claims/coverage-analysis-local-broadcast-advertising-antitrust-mdl-2024-d-o-e.docx` (passage `62914`, chunk/part `45`); also matched in 1 other doc(s): `14.0 Insurance/14.1 Policies Tail Coverage and Claims/coverage-analysis-whitfield-barrow-on-point-sunday-matter-media-liabil.docx`
- **Matched Keys:** `75 M`
- **Chunk / Snippet:**
> Plaintiffs’ July 31, 2024 Mediation Statement demands $260,000,000 in cash settlement consideration from Meridian Broadcast Network and affiliated defendants. Plaintiffs’ July 31, 2024 Mediation Statement separately requests $31,000,000 for class counsel fees and litigation expenses.
> The Policy defines Loss to include settlements, judgments and Defense Costs unless otherwise excluded. The declarations page lists a $150,000,000 aggregate limit and a $10,000,000 retention. Exclusion IV.C provides that the insurer is not liable for Loss in connection with any Claim alleging, based upon, arising out of, or attributable to price fixing, bid riggin ...

### 180. `C-107` (C42 · held-out) — acquired-brand policy overhead allocation
- **Gold Answer:** Meridian's acquired-brand policy requires a ten percent (10%) corporate overhead allocation for earnout reporting.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.2 Management Accounts General Ledger and Segment Reporting/acquired-brand-earnout-and-kpi-standardization-policy-fy2023-applicati.docx` (passage `79867`, chunk/part `6`); also matched in 2 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.5 Acquisition Agreements and Earnouts/2024-03-08-controller-email-2023-acquired-brand-earnout-standardizatio.eml`, `6.0 Commercial Contracts and Revenue Relationships/6.5 Acquisition Agreements and Earnouts/acquired-brand-earnout-and-kpi-standardization-policy.docx`
- **Matched Keys:** `10 percent`
- **Chunk / Snippet:**
> First, paid-subscriber KPI schedules must apply standardized subscriber category treatment. Direct paid subscribers are included in Paid Subscribers when they meet the active paid subscription criteria as of the applicable measurement date. Wholesale bundle subscribers are excluded from paid-subscriber KPI calculations unless approved by the Chief Financial Officer of Meridian Media Group, Inc. Promotional zero-fee accounts are excluded from Paid Subscribers and must be shown separately in subscriber input schedules and calculation schedules. CFO approval is required for exceptions to the standardized paid-subscriber KPI methodology.
> Second, ...

### 181. `C-039` (C17 · practice) — CBT accelerated-payment balance
- **Gold Answer:** the CBT production-vendor accelerated-payment program balance at June 30, 2024 was $410.0 million.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/debt-covenant-and-financing-obligation-support-june-30-2024.xlsx` (passage `77219`, chunk/part `2`); also matched in 4 other doc(s): `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/june-30-2024-production-vendor-accelerated-payment-program-accounts-pa.xlsx`, `5.0 Debt Treasury and Financing/5.1 Existing Debt Instruments and Covenant Compliance/collateral-agency-and-intercreditor-agreement-secured-revolver-and-tre.docx`, `5.0 Debt Treasury and Financing/5.2 Vendor Financing and Incentive Monetization Programs/cbt-production-vendor-accelerated-payment-program-balance-report-2024--003.xlsx` (+1 more)
- **Matched Keys:** `0.41 B`, `2024-06-30`
- **Chunk / Snippet:**
> Quarterly review recipient: Scope section | Hathaway Pierce LLP: Covenant Cert Support | Recipient listed for quarterly review: Covenant EBITDA of $3.620 billion and consolidated net leverage ratio of 3.31x
> Quarterly review recipient: Scope section | Hathaway Pierce LLP: Guild Residual Audit Notices | Recipient listed for quarterly review: Aggregate claimed residual underpayment of $146.8 million with net-debt lines at $0.0 million
> Quarterly review recipient: Scope section | Hathaway Pierce LLP: CBT Vendor Accel Payment and AP Aging 2024-06-30 | Recipient listed for quarterly review: Production vendor accelerated-payment AP balance of $410.0 ...

### 182. `C-419` (C155 · practice) — Halcyon demand omission
- **Gold Answer:** Schedule 4.15 and Schedule 4.22 do not refer to Halcyon's June 21, 2024 indemnity demand.
- **Hops:** **2** — 2 hops (parent issue `C155` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/meridian-media-group-disclosure-schedules-to-agreement-and-plan-of-mer.docx` (passage `65498`, chunk/part `39`)
- **Matched Keys:** `2024-06-21`
- **Chunk / Snippet:**
> Schedule 4.22 — Related-Party Contracts
> This Schedule 4.22 is delivered in connection with Section 4.22 of the Agreement.
> Listed Related-Party Contract
> Related party | Contract | Contract number | Execution date | Subject matter | Financial statement item | Notes
> Halcyon Pictures Holdings, LLC | Output/co-financing pact | Contract No. HAL-MPX-2019-0422 | April 22, 2019 | Covers Iron Vanguard and Skyreach franchises | Advances receivable $187,000,000 as of June 30, 2024 | No disputed amounts noted
> The listed output/co-financing pact with Halcyon Pictures Holdings, LLC relates to the Iron Vanguard and Skyreach franchises. The advances receivabl ...

### 183. `C-149` (C59 · practice) — legacy copyright ownership gap
- **Gold Answer:** title IDs CL-014, CL-027, CL-033, CL-048, CL-052, CL-061, CL-073, and CL-084 remain of record owned by Coastline or Coastline Cinemas rather than Meridian IP.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C59` needs 3 passages within 1 file)
- **Answering Doc:** `7.0 Content Rights Intellectual Property and Technology/7.1 Film Television and News Rights/coastline-legacy-feature-copyright-registration-and-chain-packet-cl-01.docx` (passage `134100`, chunk/part `1`); also matched in 2 other doc(s): `7.0 Content Rights Intellectual Property and Technology/7.1 Film Television and News Rights/key-franchise-and-network-title-copyright-chain-index-august-2024.docx`, `7.0 Content Rights Intellectual Property and Technology/7.1 Film Television and News Rights/owned-content-rights-inventory-schedule-cross-reference-2024-08-22.xlsx`
- **Matched Keys:** `CL-014`, `CL-027`, `CL-033`, `CL-048`, `CL-052`
- **Chunk / Snippet:**
> Native record source | Title-file index, copyright registration extracts, chain ledger pages and FY2023 title revenue report
> Parties and Title-File Roles
> Party | Role in Title-File Records
> Coastline Cinemas, LLC | Copyright claimant of record for listed legacy titles
> Coastline Amusements Holdings, LLC | Copyright claimant of record for listed legacy titles
> Meridian IP Holdings, LLC | Library title-file custodian
> This packet covers title IDs CL-014, CL-027, CL-033, CL-048, CL-052, CL-061, CL-073 and CL-084.
> Meridian IP Holdings, LLC maintains title-level registrations, assignments, chain ledger entries, recordation references and associated ti ...

### 184. `C-068` (C28 · held-out) — unfunded primary commitment gap
- **Gold Answer:** the sponsor primary equity commitment gap at signing is $500 million.
- **Hops:** **2** — 2 hops (parent issue `C28` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/meridian-preliminary-transaction-valuation-tax-attribute-and-ownership.xlsx` (passage `33229`, chunk/part `97`); also matched in 8 other doc(s): `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/project-lighthouse-sponsor-ownership-change-sensitivity-summary-august.xlsx`, `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/agreement-and-plan-of-merger-meridian-media-group-inc-july-8-2024.docx`, `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/post-merger-pro-forma-capitalization-and-management-incentive-reserve-.xlsx` (+5 more)
- **Matched Keys:** `0.5 B`
- **Chunk / Snippet:**
> Scenario name: Sponsor commitment subtotal | Scenario Controls scenario name equals Signing Case: Lantern Ridge plus Northwind plus Al-Ruwad commitments | Signing Case: 1000000000 | Signing Case: 1000000000 | OK: OK | Scenario Controls: Sponsor Primary Inputs
> Scenario name: Parent / EFI-funded primary amount | Scenario Controls scenario name equals Signing Case: Leg C total primary equity injection less sponsor investor subtotal | Signing Case: 500000000 | Signing Case: 500000000 | OK: OK | Scenario Controls: Sponsor Primary Inputs
> Scenario name: Leg C total primary reconciliation | Scenario Controls scenario name equals Signing Case: Sponsor ...

### 185. `C-027` (C12 · held-out) — July 2024 flash OIBDA actual
- **Gold Answer:** July 2024 flash actual adjusted OIBDA was $132.0 million.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/finance-follow-up-july-5-board-case-and-july-flash-inputs.eml` (passage `69121`, chunk/part `1`); also matched in 4 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/ltm-june-30-2024-adjusted-oibda-and-transaction-expense-support.xlsx`, `4.0 Financial Reporting and Accounting/4.2 Management Accounts General Ledger and Segment Reporting/july-2024-flash-results-package.xlsx`, `4.0 Financial Reporting and Accounting/4.2 Management Accounts General Ledger and Segment Reporting/q2-2024-and-july-2024-segment-results-update.xlsx` (+1 more)
- **Matched Keys:** `0.132 B`
- **Chunk / Snippet:**
> - The July 5 board case remained the forecast case used for the transaction materials then in process.
> Q2 2024 adjusted OIBDA
> | Item | Amount |
> | --- | ---: |
> | Q2 2024 budgeted adjusted OIBDA | $650.0 million |
> | Q2 2024 actual adjusted OIBDA | $498.0 million |
> | Shortfall below budget | $152.0 million |
> Calculation: $650.0 million less $498.0 million = $152.0 million.
> July 2024 flash adjusted OIBDA
> | Item | Amount |
> | --- | ---: |
> | July 2024 budgeted adjusted OIBDA | $214.0 million |
> | July 2024 flash actual adjusted OIBDA | $132.0 million |
> | Shortfall below budget | $82.0 million |
> Calculation: $214.0 million less $132.0 million = $82.0 ...

### 186. `C-492` (C178 · held-out) — top talent consents absence
- **Gold Answer:** executed change-of-control consents, waivers, or amendments from Adrienne Fothergill, Marcus Ordway, and Priya Sundaram-Bell covering the Halcyon transaction are absent.
- **Hops:** **2** — 2 hops (parent issue `C178` needs 4 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/special-committee-preliminary-halcyon-indication-review-may-31-2024.pptx` (passage `70257`, chunk/part `8`); also matched in 1 other doc(s): `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/form-co-annex-c-supporting-documents-and-confidentiality-claims-index.docx`
- **Chunk / Snippet:**
> SEC: S-4 / proxy review and Class B vote disclosures
> DOJ Antitrust and FTC: HSR filing and antitrust review
> CFIUS: voluntary notice driven by Al-Ruwad participation
> EC DG Comp and CMA: relevant international merger control
> Ofcom, IFT and ACMA: local media and broadcast approvals
> Known Litigation and Dispute Diligence
> Vistari Studios PLC v. Meridian Pictures, Inc., Case No. 22-CV-08147, S.D.N.Y.
> Vistari alleges breach of 2016 international distribution / sublicensing agreement
> Vistari matter covers approximately 140 library titles
> Damages sought in Vistari matter: $200 million
> In re Local Broadcast Advertising Antitrust Litigation, MDL No. 308 ...

### 187. `C-022` (C10 · held-out) — Vistari-disputed title revenue
- **Gold Answer:** Meridian Pictures recognized $126.0 million of FY2023 and H1 2024 sublicensing revenue on Vistari-disputed library titles.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/meridian-pictures-revenue-ledger-vistari-schedule-a-titles-fy2023-h1-2.xlsx` (passage `96334`, chunk/part `3`); also matched in 1 other doc(s): `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/june-30-2024-meridian-pictures-library-sublicensing-reserve-and-deferr.xlsx`
- **Matched Keys:** `0.126 B`
- **Chunk / Snippet:**
> Court / Forum: FY2024 Q2 Revenue on Vistari Title Population | S.D.N.Y.: 20000000 | text: $#,##0.0,, million | 07 Damages Demand Reference: 04 Period Revenue Summary
> Court / Forum: Total FY2023 through H1 2024 Revenue on Vistari Title Population | S.D.N.Y.: 126000000 | text: $#,##0.0,, million | 07 Damages Demand Reference: 04 Period Revenue Summary
> Court / Forum: Reserve for Vistari-Disputed Title Sublicensing Revenue at June 30, 2024 | S.D.N.Y.: 0 | text: $#,##0.0,, million | 07 Damages Demand Reference: 06 Reserve and Deferred Revenue
> Court / Forum: Deferred Revenue for Vistari-Disputed Title Sublicensing Revenue at June 30, 2024 | S.D.N.Y ...

### 188. `C-250` (C94 · held-out) — Vancouver reserve demand
- **Gold Answer:** Vancouver Film Studios demanded a CAD 750,000 remediation reserve.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/vancouver-production-services-stage-3-drain-release-incident-and-remed.docx` (passage `54460`, chunk/part `9`) (+6 other passage(s) in same doc)
- **Matched Keys:** `0.75 M`
- **Chunk / Snippet:**
> Vancouver Film Studios Ltd., the Landlord, issued an August 6, 2024 letter titled Stage 3 Drain Release — Remediation Plan and Cost Reserve. The letter was addressed to Meridian Pictures, Inc. and concerned the Stage 3 loading bay floor drain release at the Premises. The Landlord Letter demanded that Tenant deliver a written remediation plan within ten business days, fund or provide security for a CAD 750,000 remediation reserve, and acknowledge Landlord’s reserved right to draw on the Security Deposit for all investigation, remediation and professional costs.
> The Lease security deposit is CAD 650,000. The landlord’s requested remediation res ...

### 189. `C-220` (C83 · practice) — Radius NOC absence
- **Gold Answer:** no Radius Developers no-objection certificate dated on or before May 9, 2024 or later written waiver of the 60-day pre-signing NOC requirement exists.
- **Hops:** **2** — 2 hops (parent issue `C83` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/international-and-canada-facilities-lease-and-workspace-abstract-matri.xlsx` (passage `48688`, chunk/part `5`); also matched in 1 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-material-lease-estoppel-certificate-tracker-august-.xlsx`
- **Matched Keys:** `2024-05-09`
- **Chunk / Snippet:**
> Facility ID (text): INT-IN-MUM-001 | Facility / Location (text): Mumbai Operations | Country (text): India | Instrument Type (text): Lease | Tenant or Licensee (text): StreamOne Media Services, LLC | Tenant Capacity / Branch (text): acting through its India operations branch | Landlord or Licensor (text): Radius Developers | Premises / Location (text): One BKC, G-Block, Bandra Kurla Complex, Mumbai 400051 | Premises Detail (text): StreamOne India Operations | Rentable Square Feet or Seats (number/text): 95000 | Annual Rent / Base Rent Amount (number/text): 420000000 | Rent Currency (text): INR | Security Deposit (number/text): 210000000 | Sec ...

### 190. `C-480` (C175 · practice) — PSU incremental shares
- **Gold Answer:** the full 5.7 million target PSU population adds another 5.7 million Class B-equivalent shares under the change-of-control formula.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-2014-equity-incentive-plan-psu-ledger-and-cic-settlement-extr.xlsx` (passage `71138`, chunk/part `70`); also matched in 4 other doc(s): `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-employee-equity-change-in-control-settlement-ledger-july-2024.xlsx`, `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-equity-award-dilution-and-psu-settlement-worksheet-june-30-20.xlsx`, `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-equity-award-overhang-summary-ledger-june-30-2024.xlsx` (+1 more)
- **Matched Keys:** `5,700`, `5,700`
- **Chunk / Snippet:**
> Model Line (text) | Target PSUs (number) | PSU Settlement Assumption (text) | CIC Vesting Multiple (percentage) | CIC Settlement Shares (number) | Incremental Shares Above Target (number) | Class B-Equivalent Share Value (currency) | Target Value at 100% (currency) | CIC Settlement Value at 200% (currency) | Incremental PSU Value (currency) | Formula Description (text)
> Total PSUs outstanding at target | 5700000 | 100% target | 100% | 5700000 | 0 | 15 | 85500000 | 85500000 | 0 | Target PSUs outstanding at target performance equal 5,700,000 shares.
> Total PSUs at 200% CIC vesting | 5700000 | 200% of Target PSUs for CIC settlement | 200% | 114000 ...

### 191. `C-037` (C16 · held-out) — DGA residual audit exposure
- **Gold Answer:** the DGA claimed residual underpayment is $12.6 million.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/dga-residuals-audit-notice-for-streaming-and-basic-cable-reuse.eml` (passage `55160`, chunk/part `2`); also matched in 7 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-guild-residual-settlement-assessment-letter-july-2024.docx`, `13.0 Litigation Claims and Legal Operations/13.3 Legal Holds Preservation and Records Management/legal-hold-notice-dga-residuals-audit.docx`, `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/debt-covenant-and-financing-obligation-support-june-30-2024.xlsx` (+4 more)
- **Matched Keys:** `12,600`
- **Chunk / Snippet:**
> DGA claims residual underpayments of $12,600,000 for the covered audit population. This amount relates to the residuals audit for streaming and basic-cable reuse during the audit period January 1, 2021 through December 31, 2023. The claimed amount is based on DGA’s audit review and is subject to further supplementation, correction and reconciliation as additional reporting and records are produced.
> DGA demands payment of the claimed residual underpayments, together with corrected reporting and supporting statements, no later than October 15, 2024. Payment should be accompanied by corrected residual statements and backup sufficient to reconcil ...

### 192. `C-252` (C95 · practice) — Mumbai environmental certificate expiration
- **Gold Answer:** the last environmental occupancy certificate for StreamOne's Mumbai premises expired on March 31, 2024.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/one-bkc-mumbai-operations-fire-life-safety-and-environmental-occupancy.docx` (passage `53576`, chunk/part `0`); also matched in 1 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/radius-developers-streamone-india-compliance-certificates-notice-july-.eml`
- **Matched Keys:** `2024-03-31`
- **Chunk / Snippet:**
> One BKC Mumbai Operations - Fire Life Safety and Environmental Occupancy Certificates FY2023-2024.
> Effective Date: April 1, 2023
> Certificate Packet Period: FY2023-2024; April 1, 2023 through March 31, 2024
> Subject
> Annual fire/life-safety and environmental occupancy certificate packet for the One BKC Mumbai operations premises.
> Facility / Premises Identification
> Facility / Premises: One BKC, G-Block, Bandra Kurla Complex, Mumbai 400051, India
> Tenant / Occupant: StreamOne Media Services, LLC, acting through its India operations branch
> Landlord: Radius Developers
> Covered Area: StreamOne India Operations — Floors 18-20, 95,000 square feet
> Certify ...

### 193. `C-318` (C119 · practice) — parental gate bypass
- **Gold Answer:** the Junior Jam Kids Hub parental gate can be bypassed by selecting I am a grown-up.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C119` needs 2 passages within 1 file)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/junior-jam-kids-hub-and-kaiju-legion-toy-drop-privacy-review.docx` (passage `8744`, chunk/part `5`); also matched in 1 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/junior-jam-kids-hub-event-instrumentation-specification-april-2024.txt`
- **Chunk / Snippet:**
> The completed review confirms that the approved product data fields for the Junior Jam Kids Hub are child profile nickname, birth month, birth year, household ID, device ID, viewing history, favorites, and voice-search transcript snippets. These fields support profile display, age-appropriate experience configuration, account linkage, parental controls, entitlement verification, playback, troubleshooting, search fulfillment, favorites, continue-watching, product support, and service operation.
> The parent gate consent flow text approved for this implementation is: “If parent gate appears, user may select ‘I am a grown-up’ to continue.” The use ...

### 194. `C-488` (C177 · practice) — Cavalry MFN constraint
- **Gold Answer:** Cavalry's affiliate-wide MFN automatically conforms retroactively to more favorable toy, collectible, or interactive-figure terms granted by Licensor or any Affiliate for comparable action/adventure franchises.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C177` needs 4 passages within 1 file)
- **Answering Doc:** `6.0 Commercial Contracts and Revenue Relationships/6.3 Consumer Products and Merchandising Licenses/master-toy-license-agreement-iron-vanguard-and-kaiju-legion-cavalry-to.docx` (passage `127441`, chunk/part `34`)
- **Chunk / Snippet:**
> As a separately stated commercial term, Licensee will make a marketing-fund contribution equal to 2.0% of Net Wholesale Sales of Licensed Products, capped at $4,000,000 per Contract Year. The contribution may be satisfied through Licensee’s documented spending or commitments for consumer marketing, retailer support, product launch programs, trade marketing, promotional displays, digital advertising, catalog placement, fan-event activation or other marketing activities for Licensed Products.
> The marketing-fund contribution is not a royalty and is not included in the calculation of Guaranteed Minimum Royalties unless the parties expressly agree ...

### 195. `C-329` (C123 · practice) — KMDN missing issues/programs list
- **Gold Answer:** KMDN-TV's Q2 2024 Issues/Programs List was not uploaded as of 2024-08-20.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C123` needs 2 passages within 1 file)
- **Answering Doc:** `9.0 Regulatory Filings and Government Inquiries/9.3 Broadcast Station Compliance/kmdn-tv-los-angeles-opif-upload-history-2024-ytd.xlsx` (passage `182762`, chunk/part `2`); also matched in 1 other doc(s): `9.0 Regulatory Filings and Government Inquiries/9.3 Broadcast Station Compliance/mbn-o-o-stations-2024-fcc-compliance-calendar-opif-and-public-file.xlsx`
- **Matched Keys:** `2024-08-20`
- **Chunk / Snippet:**
> Register ID (text): KMDN-OPIF-2024-001 | Station (text): KMDN-TV | Market (text): Los Angeles | FCC Facility ID (number): 35107 | Licensee (text): Meridian Broadcast Network, LLC | OPIF Category (text): Issues/Programs Lists | OPIF Document Type (text): Quarterly Issues/Programs List | Reporting Period (text): Q4 2023 | Due Date (date): 2024-01-10 | Upload Date (date): 2024-01-09 | OPIF Confirmation Number (text): FCC-OPIF-KMDN-2024-0001 | Uploader or Source System (text): MBN Regulatory Compliance | Status (text): Uploaded | Notes (text): Uploaded within 2024 YTD coverage period. | Days From Due Date (number/formula): -1 | Within Upload Cove ...

### 196. `C-200` (C76 · held-out) — Sydney landlord consent omission
- **Gold Answer:** Schedule 4.4 omits the Winten Property Group consent required by the Sydney lease foreign-investor condition.
- **Hops:** **2** — 2 hops (parent issue `C76` needs 5 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/lease-agreement-1-denison-street-sydney-headquarters-winten-property-g.docx` (passage `48799`, chunk/part `77`); also matched in 1 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-international-and-canada-facilities-landlord-consen.xlsx`
- **Chunk / Snippet:**
> 1.  The Special Conditions in this Clause 31 prevail over the general clauses to the extent of any inconsistency.
> 2.  The Premises are intended to be used as Meridian Media Australia Pty Ltd.’s Sydney headquarters.
> 3.  The parties confirm that the Premises comprise 68,000 rentable square feet at 1 Denison Street, North Sydney NSW 2060, Australia, subject to the measurement and description provisions of this Lease.
> 4.  The parties confirm that the Annual Rent is AUD 6,900,000.
> 5.  The parties confirm that the Lease expires on July 31, 2029 unless terminated earlier in accordance with this Lease or extended by written agreement signed by the pa ...

### 197. `C-298` (C112 · held-out) — CPRA open request
- **Gold Answer:** request ID CCPA-CA-240511-004 remained open as of 2024-08-21.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/streamone-california-privacy-request-queue-export-may-2024-intake.xlsx` (passage `12605`, chunk/part `12`); also matched in 1 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/streamone-california-privacy-request-workflow-and-verification-sop-apr.docx`
- **Matched Keys:** `2024-08-21`, `CCPA-CA-240511-004`
- **Chunk / Snippet:**
> Request ID (text): CCPA-CA-240511-004 | Pseudonymized Consumer Identifier (text): PSEUDO-CA-MAY-004 | Product (text): StreamOne | State (text): CA | Request Type (text): access | Receipt Date (date): 2024-05-11 | Intake Channel (text): StreamOne account privacy settings | Verification Method (text): government ID upload required | Verification Status (text): pending | Status (text): open | Status-as-of Date (date): 2024-08-21 | Notes (text): Government ID upload pending as of status-as-of date. | Initial Response Due Date (date/formula): 2024-06-25 | Extended Response Due Date (date/formula): 2024-08-09 | Elapsed Days (number/formula): 102 | ...

### 198. `C-154` (C61 · practice) — StreamOne international license amendment absence
- **Gold Answer:** no amendment expands the Meridian IP-to-StreamOne intercompany trademark and technology license beyond the United States and Canada.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.1 Entity Organization/meridian-group-intercompany-agreements-register-as-of-august-22-2024.xlsx` (passage `710`, chunk/part `8`) (+2 other passage(s) in same doc)
- **Chunk / Snippet:**
> MMG-IP-2020-001 | Meridian IP-to-StreamOne Intercompany Trademark and Technology License | Trademark and Technology License | 2020-01-01 | Meridian IP Holdings, LLC; StreamOne Media Services, LLC | Meridian IP Holdings, LLC — licensor; StreamOne Media Services, LLC — licensee | Royalty-bearing license; Section 2.1 grants StreamOne a non-exclusive, royalty-bearing license to use the StreamOne Marks and StreamOne Platform Technology solely in the United States and Canada. | StreamOne U.S. Trademark Registration No. 5,882,441; StreamOne Platform Technology | United States and Canada | Legal; Tax | 1.0 Corporate Organization and Governance/1.1 En ...

### 199. `C-020` (C9 · practice) — PrismStream MFN revenue reduction
- **Gold Answer:** the July 1, 2024 Cablecrest rate amendment reduces PrismStream's 2025 forecast revenue by $42.8 million unless waived.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.2 Management Accounts General Ledger and Segment Reporting/fy2025-fy2026-distributor-revenue-forecast-cablecrest-and-prismstream.xlsx` (passage `82096`, chunk/part `7`); also matched in 2 other doc(s): `4.0 Financial Reporting and Accounting/4.3 Adjusted OIBDA Forecasts and KPIs/prismstream-vmvpd-revenue-forecast-fy2025-fy2026.xlsx`, `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/prismstream-digital-2025-rate-card-and-mfn-billing-support.xlsx`
- **Matched Keys:** `42,800`, `2024-07-01`
- **Chunk / Snippet:**
> Sheet Name (text): Cablecrest_Rate_Amendment | Purpose (text): Cablecrest rate amendment impact schedule effective July 1, 2024. | Primary Data Type (text): Rate-impact calculation | Key Output / Tie-Out (text): Weighted net effective rate reduction versus prior Cablecrest rate card: 9.5%
> Sheet Name (text): PrismStream_Assumptions | Purpose (text): PrismStream agreement term, minimum guarantee and forecast notes. | Primary Data Type (text): Forecast assumptions | Key Output / Tie-Out (text): Agreement term October 1, 2023 through September 30, 2026; rates held flat
> Sheet Name (text): PrismStream_Min_Guarantee | Purpose (text): Monthly and per ...

### 200. `C-375` (C140 · held-out) — Palisade pre-group NOLs
- **Gold Answer:** Palisade federal NOLs at acquisition closing were $386,700,000.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/palisade-networks-acquisition-tax-attribute-memorandum.docx` (passage `46814`, chunk/part `5`); also matched in 1 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/federal-tax-attribute-and-ownership-change-analysis-support.xlsx`
- **Matched Keys:** `386,700`
- **Chunk / Snippet:**
> Palisade federal NOLs at acquisition closing were $386,700,000. This memorandum preserves, classifies and tracks acquired Palisade tax attributes for Meridian consolidated-return use.
> The $386,700,000 acquisition-date federal net operating loss balance consists of Palisade-origin federal NOLs generated before Palisade became a member of the Meridian consolidated federal income tax group. These NOLs are recorded by origin year, expiration category, deferred tax asset amount, SRLY classification, and Section 382 tracking reference. The federal gross deferred tax asset associated with the $386,700,000 NOL balance at a 21% federal tax rate is $81 ...

### 201. `C-231` (C87 · practice) — Mexico City estoppel absence
- **Gold Answer:** no current landlord estoppel certificate dated after July 8, 2024 exists for Torre Reforma Latino.
- **Hops:** **2** — 2 hops (parent issue `C87` needs 6 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-18-2024-special-meeting.docx` (passage `4101`, chunk/part `50`); also matched in 3 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-international-and-canada-facilities-landlord-consen.xlsx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-material-lease-estoppel-certificate-tracker-august-.xlsx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/real-property-consent-and-estoppel-deliverables-tracker.xlsx`
- **Matched Keys:** `2024-07-08`
- **Chunk / Snippet:**
> FURTHER RESOLVED, that the landlord estoppel certificate workstream under Section 6.15 and Schedule 6.15(a) includes 1290 Sixth Avenue, New York; 12100 Wilshire Blvd, Los Angeles; 2100 Riverside Parkway, Atlanta; 15 Great Marlborough Street, London; Torre Reforma Latino, Mexico City; 1 Denison Street, Sydney; One BKC, Mumbai; and 555 Brooksbank Avenue, North Vancouver; and
> FURTHER RESOLVED, that management is authorized to coordinate such requests with Halberstam Reed & Voss LLP, facilities leads, business-unit leads and counterparties, and to maintain copies of notices, consent requests, estoppel requests and responses in the transaction rec ...

### 202. `C-225` (C85 · practice) — Toronto holdover fee
- **Gold Answer:** the August 2024 WorkHaven holdover license fee invoice amount is CAD 323,400.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C85` needs 3 passages within 1 file)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/international-and-canada-facilities-lease-and-workspace-abstract-matri.xlsx` (passage `48709`, chunk/part `26`); also matched in 6 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-international-and-canada-facilities-landlord-consen.xlsx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/workhaven-canada-workspace-license-toronto-engineering-250-front-stree.docx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/workspace-license-agreement-250-front-street-west-toronto-engineering-.docx` (+3 more)
- **Matched Keys:** `323,400`
- **Chunk / Snippet:**
> Facility ID (text): CAN-ON-TOR-001 | Workspace Location (text): 250 Front Street West, Toronto, ON M5V 3G5 | Licensee (text): StreamOne Media Services, LLC | Licensor (text): WorkHaven Canada Inc. | Initial Term Start (date): 2023-01-01 | Initial Term End (date): 2024-07-31 | Dedicated Seats (number): 220 | Then-Current Monthly License Fee (number): 215600 | Currency (text): CAD | Holdover Multiplier (percent): 150% | Calculated Holdover Monthly Fee (number): 323400 | Invoice Period Start (date): 2024-08-01 | Invoice Period End (date): 2024-08-31 | Invoice Description (text): Holdover license fee for 220 dedicated seats | Invoice Amount (numb ...

### 203. `C-360` (C135 · practice) — California misallocated receipts
- **Gold Answer:** $214,700,000 of FY2023 platform-billed and gift-card receipts with California billing state were assigned to the unknown bucket rather than the California numerator.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C135` needs 2 passages within 1 file)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/state-apportionment-intercompany-royalty-and-transfer-pricing-support.xlsx` (passage `79631`, chunk/part `48`)
- **Matched Keys:** `214,700`
- **Chunk / Snippet:**
> Record Type (text): Product code assignment | Fiscal Year (number): 2023 | State / Billing State (text): All states | State Code (text): 99 | Product Codes (text): PROMO-CONVERT | Customer State Treatment (text): Promotional conversion receipts assigned to code 99 treatment | Numerator Treatment (text): Excluded from state numerator schedules | Support Statement (text): StreamOne state apportionment methodology workpaper
> Record Type (text): Platform-billed settlement export | Fiscal Year (number): 2023 | State / Billing State (text): California | State Code (text): CA | Product Codes (text): APP-SVOD; GIFT-SVOD; BUNDLE-PAL; PROMO-CONVERT | Re ...

### 204. `C-179` (C70 · held-out) — California RIF headcount
- **Gold Answer:** Project Horizon schedules 248 Los Angeles/Culver City terminations for September 30, 2024.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `8.0 Employment Labor and Benefits/8.5 Workforce Planning and WARN/project-horizon-phase-1-california-workforce-realignment-plan.docx` (passage `176048`, chunk/part `3`); also matched in 2 other doc(s): `8.0 Employment Labor and Benefits/8.5 Workforce Planning and WARN/project-horizon-selection-criteria-and-redeployment-appendix.docx`, `8.0 Employment Labor and Benefits/8.5 Workforce Planning and WARN/project-horizon-u-s-remote-workforce-appendix.docx`
- **Matched Keys:** `2024-09-30`
- **Chunk / Snippet:**
> The total Phase 1 California affected population is 248 roles. The Phase 1 separation date is September 30, 2024. Phase 1 is not contingent on Halcyon integration or closing. The planned September 30, 2024 separation date is a Meridian operating plan date and is not conditioned on completion of any Halcyon transaction activity.
> The affected population is organized into three role families at two California worksites:
> •  168 StreamOne Operations roles at 12100 Wilshire Blvd, Los Angeles, CA 90025.
> •  52 Localization QC roles at 12100 Wilshire Blvd, Los Angeles, CA 90025.
> •  28 Production Finance roles at 5555 Melrose Studios, Culver City, CA 9 ...

### 205. `C-234` (C87 · practice) — Vancouver estoppel absence
- **Gold Answer:** no current landlord estoppel certificate dated after July 8, 2024 exists for 555 Brooksbank Avenue.
- **Hops:** **2** — 2 hops (parent issue `C87` needs 6 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-18-2024-special-meeting.docx` (passage `4101`, chunk/part `50`); also matched in 2 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-international-and-canada-facilities-landlord-consen.xlsx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/real-property-consent-and-estoppel-deliverables-tracker.xlsx`
- **Matched Keys:** `2024-07-08`
- **Chunk / Snippet:**
> FURTHER RESOLVED, that the landlord estoppel certificate workstream under Section 6.15 and Schedule 6.15(a) includes 1290 Sixth Avenue, New York; 12100 Wilshire Blvd, Los Angeles; 2100 Riverside Parkway, Atlanta; 15 Great Marlborough Street, London; Torre Reforma Latino, Mexico City; 1 Denison Street, Sydney; One BKC, Mumbai; and 555 Brooksbank Avenue, North Vancouver; and
> FURTHER RESOLVED, that management is authorized to coordinate such requests with Halberstam Reed & Voss LLP, facilities leads, business-unit leads and counterparties, and to maintain copies of notices, consent requests, estoppel requests and responses in the transaction rec ...

### 206. `C-433` (C160 · held-out) — DOJ CID disclosure omission
- **Gold Answer:** Schedule 4.15 does not list Civil Investigative Demand No. 3024-ATL-117.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-broadcast-advertising-antitrust-assessment-letter-august-2024.docx` (passage `59293`, chunk/part `1`); also matched in 3 other doc(s): `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/doj-cid-intake-and-production-planning-local-broadcast-advertising.eml`, `9.0 Regulatory Filings and Government Inquiries/9.2 Regulatory Correspondence and Information Requests/doj-antitrust-cid-response-thread-local-broadcast-advertising-sales-pr.eml`, `9.0 Regulatory Filings and Government Inquiries/9.4 Antitrust and Competition Review/doj-antitrust-cid-3024-atl-117-data-collection-tracker.xlsx`
- **Matched Keys:** `ATL-117`
- **Chunk / Snippet:**
> HRV engagement reference | Engagement letter effective September 20, 2023
> MDL engagement scope | Antitrust pleadings, discovery, mediation support, advertiser class allegations, settlement evaluation and coordination with MBN broadcast operations personnel
> Related government inquiry | Civil Investigative Demand No. 3024-ATL-117, issued by the U.S. Department of Justice, Antitrust Division, captioned “Local Broadcast Advertising Sales Practices”
> DOJ CID issue date | July 26, 2024
> DOJ CID response deadline / return date | September 9, 2024
> Legal operations folder | 13.0 Litigation, Claims and Legal Operations/13.2 Government Inquiries and Settl ...

### 207. `C-100` (C39 · practice) — Trace earnout claim
- **Gold Answer:** the former Trace seller representative demanded a $38,000,000 earnout payment.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/trace-seller-representative-earnout-settlement-proposal-dated-march-22.docx` (passage `60232`, chunk/part `5`) (+5 other passage(s) in same doc)
- **Matched Keys:** `38 M`
- **Chunk / Snippet:**
> This proposal addresses the objection letter dated March 15, 2024 delivered by Trace Seller Representative LLC with respect to MCNG’s FY2023 Trace earnout calculation. MCNG understands that the Seller Representative objects to the Meridian corporate overhead allocation charged to Trace in the Reported Calculation and has demanded payment of the $38,000,000 FY2023 earnout payment, together with interest at 8% per annum from March 31, 2024.
> MCNG disputes the Seller Representative’s objection and maintains its ordinary-course position with respect to the calculation submitted under the Trace Acquisition Agreement. At the same time, MCNG is prepa ...

### 208. `C-201` (C76 · held-out) — Mumbai NOC omission
- **Gold Answer:** Schedule 4.4 omits the Radius Developers pre-signing no-objection certificate requirement for the Mumbai lease.
- **Hops:** **2** — 2 hops (parent issue `C76` needs 5 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/international-and-canada-facilities-lease-and-workspace-abstract-matri.xlsx` (passage `48688`, chunk/part `5`); also matched in 2 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/lease-agreement-one-bkc-mumbai-india-operations-radius-developers.docx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-material-lease-estoppel-certificate-tracker-august-.xlsx`
- **Chunk / Snippet:**
> Facility ID (text): INT-IN-MUM-001 | Facility / Location (text): Mumbai Operations | Country (text): India | Instrument Type (text): Lease | Tenant or Licensee (text): StreamOne Media Services, LLC | Tenant Capacity / Branch (text): acting through its India operations branch | Landlord or Licensor (text): Radius Developers | Premises / Location (text): One BKC, G-Block, Bandra Kurla Complex, Mumbai 400051 | Premises Detail (text): StreamOne India Operations | Rentable Square Feet or Seats (number/text): 95000 | Annual Rent / Base Rent Amount (number/text): 420000000 | Rent Currency (text): INR | Security Deposit (number/text): 210000000 | Sec ...

### 209. `C-214` (C81 · practice) — Winten consent absence
- **Gold Answer:** no executed landlord consent or waiver from Winten Property Group exists for the Halcyon/Meridian transaction.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C81` needs 2 passages within 1 file)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/international-and-canada-facilities-lease-and-workspace-abstract-matri.xlsx` (passage `48686`, chunk/part `3`); also matched in 2 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-material-lease-estoppel-certificate-tracker-august-.xlsx`, `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/winten-property-group-consent-request-correspondence-1-denison-street-.eml`
- **Chunk / Snippet:**
> Facility ID (text): INT-AU-SYD-001 | Facility / Location (text): Sydney HQ | Country (text): Australia | Instrument Type (text): Lease | Tenant or Licensee (text): Meridian Media Australia Pty Ltd. | Landlord or Licensor (text): Winten Property Group | Premises / Location (text): 1 Denison Street, North Sydney NSW 2060 | Premises Detail (text): Sydney headquarters | Rentable Square Feet or Seats (number/text): 68000 | Annual Rent / Base Rent Amount (number/text): 6900000 | Rent Currency (text): AUD | Initial Term Start (date): 2019-08-01 | Term Expiry / Expiration (date): 2029-07-31 | Primary Assignment / Transfer Clause Reference (text): Cla ...

### 210. `C-121` (C47 · practice) — retained rights legal conclusion
- **Gold Answer:** Meridian does not own all exploitation rights under the Fothergill, Ordway, and Sundaram-Bell overall deals.
- **Hops:** **2** — 2 hops (parent issue `C47` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/special-committee-authority-and-process-materials-june-24-2024.pptx` (passage `70229`, chunk/part `10`); also matched in 7 other doc(s): `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/special-committee-preliminary-halcyon-indication-review-may-31-2024.pptx`, `4.0 Financial Reporting and Accounting/4.3 Adjusted OIBDA Forecasts and KPIs/project-lighthouse-management-deal-presentation-performance-and-kpi-ov.pptx`, `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/talent-overall-deals-ap-aging-august-15-2024.xlsx` (+4 more)
- **Chunk / Snippet:**
> Vistari matter pending in S.D.N.Y.
> Alleges breach of 2016 distribution / sublicensing agreement for approximately 140 titles
> Damages sought in Vistari matter: $200 million
> In re Local Broadcast Advertising Antitrust Litigation, MDL No. 3081
> Disclosed estimated exposure: $75 million to $220 million
> Insurance recovery for broadcast advertising antitrust litigation is uncertain
> Diligence Workstream: Talent, Labor and Retention
> Meridian headcount: approximately 19,400 employees as of June 30, 2024
> Guild counterparties include WGA, SAG-AFTRA and DGA
> Top 12 overall deals: $1.42 billion committed spend
> Key talent includes Adrienne Fothergill, Marcus ...

### 211. `C-191` (C73 · practice) — News leadership retention recommendation
- **Gold Answer:** addressing Vanessa Ortiz and Alan McPhee retention before closing or before FCC approval.
- **Hops:** **2** — 2 hops (parent issue `C73` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-august-18-2024-risk-management-meeting.docx` (passage `3540`, chunk/part `28`); also matched in 2 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-barrow-demand-and-fcc-inquiry-assessment-letter-august-2024.docx`, `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/company-cash-retention-pool-schedule-and-accounting-support-signing-ca.xlsx`
- **Chunk / Snippet:**
> The Board discussed the importance of maintaining ordinary News Division standards processes while regulatory workstreams continue. The directors stated that they expected management to preserve clear lines of communication among MBN leadership, News Division leadership, counsel and the Board regarding any proposed editorial framework. The Board asked management to keep the Board informed regarding any proposed editorial framework, ombudsperson role or pre-airing review protocol discussed in connection with FCC approval.
> 8. MBN News Division and *On Point Sunday* Update
> 8.1 Background of June 30, 2024 Broadcast
> Gregory Halstead, Vanessa Ortiz ...

### 212. `C-144` (C57 · practice) — Palisade+ international trademark gaps
- **Gold Answer:** Palisade+ has no local trademark applications or registrations in the United Kingdom, Mexico, and Australia.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-written-consent-2021-annual-budget-and-officer-authoriz.docx` (passage `5260`, chunk/part `20`); also matched in 2 other doc(s): `7.0 Content Rights Intellectual Property and Technology/7.3 Trademarks and Brand Control/meridian-ip-international-trademark-docket-franchise-title-marks-q2-20.xlsx`, `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/project-lighthouse-cfius-voluntary-notice.docx`
- **Chunk / Snippet:**
> RESOLVED, that the Authorized Officers are authorized to prepare, execute and file, or cause to be prepared, executed and filed, all ordinary-course reports, notices, certificates, applications, registrations and other submissions required or advisable in connection with the Company’s business and the implementation of the 2021 Annual Budget.
> RESOLVED FURTHER, that the authority granted herein includes ordinary-course filings, certifications, notices and submissions relating to SEC reporting and securities-law compliance, NASDAQ compliance for the Company’s Class B ticker MMGB, Federal Communications Commission filings and station-related ord ...

### 213. `C-396` (C147 · practice) — Pennsylvania tax exposure
- **Gold Answer:** the Pennsylvania streaming sales-tax non-collection implies approximately $30.2 million of principal state sales-tax exposure before interest and penalties.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `11.0 Tax/11.1 Tax Returns and Filing Footprint/pennsylvania-sales-and-use-tax-returns-and-streaming-product-workpaper.docx` (passage `29315`, chunk/part `40`) (+1 other passage(s) in same doc)
- **Matched Keys:** `30,200`
- **Chunk / Snippet:**
> The workpaper does not compute interest, additions to tax, penalties, or other charges. The computation is presented as a principal-only calculation based on the Pennsylvania StreamOne subscription receipt totals for the covered periods and a 6.0% Pennsylvania sales tax rate.
> 10.2 Exposure Computation Table
> Period | Pennsylvania StreamOne Subscription Receipts | Sales Tax Rate Used in Workpaper | Principal Pennsylvania Sales-Tax Exposure Before Interest and Penalties
> 2021 | $118,400,000 | 6.0% | $7,104,000
> 2022 | $136,900,000 | 6.0% | $8,214,000
> 2023 | $159,800,000 | 6.0% | $9,588,000
> January 1, 2024 through June 30, 2024 | $88,600,000 | 6.0% ...

### 214. `C-004` (C1 · practice) — no accrued success fees
- **Gold Answer:** the June 30, 2024 trial balance recorded $0.0 million of accrued Blackthorne success fee.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/advisor-fee-add-back-q-a-blackthorne-and-ironford-success-fees.eml` (passage `68136`, chunk/part `1`); also matched in 5 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/ltm-june-30-2024-adjusted-oibda-and-transaction-expense-support.xlsx`, `4.0 Financial Reporting and Accounting/4.2 Management Accounts General Ledger and Segment Reporting/ltm-june-30-2024-adjusted-oibda-bridge-and-transaction-cost-addbacks.xlsx`, `4.0 Financial Reporting and Accounting/4.2 Management Accounts General Ledger and Segment Reporting/meridian-media-group-consolidated-trial-balance-june-30-2024-close.xlsx` (+2 more)
- **Matched Keys:** `0`, `2024-06-30`
- **Chunk / Snippet:**
> Engagement letter references:
> For Blackthorne Cross & Co., the Blackthorne engagement letter dated April 26, 2024 identifies the relevant fee as the $22.0 million Success Fee and provides that “The Success Fee shall be earned and payable only upon consummation of the Transaction.”
> For Ironford Advisors LLC, the Ironford engagement letter dated June 3, 2024 identifies the relevant fee as the $5.5 million Transaction Fee and provides that “The Transaction Fee is contingent upon and payable at the closing of a Change of Control Transaction.”
> June 30 trial balance tie-out:
> The June 30, 2024 trial balance shows accrued Blackthorne success fee of $ ...

### 215. `C-091` (C36 · held-out) — Palisade phantom units omitted
- **Gold Answer:** Schedule 4.5(a) does not list Palisade phantom appreciation units.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/agreement-and-plan-of-merger-meridian-media-group-inc-july-8-2024.docx` (passage `64868`, chunk/part `75`); also matched in 5 other doc(s): `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/meridian-media-group-disclosure-schedules-to-agreement-and-plan-of-mer.docx`, `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/schedule-4-5-a-company-capitalization-and-equity-award-overhang.xlsx`, `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/palisade-phantom-appreciation-unit-plan-and-unit-schedule.docx` (+2 more)
- **Chunk / Snippet:**
> All issued and outstanding shares of Company common stock have been duly authorized and validly issued and are fully paid and nonassessable. Except as set forth on Schedule 4.5(a), there are no outstanding shares of capital stock or other equity interests of the Company, and there are no outstanding securities, options, warrants, restricted stock units, performance stock units, deferred stock units, rights, commitments, agreements or arrangements obligating the Company to issue, deliver, sell, repurchase or redeem any shares of capital stock or other equity interests of the Company.
> Schedule 4.5(a) lists RSUs, PSUs, options, deferred stock un ...

### 216. `C-084` (C33 · practice) — unpriced equity pool value
- **Gold Answer:** the separate management equity reserve implies $876 million of stated value at $15.00 per share.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-written-consent-transaction-implementation-resolutions.docx` (passage `5864`, chunk/part `12`); also matched in 2 other doc(s): `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/management-incentive-plan-reserve-q-a-cash-retention-and-class-b-share.eml`, `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/combined-company-pro-forma-capitalization-and-ownership-worksheet-sign.xlsx`
- **Matched Keys:** `0.876 B`
- **Chunk / Snippet:**
> WHEREAS, the proposed Management Incentive Plan Reserve consists of 58,400,000 shares of Class B Common Stock reserved for issuance under the 2024 Management Incentive Plan;
> WHEREAS, at the stated Class B value of $15.00 per share used in the transaction schedules, the Management Incentive Plan Reserve has an implied value of $876,000,000;
> WHEREAS, the Board desires to authorize the reservation of 58,400,000 shares of Class B Common Stock for issuance under the 2024 Management Incentive Plan and to authorize officers and other authorized representatives of Meridian to implement the related capitalization, equity administration, employee commu ...

### 217. `C-478` (C174 · held-out) — payroll-tax omission
- **Gold Answer:** the debt-like item for employer payroll taxes on accelerated equity awards is $0.0 million.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C174` needs 4 passages within 1 file)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/employee-equity-award-treatment-and-change-in-control-settlement-model.xlsx` (passage `65166`, chunk/part `3`); also matched in 7 other doc(s): `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-employee-equity-change-in-control-settlement-ledger-july-2024.xlsx`, `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-equity-award-employer-payroll-tax-model-closing-case.xlsx`, `3.0 Capitalization Securities and Equity Awards/3.2 Equity Award Forms and Key Grants/2014-equity-incentive-plan-executive-rsu-award-form-and-change-in-cont.docx` (+4 more)
- **Matched Keys:** `0`
- **Chunk / Snippet:**
> Input ID (text): INPUT-008 | Input Category (text): Debt-like item | Input Description (text): Debt-like item amount for employer payroll taxes on accelerated equity awards | Value (number): 0 | Unit / Format (text): USD | Source / Reference (text): Consideration and debt-like item schedule
> Input ID (text): INPUT-009 | Input Category (text): Retention pool | Input Description (text): Cash retention pool line item | Value (number): 85000000 | Unit / Format (text): USD | Source / Reference (text): Merger Agreement Section 6.12
> Input ID (text): INPUT-010 | Input Category (text): RSU transaction expense | Input Description (text): Accelerated equ ...

### 218. `C-208` (C78 · held-out) — Halcyon guaranty condition
- **Gold Answer:** Douglas Emmett requires an unconditional guaranty from Halcyon Pictures Holdings, LLC as a condition to consent.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-domestic-facilities-landlord-consent-and-estoppel-t.xlsx` (passage `50362`, chunk/part `16`); also matched in 4 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-material-lease-estoppel-certificate-tracker-august-.xlsx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/u-s-material-facilities-lease-abstract-matrix.xlsx`, `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/douglas-emmett-estoppel-and-consent-conditions-12100-wilshire-august-2.eml` (+1 more)
- **Chunk / Snippet:**
> Log ID (text): LOG-006 | Tracker ID (text): DOM-002 | Facility Name (text): StreamOne Los Angeles | Tenant Entity (text): StreamOne Media Services, LLC | Landlord (text): Douglas Emmett Inc. | Deliverable / Condition Type (text): Consent condition | Clause or Source Reference (text): Douglas Emmett consent response | Amount (currency/text): Unconditional Halcyon Pictures Holdings, LLC guaranty | Request / Received Date (date/text): 2024-08-07 | Status (text): Open consent condition | Responsible Owner (text): Meridian Real Estate Legal | Target Completion Date (date/text): 2024-08-29 | Next Action (text): Coordinate Halcyon Pictures Holdings, ...

### 219. `C-273` (C103 · practice) — Vistari shortfall
- **Gold Answer:** Vistari's unrecouped Minimum Guarantee Shortfall was $62,500,000 as of Q2 2024.
- **Hops:** **2** — 2 hops (parent issue `C103` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/vistari-matter-recoupment-cap-and-damages-summary-q2-2024.xlsx` (passage `57791`, chunk/part `12`); also matched in 3 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-vistari-litigation-exposure-assessment-august-2024.docx`, `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/vistari-studios-library-rights-settlement-discussion-term-sheet-dated-.docx`, `7.0 Content Rights Intellectual Property and Technology/7.2 Franchise Co-Financing and Participations/vistari-2016-distribution-agreement-q2-2024-participation-and-recoupme.xlsx`
- **Matched Keys:** `62,500`
- **Chunk / Snippet:**
> Line No. (number): 3 | Matter (text): Vistari Studios PLC v. Meridian Pictures, Inc., Case No. 22-CV-08147 (S.D.N.Y.) | Agreement (text): Vistari Studios International Distribution and Sublicensing Agreement | Agreement Date (date): 2016-09-30 | Period End (date): 2024-06-30 | Recoupment Line Item (text): Unrecouped Minimum Guarantee Shortfall | Amount (currency): 62500000 | Formula / Source (text): Line 1 minus Line 2 | Related Section (text): Section 15.7(c)
> Line No. (number): 4 | Matter (text): Vistari Studios PLC v. Meridian Pictures, Inc., Case No. 22-CV-08147 (S.D.N.Y.) | Agreement (text): Vistari Studios International Distribution and ...

### 220. `C-411` (C152 · held-out) — contract-research QRE overstatement
- **Gold Answer:** the R&D credit studies overstate QREs by $30.1 million from including 100% of third-party development costs.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/meridian-media-group-federal-r-d-credit-study-tax-year-2021.docx` (passage `41142`, chunk/part `38`); also matched in 2 other doc(s): `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/meridian-media-group-federal-r-d-credit-study-tax-year-2022.docx`, `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/state-apportionment-intercompany-royalty-and-transfer-pricing-support.xlsx`
- **Matched Keys:** `30,100`, `100 percent`
- **Chunk / Snippet:**
> Contract-research QREs were identified by reviewing third-party research and development services performed for Meridian’s included operating companies. Costs were identified through AP extracts, invoice review, procurement support, project approvals, technical project descriptions, and study workpapers. Project mapping was performed to the qualified projects included in this study.
> The study reviewed:
> •  Purchase orders.
> •  Statements of work.
> •  Invoice descriptions.
> •  Project approvals.
> •  Delivery-package requirements.
> •  Technical project descriptions.
> •  Acceptance and payment records.
> •  AP voucher extracts and payment records.
> •  Pro ...

### 221. `C-007` (C2 · held-out) — close-vesting retention tranche debt-like
- **Gold Answer:** the close-vesting portion of the retention pool is $42.5 million.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/board-approval-transaction-expense-summary-july-2024-signing-case.xlsx` (passage `100709`, chunk/part `22`); also matched in 4 other doc(s): `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/company-cash-retention-pool-payroll-funding-tracker-august-2024-update.xlsx`, `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/company-cash-retention-pool-schedule-and-accounting-support-signing-ca.xlsx`, `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/june-30-2024-payroll-and-retention-accrual-detail.xlsx` (+1 more)
- **Matched Keys:** `42,500`
- **Chunk / Snippet:**
> Retention Line ID (text): RET-001 | Program / Component (text): Company Cash Retention Pool | Amount (currency): 85000000 | Covered Population (text/number): Approximately 230 key employees | Vesting at Closing (percentage): 50.00% | Closing Date Tranche (formula/currency): 42500000 | Vesting at First Anniversary (percentage): 50.00% | First-Anniversary Tranche (formula/currency): 42500000 | Payment Administration (text): Company payroll or Surviving Corporation payroll after Closing | Source Reference (text): Merger Agreement Section 6.12 — Company Cash Retention Pool | Footnote ID (text): FN-001
> Retention Line ID (text): RET-TOTAL | Program ...

### 222. `C-326` (C122 · held-out) — Al-Ruwad FCC license veto
- **Gold Answer:** Al-Ruwad consent is required to sell, transfer, surrender, or materially modify any FCC broadcast license or broadcast station asset.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/al-ruwad-strategic-holdings-spc-governance-side-letter.docx` (passage `65018`, chunk/part `52`); also matched in 2 other doc(s): `2.0 Transaction Documents and Signing Records/2.2 Signing Ancillaries Funding and Support Agreements/project-lighthouse-al-ruwad-governance-and-information-rights-side-let.docx`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/fcc-governance-rights-q-a-al-ruwad-side-letter.eml`
- **Chunk / Snippet:**
> The $500,000,000 threshold shall be measured on a consolidated annual budget basis. The calculation includes MBN and Company Group broadcast capital expenditures reflected in the proposed annual consolidated budget. The calculation excludes ordinary-course programming expense, content amortization and routine maintenance below capitalization thresholds unless capitalized under the Company’s accounting policy.
> The Company shall identify the amount of broadcast capital expenditures in any annual consolidated budget package delivered to Al-Ruwad under Section 6.3. If the proposed budget exceeds the threshold in this Section 7.1, the Company shal ...

### 223. `C-226` (C85 · practice) — Toronto renewal absence
- **Gold Answer:** no executed renewal, extension agreement, or replacement workspace agreement exists for the Toronto engineering workspace.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C85` needs 3 passages within 1 file)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/workspace-license-agreement-250-front-street-west-toronto-engineering-.docx` (passage `50823`, chunk/part `30`) (+1 other passage(s) in same doc)
- **Chunk / Snippet:**
> Before and during move-in, Licensee shall provide personnel lists, access-card requests, emergency contact information, insurance certificates, billing contact details, IT onboarding information, and any other information reasonably requested by WorkHaven for access control, service delivery, emergency response, invoicing, and Building operations. Initial onboarding may include workspace orientation, IT setup, building access procedures, visitor procedures, emergency procedures, and review of WorkHaven Standards.
> 4.4 Renewal
> There is no automatic renewal of this Agreement. Any renewal, extension, expansion, contraction, or continuation beyond ...

### 224. `C-404` (C150 · held-out) — streaming indirect-tax reserve
- **Gold Answer:** the FY2023 booked reserve for streaming subscription indirect tax was $8,000,000.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/fy2023-fin-48-uncertain-tax-positions-rollforward.xlsx` (passage `31383`, chunk/part `4`); also matched in 2 other doc(s): `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/fy2023-streaming-indirect-tax-utp-reserve-support.xlsx`, `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/fy2023-tax-provision-and-indirect-tax-utp-support.xlsx`
- **Matched Keys:** `8 M`
- **Chunk / Snippet:**
> Check ID (text): UTP-CHECK-001 | Check name (text): Ending FIN 48 reserve equals ASC 740 tie-out | Workbook formula (formula text): =SUMIF('03_Master_Rollforward'!B:B,"Issue",'03_Master_Rollforward'!N:N) | Expected amount (USD): 55050000 | Calculated amount (USD): 55050000 | Variance (USD): 0 | Status (text): OK
> Check ID (text): UTP-CHECK-002 | Check name (text): Streaming subscription indirect tax category equals booked reserve | Workbook formula (formula text): =SUMIFS('03_Master_Rollforward'!N:N,'03_Master_Rollforward'!B:B,"Issue",'03_Master_Rollforward'!C:C,"Streaming subscription indirect tax") | Expected amount (USD): 8000000 | Calculat ...

### 225. `C-290` (C109 · practice) — omitted commercial consents
- **Gold Answer:** Schedule 4.04(b) omits Northgate, Summit, Cavalry, Vistari, Adrienne Fothergill, Marcus Ordway, and Priya Sundaram-Bell consent or termination rights.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/agreement-and-plan-of-merger-meridian-media-group-inc-july-8-2024.docx` (passage `64866`, chunk/part `73`); also matched in 2 other doc(s): `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/meridian-media-group-disclosure-schedules-to-agreement-and-plan-of-mer.docx`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/post-signing-board-process-and-regulatory-readiness-update-august-18-2.pptx`
- **Chunk / Snippet:**
> Schedule 4.04(b) lists third-party consents required under specified commercial contracts in connection with the transactions contemplated by this Agreement. Such listed consents are: Cablecrest Communications, Inc. — consent under Section 14.2 of Master Retransmission and Carriage Agreement; and Skyband Satellite Systems, LLC — waiver under Section 13.8 of DBS Carriage Agreement.
> Schedule 4.04(b) does not list Northgate Broadcasting Group, Inc.; Summit Broadcast Holdings, Inc.; Cavalry Toys & Consumer Products, Inc.; Vistari Studios PLC; Adrienne Fothergill; Marcus Ordway; or Priya Sundaram-Bell.
> The Company shall use the efforts required by ...

### 226. `C-059` (C25 · practice) — Coastline non-managing unit approval threshold
- **Gold Answer:** Coastline LLC Agreement Section 6.7(b) required approval of holders of at least 66 2/3% of Non-Managing Units for dispositions above $500,000,000.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C25` needs 3 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.1 Entity Organization/coastline-amusements-holdings-llc-amended-and-restated-limited-liabili.docx` (passage `73`, chunk/part `57`); also matched in 2 other doc(s): `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/coastline-amusements-holdings-managing-member-written-consent-approvin.docx`, `2.0 Transaction Documents and Signing Records/2.2 Signing Ancillaries Funding and Support Agreements/coastline-amusements-managing-member-transaction-approval-consent-pack.docx`
- **Matched Keys:** `3 percent`, `0.5 B`
- **Chunk / Snippet:**
> 8.  disposition of Company assets or equity interests above the threshold set forth in Section 6.7(b); and
> 9.  any transaction or amendment that would alter the 52.0% Managing Member Units and 48.0% Non-Managing Units economics except as approved under this Agreement.
> Unless a specific approval threshold is stated in this Agreement, a reserved matter shall require approval of the Managing Member and the approval of any class of Units materially and adversely affected by such action.
> Section 6.7(b) — Major Disposition Approval
> The Company shall not sell, transfer or otherwise dispose of assets or equity interests having an aggregate value in e ...

### 227. `C-031` (C14 · held-out) — excluded deferred subscriber revenue
- **Gold Answer:** $487 million of current deferred subscriber revenue is excluded from the Merger Agreement NWC and indebtedness definitions.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/target-net-working-capital-definition-and-closing-adjustment-schedule.xlsx` (passage `66288`, chunk/part `4`); also matched in 2 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/net-working-capital-and-balance-sheet-detail-support-june-30-2024.xlsx`, `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/june-2024-deferred-subscriber-revenue-and-distributor-credit-liability.xlsx`
- **Matched Keys:** `0.487 B`
- **Chunk / Snippet:**
> Indebtedness treatment — deferred revenue | Indebtedness does not include deferred revenue. | 487000000 | 0 | 0 | Section 1.1; Schedule 1.1
> Indebtedness treatment — distributor rebates and true-ups | Indebtedness does not include accrued distributor rebates, service credits and carriage-fee true-ups. | 132000000 | 0 | 0 | Section 1.1; Schedule 1.1
> Related-party receivables | Related-party receivables are included in current assets for target NWC unless specifically excluded. | 1 | Section 1.1; Schedule 1.1
> Coastline Cinemas, LLC receivable | The NWC schedule contains no specific exclusion for the Coastline Cinemas, LLC receivable. | 63200000 ...

### 228. `C-051` (C22 · held-out) — unaired makegood revenue
- **Gold Answer:** MBN recognized $74.3 million of FY2023 advertising revenue for unaired makegood inventory.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/distributor-revenue-concentration-and-advertising-revenue-support.xlsx` (passage `77355`, chunk/part `4`); also matched in 4 other doc(s): `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/fy2023-mbn-advertising-makegood-deferred-revenue-detail.xlsx`, `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/mbn-national-advertising-revenue-gl-extract-fy2023.xlsx`, `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/december-31-2023-mbn-advertising-makegood-deferred-revenue-support.xlsx` (+1 more)
- **Matched Keys:** `74,300`
- **Chunk / Snippet:**
> Index No. (number): 18 | Field (text): Distributor A/R Aging tab | Value (text): Disputed A/R $198.0mm; calculated policy reserve $132.0mm | Source / Reference (text): Distributor A/R aging extract | Effective or As-Of Date (date/text): 2024-06-30
> Index No. (number): 19 | Field (text): Allowance Rollforward tab | Value (text): Ending allowance for doubtful distributor accounts $31.0mm | Source / Reference (text): General ledger allowance roll-forward | Effective or As-Of Date (date/text): 2024-06-30
> Index No. (number): 20 | Field (text): MBN Advertising Traffic Log tab | Value (text): Unaired impressions 1,930,000,000; revenue equivalent $74. ...

### 229. `C-343` (C128 · held-out) — sanctions KYC legal conclusion
- **Gold Answer:** Meridian's sanctions/KYC file for Al-Ruwad is incomplete because it lacks UBO and controlling-person sanctions screening.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.4 Sanctions Export Controls and KYC/al-ruwad-strategic-holdings-spc-ownership-and-controlling-person-certi.xlsx` (passage `23255`, chunk/part `13`); also matched in 1 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.4 Sanctions Export Controls and KYC/project-lighthouse-sponsor-kyc-memorandum-al-ruwad-strategic-holdings-.docx`
- **Chunk / Snippet:**
> Worksheet Date (date): 2024-07-03 | Field Name (text): UBO Chain | Field Value (text): Not performed; reliance on sponsor certificate pending receipt of full ownership chart. | Associated Investor (text): Al-Ruwad Strategic Holdings SPC | Reliance Context (text): Project Lighthouse sponsor KYC | Source Sheet (text): KYC_Screening_Jul03
> Worksheet Date (date): 2024-07-03 | Field Name (text): Government-affiliated owners | Field Value (text): No separate screening completed as of memo date. | Associated Investor (text): Al-Ruwad Strategic Holdings SPC | Reliance Context (text): Project Lighthouse sponsor KYC | Source Sheet (text): KYC_Screening_ ...

### 230. `C-126` (C50 · held-out) — UK JV limited rights
- **Gold Answer:** Meridian UK's exclusive exploitation rights under the content-JV documents are limited to United Kingdom and Ireland free-to-air broadcast, pay television, and StreamOne UK/Ireland subscription streaming.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-uk-board-minutes-content-jv-commissioning-slate-approval.docx` (passage `6789`, chunk/part `1`); also matched in 13 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.3 Product Marketing and Consumer Compliance/meridian-uk-autumn-originals-campaign-creative-approval.docx`, `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/meridian-media-uk-ltd-2024-uk-certificate-of-residence-and-us-treaty-f.docx`, `4.0 Financial Reporting and Accounting/4.3 Adjusted OIBDA Forecasts and KPIs/acquired-and-licensed-content-cost-capitalization-policy-streamone-and.docx` (+10 more)
- **Chunk / Snippet:**
> Meridian Media UK Ltd., a private company limited by shares incorporated in England and Wales with Companies House No. 07214498 and with its principal office at 15 Great Marlborough Street, London W1F 7HL, United Kingdom, is an international operating subsidiary within the Meridian Media Group, Inc. group. For purposes of these minutes, Meridian Media UK Ltd. is referred to as Meridian UK or the Company.
> Meridian UK operates as Meridian’s United Kingdom broadcast and content-joint-venture business. In the ordinary course of its business, Meridian UK develops, commissions, acquires and exploits audiovisual content and related format rights for ...

### 231. `C-314` (C117 · practice) — StartNext DPIA legal conclusion
- **Gold Answer:** StreamOne launched StartNext for UK/EU users including kids profiles without a required DPIA.
- **Hops:** **2** — 2 hops (parent issue `C117` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.3 Product Marketing and Consumer Compliance/streamone-startnext-personalized-recommendations-launch-approval-memo.docx` (passage `22851`, chunk/part `35`)
- **Chunk / Snippet:**
> Assessment name | StartNext personalized next-title recommendation and churn-save prompt ranking | Privacy Legal / Product | Recorded
> Product review ID | S1-STARTNEXT-LAUNCH-2024-0613 | StreamOne Product | Recorded
> DPIA / privacy review reference | S1-DPIA-STARTNEXT-2024-0613 | Privacy Legal | Recorded
> Controller / platform operator | StreamOne Media Services, LLC | StreamOne Media Services, LLC | Recorded
> Parent privacy governance owner | Meridian Media Group, Inc. | Meridian Media Group, Inc. | Recorded
> Jurisdictions reviewed | United States; United Kingdom; European Union; Canada; Australia | Privacy Legal / Parent compliance | Recorded
> Da ...

### 232. `C-377` (C141 · practice) — federal credit carryforwards
- **Gold Answer:** Meridian had $148.6 million of federal general business and foreign tax credit carryforwards.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C141` needs 2 passages within 1 file)
- **Answering Doc:** `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/federal-credit-carryforward-and-section-383-cash-tax-model-signing-cas.xlsx` (passage `30002`, chunk/part `9`); also matched in 4 other doc(s): `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/fy2023-federal-credit-carryforward-schedule-consolidated-group.xlsx`, `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/fy2023-tax-attribute-dta-and-tax-basis-support-schedule.xlsx`, `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/project-lighthouse-post-closing-cash-tax-forecast-fy2025-fy2029-signin.xlsx` (+1 more)
- **Matched Keys:** `148,600`
- **Chunk / Snippet:**
> Credit Category Code (text): FED-FTC | Credit Category Name (text): Federal foreign tax credit carryforward | Credit Type (text): Foreign tax credit | As-Of Date (date): 2023-12-31 | Carryforward Balance (currency): 31200000 | Federal Group Parent (text): Meridian Media Group, Inc. | Source / Tie-Out Reference (text): FY2023 federal credit attribute support
> Credit Category Code (text): FED-QPMT | Credit Category Name (text): Federal qualified production / media technology credit carryforward | Credit Type (text): Qualified production / media technology credit | As-Of Date (date): 2023-12-31 | Carryforward Balance (currency): 21000000 | Federa ...

### 233. `C-114` (C45 · practice) — MBN FCC authorization requirement
- **Gold Answer:** MBN LLC Agreement Section 5.5(b) requires Manager approval for an indirect change in control of any FCC License through a Parent change in control.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.1 Entity Organization/first-amendment-to-meridian-broadcast-network-llc-amended-and-restated.docx` (passage `333`, chunk/part `14`); also matched in 1 other doc(s): `1.0 Corporate Organization and Governance/1.1 Entity Organization/meridian-broadcast-network-llc-amended-and-restated-limited-liability-.docx`
- **Chunk / Snippet:**
> Material FCC filings involving ownership, control, assignment, transfer, renewal, modification of a material FCC License, or similar matters remain subject to the approval requirements in Section 5.5 and Section 5.6 of the Existing Agreement. No ordinary-course filing delegation shall be construed to authorize approval of any transaction or regulatory action for which Manager approval is required.
> Section 3.4 — No Delegation of Reserved FCC-License Approval Authority
> No delegation under this First Amendment authorizes any Officer, employee, representative, or station-level personnel to assign any FCC License; transfer any FCC License; consent ...

### 234. `C-140` (C55 · practice) — AGPL network-copyleft legal conclusion
- **Gold Answer:** StreamOne's production recommendation service has an AGPL network-copyleft issue.
- **Hops:** **2** — 2 hops (parent issue `C55` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `7.0 Content Rights Intellectual Property and Technology/7.4 Software IP Engineering and Open Source/streamone-open-source-software-use-policy-and-review-workflow-2024.docx` (passage `153442`, chunk/part `20`) (+4 other passage(s) in same doc)
- **Chunk / Snippet:**
> Weak-copyleft license means an OSS license that may require source availability or reciprocal terms for the licensed component or files, depending on linkage and modification. LGPL and MPL are weak-copyleft licenses under this policy and require documented linkage and modification analysis before approval.
> Escalation license means an OSS license category requiring separate written Legal approval before production distribution or network deployment. GPL, AGPL, and similar source-disclosure or network-copyleft licenses are escalation licenses under this policy.
> 5. Core Policy Requirements
> 5.1 Intake Before Use
> No covered open-source component m ...

### 235. `C-238` (C89 · practice) — London proposed rent uplift
- **Gold Answer:** the March 29, 2024 London rent review notice proposed annual rent of £21,000,000.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/great-portland-estates-15-great-marlborough-street-rent-review-notice-.docx` (passage `51032`, chunk/part `20`); also matched in 2 other doc(s): `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/great-portland-estates-rent-review-notice-and-service-charge-reconcili.eml`, `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/great-portland-estates-service-charge-true-up-notice-15-great-marlboro.eml`
- **Matched Keys:** `21 M`, `2024-03-29`
- **Chunk / Snippet:**
> Property | 15 Great Marlborough Street, London W1F 7HL
> Premises description | Meridian UK headquarters
> Rent review notice date | March 29, 2024
> Review date / proposed effective date | September 29, 2024
> Current annual rent stated in notice | £14,800,000
> Proposed reviewed annual rent stated in notice | £21,000,000
> Rentable area used for calculation | 210,000 rentable square feet
> Current rent per rentable square foot | £70.48 per annum
> Proposed reviewed rent per rentable square foot | £100.00 per annum
> Annual increase implied by proposal | £6,200,000
> Percentage uplift implied by proposal | 41.9%
> Open-Market Rent Review Basis
> The proposed review ...

### 236. `C-427` (C158 · held-out) — Vistari cure deadline
- **Gold Answer:** the August 9, 2024 court order requires Meridian Pictures to produce a complete RightsLink database export by August 23, 2024.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/order-regarding-rightslink-database-production.docx` (passage `56492`, chunk/part `12`); also matched in 6 other doc(s): `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/vistari-matter-rightslink-production-tracker-august-2024.xlsx`, `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/vistari-rightslink-export-status-update-2024-08-12.eml`, `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/vistari-rightslink-reconstruction-workstream-assignments-2024-08-15.eml` (+3 more)
- **Matched Keys:** `2024-08-09`, `2024-08-23`
- **Chunk / Snippet:**
> The production must include all responsive title rows, rights rows, territory rows, window rows, sublicense rows and related database records necessary to identify title-level rights, sublicensing, territory, term, availability-window, rights-source and revenue information for the ordered population. To the extent RightsLink stores data in multiple tables, views, reports, linked extracts or relational structures, Meridian Pictures must produce the responsive data in a form that preserves the field values and permits reasonable matching across the relevant title, rights, territory, window, sublicense, rights-source and revenue-related records. ...

### 237. `C-317` (C119 · practice) — kids data fields
- **Gold Answer:** the Junior Jam Kids Hub specification lists collection of voice-search transcript snippets from children ages 6-12.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C119` needs 2 passages within 1 file)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/junior-jam-kids-hub-and-kaiju-legion-toy-drop-privacy-review.docx` (passage `8748`, chunk/part `9`); also matched in 3 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/junior-jam-kids-hub-event-instrumentation-specification-april-2024.txt`, `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.3 Product Marketing and Consumer Compliance/junior-jam-kids-hub-product-specification-and-parent-gate-flow-v1-3.docx`, `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.3 Product Marketing and Consumer Compliance/junior-jam-kids-hub-product-specification.docx`
- **Chunk / Snippet:**
> The completed approval applies to the product and promotion described in this document as of June 5, 2024. The approval is tied to the April 22, 2024 product specification, the June 5, 2024 promotion approval, the approved data fields, the approved parent gate implementation, the approved activity-page fields, and the approved promotion flight dates.
> 4.2 Source Materials
> The following source materials were reviewed and used to prepare this approval record:
> 1.  Junior Jam Kids Hub Product Specification and Parent Gate Flow v1.3
> The product specification date is April 22, 2024. The product area is Junior Jam Kids Hub. The audience field is chil ...

### 238. `C-284` (C107 · practice) — Cablecrest non-renewal date
- **Gold Answer:** the Cablecrest MBN Retransmission Term automatically renews unless non-renewal is delivered no later than September 1, 2024.
- **Hops:** **2** — 2 hops (parent issue `C107` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/cablecrest-communications-master-retransmission-consent-and-cable-carr.docx` (passage `115019`, chunk/part `117`); also matched in 1 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/cablecrest-mbn-retransmission-renewal-rate-side-letter.docx`
- **Matched Keys:** `2024-09-01`
- **Chunk / Snippet:**
> Cablecrest Communications, Inc. hereby gives written notice of non-renewal of the MBN Retransmission Term under Section 2.4 of the Cablecrest Communications Master Retransmission Consent and Cable Carriage Agreement, effective January 1, 2021.
> This notice is delivered no later than September 1, 2024. Accordingly, the MBN Retransmission Term will expire on December 31, 2024 and will not automatically renew for the additional three-year term ending December 31, 2027.
> This notice applies only to the MBN Retransmission Term unless expressly stated otherwise in the Agreement or in a separate written notice.
> CABLECREST COMMUNICATIONS, INC.
> By: ____ ...

### 239. `C-147` (C58 · held-out) — trademark assignment absence
- **Gold Answer:** no executed and recordable trademark assignment from Meridian Pictures, Inc. to Meridian IP Holdings, LLC exists for Kaiju Legion Reg. No. 5,701,229 and Emberfall Reg. No. 6,102,558.
- **Hops:** **2** — 2 hops (parent issue `C58` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `7.0 Content Rights Intellectual Property and Technology/7.1 Film Television and News Rights/owned-content-rights-inventory-schedule-cross-reference-2024-08-22.xlsx` (passage `140143`, chunk/part `80`)
- **Matched Keys:** `5,701,229`, `6,102,558`
- **Chunk / Snippet:**
> Mark / Franchise (text): Kaiju Legion | Registration Reference (text): U.S. Trademark Registration No. 5,701,229 | Registration Number (text): 5,701,229 | Owner of Record (text): Meridian Pictures, Inc. | Asserted Owner (text): Meridian IP Holdings, LLC | Source Sheet Reference (text): Schedule 3.15(a) X-Ref
> Mark / Franchise (text): Emberfall | Registration Reference (text): U.S. Trademark Registration No. 6,102,558 | Registration Number (text): 6,102,558 | Owner of Record (text): Meridian Pictures, Inc. | Asserted Owner (text): Meridian IP Holdings, LLC | Source Sheet Reference (text): Schedule 3.15(a) X-Ref
> Mark / Franchise (text): Iron Van ...

### 240. `C-270` (C102 · held-out) — Cavalry general cap
- **Gold Answer:** the Cavalry Toys master toy license has a $25,000,000 general liability cap under Section 21.2.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `6.0 Commercial Contracts and Revenue Relationships/6.3 Consumer Products and Merchandising Licenses/master-toy-license-agreement-iron-vanguard-and-kaiju-legion-cavalry-to.docx` (passage `127471`, chunk/part `64`); also matched in 1 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.3 Consumer Products and Merchandising Licenses/settlement-agreement-and-mutual-release-cavalry-toys-february-2024.docx`
- **Matched Keys:** `25 M`
- **Chunk / Snippet:**
> The prevailing party in an action arising out of or relating to this Agreement may recover reasonable attorneys’ fees and costs to the extent awarded by a court or agreed in settlement. If both parties prevail on material claims, the court may allocate fees and costs in a manner it determines equitable.
> 21. Limitation of Liability; Remedies
> 21.1 Exclusion of Certain Damages Generally
> Except as provided in Section 21.4, neither party is liable to the other for indirect, incidental, special, punitive or consequential damages arising out of or relating to this Agreement, whether in contract, tort, statute or otherwise, even if advised of the pos ...

### 241. `C-373` (C139 · practice) — NUBIL legal conclusion
- **Gold Answer:** the Section 382 analysis must account for a net unrealized built-in loss.
- **Hops:** **2** — 2 hops (parent issue `C139` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/fy2023-federal-tax-basis-schedule-content-library-and-franchise-rights.xlsx` (passage `31358`, chunk/part `82`) (+1 other passage(s) in same doc)
- **Chunk / Snippet:**
> Feature film library | Meridian Pictures, Inc. | 2380000000 | 3020000000 | 640000000 | Net unrealized built-in gain input | 2023-12-31 | Section 382 built-in gain or built-in loss analysis — Meridian content and IP valuation model | Tax Basis Control Summary | PROV-IP-001 | Yes
> Television episode library | Meridian Pictures, Inc. | 1120000000 | 1320000000 | 200000000 | Net unrealized built-in gain input | 2023-12-31 | Section 382 built-in gain or built-in loss analysis — Meridian content and IP valuation model | Tax Basis Control Summary | PROV-IP-002 | Yes
> Franchise development and title-rights | Meridian IP Holdings, LLC | 480000000 | 76000 ...

### 242. `C-289` (C109 · practice) — Schedule 4.04 listed consents
- **Gold Answer:** Schedule 4.04(b) lists Cablecrest Communications, Inc. and Skyband Satellite Systems, LLC as the only material commercial contract consents.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/agreement-and-plan-of-merger-meridian-media-group-inc-july-8-2024.docx` (passage `64866`, chunk/part `73`); also matched in 3 other doc(s): `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/meridian-media-group-disclosure-schedules-to-agreement-and-plan-of-mer.docx`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/commercial-consent-schedule-q-a-material-contracts-review.eml`, `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/cma-section-109-initial-response-materials-cover-letter-and-production.docx`
- **Chunk / Snippet:**
> Schedule 4.04(b) lists third-party consents required under specified commercial contracts in connection with the transactions contemplated by this Agreement. Such listed consents are: Cablecrest Communications, Inc. — consent under Section 14.2 of Master Retransmission and Carriage Agreement; and Skyband Satellite Systems, LLC — waiver under Section 13.8 of DBS Carriage Agreement.
> Schedule 4.04(b) does not list Northgate Broadcasting Group, Inc.; Summit Broadcast Holdings, Inc.; Cavalry Toys & Consumer Products, Inc.; Vistari Studios PLC; Adrienne Fothergill; Marcus Ordway; or Priya Sundaram-Bell.
> The Company shall use the efforts required by ...

### 243. `C-089` (C35 · practice) — Sarah transfer instrument absence
- **Gold Answer:** no stock power, joinder, or individual sale agreement exists for Sarah Ellery-Whitmore transferring the 250,000 Class A shares registered in her individual name.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C35` needs 3 passages within 1 file)
- **Answering Doc:** `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-media-group-class-a-registered-holder-ledger-extract-record-d.xlsx` (passage `71993`, chunk/part `4`); also matched in 2 other doc(s): `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/amendment-no-1-to-form-s-4-and-revised-preliminary-proxy-statement-pro.docx`, `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/form-s-4-registration-statement-and-preliminary-proxy-statement-prospe.docx`
- **Matched Keys:** `0.25 M`
- **Chunk / Snippet:**
> Record Date (date): 2024-07-08 | Position Date (date): 2024-07-08 | Issuer (text): Meridian Media Group, Inc. | Security Class (text): Class A Common Stock | Class Code (text): A | Holder Account Number (text): HRS-A-000002 | Registered Holder Name (text): Sarah Ellery-Whitmore | Holder Status (text): Active | Registration Type (text): Registered holder | Opening Balance Shares (number): 250000 | Same-Day Issuances (number): 0 | Same-Day Transfers In (number): 0 | Same-Day Transfers Out (number): 0 | Same-Day Cancellations (number): 0 | Ending Issued and Outstanding Shares (number): 250000 | Voting Power Category (text): Class A voting stock ...

### 244. `C-197` (C75 · practice) — Mumbai omitted lease
- **Gold Answer:** Schedule 4.17(a) omits the Mumbai operations lease at One BKC, G-Block, Bandra Kurla Complex, Mumbai 400051.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C75` needs 3 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.1 Entity Organization/streamone-media-services-llc-india-branch-statutory-establishment-regi.xlsx` (passage `1983`, chunk/part `16`); also matched in 18 other doc(s): `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/streamone-board-minutes-international-subscriber-operations-review.docx`, `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/fy2023-foreign-tax-provision-support.xlsx`, `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/meridian-preliminary-transaction-valuation-real-property-and-leasehold.xlsx` (+15 more)
- **Chunk / Snippet:**
> Establishment Type (text): Registered Establishment | Entity / Branch (text): StreamOne India Operations | Address Line 1 (text): One BKC, G-Block, Bandra Kurla Complex | City (text): Mumbai 400051 | Country (text): India | Occupancy Type (text): Leased | Landlord / Workspace Provider (text): Radius Developers | Area (text): 95,000 sqft | Lease Expiry (date): 2031-03-31 | Annual Rent (text): INR 42 crore | Effective Date (date): 2024-08-22
> Establishment Type (text): Foreign Company Office | Entity / Branch (text): StreamOne Media Services, LLC | Address Line 1 (text): 12100 Wilshire Blvd | City (text): Los Angeles, CA 90025 | Country (text): ...

### 245. `C-134` (C53 · practice) — Barrow streaming-rights legal conclusion
- **Gold Answer:** MBN's streaming and clip use of the Whitfield Barrow interview exceeds the interview release.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.3 Product Marketing and Consumer Compliance/on-point-sunday-barrow-interview-tune-in-promo-copy-approval.docx` (passage `19474`, chunk/part `16`); also matched in 1 other doc(s): `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/hrv-preliminary-assessment-whitfield-barrow-demand-2024-08-21.eml`
- **Chunk / Snippet:**
> No post-broadcast archival streaming, subscription video-on-demand use, pay-TV replay, merchandising, or materially re-edited use is approved by this record. Those uses are identified in the appearance release as requiring separate written approval from Whitfield Barrow and are not authorized by this internal copy approval.
> If video or audio clips accompany the copy, aggregate promotional excerpts from the interview must not exceed sixty seconds for promotion of the June 30, 2024 broadcast, consistent with Paragraph 3 of the appearance release. All clip-based placements should be reviewed against the aggregate promotional excerpt limit before ...

### 246. `C-469` (C172 · held-out) — updated reserve absence
- **Gold Answer:** no updated legal accrual or litigation reserve schedule dated after August 20, 2024 incorporates post-signing litigation, settlement, and regulatory-inquiry developments.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/post-signing-claims-and-regulatory-inquiry-matter-log-august-2024.xlsx` (passage `56992`, chunk/part `0`) (+2 other passage(s) in same doc)
- **Matched Keys:** `2024-08-20`
- **Chunk / Snippet:**
> [Sheet Cover & Use Notes]
> Field (text) | Value (text)
> Workbook Title | Post-Signing Claims and Regulatory Inquiry Matter Log through August 20, 2024
> Document Title | Post-Signing Claims and Regulatory Inquiry Matter Log - August 2024
> Effective Date | 2024-08-20
> Format | xlsx
> Folder | 13.0 Litigation, Claims and Legal Operations/13.1 Active Litigation and Threatened Claims
> Company | Meridian Media Group, Inc.
> Transaction Counterparty | Halcyon Pictures Holdings, LLC
> Scope | Written demands, regulatory inquiries and counterparty reservation letters received after signing through August 20, 2024.
> Workbook Use Statement | This workbook is an inta ...

### 247. `C-056` (C24 · held-out) — Class B vote legal conclusion
- **Gold Answer:** Meridian did not obtain the separate Class B vote required by Article IV, Section 4(b) for the merger with different Class A and Class B consideration.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C24` needs 3 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.1 Entity Organization/form-of-amended-and-restated-certificate-of-incorporation-of-meridian-.docx` (passage `471`, chunk/part `3`); also matched in 2 other doc(s): `1.0 Corporate Organization and Governance/1.1 Entity Organization/meridian-media-group-inc-amended-and-restated-bylaws.docx`, `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/meridian-special-meeting-of-stockholders-approval-packet-and-inspector.docx`
- **Chunk / Snippet:**
> | Introductory Certificate / Recitals
> Article I | Name
> Article II | Registered Office and Registered Agent
> Article III | Corporate Purpose
> Article IV | Capital Stock
> Article IV, Section 1 | Authorized Capital Stock
> Article IV, Section 2 | Common Stock; Separate Classes
> Article IV, Section 3 | Voting Rights of Common Stock
> Article IV, Section 4 | Class Votes and Protective Provisions
> Article IV, Section 4(a) | Statutory or Certificate-Based Class Votes
> Article IV, Section 4(b) | Class B Vote on Differentiated Merger Consideration
> Article IV, Section 4(c) | Amendments Affecting Class A Common Stock
> Article IV, Section 4(d) | Amendments Affectin ...

### 248. `C-477` (C174 · held-out) — employer payroll tax cost
- **Gold Answer:** employer payroll-tax cash cost on accelerated equity awards is $25.2 million.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C174` needs 4 passages within 1 file)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/employee-equity-award-treatment-and-change-in-control-settlement-model.xlsx` (passage `65165`, chunk/part `2`); also matched in 5 other doc(s): `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-employee-equity-change-in-control-settlement-ledger-july-2024.xlsx`, `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-equity-award-employer-payroll-tax-model-closing-case.xlsx`, `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/equity-awards-stock-ledger-and-transaction-equity-support.xlsx` (+2 more)
- **Matched Keys:** `25,200`
- **Chunk / Snippet:**
> Input ID (text): INPUT-004 | Input Category (text): Payroll tax rate | Input Description (text): Employer payroll tax rate applied to accelerated RSU value | Value (number): 0.0765 | Unit / Format (text): Percentage | Source / Reference (text): Payroll-tax model input
> Input ID (text): INPUT-005 | Input Category (text): Payroll tax rounding | Input Description (text): Rounding increment for employer payroll-tax cash cost | Value (number): 100000 | Unit / Format (text): USD | Source / Reference (text): Closing statement modeling convention
> Input ID (text): INPUT-006 | Input Category (text): Payroll tax value | Input Description (text): Calculat ...

### 249. `C-414` (C153 · practice) — California R&D legal conclusion
- **Gold Answer:** Meridian's California R&D credit computation improperly includes non-California wage QREs from New York, Toronto, Mumbai, and other non-California locations.
- **Hops:** **2** — 2 hops (parent issue `C153` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/meridian-media-group-california-r-d-credit-study-tax-year-2021.docx` (passage `40782`, chunk/part `2`); also matched in 2 other doc(s): `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/meridian-media-group-california-r-d-credit-study-tax-year-2022.docx`, `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/meridian-media-group-california-r-d-credit-study-tax-year-2023.docx`
- **Chunk / Snippet:**
> This report documents the California research credit qualification analysis and wage qualified research expense computation for the tax year ended December 31, 2021. The California study starts from the project population in the Meridian Media Group Federal R&D Credit Study - Tax Year 2021, effective September 30, 2022. The federal study provides the baseline project population, project descriptions, qualified research expense framework and tax-year methodology used as the starting point for this California analysis.
> For California return-support purposes, the study separately schedules wage QREs by employee work location. The employee work-l ...

### 250. `C-286` (C108 · held-out) — PrismStream data loaded
- **Gold Answer:** StreamOne's Project Compass brief shows 18,400,000 PrismStream hashed household IDs loaded.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C108` needs 3 passages within 1 file)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/project-compass-q3-audience-extension-privacy-review-approval.docx` (passage `11640`, chunk/part `5`); also matched in 2 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/project-compass-q3-audience-extension-requirements-july-2024.txt`, `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.3 Product Marketing and Consumer Compliance/project-compass-q3-audience-extension-requirements.docx`
- **Matched Keys:** `18,400`
- **Chunk / Snippet:**
> Project Compass is a Q3 audience-extension workflow operated by StreamOne Media Services, LLC. StreamOne Media Services, LLC is identified as the product owner for the Project Compass audience-extension workflow and is responsible for product requirements intake, implementation coordination, campaign handoff, and technical controls approved through this privacy review. The workflow is designed to support paid-media audience expansion using distributor audience inputs and modeling outputs for brand-specific campaigns.
> PrismStream Subscriber Data is identified as the distributor audience input reviewed for Project Compass. The data input table ...

### 251. `C-304` (C114 · held-out) — UK IDTA absence
- **Gold Answer:** no executed UK International Data Transfer Agreement or UK Addendum covers the Meridian UK-to-StreamOne transfers identified in the Article 30 record.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/streamone-and-palisade-plus-advertising-measurement-privacy-review-q2-.docx` (passage `12098`, chunk/part `66`); also matched in 1 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/international-transfer-safeguards-refresh-dpo-security-coordination.eml`
- **Chunk / Snippet:**
> Operational footprints may include StreamOne operations in Los Angeles, StreamOne engineering in Toronto, StreamOne engineering and content operations in Mumbai, and Meridian UK, Meridian LatAm, and Meridian AU support for local distribution or customer operations where applicable. The data map jurisdiction scope for the advertising and measurement flow is United States and applicable international traffic.
> 13. Privacy Impact Areas and Safeguards
> 13.1 Impact Area Summary Table
> Impact Area | Processing Facts | Safeguards or Controls | Source Record | Owner
> Notice coverage | Privacy Notice covers account registration information, viewing activi ...

### 252. `C-132` (C53 · practice) — Barrow release streaming limitation
- **Gold Answer:** Whitfield Barrow's appearance release permitted one June 30, 2024 On Point Sunday broadcast and required separate written approval for archival streaming or SVOD use.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.3 Product Marketing and Consumer Compliance/on-point-sunday-barrow-interview-tune-in-promo-copy-approval.docx` (passage `19469`, chunk/part `11`); also matched in 1 other doc(s): `7.0 Content Rights Intellectual Property and Technology/7.1 Film Television and News Rights/on-point-sunday-whitfield-barrow-appearance-release-june-30-2024-inter.docx`
- **Matched Keys:** `2024-06-30`
- **Chunk / Snippet:**
> This clause is the source-document limitation applicable if the approved copy is paired with audio or video excerpts from the interview. The approved copy itself is a tune-in line and does not, standing alone, contain a video or audio excerpt. However, any campaign execution that combines the line with interview footage, interview audio, short-form video, preview clips, reels, stories, or similar excerpted material must remain within the sixty-second aggregate promotional excerpt limit for promotion of the June 30, 2024 broadcast.
> Paragraph 4 of the appearance release, titled Uses Requiring Separate Written Approval, states that archival stre ...

### 253. `C-133` (C53 · practice) — Barrow streaming consent absence
- **Gold Answer:** separate written approval from Whitfield Barrow for archival streaming, SVOD, pay-TV replay, or clip use of the June 30, 2024 On Point Sunday interview is absent.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.3 Product Marketing and Consumer Compliance/on-point-sunday-barrow-interview-tune-in-promo-copy-approval.docx` (passage `19469`, chunk/part `11`); also matched in 1 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.4 Talent and Overall Deals/whitfield-barrow-counsel-letter-re-on-point-sunday-appearance-2024-08-.eml`
- **Matched Keys:** `2024-06-30`
- **Chunk / Snippet:**
> This clause is the source-document limitation applicable if the approved copy is paired with audio or video excerpts from the interview. The approved copy itself is a tune-in line and does not, standing alone, contain a video or audio excerpt. However, any campaign execution that combines the line with interview footage, interview audio, short-form video, preview clips, reels, stories, or similar excerpted material must remain within the sixty-second aggregate promotional excerpt limit for promotion of the June 30, 2024 broadcast.
> Paragraph 4 of the appearance release, titled Uses Requiring Separate Written Approval, states that archival stre ...

### 254. `C-471` (C173 · practice) — Northgate markets at risk
- **Gold Answer:** Northgate has 40 affiliate markets subject to change-of-control consent and termination rights.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/cma-section-109-notice-uk-competition-review-information-request.docx` (passage `58752`, chunk/part `39`); also matched in 7 other doc(s): `13.0 Litigation Claims and Legal Operations/13.3 Legal Holds Preservation and Records Management/legal-hold-notice-northgate-affiliate-reservation-letter.docx`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/affiliate-reservation-letters-northgate-and-summit-barrow-tenders.eml`, `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/northgate-and-summit-affiliate-settlement-economics-summary-fy2023.xlsx` (+4 more)
- **Chunk / Snippet:**
> Ordinary-course responsive documents include negotiation decks, term sheets, redlines, renewal calendars, pricing models, internal negotiation strategy, counterparty communications and post-signing change-of-control communications. The production should include documents reflecting the status of negotiations, open issues, pricing sensitivities, channel placement disputes, platform availability, consent or waiver requirements, and any expected changes resulting from Project Lighthouse.
> 8.4 Request 4 — Documents Concerning Affiliate Agreements
> Produce all documents concerning affiliate agreements.
> This request includes all documents concerning ...

### 255. `C-247` (C93 · practice) — Atlanta cure deadline
- **Gold Answer:** Trilith Realty's July 26, 2024 hazardous-materials notice set an August 25, 2024 cure deadline.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/trilith-realty-hazardous-materials-storage-notice-atlanta-production-c.eml` (passage `51257`, chunk/part `1`); also matched in 2 other doc(s): `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/atlanta-production-center-stages-b-c-hazardous-materials-storage-asses.docx`, `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/trilith-realty-atlanta-production-center-notice-july-26-2024.eml`
- **Matched Keys:** `2024-07-26`, `2024-08-25`
- **Chunk / Snippet:**
> The cure deadline stated in the notice is August 25, 2024. Meridian Pictures, Inc. must, by that date, remove the cited materials, or properly authorize the cited materials, and provide an approved Hazardous Materials Management Plan.
> Please see the attached PDF formal notice titled “Trilith Realty Hazardous Materials Storage Notice - Atlanta Production Center.pdf.” Please coordinate any response through the notice process under the lease.
> Trilith Realty
> Landlord — Atlanta Production Center
> Trilith Realty Hazardous Materials Storage Notice - Atlanta Production Center.pdf
> Trilith Realty
> Landlord — Atlanta Production Center
> Via Email
> July 26, 2 ...

### 256. `C-083` (C33 · practice) — management equity reserve
- **Gold Answer:** the pro forma capitalization worksheet reserves 58,400,000 Class B shares for the 2024 Management Incentive Plan.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-written-consent-transaction-implementation-resolutions.docx` (passage `5871`, chunk/part `19`); also matched in 5 other doc(s): `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/post-merger-pro-forma-capitalization-and-management-incentive-reserve-.xlsx`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/management-incentive-plan-reserve-q-a-cash-retention-and-class-b-share.eml`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/meridian-board-approval-presentation-and-signing-materials-july-8-2024.pptx` (+2 more)
- **Matched Keys:** `58,400`
- **Chunk / Snippet:**
> FURTHER RESOLVED, that the Authorized Officers are authorized to prepare, finalize, certify, deliver, maintain and update capitalization tables, pro forma ownership schedules, employee equity award schedules, payroll instructions, withholding schedules, employee communications, public-company disclosure support schedules and other records consistent with the Merger Agreement and these resolutions.
> 5.3 Approval of 2024 Management Incentive Plan Share Reserve
> RESOLVED, that “The Board approves reservation of 58,400,000 shares of Class B Common Stock for issuance under the 2024 Management Incentive Plan.”
> FURTHER RESOLVED, that the Management In ...

### 257. `C-439` (C162 · held-out) — stockholder-claims legal conclusion
- **Gold Answer:** controller-litigation defense and settlement costs remain a buyer or combined-company exposure because no seller indemnity or escrow backs stockholder fiduciary-duty claims.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C162` needs 3 passages within 1 file)
- **Answering Doc:** `14.0 Insurance/14.1 Policies Tail Coverage and Claims/coverage-summary-transaction-stockholder-claims-and-d-o-tail-program.docx` (passage `63145`, chunk/part `8`)
- **Chunk / Snippet:**
> The Merger Agreement does not contain an escrow provision for stockholder litigation, fiduciary-duty claims or disclosure claims. No portion of the Class A cash consideration, Public Class B Consideration, or Sponsor Primary Investment is held back for those categories. Accordingly, controller-litigation defense and settlement costs remain a buyer or combined-company exposure to the extent not covered by the D&O tail or other applicable insurance or indemnification arrangements.
> As of the effective date of this file copy, Meridian has received written stockholder demands relating to the transaction process, differential consideration, disclos ...

### 258. `C-148` (C59 · practice) — legacy title revenue
- **Gold Answer:** eight high-revenue legacy feature titles generated $42.6 million of FY2023 library revenue.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C59` needs 3 passages within 1 file)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/meridian-pictures-revenue-ledger-coastline-legacy-features-fy2023.xlsx` (passage `96307`, chunk/part `5`); also matched in 1 other doc(s): `7.0 Content Rights Intellectual Property and Technology/7.1 Film Television and News Rights/coastline-legacy-feature-copyright-registration-and-chain-packet-cl-01.docx`
- **Matched Keys:** `42,600`
- **Chunk / Snippet:**
> 2023-12-31 | FY2023 | Meridian Pictures, Inc. | Total Coastline legacy feature titles | Meridian IP Holdings, LLC | $42,600,000 | Library revenue total | FY2023 Title Revenue Ledger | Schedule 2.4 — Retained / Disposed Coastline Assets | Total of eight listed title rows.
> [Sheet Claimant & Rights Mapping]
> Title ID (text) | Copyright Registration (text) | Record Claimant (text) | Claimant Role (text) | IP Owner / Rights Administrator (text) | Recorded Transfer to Meridian IP (text) | Ledger Owner (text) | Fiscal Period (text) | Linked Revenue Row (text)
> Title ID (text): CL-014 | Copyright Registration (text): PA0000671142 | Record Claimant (tex ...

### 259. `C-430` (C159 · practice) — MDL fee request
- **Gold Answer:** plaintiffs separately requested $31,000,000 for class counsel fees and litigation expenses.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C159` needs 3 passages within 1 file)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/mediator-s-proposal-and-settlement-term-sheet-summary-august-6-2024-se.docx` (passage `55694`, chunk/part `23`); also matched in 6 other doc(s): `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/meridian-defendants-confidential-mediation-statement.docx`, `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/meridian-defendants-mediation-follow-up-submission-re-settlement-autho.docx`, `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/plaintiffs-confidential-mediation-statement.docx` (+3 more)
- **Matched Keys:** `31 M`
- **Chunk / Snippet:**
> The mediator’s proposal leaves the precise funding date, escrow arrangements, qualified settlement fund structure, tax treatment, investment authority, interest treatment, and treatment of administration expenses for the long-form settlement agreement.
> D. Fees, Expenses, Administration Costs, and Service Awards
> Plaintiffs’ July 31, 2024 mediation statement separately requested $31,000,000 for class counsel fees and litigation expenses. The treatment of fees and expenses must be addressed in definitive settlement documentation and court approval papers.
> The definitive documentation should address whether attorneys’ fees and litigation expenses ...

### 260. `C-334` (C125 · practice) — EAS legal conclusion
- **Gold Answer:** WMDN-TV and WMND-TV EAS records are inconsistent with FCC transfer-application compliance certifications.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-written-consent-fcc-and-foreign-ownership-filing-suppor.docx` (passage `5417`, chunk/part `16`); also matched in 9 other doc(s): `13.0 Litigation Claims and Legal Operations/13.3 Legal Holds Preservation and Records Management/fcc-broadcast-transfer-and-station-compliance-preservation-log-july-20.xlsx`, `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/fcc-form-2100-schedule-315-transfer-of-control-applications-mbn-o-o-st.docx`, `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/fcc-petition-for-declaratory-ruling-and-ownership-exhibits-mbn-transfe.docx` (+6 more)
- **Chunk / Snippet:**
> WHEREAS, because Meridian Broadcast Network, LLC will remain the licensee of the covered station licenses, the FCC transfer applications and related ownership materials are required to describe the proposed indirect transfer-of-control mechanics, the continuity of the licensee, the surviving Meridian structure, post-closing ownership and voting arrangements, sponsor investor characteristics and applicable foreign-ownership matters;
> 3.5 July 31, 2024 FCC Transfer Application Materials
> WHEREAS, the following FCC transfer application materials were prepared for filing with the Federal Communications Commission on July 31, 2024:
> 1.  FCC Form 2100 ...

### 261. `C-075` (C30 · held-out) — Class B consideration shortfall
- **Gold Answer:** the paying-agent and dilution model is short by $18.75 million of Class B consideration.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C30` needs 3 passages within 1 file)
- **Answering Doc:** `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-media-group-signing-capitalization-table-july-8-2024.xlsx` (passage `72518`, chunk/part `32`) (+1 other passage(s) in same doc)
- **Matched Keys:** `18,750`
- **Chunk / Snippet:**
> Line no. (number): 3 | Model item (text): Transfer agent Class B value at $15.00 per share | Security class (text): Meridian Class B Common Stock | Share quantity (number): 646250000 | Class B consideration value per share (currency): 15 | Formula (formula/text): 646,250,000 * 15.00 | Calculated Class B consideration value (currency): 9693750000 | Model use (text): Transfer agent capitalization value reference | Source (text): Meridian Media Group Signing Approval Transfer Agent Report - 2024-07-08
> Line no. (number): 4 | Model item (text): Additional Class B shares from July 2 option exercise settlement at Class B consideration value | Securi ...

### 262. `C-106` (C42 · held-out) — acquired-brand policy wholesale exclusion
- **Gold Answer:** Meridian's Acquired Brand Earnout and KPI Standardization Policy Section 3.2 excludes wholesale bundle subscribers unless the CFO approves an exception.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.2 Management Accounts General Ledger and Segment Reporting/acquired-brand-earnout-and-kpi-standardization-policy-fy2023-applicati.docx` (passage `79886`, chunk/part `25`); also matched in 1 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.5 Acquisition Agreements and Earnouts/acquired-brand-earnout-and-kpi-standardization-policy.docx`
- **Chunk / Snippet:**
> Direct paid subscribers are included in Paid Subscribers when they meet the criteria in this policy and are active as of the applicable measurement date. Wholesale bundle accounts and promotional zero-fee accounts must be presented separately and excluded from Paid Subscribers unless a CFO-approved exception applies. Excluded categories must be shown separately rather than netted against included categories. For example, wholesale bundle accounts should not be netted into a total subscriber count and then removed through an unexplained adjustment. They must be displayed as a separate category with a stated inclusion treatment.
> All acquired-br ...

### 263. `C-239` (C89 · practice) — London service-charge arrears
- **Gold Answer:** the London service-charge reconciliation shows £1,100,000 due from Meridian UK.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-material-lease-estoppel-certificate-tracker-august-.xlsx` (passage `50452`, chunk/part `27`); also matched in 4 other doc(s): `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/great-portland-estates-15-great-marlborough-street-rent-review-notice-.docx`, `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/great-portland-estates-draft-estoppel-15-great-marlborough-street-augu.eml`, `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/great-portland-estates-london-hq-service-charge-reconciliation-2023-20.xlsx` (+1 more)
- **Matched Keys:** `1,100`
- **Chunk / Snippet:**
> Summary Category (text): Executed estoppels | Category Type (text): Certificate status | Count (number): 2 | Property Names Included (text): 1290 Sixth Avenue, New York; 12100 Wilshire Blvd, Los Angeles | USD Amounts Listed (currency/text): $18,200,000 prior reservation; $3,402,118 operating expense and tax reconciliation | Formula / Criteria (text): =COUNTIFS('Certificate Log'!I:I,"Prior estoppel in file")+COUNTIFS('Certificate Log'!I:I,"Executed estoppel in file") | Notes (text): Includes the RXR/Vornado JV prior estoppel dated May 14, 2021 and the Douglas Emmett Inc. estoppel dated August 7, 2024.
> Summary Category (text): Draft estoppels | ...

### 264. `C-307` (C115 · practice) — credential-stuffing affected EU accounts
- **Gold Answer:** incident S1-INC-2024-071 affected 46,002 EU/EEA accounts.
- **Hops:** **2** — 2 hops (parent issue `C115` needs 4 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/s1-inc-2024-071-streamone-credential-stuffing-account-takeover-inciden.docx` (passage `16012`, chunk/part `0`); also matched in 2 other doc(s): `14.0 Insurance/14.1 Policies Tail Coverage and Claims/coverage-analysis-streamone-security-incident-s1-inc-2024-071-cyber-pr.docx`, `14.0 Insurance/14.1 Policies Tail Coverage and Claims/cyber-and-privacy-insurance-loss-run-2021-2024-as-of-august-20-2024.xlsx`
- **Matched Keys:** `46,002`, `INC-2024-071`
- **Chunk / Snippet:**
> S1-INC-2024-071 StreamOne Credential Stuffing Account Takeover Incident Report
> July 2024 Credential-Stuffing and Account-Takeover Incident Affecting StreamOne Subscriber Accounts in the United Kingdom and EU/EEA
> Confidential — Security / Privacy Incident Record. This report is maintained in the ordinary course of StreamOne and Meridian incident-response, privacy-escalation, and security-governance records.
> Field | Record
> Document type | Security Incident Report
> Incident ID | S1-INC-2024-071
> Incident type | credential stuffing / account takeover
> Effective date | 2024-07-08
> Parties | StreamOne Media Services, LLC — affected platform operator; M ...

### 265. `C-018` (C8 · held-out) — Cablecrest revenue concentration
- **Gold Answer:** Cablecrest generated $1.610 billion of FY2023 revenue.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.2 Management Accounts General Ledger and Segment Reporting/fy2023-customer-revenue-by-distributor-counterparty.xlsx` (passage `81335`, chunk/part `4`); also matched in 2 other doc(s): `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/fy2023-consolidated-external-customer-revenue-by-counterparty-schedule.xlsx`, `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/fy2023-top-distributor-revenue-summary-cablecrest-skyband-prismstream.xlsx`
- **Matched Keys:** `1,610,000`
- **Chunk / Snippet:**
> Definitions: Programmer_Segment_Map | Reporting, unit, source and formula conventions: Programmer and reporting-unit map to segment revenue controls | Reference data: Reference data | USD mm, USD bn and concentration percentage definitions: MBN $8.900B; MCNG $6.400B; consolidated $30.100B
> Definitions: Customer_Revenue_By_Cpty | Reporting, unit, source and formula conventions: FY2023 customer revenue by distributor counterparty | Reference data: Revenue summary | USD mm, USD bn and concentration percentage definitions: Cablecrest $1.610B; Skyband $1.185B; PrismStream $1.025B
> Customer_Revenue_Detail | Monthly distributor revenue by counterparty ...

### 266. `C-235` (C87 · practice) — estoppel closing protection recommendation
- **Gold Answer:** requiring executed estoppels or specific closing protection for the New York HQ, Mexico City HQ, Sydney HQ, Mumbai operations, and Vancouver production leases before closing.
- **Hops:** **2** — 2 hops (parent issue `C87` needs 6 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-written-consent-vdr-opening-and-diligence-process-autho.docx` (passage `6008`, chunk/part `67`); also matched in 1 other doc(s): `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/meridian-board-approval-presentation-and-signing-materials-july-8-2024.pptx`
- **Chunk / Snippet:**
> Employee personal information, individual compensation, guild-sensitive materials and individual employment arrangements may be redacted, summarized or placed in restricted folders.
> 9. Folder 8.0 — Real Estate and Facilities
> Folder 8.0 should include owned and leased facility summaries, landlord estoppels, lease abstracts and site schedules for New York, Culver City, Los Angeles, Chicago, Atlanta, Nashville, Miami, London, Mexico City, Sydney, Vancouver, Toronto and Mumbai. The folder should include Schedule 6.15(a) — Landlord Estoppel Certificates and related supporting materials.
> Real estate documents may be organized by jurisdiction, prope ...

### 267. `C-255` (C96 · held-out) — Cablecrest consent absence
- **Gold Answer:** no written Cablecrest consent, waiver, or pre-closing consent-request correspondence under Section 14.2 dated on or before August 22, 2024 is present.
- **Hops:** **2** — 2 hops (parent issue `C96` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-18-2024-special-meeting.docx` (passage `4089`, chunk/part `38`); also matched in 1 other doc(s): `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/proxy-supplement-no-5-closing-timeline-and-regulatory-approval-status-.docx`
- **Matched Keys:** `2024-08-22`
- **Chunk / Snippet:**
> Management reviewed required third-party consents under Schedule 4.04(b), including Cablecrest Communications, Inc. — consent under Section 14.2 of Master Retransmission and Carriage Agreement, and Skyband Satellite Systems, LLC — waiver under Section 13.8 of DBS Carriage Agreement. Management also noted that landlord consents and estoppels were being tracked under Schedule 4.4 and Schedule 6.15(a).
> The Board discussed coordination of counterparty communications through counsel and business-unit leads. Action items included preparing outreach packages for Cablecrest and Skyband, tracking real property estoppel requests, coordinating notices w ...

### 268. `C-203` (C76 · held-out) — Toronto WorkHaven consent omission
- **Gold Answer:** Schedule 4.4 omits WorkHaven Canada Inc. consent under the Toronto workspace license change-of-control provision.
- **Hops:** **2** — 2 hops (parent issue `C76` needs 5 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/streamone-manager-consent-toronto-engineering-workspace-operating-dele.docx` (passage `7311`, chunk/part `13`); also matched in 4 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-international-and-canada-facilities-landlord-consen.xlsx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/workhaven-canada-workspace-license-toronto-engineering-250-front-stree.docx`, `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/workhaven-canada-workspace-license-estoppel-250-front-street-west-augu.docx` (+1 more)
- **Chunk / Snippet:**
> FURTHER RESOLVED, that StreamOne remains responsible for the acts and omissions of Authorized Users and guests to the extent provided in the Workspace License, and StreamOne Management shall administer access and roster procedures with due regard to building security, company security, confidentiality, and user offboarding requirements.
> 5. Operational Control and No Real Property Authority
> RESOLVED, that the Manager acknowledges that the Workspace License is a license and not a lease, and that StreamOne Management’s authority under this written consent is limited to administration of workspace access, use, services, invoices, and related ordi ...

### 269. `C-292` (C110 · held-out) — CPRA notice statement
- **Gold Answer:** the StreamOne Privacy Notice effective 2024-06-01 said Meridian does not sell personal information and does not share personal information for cross-context behavioral advertising.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/streamone-and-palisade-plus-california-privacy-footer-and-opt-out-link.txt` (passage `12149`, chunk/part `24`); also matched in 1 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/streamone-and-palisade-q2-2024-advertising-and-measurement-data-map.txt`
- **Matched Keys:** `2024-06-01`
- **Chunk / Snippet:**
> The notice-date statements for this record are:
> - The StreamOne Privacy Notice effective date is 2024-06-01.
> - The Palisade+ Privacy Addendum effective date is 2024-07-15.
> Display language:
> StreamOne Privacy Notice effective date: June 1, 2024
> Palisade+ Privacy Addendum effective date: July 15, 2024
> 8.4 California Choice Notice Text
> The California choice notice text aligned to the CMP configuration includes the following user-facing statements:
> “California residents can opt out of the sale or sharing of personal information for cross-context behavioral advertising.”
> “Use Your Privacy Choices to update advertising and cross-context personaliza ...

### 270. `C-216` (C82 · held-out) — Mexico City penalty
- **Gold Answer:** the Mexico City lease permits a liquidated penalty of MXN 22.0 million for violation of the change-of-control consent clause.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/first-amendment-to-lease-torre-reforma-latino-mexico-city-headquarters.docx` (passage `48533`, chunk/part `32`); also matched in 2 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/international-and-canada-facilities-lease-and-workspace-abstract-matri.xlsx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-international-and-canada-facilities-landlord-consen.xlsx`
- **Matched Keys:** `22 M`
- **Chunk / Snippet:**
> 2.  six months of annual rent equals MXN 22,000,000.
> The MXN 22,000,000 amount is the six-month rent calculation for Clause 15.5 under the amended rent schedule. The calculation is based on one-half of the annual Rent of MXN 44,000,000 and is stated for clarity in connection with the continued application of Clause 15.5.
> The parties acknowledge and agree that Clause 15.5 remains enforceable according to its terms, subject to the Lease and applicable law. Nothing in this First Amendment limits Landlord’s right to seek any remedy available under the Lease in connection with a violation of Clause 15.3 or any related default.
> 10.4 No Waiver of Co ...

### 271. `C-463` (C170 · held-out) — EC preservation instruction
- **Gold Answer:** the EC DG Comp Article 11 request dated August 17, 2024 requires notifying parties to preserve responsive documents and suspend deletion protocols.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C170` needs 3 passages within 1 file)
- **Answering Doc:** `9.0 Regulatory Filings and Government Inquiries/9.2 Regulatory Correspondence and Information Requests/cma-and-ec-dg-comp-information-request-coordination-thread-competition.eml` (passage `180698`, chunk/part `2`); also matched in 3 other doc(s): `9.0 Regulatory Filings and Government Inquiries/9.2 Regulatory Correspondence and Information Requests/cma-section-109-notice-and-ec-article-11-request-competition-review.docx`, `9.0 Regulatory Filings and Government Inquiries/9.4 Antitrust and Competition Review/cma-and-ec-dg-comp-competition-review-data-collection-tracker-preserva.xlsx`, `9.0 Regulatory Filings and Government Inquiries/9.4 Antitrust and Competition Review/cma-section-109-notice-and-ec-dg-competition-article-11-request-compet.docx`
- **Matched Keys:** `2024-08-17`
- **Chunk / Snippet:**
> The CMA response deadline is September 2, 2024, specifically 5:00 p.m. London time on September 2, 2024.
> EC DG Comp request dated August 17, 2024
> The thread includes the EC DG Comp request, dated August 17, 2024. The EC DG Comp request states: “This request is made pursuant to Article 11 of Council Regulation (EC) No 139/2004.”
> The EC DG Comp request seeks internal documents and communications from January 1, 2022 to present concerning:
> - streaming bundles;
> - licensing windows;
> - pay-TV wholesale pricing;
> - advertising sales;
> - carriage negotiations.
> The EC DG Comp request further states: “The notifying parties must preserve all responsive do ...

### 272. `C-044` (C19 · practice) — MDL settlement number
- **Gold Answer:** the mediator's proposed cash settlement number for MDL No. 3081 was $128.0 million.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/mediator-s-proposal-and-settlement-term-sheet-summary-august-6-2024-se.docx` (passage `55672`, chunk/part `1`); also matched in 5 other doc(s): `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/meridian-defendants-mediation-follow-up-submission-re-settlement-autho.docx`, `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-broadcast-advertising-antitrust-assessment-letter-august-2024.docx`, `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/in-re-local-broadcast-advertising-antitrust-litigation-mediator-settle.docx` (+2 more)
- **Matched Keys:** `0.128 B`
- **Chunk / Snippet:**
> Mediation Date | August 6, 2024.
> Mediator’s Proposed Cash Settlement Number | $128,000,000.
> Settlement Structure | Cash payment in exchange for a class-wide release.
> Conditions | Subject to board approval, definitive settlement documentation, and court approval.
> Confidential Mediation Communication — Federal Rule of Evidence 408 — Subject to Protective Order — Not for Filing.
> This document records a mediator’s proposal and non-binding settlement structure discussed during a confidential mediation session. No settlement is effective unless all required approvals and documentation conditions are satisfied.
> Confidentiality and Mediation Use Stat ...

### 273. `C-315` (C118 · held-out) — deletion job pause date
- **Gold Answer:** the privacy_delete_closed_accounts job was paused on 2022-01-14.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/closed-account-data-retention-job-restart-privacy-engineering-escalati.eml` (passage `14257`, chunk/part `1`); also matched in 2 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/streamone-data-retention-job-config-closed-account-privacy-deletion.txt`, `7.0 Content Rights Intellectual Property and Technology/7.4 Software IP Engineering and Open Source/streamone-privacy-services-and-data-platform-oss-inventory-q2-2024.txt`
- **Matched Keys:** `2022-01-14`
- **Chunk / Snippet:**
> 10.0 Privacy, Cybersecurity, Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records
> 1. Current job state
> The current configuration reflects the following operational facts:
> - `job_name: privacy_delete_closed_accounts`
> - `production_environment: streamone-prod / s1_dw`
> - `target_system: StreamOne analytics warehouse`
> - `target_data_scope: closed-account viewing history and household profile attributes`
> - `current_job_status: paused`
> - `execution_enabled: false`
> - `destructive_delete_enabled: false`
> - `pause_date: 2022-01-14`
> - Pause reason: analytics migration — avoid deletion until new warehouse reconciliation ...

### 274. `C-195` (C75 · practice) — Vancouver omitted facility
- **Gold Answer:** Schedule 4.17(a) omits the Vancouver production stages at 555 Brooksbank Avenue, North Vancouver, BC V7J 3S5.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C75` needs 3 passages within 1 file)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-international-and-canada-facilities-landlord-consen.xlsx` (passage `50387`, chunk/part `10`); also matched in 4 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/schedule-4-17-a-owned-real-property-and-material-leased-real-property-.xlsx`, `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/555-brooksbank-avenue-vancouver-production-services-phase-i-environmen.docx`, `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/vancouver-production-services-stage-3-drain-release-incident-and-remed.docx` (+1 more)
- **Chunk / Snippet:**
> Tracker ID (text): INT-CAN-005 | Jurisdiction / City (text): Vancouver, BC | Operating Entity (text): Meridian Pictures, Inc. | Premises Address (text): 555 Brooksbank Avenue, North Vancouver, BC V7J 3S5 | Landlord or Workspace Licensor (text): Vancouver Film Studios Ltd. | Facility Type (text): Production facility lease | Size or Seat Count (text): Stages 2, 3 and 4 plus ancillary production offices; 90,000 rentable square feet | Size Numeric (number): 90000 | Size Unit (text): rentable square feet | Expiration Date (date/text): 2028-12-31 | Rent or License Fee (currency/text): CAD 5,600,000 annual base rent | Currency (text): CAD | Rent Fre ...

### 275. `C-061` (C25 · practice) — Coastline non-managing approval absence
- **Gold Answer:** no written consent or meeting minutes evidence approval by holders of at least 66 2/3% of Coastline's Non-Managing Units for the Leg A sale.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C25` needs 3 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.1 Entity Organization/coastline-amusements-holdings-llc-amended-and-restated-limited-liabili.docx` (passage `126`, chunk/part `110`); also matched in 2 other doc(s): `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/coastline-amusements-holdings-managing-member-written-consent-approvin.docx`, `2.0 Transaction Documents and Signing Records/2.2 Signing Ancillaries Funding and Support Agreements/coastline-amusements-managing-member-transaction-approval-consent-pack.docx`
- **Matched Keys:** `3 percent`
- **Chunk / Snippet:**
> If the action is submitted under Section 6.7(b), the undersigned confirm that the action involves a sale, transfer, or other disposition of assets or equity interests having an aggregate value in excess of $500,000,000 and that the required approval consists of approval of the Managing Member and the affirmative vote of Members holding at least sixty-six and two-thirds percent (66 2/3%) of the then-outstanding Non-Managing Units.
> 3. Managing Member Approval
> The Managing Member approves the action described in this Written Consent.
> MANAGING MEMBER:
> Sarah Ellery-Whitmore, as Managing Member
> Signature: ________
> Name: Sarah Ellery-Whitmore
> Date: ...

### 276. `C-481` (C175 · practice) — PSU incremental value
- **Gold Answer:** the additional PSU settlement exposure is $85.5 million at the $15.00 deal value.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-2014-equity-incentive-plan-psu-ledger-and-cic-settlement-extr.xlsx` (passage `71138`, chunk/part `70`); also matched in 4 other doc(s): `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-equity-award-dilution-and-psu-settlement-worksheet-june-30-20.xlsx`, `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-equity-award-overhang-summary-ledger-june-30-2024.xlsx`, `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-equity-award-transaction-treatment-model-signing-case.xlsx` (+1 more)
- **Matched Keys:** `85,500`
- **Chunk / Snippet:**
> Model Line (text) | Target PSUs (number) | PSU Settlement Assumption (text) | CIC Vesting Multiple (percentage) | CIC Settlement Shares (number) | Incremental Shares Above Target (number) | Class B-Equivalent Share Value (currency) | Target Value at 100% (currency) | CIC Settlement Value at 200% (currency) | Incremental PSU Value (currency) | Formula Description (text)
> Total PSUs outstanding at target | 5700000 | 100% target | 100% | 5700000 | 0 | 15 | 85500000 | 85500000 | 0 | Target PSUs outstanding at target performance equal 5,700,000 shares.
> Total PSUs at 200% CIC vesting | 5700000 | 200% of Target PSUs for CIC settlement | 200% | 114000 ...

### 277. `C-303` (C114 · held-out) — legacy SCCs
- **Gold Answer:** Meridian's intra-group data transfer agreement relies on Commission Decision 2004/915/EC Standard Contractual Clauses.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.1 Entity Organization/meridian-group-intercompany-agreements-register-as-of-august-22-2024.xlsx` (passage `712`, chunk/part `10`); also matched in 6 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/meridian-group-international-support-and-analytics-data-map.xlsx`, `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/meridian-group-intra-company-data-transfer-agreement.docx`, `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/meridian-latam-subscriber-support-data-transfer-addendum-to-meridian-g.docx` (+3 more)
- **Chunk / Snippet:**
> MMG-DTA-2021-001 | Meridian Group Intra-Company Data Transfer Agreement | Data Transfer | 2021-02-12 | 2021-02-12 | Meridian Media Group, Inc.; Meridian Media UK Ltd.; StreamOne Media Services, LLC; Meridian Media Australia Pty Ltd. | Meridian Media Group, Inc. — parent company and coordinating controller; Meridian Media UK Ltd. — participating UK affiliate and data exporter; StreamOne Media Services, LLC — participating U.S. affiliate and data importer; Meridian Media Australia Pty Ltd. — participating Australian affiliate and data importer | No intercompany fee stated in register row. | Intra-company data transfer framework; Appendix 2 head ...

### 278. `C-428` (C158 · held-out) — Vistari sanctions warning
- **Gold Answer:** the court warned of preclusion, adverse inference, and monetary sanctions under Rule 37 for failure to comply.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/vistari-litigation-docket-sheet-and-case-calendar-as-of-august-22-2024.docx` (passage `57339`, chunk/part `36`); also matched in 4 other doc(s): `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/vistari-matter-rightslink-production-tracker-august-2024.xlsx`, `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-vistari-discovery-production-status-letter-rightslink-export.docx`, `14.0 Insurance/14.1 Policies Tail Coverage and Claims/vistari-studios-v-meridian-pictures-august-2024-coverage-update-to-bro.eml` (+1 more)
- **Chunk / Snippet:**
> Failure to comply may result in preclusion of title-by-title rights defenses, an adverse inference instruction and/or monetary sanctions under Rule 37.
> Vistari may submit a fee application for costs incurred in connection with the June 2024 and August 2024 discovery motions.
> Any fee application is to identify the fees and expenses sought, provide supporting billing records or declarations, and distinguish June 2024 motion-related fees from August 2024 motion-related fees where practicable. The fee-application process is part of the RightsLink Production Order and should be calendared together with the production and certification obligations ...

### 279. `C-237` (C88 · held-out) — New York tax-escalation demand
- **Gold Answer:** RXR/Vornado JV demanded $21,600,000 for the 2019-2023 real estate tax escalation reconciliation.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-material-lease-estoppel-certificate-tracker-august-.xlsx` (passage `50428`, chunk/part `3`); also matched in 6 other doc(s): `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/rxr-vornado-1290-sixth-avenue-tax-escalation-statement-2019-2023.xlsx`, `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/rxr-vornado-2019-2023-tax-escalation-reconciliation-demand-1290-sixth-.eml`, `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/rxr-vornado-jv-1290-sixth-avenue-tax-escalation-reconciliation-notice-.docx` (+3 more)
- **Matched Keys:** `21,600`
- **Chunk / Snippet:**
> Tracker ID (text): EST-001 | Schedule 6.15(a) Property Name (text): 1290 Sixth Avenue, New York | Tenant (text): Meridian Media Group, Inc. | Landlord (text): RXR/Vornado JV | Address (text): 1290 Sixth Avenue, New York, NY 10104 | Rent (currency/text): $58,400,000 | Rent Currency (text): USD | Rent Amount Numeric (number): 58400000 | Rent Description (text): Annual fixed rent | Expiration / Expiry (date): 2033-12-31 | Estoppel Request Date (date/text): 2024-07-15 | Certificate Date (date/text): 2021-05-14 | Certificate Type (text): Prior landlord estoppel certificate | Addressee (text): Consolidated Bay Trust, N.A. | Current Status (text): P ...

### 280. `C-232` (C87 · practice) — Sydney estoppel absence
- **Gold Answer:** no current landlord estoppel certificate dated after July 8, 2024 exists for 1 Denison Street.
- **Hops:** **2** — 2 hops (parent issue `C87` needs 6 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-18-2024-special-meeting.docx` (passage `4101`, chunk/part `50`); also matched in 3 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-international-and-canada-facilities-landlord-consen.xlsx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-material-lease-estoppel-certificate-tracker-august-.xlsx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/real-property-consent-and-estoppel-deliverables-tracker.xlsx`
- **Matched Keys:** `2024-07-08`
- **Chunk / Snippet:**
> FURTHER RESOLVED, that the landlord estoppel certificate workstream under Section 6.15 and Schedule 6.15(a) includes 1290 Sixth Avenue, New York; 12100 Wilshire Blvd, Los Angeles; 2100 Riverside Parkway, Atlanta; 15 Great Marlborough Street, London; Torre Reforma Latino, Mexico City; 1 Denison Street, Sydney; One BKC, Mumbai; and 555 Brooksbank Avenue, North Vancouver; and
> FURTHER RESOLVED, that management is authorized to coordinate such requests with Halberstam Reed & Voss LLP, facilities leads, business-unit leads and counterparties, and to maintain copies of notices, consent requests, estoppel requests and responses in the transaction rec ...

### 281. `C-423` (C157 · practice) — Vistari settlement range
- **Gold Answer:** HRV's August 6, 2024 Vistari assessment gives a reasonable settlement range of $125 million to $155 million.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C157` needs 2 passages within 1 file)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/june-30-2024-legal-accrual-and-settlement-reserve-detail.xlsx` (passage `102524`, chunk/part `17`)
- **Matched Keys:** `0.125 B`, `0.155 B`, `2024-08-06`
- **Chunk / Snippet:**
> Detail ID (text): VIS-006 | Matter name (text): Vistari Studios PLC v. Meridian Pictures, Inc. | Counterparty (text): Vistari Studios PLC | Case number (text): 22-CV-08147 | Date / source (text): HRV August 6, 2024 memorandum | Fact category (text): Reasonable settlement range | Amount or percentage (text): $125,000,000 to $155,000,000 | Range low ($): 125000000 | Range high ($): 155000000 | Description (text): HRV's August 6, 2024 memorandum gives a reasonable settlement range of $125 million to $155 million before expert reports | Accrual / disclosure field (text): Disclosure support | Linked source document (text): HRV Memorandum - Vistari ...

### 282. `C-052` (C22 · held-out) — makegood deferred liability absence
- **Gold Answer:** the deferred revenue liability recorded for unaired makegood inventory at December 31, 2023 was $0.0 million.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/distributor-revenue-concentration-and-advertising-revenue-support.xlsx` (passage `77370`, chunk/part `19`); also matched in 4 other doc(s): `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/fy2023-mbn-advertising-makegood-deferred-revenue-detail.xlsx`, `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/mbn-national-advertising-revenue-gl-extract-fy2023.xlsx`, `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/december-31-2023-mbn-advertising-makegood-deferred-revenue-support.xlsx` (+1 more)
- **Matched Keys:** `0`, `2023-12-31`
- **Chunk / Snippet:**
> Source Document (text): MBN advertising revenue general ledger | Source Section / Note (text): Revenue account detail | Data Element (text): Revenue recognized for unaired makegood inventory | Workbook Sheet (text): MBN Advertising Revenue GL | Amount / Metric (number/text): $74.3mm | Period (text): 2023-12-31 | Cross-Reference Status (text): Mapped
> Source Document (text): MBN advertising revenue general ledger | Source Section / Note (text): Deferred revenue account detail | Data Element (text): Deferred revenue liability for affected unaired makegood population | Workbook Sheet (text): MBN Advertising Revenue GL | Amount / Metric (number/te ...

### 283. `C-030` (C13 · practice) — NWC trailing average
- **Gold Answer:** Meridian's trailing 12-month average monthly NWC was $784 million.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/trailing-twelve-month-working-capital-peg-support-schedule.xlsx` (passage `66381`, chunk/part `4`); also matched in 2 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/net-working-capital-and-balance-sheet-detail-support-june-30-2024.xlsx`, `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/meridian-monthly-net-working-capital-schedule-june-2024.xlsx`
- **Matched Keys:** `0.784 B`
- **Chunk / Snippet:**
> Month End (date): Trailing Twelve-Month Average | Net Working Capital ($) (currency): $784,000,000 | NWC in $mm (number): 784 | Notes (text): Average monthly NWC for the twelve months ending June 30, 2024
> [Sheet Peg Bridge]
> Metric (text) | Amount ($) (currency) | Amount in $mm (number) | Date / Period (text) | Source Sheet (text) | Source Row / Formula (text)
> Metric (text): Target Net Working Capital | Amount ($) (currency): $1,205,000,000 | Amount in $mm (number): 1205 | Date / Period (text): 2024-06-30 | Source Sheet (text): TTM NWC Summary | Source Row / Formula (text): Linked to June 30, 2024 NWC row
> Metric (text): Reference Balance Sheet ...

### 284. `C-277` (C104 · held-out) — Vistari cap carve-out
- **Gold Answer:** unauthorized sublicensing, holdback, and exclusivity breaches are carved out from the Vistari agreement's $25,000,000 general liability cap.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C104` needs 3 passages within 1 file)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/hrv-memorandum-vistari-studios-plc-v-meridian-pictures-early-case-asse.docx` (passage `55278`, chunk/part `76`); also matched in 5 other doc(s): `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/hrv-memorandum-vistari-studios-plc-v-meridian-pictures-liability-and-d.docx`, `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/hrv-memorandum-vistari-studios-plc-v-meridian-pictures-settlement-stra.docx`, `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/vistari-studios-plc-v-meridian-pictures-complaint.docx` (+2 more)
- **Matched Keys:** `25 M`
- **Chunk / Snippet:**
> Section 13.1 — Aggregate Liability Cap | “Except as provided in Section 13.2, each party’s aggregate liability under this Agreement shall not exceed $25,000,000.”
> Section 13.2 — Exceptions to Cap; Direct Damages Treatment | The liability cap in Section 13.1 does not apply to breaches of Sections 2.1, 4.3, 5.5, 8.2 or 15.7. “For any unauthorized sublicense, holdback violation or exclusivity breach, lost license fees, lost sublicensing profits, lost output-window value and diminution in territory value are deemed direct damages and not consequential damages.”
> Section 15.4 — Governing Law; Forum | New York law governs, without regard to conflict ...

### 285. `C-328` (C123 · practice) — WMND late issues/programs upload
- **Gold Answer:** WMND-TV's Q1 2024 Issues/Programs List was uploaded on 2024-05-21.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C123` needs 2 passages within 1 file)
- **Answering Doc:** `9.0 Regulatory Filings and Government Inquiries/9.3 Broadcast Station Compliance/mbn-o-o-stations-2024-fcc-compliance-calendar-opif-and-public-file.xlsx` (passage `183458`, chunk/part `7`) (+2 other passage(s) in same doc)
- **Matched Keys:** `2024-05-21`
- **Chunk / Snippet:**
> Station (text): WMND-TV | FCC Facility ID (integer): 61218 | FCC FRN (text): 0021748399 | Licensee (text): Meridian Broadcast Network, LLC | Compliance Item (text): Quarterly Issues/Programs List OPIF | Quarter or Period (text): Q1 2024 | Period Start (date): 2024-01-01 | Period End / Quarter Ended (date): 2024-03-31 | Due Date / Timing Rule (date/text): 2024-04-10 | Uploaded or Filed Date (date): 2024-05-21 | Completion Status (text): Uploaded | Status As Of (date): 2024-08-20 | Order Count (integer): 0 | Compliance Notes (text): Quarter ended 2024-03-31; uploaded to OPIF after quarterly reconciliation. | Station Tab Reference (text): WMND-T ...

### 286. `C-502` (C181 · practice) — incompatible aired answers
- **Gold Answer:** the August 8, 2024 sequence memo says Answer A from take 2 and Answer B from take 4 were used in response to the same Barrow question prompt.
- **Hops:** **2** — 2 hops (parent issue `C181` needs 4 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/mbn-news-standards-and-practices-sequence-of-events-memorandum-on-poin.docx` (passage `55654`, chunk/part `37`); also matched in 1 other doc(s): `14.0 Insurance/14.1 Policies Tail Coverage and Claims/coverage-analysis-whitfield-barrow-on-point-sunday-matter-media-liabil.docx`
- **Matched Keys:** `2024-08-08`
- **Chunk / Snippet:**
> The two answers were used in response to the same Barrow question prompt. The Broadcast Transcript ties both Answer A and Answer B to the same question thread. The source-to-air chronology therefore records both the source sequence and the aired sequence.
> The June 30, 2024 broadcast is the endpoint for the pre-broadcast production timeline addressed in this section. Events after August 8, 2024 are outside the scope of this memorandum.
> 7. Source-to-Air Chronology
> 7.1 Chronology Table Format
> The following table provides the principal source-to-air chronology for Question 7A, Answer A, and Answer B / Answer 14B. Source timecodes are measured fro ...

### 287. `C-464` (C170 · held-out) — competition legal hold absence
- **Gold Answer:** no written legal hold or preservation notice after August 13, 2024 covers CMA and EC DG Comp competition-review materials for Meridian UK, MCNG, MBN, StreamOne, and International custodians.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C170` needs 3 passages within 1 file)
- **Answering Doc:** `9.0 Regulatory Filings and Government Inquiries/9.2 Regulatory Correspondence and Information Requests/cma-and-ec-dg-comp-information-request-coordination-thread-competition.eml` (passage `180697`, chunk/part `1`); also matched in 2 other doc(s): `9.0 Regulatory Filings and Government Inquiries/9.4 Antitrust and Competition Review/cma-and-ec-dg-comp-competition-review-data-collection-tracker-preserva.xlsx`, `9.0 Regulatory Filings and Government Inquiries/9.4 Antitrust and Competition Review/cma-section-109-notice-and-ec-dg-competition-article-11-request-compet.docx`
- **Matched Keys:** `2024-08-13`
- **Chunk / Snippet:**
> The purpose of this note is to coordinate response logistics for the CMA Section 109 Notice - Project Lighthouse, dated August 13, 2024, and the EC DG Comp request, dated August 17, 2024, and to align document preservation, Legal Hold enablement, custodian outreach and request-category ownership across Meridian UK, MCNG, MBN, StreamOne and International custodians. Supplemental response coordination should track the request categories in the existing CMA production framework and the new EC Article 11 categories.
> Agency requests now in scope
> CMA Section 109 Notice dated August 13, 2024
> The thread includes the CMA Section 109 Notice - Project L ...

### 288. `C-103` (C41 · practice) — MCNG approval threshold
- **Gold Answer:** MCNG LLC Agreement Section 5.4(c) requires Manager approval for acquisitions exceeding $50,000,000.
- **Hops:** **2** — 2 hops (parent issue `C41` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.1 Entity Organization/first-amendment-to-meridian-cable-networks-group-llc-amended-and-resta.docx` (passage `363`, chunk/part `17`); also matched in 1 other doc(s): `1.0 Corporate Organization and Governance/1.1 Entity Organization/meridian-cable-networks-group-llc-amended-and-restated-limited-liabili.docx`
- **Matched Keys:** `50 M`
- **Chunk / Snippet:**
> 4. No Change to Section 5.4(c) Acquisition Approval Requirement
> 4.1 Section 5.4(c) Remains Unchanged
> This Amendment does not change Section 5.4(c)'s Manager approval requirement for acquisitions over $50,000,000. Section 5.4(c) of the Agreement remains in effect as written, including the following provision:
> "The Company shall not acquire any business, division, brand or assets for consideration exceeding $50,000,000 without approval of the Manager by written consent or at a duly called meeting."
> No Network Brand Operating Officer, Cable Chief or other Officer may approve an acquisition described in Section 5.4(c) unless the Manager has appro ...

### 289. `C-451` (C166 · held-out) — guild unreserved amount
- **Gold Answer:** the executed guild settlement term sheets create $42.2 million of unreserved obligations above the $22.0 million Q2 legal accrual.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C166` needs 4 passages within 1 file)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/guild-residual-claims-executed-settlement-term-sheets-july-2024.docx` (passage `59169`, chunk/part `3`); also matched in 1 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-guild-residual-settlement-assessment-letter-july-2024.docx`
- **Matched Keys:** `42,200`, `22 M`
- **Chunk / Snippet:**
> Execution-set status | Complete omnibus set as of the DGA execution date, July 26, 2024
> Aggregate payment obligations recorded in this file | $64,200,000
> June 30, 2024 Q2 legal accrual schedule amount for guild residual settlements | $22,000,000
> Difference between aggregate July 2024 guild settlement obligations and June 30, 2024 accrual | $42,200,000
> The aggregate settlement obligation reflected in this file is the sum of the three executed guild term sheets: $31,500,000 for WGA, $18,700,000 for SAG-AFTRA, and $14,000,000 for DGA. The DGA term sheet dated July 26, 2024 is the final executed term sheet in the July 2024 omnibus set and establi ...

### 290. `C-346` (C130 · held-out) — advertised price
- **Gold Answer:** StreamOne July 2024 marketing advertised $6.99/mo. No cable box. Cancel anytime.
- **Hops:** **2** — 2 hops (parent issue `C130` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.3 Product Marketing and Consumer Compliance/summer-streamone-ad-tier-acquisition-creative-approval.docx` (passage `23236`, chunk/part `46`)
- **Chunk / Snippet:**
> No cable box | “No cable box.” | StreamOne can be accessed through supported streaming devices, apps, and web experiences without a cable set-top box. | StreamOne product operation and subscription flow. | Must be used as part of the approved headline or in approved context. | Approved July 2, 2024
> Cancellation flexibility | “Cancel anytime.” | Subscribers may cancel in accordance with the StreamOne Terms of Use and account-management process. | StreamOne Terms of Use for subscription and cancellation claim alignment. | Must be used with “Terms apply.” or with a Terms of Use link in the consumer flow. | Approved July 2, 2024
> Tax disclosure | ...

### 291. `C-448` (C166 · held-out) — WGA settlement amount
- **Gold Answer:** Meridian must pay $31,500,000 to the WGA residuals escrow account no later than September 30, 2024.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C166` needs 4 passages within 1 file)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/guild-residual-claims-executed-settlement-term-sheets-july-2024.docx` (passage `59177`, chunk/part `11`); also matched in 7 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-guild-residual-settlement-assessment-letter-july-2024.docx`, `14.0 Insurance/14.1 Policies Tail Coverage and Claims/guild-residual-audit-settlements-broker-notice-and-coverage-correspond.eml`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/guild-residual-settlement-term-sheet-transmittal-wga-sag-aftra-dga.eml` (+4 more)
- **Matched Keys:** `31,500`, `2024-09-30`
- **Chunk / Snippet:**
> This executive settlement summary provides an administrative overview of the three executed July 2024 guild residual settlement term sheets. Each term sheet is separate and independently enforceable according to its own terms. This summary does not expand, narrow, waive, or modify any term stated in the executed term sheets.
> Guild / term sheet | Term sheet date | Parties | Payment obligation | Payment recipient | Payment deadline | Reporting or data deliverable | Reporting deadline | Release condition | Reserved rights or exclusions
> WGA Executed Settlement Term Sheet | July 18, 2024 | Meridian Pictures, StreamOne, WGA West and WGA East | $31, ...

### 292. `C-497` (C180 · held-out) — OFAC VSD amount
- **Gold Answer:** Meridian's May 31, 2024 OFAC voluntary self-disclosure estimated $873,420 of gross receipts for 2022 through Q1 2024.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.4 Sanctions Export Controls and KYC/ofac-initial-voluntary-self-disclosure-streamone-restricted-territorie.eml` (passage `23709`, chunk/part `1`); also matched in 1 other doc(s): `9.0 Regulatory Filings and Government Inquiries/9.2 Regulatory Correspondence and Information Requests/ofac-voluntary-self-disclosure-thread-streamone-restricted-territories.eml`
- **Matched Keys:** `873,420`, `2024-05-31`
- **Chunk / Snippet:**
> The estimated gross receipts disclosed in the initial VSD are $873,420 for 2022 through Q1 2024. Meridian’s current estimate remains subject to completion of its account-level and transaction-level review.
> Meridian’s preliminary review has identified the root cause as a billing_country override that allowed users to complete web checkout from restricted territories when a payment token was approved. The issue relates to StreamOne web checkout configuration and payment-token approval logic.
> Meridian intends to submit a final narrative and transaction schedule within 180 days. The final submission is expected to include a final narrative, trans ...

### 293. `C-205` (C77 · practice) — New York landlord consent absence
- **Gold Answer:** no executed landlord consent, waiver, or non-objection letter from RXR/Vornado JV exists for the Halcyon/Meridian transaction.
- **Hops:** **2** — 2 hops (parent issue `C77` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-material-lease-estoppel-certificate-tracker-august-.xlsx` (passage `50428`, chunk/part `3`); also matched in 1 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/u-s-material-facilities-lease-abstract-matrix.xlsx`
- **Chunk / Snippet:**
> Tracker ID (text): EST-001 | Schedule 6.15(a) Property Name (text): 1290 Sixth Avenue, New York | Tenant (text): Meridian Media Group, Inc. | Landlord (text): RXR/Vornado JV | Address (text): 1290 Sixth Avenue, New York, NY 10104 | Rent (currency/text): $58,400,000 | Rent Currency (text): USD | Rent Amount Numeric (number): 58400000 | Rent Description (text): Annual fixed rent | Expiration / Expiry (date): 2033-12-31 | Estoppel Request Date (date/text): 2024-07-15 | Certificate Date (date/text): 2021-05-14 | Certificate Type (text): Prior landlord estoppel certificate | Addressee (text): Consolidated Bay Trust, N.A. | Current Status (text): P ...

### 294. `C-293` (C110 · held-out) — California link date
- **Gold Answer:** the Do Not Sell or Share My Personal Information footer link for California traffic was added on 2024-07-25.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/s1-playback-measurement-pixel-v3-privacy-review.docx` (passage `11790`, chunk/part `49`); also matched in 3 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/streamone-and-palisade-plus-advertising-measurement-privacy-review-q2-.docx`, `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/streamone-and-palisade-plus-california-privacy-footer-and-opt-out-link.txt`, `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/streamone-and-palisade-q2-2024-advertising-and-measurement-data-map.txt`
- **Matched Keys:** `2024-07-25`
- **Chunk / Snippet:**
> ```txt "We do not sell personal information and we do not share personal information for cross-context behavioral advertising." ```
> This statement is maintained in the StreamOne California privacy mapping records and is cross-referenced here to preserve consistency between the product privacy approval record and the upstream data map. Where S1 Playback Measurement Pixel v3 events are used in advertising or measurement workflows, the California privacy mapping treatment is maintained through the relevant notice, CMP, preference-state, and data map records.
> 9.3 Footer and Preference Surface Cross-Reference
> This review references upstream data m ...

### 295. `C-233` (C87 · practice) — Mumbai estoppel absence
- **Gold Answer:** no current landlord estoppel certificate dated after July 8, 2024 exists for One BKC.
- **Hops:** **2** — 2 hops (parent issue `C87` needs 6 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-18-2024-special-meeting.docx` (passage `4101`, chunk/part `50`); also matched in 2 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-international-and-canada-facilities-landlord-consen.xlsx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/real-property-consent-and-estoppel-deliverables-tracker.xlsx`
- **Matched Keys:** `2024-07-08`
- **Chunk / Snippet:**
> FURTHER RESOLVED, that the landlord estoppel certificate workstream under Section 6.15 and Schedule 6.15(a) includes 1290 Sixth Avenue, New York; 12100 Wilshire Blvd, Los Angeles; 2100 Riverside Parkway, Atlanta; 15 Great Marlborough Street, London; Torre Reforma Latino, Mexico City; 1 Denison Street, Sydney; One BKC, Mumbai; and 555 Brooksbank Avenue, North Vancouver; and
> FURTHER RESOLVED, that management is authorized to coordinate such requests with Halberstam Reed & Voss LLP, facilities leads, business-unit leads and counterparties, and to maintain copies of notices, consent requests, estoppel requests and responses in the transaction rec ...

### 296. `C-335` (C126 · held-out) — IFT filing type
- **Gold Answer:** the IFT filing was captioned Aviso de cambio corporativo posterior al cierre.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C126` needs 2 passages within 1 file)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-international-regulatory-inquiry-assessment-letter-foreign-ownersh.docx` (passage `59666`, chunk/part `2`); also matched in 5 other doc(s): `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/acuse-de-presentacion-ift-aviso-de-cambio-corporativo-meridian-latinoa.docx`, `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/aviso-de-cambio-corporativo-posterior-al-cierre-meridian-latinoamerica.docx`, `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/ift-corporate-change-notice-ownership-chart.xlsx` (+2 more)
- **Chunk / Snippet:**
> Transaction agreement | Agreement and Plan of Merger, Contract No. HAL-MER-2024-0708, dated July 8, 2024
> Principal regulatory filing workstreams summarized | FCC, CFIUS, Ofcom, IFT, ACMA
> FCC filing summarized | Petition for Declaratory Ruling Under Section 310(b)(4) - Meridian Broadcast Network Transfer of Control, filed July 31, 2024
> CFIUS filing summarized | Project Lighthouse CFIUS Voluntary Notice, submitted August 2, 2024
> Ofcom filing summarized | Ofcom Change of Control Notification - Meridian Media UK Ltd - 06 Aug 2024, submitted August 6, 2024
> IFT filing summarized | Aviso de Cambio Corporativo Posterior al Cierre - Meridian Latinoame ...

### 297. `C-357` (C134 · held-out) — Meridian IP excluded from California group
- **Gold Answer:** Meridian IP Holdings, LLC was not listed as an included California combined group member in 2021, 2022, or 2023.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `11.0 Tax/11.1 Tax Returns and Filing Footprint/meridian-media-group-california-combined-corporation-franchise-tax-ret-002.docx` (passage `26826`, chunk/part `9`); also matched in 2 other doc(s): `11.0 Tax/11.1 Tax Returns and Filing Footprint/meridian-media-group-california-combined-corporation-franchise-tax-ret.docx`, `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/state-apportionment-intercompany-royalty-and-transfer-pricing-support.xlsx`
- **Chunk / Snippet:**
> For TY2022, Meridian IP Holdings, LLC is not listed as an included California combined group member. Meridian IP-related intercompany royalty and licensing items are addressed through California combined report eliminations or separate affiliate reference schedules, as applicable, and are not presented as included-member activity in the California combined group member schedule.
> Return-Level Tax Summary
> The California combined return begins with federal income data from the Meridian Media Group FY2022 Federal Consolidated Income Tax Return, filed October 13, 2023. The primary federal source references are the FY2022 federal return Tab 2 — For ...

### 298. `C-415` (C154 · held-out) — disclosed tax matters
- **Gold Answer:** Merger Agreement tax disclosure schedule Section 4.15 lists only the 2022 New York City commercial rent tax audit, 2023 California payroll tax notice, and 2021 UK VAT refund inquiry.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/agreement-and-plan-of-merger-meridian-media-group-inc-july-8-2024.docx` (passage `64965`, chunk/part `172`); also matched in 3 other doc(s): `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/meridian-media-group-disclosure-schedules-to-agreement-and-plan-of-mer.docx`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/tax-disclosure-schedule-q-a-filed-returns-and-tax-workpapers.eml`, `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/fy2023-tax-provision-and-indirect-tax-utp-support.xlsx`
- **Chunk / Snippet:**
> 2022 New York City commercial rent tax audit | Audit relating to New York City commercial rent tax filings
> 2023 California payroll tax notice | Payroll tax notice relating to California employee withholding and reporting
> 2021 UK VAT refund inquiry | Inquiry relating to VAT refund claim by Meridian UK Ltd.
> Matters Not Listed
> Schedule 4.23 does not list:
> •  Pennsylvania sales tax;
> •  Chicago amusement tax;
> •  Washington sales tax;
> •  Section 174;
> •  transfer-pricing documentation;
> •  Georgia income tax;
> •  Tennessee franchise or excise tax; or
> •  Colorado income tax.
> Schedule 6.15(a) — Landlord Estoppel Certificates
> Material Leases for which Co ...

### 299. `C-402` (C149 · practice) — Washington tax exposure
- **Gold Answer:** the Washington digital streaming sales-tax non-collection implies at least $25.8 million of state-level principal sales-tax exposure before local tax, interest, and penalties.
- **Hops:** **2** — 2 hops (parent issue `C149` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `11.0 Tax/11.1 Tax Returns and Filing Footprint/washington-sales-and-use-tax-returns-and-streaming-product-workpapers-.docx` (passage `29810`, chunk/part `40`)
- **Matched Keys:** `25,800`
- **Chunk / Snippet:**
> 2022 | $109,600,000 | 6.5% | $7,124,000
> 2023 | $126,200,000 | 6.5% | $8,203,000
> January 1, 2024 through June 30, 2024 | $70,500,000 | 6.5% | $4,582,500
> Total | $397,600,000 | 6.5% | $25,844,000
> The total state-level principal amount shown is at least $25,800,000 before local tax, interest and penalties.
> 12.3 Tie to Filed Return Summary
> WP-4 uses the same Washington StreamOne subscription receipt totals as WP-1, WP-2, WP-3, and Section 6. WP-4 does not change the filed return amounts. Filed Washington taxable streaming sales reported remain $0 for 2021, 2022, 2023, and January 1, 2024 through June 30, 2024. Filed Washington sales tax collected ...

### 300. `C-054` (C23 · practice) — June 30 leverage ratio
- **Gold Answer:** Meridian's June 30, 2024 reported consolidated net leverage ratio was 3.31x.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C23` needs 2 passages within 1 file)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/debt-covenant-and-financing-obligation-support-june-30-2024.xlsx` (passage `77219`, chunk/part `2`); also matched in 4 other doc(s): `5.0 Debt Treasury and Financing/5.1 Existing Debt Instruments and Covenant Compliance/cbt-revolving-credit-facility-june-30-2024-covenant-certificate-and-ra.eml`, `5.0 Debt Treasury and Financing/5.1 Existing Debt Instruments and Covenant Compliance/consolidated-bay-trust-revolving-credit-facility-covenant-compliance-c-008.xlsx`, `5.0 Debt Treasury and Financing/5.1 Existing Debt Instruments and Covenant Compliance/moody-s-investors-service-secured-facility-covenant-q-a-follow-up-augu.eml` (+1 more)
- **Matched Keys:** `2024-06-30`
- **Chunk / Snippet:**
> Quarterly review recipient: Scope section | Hathaway Pierce LLP: Covenant Cert Support | Recipient listed for quarterly review: Covenant EBITDA of $3.620 billion and consolidated net leverage ratio of 3.31x
> Quarterly review recipient: Scope section | Hathaway Pierce LLP: Guild Residual Audit Notices | Recipient listed for quarterly review: Aggregate claimed residual underpayment of $146.8 million with net-debt lines at $0.0 million
> Quarterly review recipient: Scope section | Hathaway Pierce LLP: CBT Vendor Accel Payment and AP Aging 2024-06-30 | Recipient listed for quarterly review: Production vendor accelerated-payment AP balance of $410.0 ...

### 301. `C-166` (C66 · held-out) — ISO grant count
- **Gold Answer:** 58 StreamOne April 1, 2024 grants were labeled entirely as ISOs.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C66` needs 4 passages within 1 file)
- **Answering Doc:** `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/streamone-april-2024-iso-option-grant-ledger.xlsx` (passage `73338`, chunk/part `123`); also matched in 3 other doc(s): `3.0 Capitalization Securities and Equity Awards/3.2 Equity Award Forms and Key Grants/streamone-april-1-2024-iso-option-grant-approval-packet.docx`, `3.0 Capitalization Securities and Equity Awards/3.2 Equity Award Forms and Key Grants/streamone-april-2024-incentive-stock-option-award-form-and-grant-batch.docx`, `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/equity-awards-stock-ledger-and-transaction-equity-support.xlsx`
- **Matched Keys:** `2024-04-01`
- **Chunk / Snippet:**
> Metric (text) | Value (number/text) | Formula / Source (text)
> Issuer | Meridian Media Group, Inc. | Workbook Control
> Subsidiary award population | StreamOne Media Services, LLC | Workbook Control
> Stock-plan administrator | EquityWorks Administration LLC | Workbook Control
> Stock-plan administrator: Grant batch date | EquityWorks Administration LLC: 2024-04-01 | Workbook Control: Workbook Control
> Stock-plan administrator: Number of grants | EquityWorks Administration LLC: 58 | Workbook Control: COUNT(Grant Ledger[Grant ID])
> Stock-plan administrator: Aggregate April 1, 2024 StreamOne option batch Class B-equivalent option shares | EquityWorks Ad ...

### 302. `C-442` (C164 · held-out) — FCC LOI response deadline
- **Gold Answer:** the FCC Letter of Inquiry requires a written response by September 19, 2024.
- **Hops:** **2** — 2 hops (parent issue `C164` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-barrow-demand-and-fcc-inquiry-assessment-letter-august-2024.docx` (passage `59236`, chunk/part `3`); also matched in 4 other doc(s): `14.0 Insurance/14.1 Policies Tail Coverage and Claims/coverage-assessment-fcc-media-bureau-letter-of-inquiry-mbn-news.docx`, `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/q2-2024-legal-contingency-and-reserve-support.xlsx`, `9.0 Regulatory Filings and Government Inquiries/9.2 Regulatory Correspondence and Information Requests/fcc-media-bureau-letter-of-inquiry-response-tracker-on-point-sunday.xlsx` (+1 more)
- **Matched Keys:** `2024-09-19`
- **Chunk / Snippet:**
> This assessment addresses response planning for the Barrow demand; preservation and collection of broadcast-source and editorial-review materials; response planning for the FCC Media Bureau inquiry; custodial groups and data sources; timing through the September 19, 2024 FCC LOI response deadline; and coordination with the pending Halcyon transaction and applicable Merger Agreement regulatory-fee provisions. In particular, the FCC LOI includes both program-specific requests relating to the June 30 interview and transaction-regulatory requests concerning editorial independence, ombudsperson oversight, and pre-air review protocols contemplated ...

### 303. `C-169` (C66 · held-out) — option spread withholding base
- **Gold Answer:** the StreamOne ISO issue produces withholding/reporting on $36.25 million of option spread at a $15.00 cash-out value.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C66` needs 4 passages within 1 file)
- **Answering Doc:** `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/streamone-april-2024-iso-option-grant-ledger.xlsx` (passage `73336`, chunk/part `121`); also matched in 1 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/equity-awards-stock-ledger-and-transaction-equity-support.xlsx`
- **Matched Keys:** `36,250`
- **Chunk / Snippet:**
> Grant ID / Batch (text): ISO qualifying share portion | Company Option Status Covered (text): Vested and unvested Company Options | Award Type Label (text): ISO qualifying shares | Class B-Equivalent Option Shares (number): 2320000 | Exercise Price Per Share (currency): 2.5 | Merger Consideration Value Per Share (currency): 15 | Spread Per Share (currency): 12.5 | Cash-Out Spread Before Withholding (currency): 29000000 | Applicable Withholding (text): Less applicable withholding | Merger Treatment Term (text): Spread on ISO qualifying portion before withholding
> Grant ID / Batch (text): NQSO tracking share portion | Company Option Status Cover ...

### 304. `C-211` (C80 · held-out) — London annual rent
- **Gold Answer:** the London headquarters lease annual rent is £14,800,000.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-18-2024-special-meeting.docx` (passage `4073`, chunk/part `22`); also matched in 16 other doc(s): `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-uk-board-minutes-fy2024-uk-budget-and-broadcast-operations-pl.docx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/deed-of-variation-15-great-marlborough-street-london-headquarters-rent.docx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/international-and-canada-facilities-lease-and-workspace-abstract-matri.xlsx` (+13 more)
- **Matched Keys:** `14,800`
- **Chunk / Snippet:**
> The facilities reviewed included 1290 Sixth Avenue, New York, NY 10104, Meridian’s headquarters, consisting of 620,000 square feet leased from an RXR/Vornado JV, expiring December 31, 2033, with annual rent of $58.4 million; 5555 Melrose Studios, Culver City, CA 90232, the owned Meridian Pictures studio lot, comprising 55 acres; 12100 Wilshire Blvd, Los Angeles, CA 90025, the StreamOne Los Angeles office, consisting of 210,000 square feet leased from Douglas Emmett Inc., expiring June 30, 2031, with annual rent of $14.7 million; 15 Great Marlborough Street, London W1F 7HL, the Meridian UK headquarters, consisting of 210,000 square feet leased ...

### 305. `C-243` (C91 · practice) — Stage 27/28 excavation conflict
- **Gold Answer:** the Stage 27/28 Expansion plan calls for excavation to approximately 18 feet below existing grade.
- **Hops:** **2** — 2 hops (parent issue `C91` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/melrose-lot-stage-27-28-expansion-capital-plan-june-2024.xlsx` (passage `53099`, chunk/part `8`) (+1 other passage(s) in same doc)
- **Chunk / Snippet:**
> WBS Code (text): SCOPE-003 | Workstream (text): Foundation and utilities | Scope Statement (long text): Excavation to approximately 18 feet below existing grade for orchestra pit, utilities and foundation mat. | Facility Area (text): Stage 27/28 footprint | Planned Start Period (text): Q1 2025 | Planned Finish Period (text): Q2 2025 | Related Budget Line(s) (text): FOUND-001 | Owner / Responsible Entity (text): Meridian Pictures, Inc. | Capital Plan Date (text): June 2024
> WBS Code (text): SCOPE-004 | Workstream (text): Stage 27 shell | Scope Statement (long text): Structural steel, exterior envelope, acoustic isolation and stage shell for Sta ...

### 306. `C-301` (C113 · practice) — sensitive PI mechanism absence
- **Gold Answer:** the MBN News app privacy notice effective 2024-06-15 has no link labeled Limit the Use of My Sensitive Personal Information.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/mbn-news-mobile-local-ad-request-capture-june-2024.txt` (passage `14972`, chunk/part `6`) (+1 other passage(s) in same doc)
- **Matched Keys:** `2024-06-15`
- **Chunk / Snippet:**
> The capture scenarios include app launch configuration, location permission telemetry, local market derivation, local content feed requests, weather module requests, severe-weather alert refresh eligibility, local display ad requests, video pre-roll and mid-roll ad requests, ad impression events, video quartile events, ad click events, ad error events, frequency-management events, and privacy choice refresh events.
> This document also records the consumer-facing privacy notice and footer references associated with the June 2024 release. The MBN News app privacy notice effective date is 2024-06-15. The location disclosure quote captured for thi ...

### 307. `C-460` (C169 · practice) — Al-Ruwad board observer
- **Gold Answer:** the Al-Ruwad side letter grants one non-voting board observer for so long as Al-Ruwad owns at least 50% of its initial investment.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/al-ruwad-strategic-holdings-spc-governance-side-letter.docx` (passage `64997`, chunk/part `31`); also matched in 3 other doc(s): `2.0 Transaction Documents and Signing Records/2.2 Signing Ancillaries Funding and Support Agreements/project-lighthouse-al-ruwad-governance-and-information-rights-side-let.docx`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/cfius-follow-up-questions-al-ruwad-governance-rights.eml`, `9.0 Regulatory Filings and Government Inquiries/9.2 Regulatory Correspondence and Information Requests/cfius-follow-up-questions-thread-al-ruwad-governance-and-information-r.eml`
- **Matched Keys:** `50 percent`
- **Chunk / Snippet:**
> For so long as Al-Ruwad owns at least 50% of its Initial Investment, Al-Ruwad shall be entitled to designate one non-voting observer to attend meetings of the Board of the Combined Company. Al-Ruwad’s Initial Investment is $450,000,000. Al-Ruwad’s Initial Shares are expected to be 30,000,000 Class B shares. The 50% threshold is therefore ownership of at least 15,000,000 Class B shares, subject to customary adjustments for stock splits, stock dividends, combinations, reclassifications, recapitalizations, mergers or similar events affecting the Class B Common Stock.
> Al-Ruwad may designate the Al-Ruwad Observer by written notice to the Company a ...

### 308. `C-309` (C115 · practice) — GDPR notification legal conclusion
- **Gold Answer:** incident S1-INC-2024-071 appears to have required GDPR supervisory-authority notification.
- **Hops:** **2** — 2 hops (parent issue `C115` needs 4 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/s1-inc-2024-071-gdpr-notification-timing-dpo-escalation.eml` (passage `16010`, chunk/part `0`) (+1 other passage(s) in same doc)
- **Matched Keys:** `INC-2024-071`
- **Chunk / Snippet:**
> From: Meridian Group Data Protection Officer <dpo@meridianmedia.com>
> To: StreamOne Security Incident Response <security-ir@streamone.com>, StreamOne Legal Incident Response <legal-ir@streamone.com>
> Cc: Meridian Privacy Legal <privacylegal@meridianmedia.com>, Meridian UK Privacy <privacy@meridianmediauk.com>
> Date: Fri, 05 Jul 2024 16:52:00 +0100
> Subject: S1-INC-2024-071 — GDPR notification timing.
> Message-ID: <S1-INC-2024-071-GDPR-timing-202407051652@meridianmedia.com>
> Team,
> I am escalating notification timing for incident S1-INC-2024-071, the StreamOne credential-stuffing/account-takeover incident currently under DPO review.
> We received confi ...

### 309. `C-218` (C83 · practice) — Mumbai pre-signing NOC deadline
- **Gold Answer:** the Mumbai lease required a Radius Developers no-objection certificate by May 9, 2024 for the July 8, 2024 Merger Agreement signing.
- **Hops:** **2** — 2 hops (parent issue `C83` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/international-and-canada-facilities-lease-and-workspace-abstract-matri.xlsx` (passage `48688`, chunk/part `5`); also matched in 2 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-material-lease-estoppel-certificate-tracker-august-.xlsx`, `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/real-property-consent-and-estoppel-deliverables-tracker.xlsx`
- **Matched Keys:** `2024-05-09`, `2024-07-08`
- **Chunk / Snippet:**
> Facility ID (text): INT-IN-MUM-001 | Facility / Location (text): Mumbai Operations | Country (text): India | Instrument Type (text): Lease | Tenant or Licensee (text): StreamOne Media Services, LLC | Tenant Capacity / Branch (text): acting through its India operations branch | Landlord or Licensor (text): Radius Developers | Premises / Location (text): One BKC, G-Block, Bandra Kurla Complex, Mumbai 400051 | Premises Detail (text): StreamOne India Operations | Rentable Square Feet or Seats (number/text): 95000 | Annual Rent / Base Rent Amount (number/text): 420000000 | Rent Currency (text): INR | Security Deposit (number/text): 210000000 | Sec ...

### 310. `C-280` (C105 · practice) — Vistari DTC consent absence
- **Gold Answer:** no Vistari consent exists approving StreamOne direct-to-consumer availability for the overlapping FY2025 library titles in the UK, EEA, Latin America, Australia, or New Zealand.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `7.0 Content Rights Intellectual Property and Technology/7.1 Film Television and News Rights/streamone-fy2025-global-content-availability-slate-library-titles-2024.xlsx` (passage `141916`, chunk/part `5`) (+22 other passage(s) in same doc)
- **Chunk / Snippet:**
> Slate Period (text): FY2025 | Platform (text): StreamOne | Platform Operator (text): StreamOne Media Services, LLC | Content Supplier (text): Meridian Pictures, Inc. | Rights-Source Counterparty (text): Vistari Studios PLC | Title ID (text): VST-004 | Title Name (text): Azure Harbor | Included Picture Flag (boolean): TRUE | StreamOne Worldwide Availability Date (date): February 7, 2025 | Availability Month (text): February 2025 | Territory (text): Worldwide, including UK, EEA, LatAm, AU/NZ | Territory Components (text): Worldwide; United Kingdom; European Economic Area; Latin America; Australia and New Zealand | Platform Media (text): Subscri ...

### 311. `C-364` (C136 · held-out) — headquarters-sourced receipts amount
- **Gold Answer:** $1.060 billion of Cablecrest, Skyband, and PrismStream receipts were assigned to distributor-headquarters states for FY2023.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/fy2023-mbn-and-mcng-carriage-receipts-state-apportionment-methodology-.xlsx` (passage `38401`, chunk/part `1`); also matched in 1 other doc(s): `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/fy2023-mbn-and-mcng-distributor-carriage-receipts-market-sourcing-work.xlsx`
- **Matched Keys:** `1,060,000`
- **Chunk / Snippet:**
> Taxpayer parent: Subject | Meridian Media Group, Inc.: FY2023 state sourcing methodology for MBN and MCNG distributor carriage and retransmission receipts. | Party scope: Document specification
> Folder | 11.0 Tax/11.3 Apportionment, Indirect Tax and R&D Credits | Document specification
> Folder: Sourcing note | 11.0 Tax/11.3 Apportionment, Indirect Tax and R&D Credits: Distributor carriage fees sourced to customer legal address / billing address. | Document specification: Sourcing_Methodology
> Folder: Total FY2023 Cablecrest, Skyband and PrismStream carriage and retransmission receipts | 11.0 Tax/11.3 Apportionment, Indirect Tax and R&D Credits: ...

### 312. `C-336` (C126 · held-out) — IFT Al-Ruwad omission
- **Gold Answer:** the IFT ownership chart does not list Al-Ruwad Strategic Holdings SPC.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C126` needs 2 passages within 1 file)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-international-regulatory-inquiry-assessment-letter-foreign-ownersh.docx` (passage `59714`, chunk/part `50`); also matched in 2 other doc(s): `9.0 Regulatory Filings and Government Inquiries/9.1 Transaction Regulatory Filings/cma-section-109-initial-response-materials-cover-letter-and-production.docx`, `9.0 Regulatory Filings and Government Inquiries/9.2 Regulatory Correspondence and Information Requests/ift-clarification-request-meridian-latinoamerica-corporate-change-noti.docx`
- **Chunk / Snippet:**
> The IFT ownership chart does not list Al-Ruwad Strategic Holdings SPC. The IFT ownership chart does not include a separate sponsor-consortium issuance line. Any supplemental IFT response should therefore refer back to the filed IFT chart unless IFT requests additional ownership detail.
> 7.4.4 IFT Receipt
> The related receipt is Acuse de Presentacion IFT - Aviso de Cambio Corporativo Meridian Latinoamerica - 2024-08-07. The folio is IFT-OPE-2024-0807-01183. The date received is 07 de agosto de 2024. The receipt time is 10:42:18 horas, tiempo de la Ciudad de México.
> The receipt states that it is documentary receipt only and not a substantive appr ...

### 313. `C-139` (C55 · practice) — AGPL compliance absence
- **Gold Answer:** no commercial license, AGPL compliance approval, or source-publication process exists for graphdb-core in StreamOne's production recommendation service.
- **Hops:** **2** — 2 hops (parent issue `C55` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `7.0 Content Rights Intellectual Property and Technology/7.4 Software IP Engineering and Open Source/recommendation-service-open-source-license-inventory.txt` (passage `150367`, chunk/part `23`) (+2 other passage(s) in same doc)
- **Chunk / Snippet:**
> | Engines | `node: >=18.17` |
> | Notice category | `AGPL-3.0-only` |
> | Notice bundle status | Included in license inventory and notice text index. |
> Dependencies recorded for `graphdb-core@2.8.6`:
> | Dependency | Version |
> |---|---:|
> | `graph-query-planner` | `2.5.2` |
> | `mmap-buffer` | `0.9.7` |
> | `bloom-filter-native` | `2.0.5` |
> | `cursor-page-rank` | `1.6.2` |
> | `tslib` | `2.6.3` |
> Package-specific mitigation and approval fields for `graphdb-core@2.8.6`:
> | Package | Version | Mitigation Notes | Approval / Exception Reference | Follow-up Reference |
> |---|---:|---|---|---|
> | `graphdb-core` | `2.8.6` |  |  |  |
> The graphdb-core row renders the ...

### 314. `C-475` (C174 · held-out) — accelerated units
- **Gold Answer:** 22,000,000 unvested RSUs / employee stock units accelerate on a single trigger at closing.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C174` needs 4 passages within 1 file)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/employee-equity-award-treatment-and-change-in-control-settlement-model.xlsx` (passage `65164`, chunk/part `1`); also matched in 8 other doc(s): `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-employee-equity-change-in-control-settlement-ledger-july-2024.xlsx`, `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/meridian-equity-award-employer-payroll-tax-model-closing-case.xlsx`, `3.0 Capitalization Securities and Equity Awards/3.2 Equity Award Forms and Key Grants/2014-equity-incentive-plan-executive-rsu-award-form-and-change-in-cont.docx` (+5 more)
- **Matched Keys:** `22 M`
- **Chunk / Snippet:**
> [Sheet Key Inputs]
> Input ID (text) | Input Category (text) | Input Description (text) | Value (number) | Unit / Format (text) | Source / Reference (text)
> Input ID (text): INPUT-001 | Input Category (text): Settlement value | Input Description (text): Merger Consideration Value for employee-equity settlement purposes | Value (number): 15 | Unit / Format (text): USD per Class B-equivalent share | Source / Reference (text): Merger Agreement Section 1.1; Section 2.8(a)
> Input ID (text): INPUT-002 | Input Category (text): RSU units | Input Description (text): Unvested RSUs / employee stock units outstanding | Value (number): 22000000 | Unit / Forma ...

### 315. `C-390` (C145 · practice) — TP documentation absence
- **Gold Answer:** contemporaneous U.S. transfer-pricing documentation, OECD master file, and applicable local files are absent for tax years 2021, 2022, and 2023.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C145` needs 2 passages within 1 file)
- **Answering Doc:** `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/tax-document-index-open-tax-years.xlsx` (passage `47472`, chunk/part `75`)
- **Chunk / Snippet:**
> Row Type (list): No-entry marker | Workstream (text): Transfer Pricing Reports and Documentation | Tax Year (text): 2023 | Document Category (text): OECD master file | Covered Entities or Transaction Area (text): OECD master file | VDR Status (list): No entry listed | Notes or File Location (text): No OECD master file entry listed for tax year 2023.
> Row Type (list): No-entry marker | Workstream (text): Transfer Pricing Reports and Documentation | Tax Year (text): 2021 | Document Category (text): Applicable local file | Covered Entities or Transaction Area (text): Applicable local file | VDR Status (list): No entry listed | Notes or File Locat ...

### 316. `C-043` (C18 · held-out) — production-incentive debt-like exposure
- **Gold Answer:** Meridian has $269 million of debt-like exposure from recourse production-incentive monetizations and disputed or disallowed incentive claims.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.6 Content Economics Ultimates and Incentives/production-incentive-receivables-subledger-monetized-claims-status-jun.xlsx` (passage `109505`, chunk/part `17`) (+2 other passage(s) in same doc)
- **Matched Keys:** `0.269 B`
- **Chunk / Snippet:**
> Production incentive claims marked disallowed at June 30, 2024 | Disallowed | $16,000,000 | $0 | Disputed or disallowed production-incentive claims — $0 debt-like inclusion | $0 | Disputed and Disallowed Claims Register
> Reserve recorded against disputed or disallowed production incentive claims at June 30, 2024 | Disputed / Disallowed | $47,000,000 | $0 | Disputed or disallowed production-incentive claims — $0 debt-like inclusion | $0 | Reserve Summary
> Aggregate monetized and claim-status population | All statuses | $269,000,000 | $0 | Population total | $0 | $222,000,000 + $31,000,000 + $16,000,000
> [Sheet Disputed and Disallowed Claims ]
> Pro ...

### 317. `C-378` (C141 · practice) — Section 383 legal conclusion
- **Gold Answer:** the post-closing tax-attribute model omits Section 383 limitations on federal credit carryforwards.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C141` needs 2 passages within 1 file)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/federal-tax-attribute-and-ownership-change-analysis-support.xlsx` (passage `77647`, chunk/part `67`)
- **Chunk / Snippet:**
> 12 | Cash tax benefit control | Cumulative federal credit cash-tax offset | 42000000 | 80000000 | 111000000 | 136000000 | 148600000 | USD | Calculated | Equals cumulative forecast federal credit utilization
> 13 | Model conclusion | Credit carryforward exhaustion conclusion | Remaining credit carryforward fully utilized by FY2029 | Remaining credit carryforward fully utilized by FY2029 | Remaining credit carryforward fully utilized by FY2029 | Remaining credit carryforward fully utilized by FY2029 | Remaining credit carryforward fully utilized by FY2029 | text | Post-close cash-tax model | Total federal credit carryforwards exhausted by FY2029 ...

### 318. `C-063` (C26 · held-out) — missing May 31 minutes
- **Gold Answer:** executed Special Committee minutes for the May 31, 2024 meeting referenced in Ironford records are absent.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.2 Signing Ancillaries Funding and Support Agreements/meridian-special-committee-charter-and-transaction-recommendation-pack.docx` (passage `66957`, chunk/part `2`); also matched in 1 other doc(s): `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/ironford-special-committee-engagement-billing-follow-up-june-meeting-r.eml`
- **Matched Keys:** `2024-05-31`
- **Chunk / Snippet:**
> This packet has been compiled as of July 7, 2024 for inclusion in Meridian’s corporate records and signing files. It contains, among other records and reference materials, the April 19, 2024 full-board minutes forming the initial transaction committee; the June 24, 2024 executed Special Committee charter; references to Ironford Advisors LLC’s June 3, 2024 Special Committee engagement letter; the Special Committee process chronology; Special Committee minutes and resolutions for June-July 2024; and the July 7, 2024 Special Committee recommendation to the full Board of Directors of Meridian Media Group, Inc.
> The packet includes executed Special ...

### 319. `C-248` (C93 · practice) — Atlanta HMM plan not filed
- **Gold Answer:** Meridian Pictures' August 19, 2024 email says the hazardous materials management plan had not been filed with Trilith.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/atlanta-production-center-hmm-plan-removal-timing-2024-08-19.eml` (passage `52709`, chunk/part `0`); also matched in 1 other doc(s): `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/atlanta-production-center-stages-b-c-hazardous-materials-storage-asses.docx`
- **Matched Keys:** `2024-08-19`
- **Chunk / Snippet:**
> From: Meridian Pictures Facilities & EHS <facilities-ehs@meridianpictures.com>
> To: Meridian Pictures Studio Operations <studiooperations@meridianpictures.com>, Meridian Pictures Facilities Legal <facilitieslegal@meridianpictures.com>
> Date: Mon, 19 Aug 2024 09:14:00 -0400
> Subject: Atlanta HMM Plan / removal timing
> Message-ID: <20240819.091400.atlanta-hmm-removal@meridianpictures.com>
> MIME-Version: 1.0
> Content-Type: text/plain; charset=UTF-8
> Studio Ops / Facilities Legal,
> This is a status note on the HMM / hazardous materials management plan filing and removal timing for Atlanta Production Center, 2100 Riverside Parkway, Atlanta, GA 30354. Meri ...

### 320. `C-124` (C49 · practice) — Vistari localization joint ownership
- **Gold Answer:** the 2016 Vistari agreement makes Localization Materials owned 50% by Vistari and 50% by Meridian.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-pictures-manager-consent-library-distribution-operations-dele.docx` (passage `6361`, chunk/part `30`); also matched in 10 other doc(s): `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/hrv-memorandum-vistari-studios-plc-v-meridian-pictures-early-case-asse.docx`, `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/hrv-memorandum-vistari-studios-plc-v-meridian-pictures-liability-and-d.docx`, `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/vistari-answer-to-meridian-pictures-counterclaims.docx` (+7 more)
- **Matched Keys:** `50 percent`, `50 percent`
- **Chunk / Snippet:**
> 5.  Section 4.3 - Direct-to-Consumer Service Restriction for Included Pictures: Meridian may not make any Included Picture available on any direct-to-consumer service in the Territory without Vistari’s prior written approval.
> 6.  Section 4.6 - Ownership of Localization Materials: dubbing tracks, subtitle files, localized key art, localized trailers and other Localization Materials created or commissioned by Distributor are owned 50% by Distributor and 50% by Meridian.
> 7.  Section 4.7 - Restrictions on Exploitation of Localization Materials: neither party may exploit Localization Materials outside the Licensed Territory or outside the Licensed ...

### 321. `C-447` (C165 · practice) — Barrow affiliate exposure
- **Gold Answer:** the Barrow exposure extends to 68 affiliate markets through Northgate and Summit indemnity tenders and reservation-of-rights letters.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/affiliate-reservation-letters-northgate-and-summit-barrow-tenders.eml` (passage `68139`, chunk/part `1`) (+4 other passage(s) in same doc)
- **Chunk / Snippet:**
> The correspondence relates to network programming claims tied to the June 30, 2024 *On Point Sunday* broadcast, reservation of rights under the Northgate and Summit network affiliation agreements, and the announced Halcyon transaction. The attached letters are being provided for HRV’s review and for inclusion in the transaction Q&A / VDR process record. I have pulled the contract references from the affiliation agreement packet below.
> **Northgate — August 12 reservation-of-rights letter / January 1, 2022 agreement**
> The Northgate Network Affiliation Agreement effective January 1, 2022 includes Northgate Section 9.1 — Network Indemnity for Net ...

### 322. `C-405` (C150 · held-out) — streaming tax principal exposure
- **Gold Answer:** Pennsylvania, Chicago, and Washington streaming-tax principal exposure is approximately $66.1 million before interest and penalties.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/fy2023-tax-provision-and-indirect-tax-utp-support.xlsx` (passage `77765`, chunk/part `32`)
- **Matched Keys:** `66,100,000`
- **Chunk / Snippet:**
> Jurisdiction (text): Subtotal | Period Range (text): 2021 through January 1, 2024 through June 30, 2024 | Receipt Source (text): Pennsylvania, Chicago and Washington | Receipts Included (currency): $1,013,700,000 | Principal Exposure Before Interest and Penalties (currency): $66,182,000 | Formula (text): SUM of jurisdiction principal exposure before interest and penalties | Reserve Cross-Reference (text): Exact subtotal; approximately $66.1 million for narrative purposes
> Jurisdiction (text): Booked reserve | Period Range (text): FY2023 and Q2 2024 review | Receipt Source (text): FY2023 UTP Provision Summary | Receipts Included (currency): $0 ...

### 323. `C-067` (C28 · held-out) — signed sponsor commitments gap
- **Gold Answer:** signed sponsor primary commitments cover only $1.0 billion of the stated $1.5 billion Leg C primary equity injection.
- **Hops:** **2** — 2 hops (parent issue `C28` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/meridian-proxy-supplement-no-2-supplemental-transaction-disclosures.docx` (passage `8167`, chunk/part `25`); also matched in 23 other doc(s): `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/meridian-preliminary-transaction-valuation-tax-attribute-and-ownership.xlsx`, `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/sponsor-primary-investment-commitment-allocation-schedule.xlsx`, `2.0 Transaction Documents and Signing Records/2.2 Signing Ancillaries Funding and Support Agreements/meridian-special-committee-charter-and-transaction-recommendation-pack.docx` (+20 more)
- **Matched Keys:** `1 B`, `1,500,000`
- **Chunk / Snippet:**
> Leg B - Public Class B Merger | Applicable holders of Meridian Class B Common Stock | Cash-and-stock merger consideration; stated blended value of $15.00 per Class B share; aggregate value of $4,500,000,000; cash component of $2,750,000,000; stock component of $1,750,000,000 | Section 2.5; Exhibit C | Unchanged
> Leg C - Sponsor Primary Investment
> Under the Sponsor Primary Investment, the Halcyon sponsor consortium will make a primary equity injection into the post-close combined entity in the aggregate amount of $1,500,000,000. The stated Class B issuance value is $15.00 per share. The aggregate newly issued combined-entity Class B shares acro ...

### 324. `C-119` (C47 · practice) — Fothergill conditional assignment
- **Gold Answer:** Adrienne Fothergill's rights assignment is conditioned on full payment of all Fixed Compensation due under her agreement.
- **Hops:** **2** — 2 hops (parent issue `C47` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-pictures-board-minutes-talent-overall-deal-administration-upd.docx` (passage `6271`, chunk/part `22`); also matched in 2 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.4 Talent and Overall Deals/adrienne-fothergill-first-series-order-side-letter.docx`, `6.0 Commercial Contracts and Revenue Relationships/6.4 Talent and Overall Deals/adrienne-fothergill-overall-agreement.docx`
- **Chunk / Snippet:**
> The Board reviewed Section 8.2 Works Made for Hire; Conditional Assignment of the Adrienne Fothergill Overall Agreement. The meeting materials quoted the operative clause as follows:
> “Created Materials shall be deemed works made for hire for Company; to the extent any Created Materials are not works made for hire, Artist assigns such rights to Company upon Company’s full payment of all Fixed Compensation due under this Agreement.”
> The Board discussed the administrative significance of ensuring that payment calendars, contract files, and rights-management records remain aligned with the written agreement.
> The Board reviewed Section 12.4 Failur ...

### 325. `C-388` (C144 · held-out) — services TP legal conclusion
- **Gold Answer:** Meridian's cross-border services transfer-pricing policy undercompensates Meridian UK, Meridian LatAm, and Meridian AU.
- **Hops:** **2** — 2 hops (parent issue `C144` needs 4 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/master-content-localization-and-platform-services-agreement-streamone-.docx` (passage `45335`, chunk/part `73`); also matched in 1 other doc(s): `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/meridian-ip-cross-border-royalty-payment-ledger-mexico-and-australia-f.xlsx`
- **Chunk / Snippet:**
> For UK Provider, the Parties shall consider applicable VAT treatment, place-of-supply rules and reverse-charge procedures. For LatAm Provider, the Parties shall consider Mexican VAT requirements, electronic invoicing rules where applicable and any required tax documentation. For AU Provider, the Parties shall consider GST treatment and invoice requirements. The Parties shall also consider any indirect tax requirements arising from cross-border services, local registration status or changes in law.
> If an invoice is rejected or requires correction for tax compliance reasons, Provider shall issue a corrected invoice, credit note or supplemental ...

### 326. `C-215` (C82 · held-out) — Mexico City annual rent
- **Gold Answer:** the Mexico City lease annual rent is MXN 44,000,000.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-18-2024-special-meeting.docx` (passage `4073`, chunk/part `22`); also matched in 24 other doc(s): `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-written-consent-vdr-opening-and-diligence-process-autho.docx`, `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-latam-manager-consent-fy2024-mexico-distribution-budget.docx`, `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-latam-manager-consent-miami-and-mexico-city-operations-delega.docx` (+21 more)
- **Matched Keys:** `44 M`
- **Chunk / Snippet:**
> The facilities reviewed included 1290 Sixth Avenue, New York, NY 10104, Meridian’s headquarters, consisting of 620,000 square feet leased from an RXR/Vornado JV, expiring December 31, 2033, with annual rent of $58.4 million; 5555 Melrose Studios, Culver City, CA 90232, the owned Meridian Pictures studio lot, comprising 55 acres; 12100 Wilshire Blvd, Los Angeles, CA 90025, the StreamOne Los Angeles office, consisting of 210,000 square feet leased from Douglas Emmett Inc., expiring June 30, 2031, with annual rent of $14.7 million; 15 Great Marlborough Street, London W1F 7HL, the Meridian UK headquarters, consisting of 210,000 square feet leased ...

### 327. `C-398` (C148 · held-out) — Chicago receipts
- **Gold Answer:** Chicago billing-city StreamOne subscription receipts from 2021 through June 30, 2024 totaled $112.4 million.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/streamone-and-palisade-us-streaming-receipts-export-pa-chicago-wa-2021.xlsx` (passage `42101`, chunk/part `0`); also matched in 1 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/fy2023-tax-provision-and-indirect-tax-utp-support.xlsx`
- **Matched Keys:** `112,400`, `2024-06-30`
- **Chunk / Snippet:**
> [Sheet Cover_Export_Control]
> Field (text) | Value (text) | Applies To (text)
> Field (text): Workbook title | Value (text): StreamOne and Palisade US Streaming Receipts Export - PA Chicago WA 2021-H1 2024 | Applies To (text): Workbook
> Document kind | platform billing and settlement exports | Workbook
> Document kind: Effective date | platform billing and settlement exports: 2024-07-15 | Workbook: Workbook
> Folder | 11.0 Tax/11.3 Apportionment, Indirect Tax and R&D Credits | Workbook
> Billing data owner | StreamOne Media Services, LLC | Export
> Service affiliate | Palisade Networks, Inc. | Export
> Tax reporting parent | Meridian Media Group, Inc. | Ex ...

### 328. `C-076` (C31 · practice) — disclosed equity overhang
- **Gold Answer:** Schedule 4.5(a) disclosed an unvested ESOP / RSU overhang of 22,000,000 shares.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C31` needs 3 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-18-2024-special-meeting.docx` (passage `4079`, chunk/part `28`); also matched in 33 other doc(s): `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-written-consent-transaction-implementation-resolutions.docx`, `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/meridian-record-date-shareholder-list-and-transfer-agent-capitalizatio.docx`, `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/meridian-preliminary-transaction-valuation-purchase-price-allocation-s.xlsx` (+30 more)
- **Matched Keys:** `22 M`
- **Chunk / Snippet:**
> Management reviewed the treatment of Company equity awards under Section 2.8 of the Merger Agreement. The Company’s unvested ESOP / RSU overhang was approximately 22,000,000 shares. The Merger Consideration Value for employee-equity settlement purposes is $15.00 per Class B-equivalent share. Management noted that equity award categories listed in Schedule 4.5(a) include RSUs, PSUs, options, deferred stock units and director RSUs.
> The Board discussed exchange and settlement timing, tax withholding and employee communications. Action items included updating equity award holder records, preparing a tax withholding and payroll process memo, and c ...

### 329. `C-374` (C139 · practice) — unrestricted library deductions
- **Gold Answer:** management's tax model treats $612 million of recognition-period library amortization and impairment deductions as unrestricted deductions.
- **Hops:** **2** — 2 hops (parent issue `C139` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/project-lighthouse-library-tax-basis-and-built-in-loss-forecast-fy2025.xlsx` (passage `33776`, chunk/part `4`); also matched in 1 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/federal-tax-attribute-and-ownership-change-analysis-support.xlsx`
- **Matched Keys:** `0.612 B`
- **Chunk / Snippet:**
> Tab Order (number): 7 | Sheet Name (text): Forecast Deductions | Purpose (text): FY2025 through FY2029 library amortization / impairment deduction forecast | Key Outputs (text): Total FY2025-FY2029 deductions of $612,000,000 | Reviewed Date (date): 2024-07-16
> Tab Order (number): 8 | Sheet Name (text): Recognition Period Rollforward | Purpose (text): Rollforward from opening tax basis to ending unamortized tax basis after FY2029 | Key Outputs (text): Ending unamortized tax basis after FY2029 of $3,368,000,000 | Reviewed Date (date): 2024-07-16
> Tab Order (number): 9 | Sheet Name (text): Model Notes | Purpose (text): Model notes, conventions, an ...

### 330. `C-092` (C36 · held-out) — StreamOne creator units omitted
- **Gold Answer:** Schedule 4.5(a) does not list StreamOne creator units.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/agreement-and-plan-of-merger-meridian-media-group-inc-july-8-2024.docx` (passage `64868`, chunk/part `75`); also matched in 5 other doc(s): `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/meridian-media-group-disclosure-schedules-to-agreement-and-plan-of-mer.docx`, `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/schedule-4-5-a-company-capitalization-and-equity-award-overhang.xlsx`, `3.0 Capitalization Securities and Equity Awards/3.1 Capitalization and Stock Records/legacy-acquired-brand-phantom-equity-plans-palisade-streamone-trace.docx` (+2 more)
- **Chunk / Snippet:**
> All issued and outstanding shares of Company common stock have been duly authorized and validly issued and are fully paid and nonassessable. Except as set forth on Schedule 4.5(a), there are no outstanding shares of capital stock or other equity interests of the Company, and there are no outstanding securities, options, warrants, restricted stock units, performance stock units, deferred stock units, rights, commitments, agreements or arrangements obligating the Company to issue, deliver, sell, repurchase or redeem any shares of capital stock or other equity interests of the Company.
> Schedule 4.5(a) lists RSUs, PSUs, options, deferred stock un ...

### 331. `C-482` (C176 · held-out) — Halcyon copyright participation
- **Gold Answer:** HAL-MPX-2019-0422 Section 5.2 provides that copyright in each Co-Financed Picture and Co-Financed Series is owned 45% by Halcyon and 55% by Meridian.
- **Hops:** **2** — 2 hops (parent issue `C176` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `7.0 Content Rights Intellectual Property and Technology/7.1 Film Television and News Rights/halcyon-pictures-iron-vanguard-and-skyreach-output-and-co-financing-ag.docx` (passage `135558`, chunk/part `50`); also matched in 2 other doc(s): `7.0 Content Rights Intellectual Property and Technology/7.2 Franchise Co-Financing and Participations/first-amendment-to-iron-vanguard-and-skyreach-output-and-co-financing-.docx`, `7.0 Content Rights Intellectual Property and Technology/7.2 Franchise Co-Financing and Participations/iron-vanguard-and-skyreach-output-and-co-financing-agreement-hal-mpx-2.docx`
- **Matched Keys:** `45 percent`, `55 percent`, `HAL-MPX-2019-0422`
- **Chunk / Snippet:**
> Nothing in this Agreement transfers ownership of pre-existing Halcyon intellectual property to Meridian Pictures except as expressly stated in a project-specific instrument signed by Halcyon. Nothing in this Agreement transfers ownership of unrelated Meridian Pictures intellectual property to Halcyon except as expressly stated herein with respect to Co-Financed Pictures, Co-Financed Series, and approved rights in the Covered Franchises.
> 5.2 Copyright Ownership and Net Proceeds Participation
> Copyright in each Co-Financed Picture and Co-Financed Series is owned 45% by Halcyon and 55% by Meridian as tenants in common, subject to exploitation con ...

### 332. `C-206` (C78 · held-out) — Douglas Emmett operating-expense exception
- **Gold Answer:** Douglas Emmett's August 7, 2024 estoppel reserves a 2023 operating expense and tax reconciliation in the amount of $3,402,118.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-material-lease-estoppel-certificate-tracker-august-.xlsx` (passage `50429`, chunk/part `4`); also matched in 6 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/u-s-material-facilities-lease-abstract-matrix.xlsx`, `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/douglas-emmett-12100-wilshire-operating-expense-and-tax-reconciliation.xlsx`, `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/douglas-emmett-2023-operating-expense-and-tax-reconciliation-12100-wil.eml` (+3 more)
- **Matched Keys:** `3,402,118`, `2024-08-07`
- **Chunk / Snippet:**
> Tracker ID (text): EST-002 | Schedule 6.15(a) Property Name (text): 12100 Wilshire Blvd, Los Angeles | Tenant (text): StreamOne Media Services, LLC | Landlord (text): Douglas Emmett Inc. | Address (text): 12100 Wilshire Blvd, Los Angeles, CA 90025 | Rent (currency/text): $14,700,000 | Rent Currency (text): USD | Rent Amount Numeric (number): 14700000 | Rent Description (text): Annual base rent | Expiration / Expiry (date): 2031-06-30 | Estoppel Request Date (date/text): 2024-07-15 | Certificate Date (date/text): 2024-08-07 | Certificate Type (text): Landlord estoppel certificate | Addressee (text): StreamOne Media Services, LLC | Current Stat ...

### 333. `C-086` (C34 · held-out) — additional side economics
- **Gold Answer:** the Coastline/Ellery-Whitmore Class B holdings add $48.0 million of side economics beyond the $2.4 billion Class A cash buyout.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-special-committee-minutes-july-6-2024.docx` (passage `6505`, chunk/part `9`); also matched in 9 other doc(s): `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-special-committee-minutes-june-28-2024.docx`, `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/coastline-voting-support-agreement-covered-shares-approval-packet.docx`, `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/meridian-proxy-supplement-no-2-supplemental-transaction-disclosures.docx` (+6 more)
- **Matched Keys:** `48 M`, `2,400,000`
- **Chunk / Snippet:**
> The Special Committee noted several record points from the June 28, 2024 meeting. Sarah Ellery-Whitmore joined the first 22 minutes of the June 28 meeting and departed before advisor discussion continued. No final recommendation vote was taken at the June 28 meeting. At the June 28 meeting, the Special Committee authorized additional information requests concerning the proposed $2,400,000,000 Coastline Class A cash buyout, the $15.00 stated value for public Class B consideration, Contract No. HAL-MPX-2019-0422 and the $187,000,000 Halcyon advances receivable.
> The Special Committee further noted that, since the June 28 meeting, its advisors co ...

### 334. `C-387` (C144 · held-out) — TP adjustment exposure
- **Gold Answer:** applying the markup differential to 2021-2023 local service cost bases indicates a $29.5 million transfer-pricing adjustment exposure.
- **Hops:** **2** — 2 hops (parent issue `C144` needs 4 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/state-apportionment-intercompany-royalty-and-transfer-pricing-support.xlsx` (passage `79660`, chunk/part `77`)
- **Matched Keys:** `29,500`
- **Chunk / Snippet:**
> Record Type (text): Transfer-pricing adjustment calculation | Year / Date (number or date): 2021-2023 | Provider / Counterparty (text): Meridian Media UK Ltd.; Meridian Latinoamérica, S. de R.L. de C.V.; Meridian Media Australia Pty Ltd. | Recipient (text): StreamOne Media Services, LLC | Service Categories / Clause (text): Adjustment exposure using 11.2% median markup less 5.0% charged markup | Allocable Service Costs (currency): $476,000,000 | Markup / Benchmark (percentage or text): 6.2% | Charge / Adjustment Amount (currency): $29,500,000 | Support Statement (text): Transfer-pricing adjustment calculation
> [Sheet 10 Tax Document Index]
> Doc ...

### 335. `C-033` (C15 · practice) — doubtful-accounts recorded allowance
- **Gold Answer:** Meridian recorded a $31 million allowance for doubtful distributor accounts at June 30, 2024.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/distributor-accounts-receivable-aging-and-allowance-roll-forward-june-.xlsx` (passage `91441`, chunk/part `8`); also matched in 1 other doc(s): `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/distributor-ar-aging-and-allowance-detail-cablecrest-skyband-prismstre.xlsx`
- **Matched Keys:** `31 M`, `2024-06-30`
- **Chunk / Snippet:**
> Metric (text): Total policy reserve exposure on listed disputed AR | Cablecrest Communications, Inc. USD mm (number): 60 | Skyband Satellite Systems, LLC USD mm (number): 41.25 | PrismStream Digital, Inc. USD mm (number): 30.75 | Total USD mm (number): 132 | Formula / Source (text): =SUM(B5:B6), =SUM(C5:C6), =SUM(D5:D6), =SUM(E5:E6)
> Metric (text): Allowance for doubtful distributor accounts at June 30, 2024 | Cablecrest Communications, Inc. USD mm (number): 13.8 | Skyband Satellite Systems, LLC USD mm (number): 9.199999999999999 | PrismStream Digital, Inc. USD mm (number): 8 | Total USD mm (number): 31 | Formula / Source (text): Ties to Allow ...

### 336. `C-150` (C59 · practice) — legacy copyright assignment absence
- **Gold Answer:** executed copyright assignments to Meridian IP Holdings, LLC are absent for title IDs CL-014, CL-027, CL-033, CL-048, CL-052, CL-061, CL-073, and CL-084.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C59` needs 3 passages within 1 file)
- **Answering Doc:** `7.0 Content Rights Intellectual Property and Technology/7.1 Film Television and News Rights/coastline-legacy-feature-copyright-registration-and-chain-packet-cl-01.docx` (passage `134100`, chunk/part `1`) (+2 other passage(s) in same doc)
- **Matched Keys:** `CL-014`, `CL-027`, `CL-033`, `CL-048`, `CL-052`
- **Chunk / Snippet:**
> Native record source | Title-file index, copyright registration extracts, chain ledger pages and FY2023 title revenue report
> Parties and Title-File Roles
> Party | Role in Title-File Records
> Coastline Cinemas, LLC | Copyright claimant of record for listed legacy titles
> Coastline Amusements Holdings, LLC | Copyright claimant of record for listed legacy titles
> Meridian IP Holdings, LLC | Library title-file custodian
> This packet covers title IDs CL-014, CL-027, CL-033, CL-048, CL-052, CL-061, CL-073 and CL-084.
> Meridian IP Holdings, LLC maintains title-level registrations, assignments, chain ledger entries, recordation references and associated ti ...

### 337. `C-036` (C16 · held-out) — SAG-AFTRA residual audit exposure
- **Gold Answer:** the SAG-AFTRA claimed residual underpayment is $71.8 million.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.3 Legal Holds Preservation and Records Management/legal-hold-notice-sag-aftra-residuals-audit.docx` (passage `60964`, chunk/part `1`); also matched in 4 other doc(s): `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/debt-covenant-and-financing-obligation-support-june-30-2024.xlsx`, `8.0 Employment Labor and Benefits/8.4 Guilds Residuals and Collective Bargaining/guild-residual-audit-register-streaming-and-basic-cable-reuse-2021-202.xlsx`, `8.0 Employment Labor and Benefits/8.4 Guilds Residuals and Collective Bargaining/joint-guild-residuals-call-recap-streaming-reuse-audit-workstream.eml` (+1 more)
- **Matched Keys:** `71,800`
- **Chunk / Snippet:**
> Key audit-context amount | SAG-AFTRA claimed residual underpayment amount for audit-context purposes: $71.8 million
> Key settlement amount | Settlement payment referenced by the July 24, 2024 term sheet: $18.7 million
> Legal Operations record location | 13.0 Litigation, Claims and Legal Operations/13.3 Legal Holds, Preservation and Records Management
> Related legal file | 8.0 Employment, Labor and Benefits/8.4 Guilds, Residuals and Collective Bargaining for executed guild settlement term sheets
> Legal Operations maintains the full population of written legal holds and preservation instructions issued before the applicable matter trigger date for ...

### 338. `C-262` (C98 · held-out) — Skyband non-renewal absence
- **Gold Answer:** no written non-renewal notice to Skyband delivered on or before July 4, 2024 is present.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/skyband-satellite-systems-june-2024-subscriber-remittance-and-renewal-.xlsx` (passage `99504`, chunk/part `2`); also matched in 1 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/skyband-dbs-carriage-rate-exhibit-a-and-renewal-schedule.docx`
- **Matched Keys:** `2024-07-04`
- **Chunk / Snippet:**
> Control Field (text): Initial Term | Control Value (text/number/date): January 1, 2020 through December 31, 2024 | Linked Sheet or Formula (text): 02 Term Renewal Calendar initial term row | Effective Date (date): 2024-06-30
> Control Field (text): Renewal mechanics | Control Value (text/number/date): The agreement automatically renews for one additional five-year Renewal Term unless written non-renewal is delivered not later than 180 days before expiration of the Initial Term. | Linked Sheet or Formula (text): 02 Term Renewal Calendar renewal mechanics | Effective Date (date): 2024-06-30
> Control Field (text): Initial Term expiration date | Con ...

### 339. `C-410` (C152 · held-out) — contract-research inclusion
- **Gold Answer:** the FY2021-FY2023 R&D credit studies included contract-research costs as QREs at 100%.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/meridian-media-group-federal-r-d-credit-study-tax-year-2021.docx` (passage `41157`, chunk/part `53`); also matched in 3 other doc(s): `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/meridian-media-group-federal-r-d-credit-study-tax-year-2022.docx`, `11.0 Tax/11.3 Apportionment Indirect Tax and R&D Credits/meridian-media-group-federal-r-d-credit-study-tax-year-2023.docx`, `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/state-apportionment-intercompany-royalty-and-transfer-pricing-support.xlsx`
- **Matched Keys:** `100 percent`
- **Chunk / Snippet:**
> Project Code | Project Name | Operating Company / Companies | Contract-Research Costs Included in QREs | Inclusion Percentage | Contract-Research QRE Included
> S1-REC-REFRESH | StreamOne Recommendation Engine Refresh | StreamOne Media Services, LLC | $10,250,000 | 100% | $10,250,000
> S1-CAPSYNC-AUTO | Content Ops Workflow / CaptionSync Automation | StreamOne Media Services, LLC; Meridian Pictures, Inc. | $5,950,000 | 100% | $5,950,000
> S1-BILL-MIG | Subscriber Billing Migration | StreamOne Media Services, LLC | $6,200,000 | 100% | $6,200,000
> Total |  |  | $22,400,000 | 100% | $22,400,000
> 10.3 Contractor-Cost Schedule Tie to AP Support
> The follow ...

### 340. `C-403` (C149 · practice) — Washington tax legal conclusion
- **Gold Answer:** StreamOne did not collect Washington retail sales tax on digital streaming subscriptions.
- **Hops:** **2** — 2 hops (parent issue `C149` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.3 Adjusted OIBDA Forecasts and KPIs/streamone-fy2022-prepaid-subscription-and-gift-card-deferred-revenue-p.docx` (passage `89015`, chunk/part `8`)
- **Chunk / Snippet:**
> The core policy conclusion is that cash receipts from prepaid subscriptions and gift cards are initially recorded as deferred revenue until the related subscription service is delivered, the card is redeemed, or breakage is recognized under the documented policy. Revenue is not recognized solely upon receipt of cash for a prepaid subscription or gift-card sale. Cash collection creates an obligation for StreamOne to provide future subscription access or to honor stored value that may be applied to eligible subscription charges.
> Deferred revenue is relieved as StreamOne provides subscription access to the customer over the applicable service pe ...

### 341. `C-042` (C18 · held-out) — disputed or disallowed incentives
- **Gold Answer:** disputed or disallowed production incentive claims total $47 million.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.6 Content Economics Ultimates and Incentives/production-incentive-receivables-subledger-monetized-claims-status-jun.xlsx` (passage `109505`, chunk/part `17`) (+2 other passage(s) in same doc)
- **Matched Keys:** `47 M`
- **Chunk / Snippet:**
> Production incentive claims marked disallowed at June 30, 2024 | Disallowed | $16,000,000 | $0 | Disputed or disallowed production-incentive claims — $0 debt-like inclusion | $0 | Disputed and Disallowed Claims Register
> Reserve recorded against disputed or disallowed production incentive claims at June 30, 2024 | Disputed / Disallowed | $47,000,000 | $0 | Disputed or disallowed production-incentive claims — $0 debt-like inclusion | $0 | Reserve Summary
> Aggregate monetized and claim-status population | All statuses | $269,000,000 | $0 | Population total | $0 | $222,000,000 + $31,000,000 + $16,000,000
> [Sheet Disputed and Disallowed Claims ]
> Pro ...

### 342. `C-490` (C178 · held-out) — Ordway guaranteed compensation at risk
- **Gold Answer:** Marcus Ordway has $145,000,000 of remaining guaranteed compensation under his covered-studio provision schedule.
- **Hops:** **2** — 2 hops (parent issue `C178` needs 4 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/marcus-ordway-counsel-inquiry-re-change-in-control.eml` (passage `55610`, chunk/part `1`); also matched in 1 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.4 Talent and Overall Deals/marcus-ordway-overall-agreement.docx`
- **Matched Keys:** `0.145 B`
- **Chunk / Snippet:**
> For ease of reference, Section 13(c) provides that upon a Change in Control involving a Covered Studio Competitor, Artist’s exclusivity obligations are suspended unless Artist has provided prior written consent. Covered Studio Competitor is defined to include an entity holding at least 25% of financing rights in an active Meridian franchise. As noted in the letter, Halcyon’s co-financing share on Iron Vanguard is 45%, and Halcyon’s co-financing share on Skyreach is 45%. Remaining guaranteed compensation under the Section 13(c) schedule is $145,000,000.
> The letter also addresses the assignment and termination provisions in Sections 15.4 and 15 ...

### 343. `C-440` (C163 · practice) — legal hold deadline
- **Gold Answer:** Meridian's legal hold policy requires a written legal hold within three Business Days after receipt of a demand letter or written threat seeking monetary or injunctive relief.
- **Hops:** **2** — 2 hops (parent issue `C163` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.1 Privacy Governance and Data Transfers/streamone-consumer-data-deletion-and-suppression-runbook.docx` (passage `13178`, chunk/part `21`); also matched in 5 other doc(s): `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/mbn-news-app-data-retention-job-config-location-event-purge.txt`, `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/mbn-news-production-media-retention-schedule-2024.docx`, `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.2 Security Incidents and Technical Privacy Records/palisade-plus-data-retention-job-config-viewing-history-rollup.txt` (+2 more)
- **Chunk / Snippet:**
> This runbook is subject to the Meridian Legal Hold and Preservation Policy, effective January 1, 2024. Legal holds and preservation instructions control over ordinary-course deletion to the extent of the documented hold scope.
> The following provisions are controlling for deletion fulfillment:
> •  Section 2.1 — Three-Business-Day Hold Issuance Requirement, including the clause: “Upon receipt of a subpoena, demand letter, civil investigative demand or other written threat seeking monetary or injunctive relief, Legal shall issue a written legal hold to reasonably likely custodians within three Business Days.”
> •  Section 3.4 — Suspension of Auto-D ...

### 344. `C-441` (C163 · practice) — Barrow hold absence
- **Gold Answer:** no written legal hold notice was issued on or before August 20, 2024 to MBN News custodians for the Whitfield Barrow demand.
- **Hops:** **2** — 2 hops (parent issue `C163` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-barrow-demand-and-fcc-inquiry-assessment-letter-august-2024.docx` (passage `59234`, chunk/part `1`); also matched in 3 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-engagement-letter-whitfield-barrow-demand-and-fcc-media-bureau-inq.docx`, `14.0 Insurance/14.1 Policies Tail Coverage and Claims/coverage-assessment-fcc-media-bureau-letter-of-inquiry-mbn-news.docx`, `9.0 Regulatory Filings and Government Inquiries/9.2 Regulatory Correspondence and Information Requests/fcc-media-bureau-letter-of-inquiry-mbn-news-editorial-standards-and-on.docx`
- **Matched Keys:** `2024-08-20`
- **Chunk / Snippet:**
> Engagement reference | This assessment follows HRV’s outside counsel engagement dated August 20, 2024 for the Whitfield Barrow demand, On Point Sunday broadcast issues, and related FCC Media Bureau inquiry.
> Re: Whitfield Barrow Demand dated August 15, 2024; MBN News Standards & Practices Sequence-of-Events Memorandum dated August 8, 2024; FCC Media Bureau Letter of Inquiry dated August 20, 2024; June 30, 2024 On Point Sunday Interview
> Dear Gregory, Vanessa and Robert:
> 1. Opening Paragraph and Scope of Assessment
> Halberstam Reed & Voss LLP provides this assessment to Meridian Broadcast Network, LLC and Meridian Media Group, Inc. in our role as ...

### 345. `C-151` (C60 · held-out) — pre-1964 renewal evidence legal conclusion
- **Gold Answer:** exclusivity for pre-1964 legacy titles CL-101, CL-117, CL-123, CL-136, CL-142, and CL-149 cannot be confirmed without copyright renewal-chain materials.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `7.0 Content Rights Intellectual Property and Technology/7.1 Film Television and News Rights/key-franchise-and-network-title-copyright-chain-index-august-2024.docx` (passage `136940`, chunk/part `28`); also matched in 1 other doc(s): `7.0 Content Rights Intellectual Property and Technology/7.1 Film Television and News Rights/pre-1964-legacy-library-copyright-docket-excerpt-cl-101-cl-117-cl-123-.docx`
- **Matched Keys:** `CL-101`, `CL-117`, `CL-123`, `CL-136`, `CL-142`
- **Chunk / Snippet:**
> L-02 | Selected library / pre-1964 legacy library docket excerpt | Pre-1964 legacy library sample titles | CL-101, CL-117, CL-123, CL-136, CL-142 and CL-149 | LP0000142281; LP0000150044; LP0000163310; LP0000176083; LP0000182197; LP0000187712 | Pre-1964 Legacy Library Copyright Docket Excerpt - CL-101 CL-117 CL-123 CL-136 CL-142 CL-149 | July 31, 2024 | Meridian IP CL-series docket fields as maintained by Meridian IP Holdings, LLC | Meridian Pictures, Inc. and Meridian IP Holdings, LLC library chain records. Platform availability references for StreamOne Media Services, LLC and Palisade Networks, Inc. | Meridian IP Holdings, LLC | Six-Title Do ...

### 346. `C-079` (C32 · held-out) — plan reserve remaining
- **Gold Answer:** 2,500,000 shares remained available under the 2014 Equity Incentive Plan before the June 28, 2024 retention RSU grant.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/written-consent-of-compensation-committee-approving-june-2024-retentio.docx` (passage `7427`, chunk/part `14`); also matched in 2 other doc(s): `2.0 Transaction Documents and Signing Records/2.2 Signing Ancillaries Funding and Support Agreements/meridian-media-group-board-and-compensation-committee-transaction-appr.docx`, `3.0 Capitalization Securities and Equity Awards/3.2 Equity Award Forms and Key Grants/june-28-2024-retention-rsu-grant-approval-packet.docx`
- **Matched Keys:** `2,500`, `2024-06-28`
- **Chunk / Snippet:**
> Vesting tranche 2 | 50% on the 12-month anniversary of closing, subject to continued employment except as otherwise provided in individual award documentation
> Award documentation | Written or electronic award agreements authorized for issuance by Meridian officers
> Share reserve report referenced | Stock-plan administrator reserve report dated June 27, 2024, showing 2,500,000 shares remaining available before the June 28 grants
> Share Reserve Reference Summary
> The Committee materials included the stock-plan administrator reserve report dated June 27, 2024. The following table summarizes the share reserve references reviewed or furnished in conn ...

### 347. `C-392` (C146 · held-out) — royalty WHT exposure
- **Gold Answer:** Meridian LatAm and Meridian AU zero-withholding royalty payments create approximately $16.5 million of principal royalty withholding-tax exposure before interest and penalties.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/state-apportionment-intercompany-royalty-and-transfer-pricing-support.xlsx` (passage `79627`, chunk/part `44`)
- **Matched Keys:** `16,500`
- **Chunk / Snippet:**
> Record Type (text): Australia royalty withholding workpaper | Year (number): 2023 | Payor / Counterparty (text): Meridian Media Australia Pty Ltd. | Recipient (text): Meridian IP Holdings, LLC | Description (text): Australia royalty withholding remitted for payments to Meridian IP | Amount (currency): $0 | Support Statement (text): 2023 Australia royalty withholding workpaper
> Record Type (text): Australia royalty withholding workpaper note | Year (number): 2021-2023 | Payor / Counterparty (text): Meridian Media Australia Pty Ltd. | Recipient (text): Meridian IP Holdings, LLC | Description (text): No WHT accrued on Meridian IP outbound royalty ...

### 348. `C-041` (C18 · held-out) — recourse production-incentive receivables
- **Gold Answer:** outstanding monetized production-incentive receivables with recourse at June 30, 2024 were $222.0 million.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/debt-covenant-and-financing-obligation-support-june-30-2024.xlsx` (passage `77298`, chunk/part `81`); also matched in 9 other doc(s): `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/production-incentive-receivables-aging-and-reserve-roll-forward-june-3.xlsx`, `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/june-30-2024-production-incentive-receivables-and-monetization-detail.xlsx`, `4.0 Financial Reporting and Accounting/4.5 Working Capital Debt-Like Items and Legal Reserves/meridian-debt-like-items-and-net-debt-exclusions-register-june-30-2024.xlsx` (+6 more)
- **Matched Keys:** `0.222 B`, `2024-06-30`
- **Chunk / Snippet:**
> Claim Status / Summary Line (text): Outstanding monetized production-incentive receivables at June 30, 2024 | Related Entity (text): Meridian Pictures, Inc. | Monetized Indicator (text): Yes | Gross Claim Amount (USD mm) (number): 222 | Reserve Recorded (USD mm) (number): 0 | Net Carrying Amount (USD mm) (number): 222 | Expected Collection Date (date/text): Varies by claim | Recourse Trigger Date (date/text): Expected collection date + 270 days | Counterparty (text): Consolidated Bay Trust, N.A. | Linked Net-Debt Line (text): Recourse production-incentive monetization
> Claim Status / Summary Line (text): Approved monetized claims subtotal | Re ...

### 349. `C-279` (C105 · practice) — Vistari FY2025 titles count
- **Gold Answer:** StreamOne's FY2025 content slate includes 12 Vistari-exclusive library titles for worldwide streaming windows.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.6 Content Economics Ultimates and Incentives/streamone-global-library-acquisition-ultimates-fy2025-slate.xlsx` (passage `110198`, chunk/part `44`); also matched in 1 other doc(s): `7.0 Content Rights Intellectual Property and Technology/7.1 Film Television and News Rights/streamone-fy2025-global-content-availability-slate-library-titles-2024.xlsx`
- **Chunk / Snippet:**
> List Name (text): Territory | Allowed Value (text): Worldwide, including UK, EEA, LatAm and AU/NZ | Default Flag (boolean): 1 | Applies To Column (text): Title sheets: Territory
> List Name (text): Window Type | Allowed Value (text): StreamOne SVOD library window | Default Flag (boolean): 1 | Applies To Column (text): Title sheets: Window Type
> List Name (text): Window Type | Allowed Value (text): Palisade+ streaming business window | Default Flag (boolean): 0 | Applies To Column (text): Availability Window Definitions: Window Type
> List Name (text): Window Type | Allowed Value (text): Palisade premium linear business window | Default Flag (boole ...

### 350. `C-384` (C143 · practice) — transfer-pricing legal conclusion
- **Gold Answer:** the Meridian IP royalty under-accrual has state and transfer-pricing consequences.
- **Hops:** **2** — 2 hops (parent issue `C143` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/palisade-networks-contingent-consideration-tax-memorandum.docx` (passage `46984`, chunk/part `82`)
- **Chunk / Snippet:**
> The tax file should retain:
> •  Final memorandum.
> •  Acquisition Agreement.
> •  Earnout calculations.
> •  Payment records.
> •  Basis allocation schedules.
> •  Tax return forms and supporting statements.
> •  Ferran & Locke LLP review notes.
> •  Cross-reference to the separate Palisade tax attribute memorandum.
> The retained records should allow Meridian Tax to demonstrate the amount of contingent consideration recognized, the tax year of recognition, the exclusion of any interest component, the additional purchase price treatment, the asset category allocation, and the resulting federal and state basis consequences.
> 17. Conclusion
> Meridian Media Group ...

### 351. `C-060` (C25 · practice) — Coastline consent signer
- **Gold Answer:** the July 8, 2024 Coastline written consent was signed only by Sarah Ellery-Whitmore as Managing Member.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C25` needs 3 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/written-consent-of-the-managing-member-of-coastline-amusements-holding-007.docx` (passage `7686`, chunk/part `0`); also matched in 5 other doc(s): `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/written-consent-of-the-managing-member-of-coastline-amusements-holding-008.docx`, `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/coastline-amusements-holdings-managing-member-written-consent-approvin.docx`, `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/coastline-voting-support-agreement-covered-shares-approval-packet.docx` (+2 more)
- **Matched Keys:** `2024-07-08`
- **Chunk / Snippet:**
> WRITTEN CONSENT OF THE MANAGING MEMBER OF COASTLINE AMUSEMENTS HOLDINGS, LLC.
> Approving Entry into Purchase Agreement
> Records Information | 
> Entity | Coastline Amusements Holdings, LLC, a Delaware limited liability company
> Consent Date / Effective Date | July 8, 2024
> Subject | Approval of Coastline’s entry into the Purchase Agreement for the sale of Meridian Class A Common Stock
> Folder | 1.0 Corporate Organization and Governance/1.2 Board, Committee and Subsidiary Approvals
> Related Agreement | Coastline Stock Purchase Agreement - Halcyon Pictures Holdings and Coastline Amusements Holdings - Executed July 8 2024, dated July 8, 2024
> Related Mer ...

### 352. `C-165` (C65 · practice) — UK worker-status legal conclusion
- **Gold Answer:** the Meridian UK freelancer cohort creates UK employment-status and off-payroll working exposure for PAYE, national insurance, holiday pay, and worker rights.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `8.0 Employment Labor and Benefits/8.3 Contractors and Freelancers/priya-shah-digital-content-ops-freelance-services-agreement.docx` (passage `171527`, chunk/part `31`)
- **Chunk / Snippet:**
> Nothing in this Agreement creates an employment relationship, worker relationship, partnership, joint venture or agency between Priya Shah and Meridian UK. Priya Shah is not entitled to employee benefits, holiday pay, sick pay, pension contributions, redundancy payments, bonus, share plans or similar benefits unless required by law or expressly agreed in writing.
> Priya Shah must not represent herself as an employee, officer, agent or authorised representative of Meridian UK.
> 8.3 Tax Indemnity
> Priya Shah must indemnify Meridian UK against any tax, national insurance, penalties, interest, costs, expenses, assessments, claims or liabilities aris ...

### 353. `C-048` (C21 · practice) — Halcyon advances balance
- **Gold Answer:** the outstanding Halcyon advances receivable/payable balance at June 30, 2024 was $187.0 million.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C21` needs 3 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-special-committee-minutes-june-28-2024.docx` (passage `6716`, chunk/part `39`); also matched in 10 other doc(s): `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/ironford-final-special-committee-financial-presentation-july-7-2024.pptx`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/ironford-special-committee-valuation-discussion-july-6-2024.pptx`, `4.0 Financial Reporting and Accounting/4.1 Historical Financial Statements and Public Reporting/meridian-media-group-inc-form-10-q-for-quarter-ended-june-30-2024.docx` (+7 more)
- **Matched Keys:** `0.187 B`, `2024-06-30`
- **Chunk / Snippet:**
> Mr. Ironford requested a detailed schedule supporting the $187,000,000 outstanding Halcyon advances receivable. He requested that the schedule include an aging analysis, gross advances and recoupments by title, invoices, statements and payment history.
> Mr. Ironford also requested all reserves, allowances or write-down analyses relating to the receivable, whether prepared by Meridian Pictures, Meridian finance personnel, external auditors, consultants, management or advisors. He requested reconciliation of the receivable to Meridian Pictures’ books and records and Meridian’s consolidated financial records.
> The requested information also includ ...

### 354. `C-276` (C104 · held-out) — Vistari general liability cap
- **Gold Answer:** the Vistari agreement has a $25,000,000 general liability cap under Section 13.1.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C104` needs 3 passages within 1 file)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/hrv-memorandum-vistari-studios-plc-v-meridian-pictures-early-case-asse.docx` (passage `55225`, chunk/part `23`); also matched in 9 other doc(s): `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/hrv-memorandum-vistari-studios-plc-v-meridian-pictures-liability-and-d.docx`, `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/hrv-memorandum-vistari-studios-plc-v-meridian-pictures-settlement-stra.docx`, `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/vistari-matter-recoupment-cap-and-damages-summary-q2-2024.xlsx` (+6 more)
- **Matched Keys:** `25 M`
- **Chunk / Snippet:**
> Localization-materials topics should be evaluated with title, territory, asset type, source, platform and approval information. The defense should identify which localization materials were created or commissioned by Vistari, which were created or commissioned by Meridian, which were delivered to or accepted by either party, and which were used in connection with a challenged platform or sublicense. The 50/50 ownership provision must be read together with the restriction on exploitation outside the Licensed Territory or outside Licensed Media absent prior written consent.
> Relevant records include localization budgets, dubbing and subtitle ven ...

### 355. `C-285` (C107 · practice) — Cablecrest non-renewal absence
- **Gold Answer:** no Cablecrest non-renewal notice dated on or before August 22, 2024 is present.
- **Hops:** **2** — 2 hops (parent issue `C107` needs 2 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `14.0 Insurance/14.1 Policies Tail Coverage and Claims/coverage-analysis-whitfield-barrow-on-point-sunday-matter-media-liabil.docx` (passage `63031`, chunk/part `25`)
- **Matched Keys:** `2024-08-22`
- **Chunk / Snippet:**
> The $75,000,000 limit should be presented internally as a Policy term rather than a confirmed recovery amount. Likewise, the $5,000,000 retention should be identified as a per-Claim Policy term subject to Northshore’s confirmation of Claim treatment, covered Loss, defense expense, erosion, allocation, and any applicable consent or reporting provisions.
> 5.3 Notice Requirement — Section VII.A
> Meridian’s media-liability policy Section VII.A requires written notice of any Claim as soon as practicable after Risk Management or Legal becomes aware of the Claim.
> The Barrow Demand should be evaluated against Section VII.A because it is a written deman ...

### 356. `C-058` (C24 · held-out) — Class B outstanding
- **Gold Answer:** 646.25 million Class B shares were outstanding and entitled to vote.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C24` needs 3 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/inspector-of-election-final-report-special-meeting-of-stockholders-aug.xlsx` (passage `7965`, chunk/part `6`); also matched in 1 other doc(s): `1.0 Corporate Organization and Governance/1.3 Stockholder Approvals and Voting Records/meridian-special-meeting-of-stockholders-approval-packet-and-inspector.docx`
- **Matched Keys:** `646,250`
- **Chunk / Snippet:**
> Line no. (number): 1 | Security class (text): Meridian Class A Common Stock | Shares outstanding and entitled to vote (number): 41000000 | Voting population source (text): Inspector's tabulation | Meeting held date (date): 2024-08-21 | Tabulated vote categories accounted (formula/number): =SUM('05_Vote_Tabulation_by_Class'!D2:G2) | Population variance (formula/number): =G2-D2
> Line no. (number): 2 | Security class (text): Meridian Class B Common Stock | CUSIP (security identifier) (text): 58974C109 | Shares outstanding and entitled to vote (number): 646250000 | Voting population source (text): Inspector's tabulation | Meeting held date (date): ...

### 357. `C-029` (C13 · practice) — NWC peg
- **Gold Answer:** the Merger Agreement target net working capital peg is $1.205 billion.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/agreement-and-plan-of-merger-meridian-media-group-inc-july-8-2024.docx` (passage `64953`, chunk/part `160`); also matched in 5 other doc(s): `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/meridian-media-group-disclosure-schedules-to-agreement-and-plan-of-mer.docx`, `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/schedule-2-1-consideration-allocation-and-exchange-mechanics.xlsx`, `2.0 Transaction Documents and Signing Records/2.1 Merger Agreement and Core Transaction Documents/target-net-working-capital-definition-and-closing-adjustment-schedule.xlsx` (+2 more)
- **Matched Keys:** `1,205,000`
- **Chunk / Snippet:**
> The inclusion of any information in these Disclosure Schedules shall not be deemed an admission that such information is material, required to be disclosed, outside the ordinary course of business, or a violation of any Contract or Law. The headings contained in these Disclosure Schedules are included for convenience only and shall not affect the interpretation of the Agreement.
> Schedule 1.1 — Definitions and Net Working Capital Methodology
> Target Net Working Capital
> Target Net Working Capital is $1,205,000,000. The reference balance sheet date for the net working capital peg is June 30, 2024.
> Methodology
> Net Working Capital shall be calculat ...

### 358. `C-146` (C58 · held-out) — Emberfall record owner
- **Gold Answer:** the USPTO record for Emberfall U.S. Trademark Registration No. 6,102,558 shows Meridian Pictures, Inc. as owner of record.
- **Hops:** **2** — 2 hops (parent issue `C58` needs 3 facts across 2+ files; this fact itself is 1-hop)
- **Answering Doc:** `7.0 Content Rights Intellectual Property and Technology/7.3 Trademarks and Brand Control/uspto-tsdr-record-extract-kaiju-legion-and-emberfall.docx` (passage `146787`, chunk/part `3`) (+2 other passage(s) in same doc)
- **Matched Keys:** `6,102,558`
- **Chunk / Snippet:**
> 1.  Registry Record 1: Kaiju Legion, U.S. Trademark Registration No. 5,701,229.
> 2.  Registry Record 2: Emberfall, U.S. Trademark Registration No. 6,102,558.
> Summary Index of Included Trademark Records
> The following index summarizes the included trademark records and the related schedule cross-reference fields maintained in the Meridian IP Holdings, LLC registry records file.
> Record No. | Mark | U.S. Registration No. | USPTO Owner of Record | Assignment Record Summary | Goods / Services Summary | Disclosure Schedule Section 3.15(a) Cross-Reference
> Record 1 | Kaiju Legion | 5,701,229 | Meridian Pictures, Inc. | USPTO assignment history shows no ...

### 359. `C-342` (C128 · held-out) — UBO screening absence
- **Gold Answer:** no ultimate beneficial-owner chain screening was performed for Al-Ruwad as of the July 3, 2024 sanctions/KYC memorandum.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `10.0 Privacy Cybersecurity Consumer and Sanctions Compliance/10.4 Sanctions Export Controls and KYC/project-lighthouse-sponsor-kyc-memorandum-al-ruwad-strategic-holdings-.docx` (passage `23787`, chunk/part `9`) (+3 other passage(s) in same doc)
- **Matched Keys:** `2024-07-03`
- **Chunk / Snippet:**
> This memorandum records the July 3, 2024 screening entries and the memo fields maintained for Project Lighthouse sponsor KYC. The screening entries are limited to the names shown in the table above and the sanctions category reflected in the screening log. The UBO chain field and government-affiliated owner field are addressed in separate sections below, and supplemental owner screening may be performed after receipt of the full ownership chart and related certification materials.
> 5. Screening Results
> The sanctions screening results for the screened names recorded in this memorandum are set out below. These entries reflect the screening recor ...

### 360. `C-040` (C17 · practice) — accelerated payments debt-like
- **Gold Answer:** $410 million of production-vendor accelerated-payment obligations funded by CBT should be added to net debt as debt-like financing obligations.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `5.0 Debt Treasury and Financing/5.2 Vendor Financing and Incentive Monetization Programs/cbt-production-vendor-accelerated-payment-program-balance-report-2024--003.xlsx` (passage `113826`, chunk/part `4`); also matched in 1 other doc(s): `5.0 Debt Treasury and Financing/5.2 Vendor Financing and Incentive Monetization Programs/cbt-production-vendor-accelerated-payment-program-balance-report-2024-.xlsx`
- **Matched Keys:** `0.41 B`
- **Chunk / Snippet:**
> Metric (text): July 2024 newly funded approved invoices | Amount (currency, USD millions): $96.4M | Unit (text): USD millions | Formula or Link (text): Monthly Activity
> Metric (text): July 2024 repayments to CBT | Amount (currency, USD millions): $67.8M | Unit (text): USD millions | Formula or Link (text): Monthly Activity
> Metric (text): Net July 2024 balance increase | Amount (currency, USD millions): $28.6M | Unit (text): USD millions | Formula or Link (text): $96.4M minus $67.8M
> Metric (text): Beginning outstanding balance at July 1, 2024 | Amount (currency, USD millions): $410.0M | Unit (text): USD millions | Formula or Link (text): $438. ...

### 361. `C-408` (C151 · practice) — R&D reserve
- **Gold Answer:** the FIN 48 reserve for federal and state R&D credits is $4.5 million.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/fy2023-federal-rd-credit-and-section-174-utp-support.xlsx` (passage `31133`, chunk/part `2`); also matched in 1 other doc(s): `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/fy2023-fin-48-uncertain-tax-positions-rollforward.xlsx`
- **Matched Keys:** `4,500`
- **Chunk / Snippet:**
> Tax advisor / provision support party: Federal and state R&D credits reserve | Ferran & Locke LLP: 4500000 | Source register: 04_RD_Credit_Reserve_Support | Advisor assisting management with UTP support compilation: Reserve covers sampling risk and contractor documentation
> Tax advisor / provision support party: Specific internal-use software qualification reserve | Ferran & Locke LLP: 0 | Source register: 10_IUS_Qualification_Workpaper | Advisor assisting management with UTP support compilation: No specific reserve for internal-use software qualification
> Source register location | 11_Source_Register | 11_Source_Register | Register of source d ...

### 362. `C-245` (C92 · held-out) — Chicago abatement estimate
- **Gold Answer:** the 2024 hazardous materials survey estimated $6,800,000 of asbestos and PCB abatement cost for 501 North State Street.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C92` needs 2 passages within 1 file)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/remediation-cost-memorandum-wmdn-tv-chicago-hazardous-materials-abatem.docx` (passage `54134`, chunk/part `45`); also matched in 1 other doc(s): `12.0 Real Estate Facilities and Environmental/12.3 Environmental and Facilities Compliance/wmdn-tv-chicago-studios-limited-hazardous-building-materials-survey.docx`
- **Matched Keys:** `6,800`
- **Chunk / Snippet:**
> The PCB-containing fluorescent ballast quantity is based on the Studio A lighting grid. Prior to removal, the final access plan should confirm electrical isolation requirements, lockout/tagout procedures, lift or catwalk access, safe overhead work procedures, temporary lighting needs, and production schedule constraints. Removed ballasts should be inventoried and documented as part of the closeout package.
> The quantities in this appendix provide the basis for the cost estimate and should be used to develop the abatement procurement package. Any revised construction drawings, expanded demolition, newly opened concealed spaces, or additional wo ...

### 363. `C-062` (C26 · held-out) — Special Committee exclusive authority date
- **Gold Answer:** the Special Committee first received sole and exclusive negotiating authority on June 24, 2024.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-18-2024-special-meeting.docx` (passage `4090`, chunk/part `39`); also matched in 16 other doc(s): `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-5-2024-special-meeting.docx`, `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-7-2024-special-meeting.docx`, `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-july-8-2024-transaction-approval-meeting.docx` (+13 more)
- **Matched Keys:** `2024-06-24`
- **Chunk / Snippet:**
> The Special Committee remains composed of Judge Harriet Coleman, Chair; Prof. Jonathan Ives, Member; and Alicia Renwood, Member. The Board reviewed the Special Committee’s authority under the Meridian Board Written Consent - Special Committee Charter effective June 24, 2024, including the authority clause: “The Special Committee shall have the sole and exclusive power and authority to review, evaluate, negotiate, accept or reject any transaction involving Halcyon Pictures Holdings, LLC, Coastline Amusements Holdings, LLC or their respective affiliates.”
> Mr. Corliss reported that Corliss Whitfield LLP, Ironford Advisors LLC, Halberstam Reed & ...

### 364. `C-371` (C138 · held-out) — unrestricted NOL model use
- **Gold Answer:** management's model schedules unrestricted utilization of $1.487 billion of federal NOLs by FY2029.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/meridian-preliminary-transaction-valuation-tax-attribute-and-ownership.xlsx` (passage `33179`, chunk/part `47`); also matched in 4 other doc(s): `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/project-lighthouse-post-closing-cash-tax-forecast-fy2025-fy2029-signin.xlsx`, `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/project-lighthouse-section-382-ownership-change-input-sheet-signing-ca.xlsx`, `11.0 Tax/11.4 Intercompany Transfer Pricing and Withholding/palisade-networks-acquisition-tax-attribute-memorandum.docx` (+1 more)
- **Matched Keys:** `1,487,000`
- **Chunk / Snippet:**
> Attribute Category (text): Federal NOL carryforward total | Origin Tax Year (number/text): All | Originating Entity (text): Meridian Media Group, Inc. | Beginning Balance (currency): 1316300000 | Current-Year Addition (currency): 170700000 | Utilization (currency): 0 | Ending Balance (currency): 1487000000 | Expiration Year (number/text): Mixed | Indefinite-Carryforward Flag (Yes/No): Mixed | Limitation Code (text): Mixed | Federal Tax Rate (percentage): 0.21 | Gross Deferred Tax Asset (currency): 312270000 | Source Workbook (text): FY2023 Federal NOL Carryforward Schedule - Consolidated Group | Source Sheet (text): Summary | Source Line / Re ...

### 365. `C-050` (C21 · practice) — Halcyon advances debt-like treatment
- **Gold Answer:** the $187 million Halcyon co-financing advance balance should be treated as debt-like or reflected in valuation.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C21` needs 3 passages within 1 file)
- **Answering Doc:** `1.0 Corporate Organization and Governance/1.2 Board Committee and Subsidiary Approvals/meridian-board-minutes-may-23-2024-regular-meeting.docx` (passage `5005`, chunk/part `34`); also matched in 7 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/sec-voluntary-production-request-meridian-coastline-halcyon-transactio.docx`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/ironford-advisors-special-committee-fairness-valuation-model-project-l.xlsx`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/ironford-special-committee-valuation-discussion-july-6-2024.pptx` (+4 more)
- **Matched Keys:** `0.187 B`
- **Chunk / Snippet:**
> The Board reviewed the existing Halcyon–Meridian Pictures co-financing pact executed April 22, 2019, identified as Contract No. HAL-MPX-2019-0422. The pact covers Iron Vanguard and Skyreach, with Halcyon as a 45% co-financier. Management noted that co-financing materials would need to identify participation rights, approvals, accounting treatment, distribution rights and any restrictions relevant to process planning.
> The Board also asked that the strategic review data-room tracker include Meridian Pictures advances receivable reporting, including the $187 million advances receivable balance reflected as of June 30, 2024 in the data-room sched ...

### 366. `C-035` (C16 · held-out) — WGA residual audit exposure
- **Gold Answer:** the WGA claimed residual underpayment is $62.4 million.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `11.0 Tax/11.2 Tax Provision Attributes and Transaction Tax Models/q2-2024-tax-contingency-update-and-open-year-utp-summary.xlsx` (passage `34665`, chunk/part `10`); also matched in 12 other doc(s): `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/wga-residuals-audit-notice-for-streaming-and-basic-cable-reuse.eml`, `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/guild-residual-claims-executed-settlement-term-sheets-july-2024.docx`, `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/hrv-engagement-letter-guild-residuals-and-short-form-writer-matters.docx` (+9 more)
- **Matched Keys:** `62,400`
- **Chunk / Snippet:**
> SRC-002 | Q2 2024 Interim Tax Provision Workbook | Tax provision workpapers and UTP schedules | 2024-06-30 | Meridian Media Group, Inc.; Ferran & Locke LLP | Interim ASC 740 provision for quarter and six months ended June 30, 2024 | Q2_2024_Reserve_Import; Q2_to_Open_Year_Reconciliation; Open_Year_Status_Summary | Q2 total reserve 73087000 | 11.0 Tax/11.2 Tax Provision, Attributes and Transaction Tax Models | Used for Q2 reserve reconciliation
> SRC-003 | WGA Residuals Audit Notice - 2021-2023 Streaming and Basic Cable Reuse | Guild audit correspondence | 2024-06-20 | Writers Guild of America; Meridian Pictures, Inc.; StreamOne Media Services, ...

### 367. `C-454` (C167 · practice) — Cavalry cure deadline
- **Gold Answer:** Cavalry's August 19, 2024 cure notice sets a September 3, 2024 cure deadline.
- **Hops:** **1** — 1 hop / multi-passage (parent issue `C167` needs 4 passages within 1 file)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.1 Active Litigation and Threatened Claims/post-signing-claims-and-regulatory-inquiry-matter-log-august-2024.xlsx` (passage `57000`, chunk/part `8`); also matched in 5 other doc(s): `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/cavalry-toys-marketing-support-settlement-correspondence-dated-august-.docx`, `14.0 Insurance/14.1 Policies Tail Coverage and Claims/cavalry-toys-marketing-support-cure-notice-claim-notice-to-ip-licensin.eml`, `2.0 Transaction Documents and Signing Records/2.3 Advisor Engagements and Deal Process Materials/cavalry-toys-settlement-correspondence-marketing-support.eml` (+2 more)
- **Matched Keys:** `2024-08-19`, `2024-09-03`
- **Chunk / Snippet:**
> PS-007 | 2024-08-19 | Counterparty cure notice | Cavalry Toys correspondence regarding February 2024 settlement marketing-support obligations for Iron Vanguard and Kaiju Legion dated August 19, 2024 | Cavalry Toys & Consumer Products, Inc. | Meridian IP / Meridian Pictures franchise licensing | Halberstam Reed & Voss LLP | 2024-09-03 | Cure alleged marketing-support shortfall for Kaiju Legion and Iron Vanguard licensed toy-line marketing support | Tracking field open; legal operations follow-up pending under Merger Agreement Section 6.5(a) | No accrual determination in intake log | Confirm qualifying support booked to date and draft cure resp ...

### 368. `C-261` (C98 · held-out) — Skyband auto-renewal term
- **Gold Answer:** Skyband auto-renewal extends the agreement from January 1, 2025 through December 31, 2029.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `4.0 Financial Reporting and Accounting/4.4 Revenue Receivables and Reserves/skyband-satellite-systems-june-2024-subscriber-remittance-and-renewal-.xlsx` (passage `99514`, chunk/part `12`); also matched in 2 other doc(s): `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/skyband-dbs-carriage-rate-exhibit-a-and-renewal-schedule.docx`, `6.0 Commercial Contracts and Revenue Relationships/6.1 Distribution Carriage and Affiliate Agreements/skyband-satellite-systems-dbs-carriage-agreement.docx`
- **Matched Keys:** `2025-01-01`, `2029-12-31`
- **Chunk / Snippet:**
> Term Line (text): Renewal Contract Year 2025 | Agreement Party Set (text): Meridian Broadcast Network, LLC; Meridian Cable Networks Group, LLC; Skyband Satellite Systems, LLC | Term Name (text): Renewal Term | Term Start Date (date): 2025-01-01 | Term End Date (date): 2029-12-31 | Renewal Count (number): 1 | Renewal Term Length (text): five years | Renewal Mechanics (text): Automatic Renewal Term year one billing period. | Contract Year (number): 2025 | Contract Year Start Date (date): 2025-01-01 | Contract Year End Date (date): 2025-12-31 | Rate Rule (text): $3.28 multiplied by 1.02 equals $3.3456 monthly per-subscriber license fee | Status ...

### 369. `C-096` (C38 · held-out) — StreamOne earnout amount
- **Gold Answer:** the StreamOne subscriber earnout payment is $175,000,000 if Paid Subscribers as of June 30, 2024 are at least 72,000,000.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `13.0 Litigation Claims and Legal Operations/13.2 Government Inquiries and Settlement Records/streamone-founder-sellers-earnout-settlement-proposal-dated-august-6-2.docx` (passage `60176`, chunk/part `12`); also matched in 9 other doc(s): `4.0 Financial Reporting and Accounting/4.2 Management Accounts General Ledger and Segment Reporting/acquired-brand-earnout-and-kpi-standardization-policy-fy2023-applicati.docx`, `6.0 Commercial Contracts and Revenue Relationships/6.5 Acquisition Agreements and Earnouts/2024-07-10-controller-email-streamone-june-kpi-earnout-package.eml`, `6.0 Commercial Contracts and Revenue Relationships/6.5 Acquisition Agreements and Earnouts/streamone-acquisition-agreement-amendment-no-1-earnout-administration.docx` (+6 more)
- **Matched Keys:** `0.175 B`, `72 M`, `2024-06-30`
- **Chunk / Snippet:**
> “Definitive Settlement Documentation” means a written settlement agreement and mutual release, together with any required certificates, payment-direction documents, tax forms, approvals, acknowledgments, and related instruments, executed and delivered by StreamOne Media Services, LLC, Meridian Media Group, Inc., and StreamOne Founder Seller Representative LLC. No draft, markup, email, oral statement, acknowledgment of receipt, or negotiation history will constitute Definitive Settlement Documentation.
> Earnout Payment.  “Earnout Payment” means the subscriber earnout payment under the Acquisition Agreement that equals $175,000,000 if Paid Subsc ...

### 370. `C-223` (C84 · held-out) — Vancouver non-recapture agreement absence
- **Gold Answer:** no executed consent, waiver, or non-recapture agreement from Vancouver Film Studios Ltd. exists.
- **Hops:** **1** — 1 hop (single passage)
- **Answering Doc:** `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/international-and-canada-facilities-lease-and-workspace-abstract-matri.xlsx` (passage `48689`, chunk/part `6`); also matched in 2 other doc(s): `12.0 Real Estate Facilities and Environmental/12.1 Property Schedules Leases and Title/project-lighthouse-material-lease-estoppel-certificate-tracker-august-.xlsx`, `12.0 Real Estate Facilities and Environmental/12.2 Landlord Correspondence Estoppels and Consents/vancouver-film-studios-consent-process-correspondence-555-brooksbank-a.eml`
- **Chunk / Snippet:**
> Facility ID (text): CAN-BC-VAN-001 | Facility / Location (text): Vancouver Production | Country (text): Canada | Instrument Type (text): Lease | Tenant or Licensee (text): Meridian Pictures, Inc. | Landlord or Licensor (text): Vancouver Film Studios Ltd. | Premises / Location (text): 555 Brooksbank Avenue, North Vancouver, BC V7J 3S5 | Premises Detail (text): Stages 2, 3 and 4 and ancillary production offices | Rentable Square Feet or Seats (number/text): 90000 | Annual Rent / Base Rent Amount (number/text): 5600000 | Rent Currency (text): CAD | Initial Term Start (date): 2021-01-01 | Term Expiry / Expiration (date): 2028-12-31 | Primary Assi ...
