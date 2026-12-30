# Phase 3: extraction evaluation against CUAD

Spec 8.3, measurement 1. 30 contracts, extraction model `gpt-5.4-mini`, generated 2026-12-09 by `uv run python -m contract_graphrag.evaluation.extraction_eval`.

Each graph is normalized as the load writes it to Neo4j, then compared field by field with the CUAD annotations in `master_clauses.csv`. Precision: of the facts extracted, the share CUAD also has. Recall: of the facts CUAD has, the share extracted. Counts are summed over all contracts first.

| Field | Precision | Recall | Matched | Extra | Missed |
|---|---|---|---|---|---|
| parties | 97% | 95% | 60 | 2 | 3 |
| agreement_date | 90% | 79% | 19 | 2 | 5 |
| effective_date | 100% | 91% | 21 | 0 | 2 |
| expiration_date | 100% | 25% | 3 | 0 | 9 |
| governing_law | 100% | 100% | 24 | 0 | 0 |
| clauses | 78% | 72% | 131 | 37 | 51 |

## Clause check

Every extracted clause is checked by a second LLM call (`clause_check`, Task 6b): does the passage answer its category's CUAD question with yes? Clauses that do not fit are dropped. Clauses as extracted, before the check:

| Clauses | Precision | Recall | Matched | Extra | Missed |
|---|---|---|---|---|---|
| before the check | 64% | 87% | 158 | 88 | 24 |
| after the check | 78% | 72% | 131 | 37 | 51 |

Why the check, how it was tuned and where it still errs: `docs/evaluation/clause-check.md`.

Not measured: whom a clause binds or benefits (`BINDS`, `BENEFITS`). CUAD says which clause categories a contract has, not their direction; only the hand-written Vitamin Shoppe graph (spec 4.6) checks those.

## Extraction health

- Facts dropped by the checks (quote not in its chunk, unknown party, value not in its quote): 494 of 1228 (40%).
- Duplicate entity rate: 2 of 31 parties (6%) are in a candidate pair (names at least 85% alike, or one inside the other):
  - VerticalNet Enterprises LLC / VerticalNet, Inc.

## Per contract

Extra: extracted, not in CUAD. Missed: in CUAD, not extracted.

- `BELLRINGBRANDS,INC_02_07_2020-EX-10.18-MASTER SUPPLY AGREEMENT`
  - expiration_date: extra -; missed ['2024-10-31']
  - clauses: extra ['Minimum Commitment', 'Price Restrictions']; missed -
- `BellringBrandsInc_20190920_S-1_EX-10.12_11817081_EX-10.12_Manufacturing Agreement1`
  - clauses: extra ['Change Of Control', 'Ip Ownership Assignment', 'Volume Restriction']; missed -
- `BellringBrandsInc_20190920_S-1_EX-10.12_11817081_EX-10.12_Manufacturing Agreement2`: all fields match
- `BellringBrandsInc_20190920_S-1_EX-10.12_11817081_EX-10.12_Manufacturing Agreement3`
  - parties: extra -; missed ['heritage and premier']
- `BellringBrandsInc_20190920_S-1_EX-10.12_11817081_EX-10.12_Manufacturing Agreement4`: all fields match
- `BravatekSolutionsInc_20170418_8-K_EX-10.1_10205739_EX-10.1_Reseller Agreement`
  - agreement_date: extra -; missed ['2017-04-07']
  - clauses: extra -; missed ['Revenue/Profit Sharing']
- `CardlyticsInc_20180112_S-1_EX-10.16_11002987_EX-10.16_Maintenance Agreement1`
  - agreement_date: extra -; missed ['2010-11-04']
  - clauses: extra ['Exclusivity', 'Price Restrictions']; missed ['Anti-Assignment', 'Audit Rights', 'Cap On Liability', 'Ip Ownership Assignment', 'Irrevocable Or Perpetual License', 'License Grant', 'Non-Transferable License', 'Source Code Escrow', 'Third Party Beneficiary']
- `CardlyticsInc_20180112_S-1_EX-10.16_11002987_EX-10.16_Maintenance Agreement2`
  - parties: extra ['enter company name']; missed ['supplier']
  - clauses: extra ['Price Restrictions']; missed -
- `CardlyticsInc_20180112_S-1_EX-10.16_11002987_EX-10.16_Maintenance Agreement3`
  - agreement_date: extra ['2011-03-03']; missed ['2011-03-04']
- `CardlyticsInc_20180112_S-1_EX-10.16_11002987_EX-10.16_Maintenance Agreement4`
  - clauses: extra -; missed ['Warranty Duration']
- `ChinaRealEstateInformationCorp_20090929_F-1_EX-10.32_4771615_EX-10.32_Content License Agreement`
  - clauses: extra ['Non-Disparagement']; missed ['Exclusivity', 'License Grant', 'Most Favored Nation']
- `FEDERATEDGOVERNMENTINCOMESECURITIESINC_04_28_2020-EX-99.SERV AGREE-SERVICES AGREEMENT`
  - clauses: extra ['Termination For Convenience']; missed -
- `FEDERATEDGOVERNMENTINCOMESECURITIESINC_04_28_2020-EX-99.SERV AGREE-SERVICES AGREEMENT_AMENDMENT`: all fields match
- `FEDERATEDGOVERNMENTINCOMESECURITIESINC_04_28_2020-EX-99.SERV AGREE-SERVICES AGREEMENT_POWEROF`
  - clauses: extra -; missed ['Anti-Assignment']
- `FEDERATEDGOVERNMENTINCOMESECURITIESINC_04_28_2020-EX-99.SERV AGREE-SERVICES AGREEMENT_SECONDAMENDMENT`: all fields match
- `GSVINC_05_15_1998-EX-10-SPONSORSHIP AGREEMENT`
  - clauses: extra ['Joint Ip Ownership', 'No-Solicit Of Customers', 'Post-Termination Services', 'Uncapped Liability']; missed ['Non-Compete']
- `INTELLIGENTHIGHWAYSOLUTIONS,INC_01_18_2018-EX-10.1-Strategic Alliance Agreement`
  - effective_date: extra -; missed ['2018-01-10']
  - clauses: extra -; missed ['Minimum Commitment']
- `ImpresseCorp_20000322_S-1A_EX-10.11_5199234_EX-10.11_Co-Branding Agreement`
  - expiration_date: extra -; missed ['2001-06-03']
  - clauses: extra ['Price Restrictions']; missed ['License Grant', 'Non-Compete', 'Uncapped Liability']
- `InvendaCorp_20000828_S-1A_EX-10.2_2588206_EX-10.2_Co-Branding Agreement`
  - clauses: extra ['Exclusivity', 'Termination For Convenience']; missed ['Affiliate License-Licensee', 'Anti-Assignment', 'Competitive Restriction Exception', 'Non-Compete', 'Revenue/Profit Sharing']
- `LEJUHOLDINGSLTD_03_12_2014-EX-10.34-INTERNET CHANNEL COOPERATION AGREEMENT`
  - agreement_date: extra -; missed ['2010-04-29']
  - effective_date: extra -; missed ['2010-04-29']
  - expiration_date: extra -; missed ['2014-08-01']
  - clauses: extra ['License Grant', 'Post-Termination Services', 'Price Restrictions', 'Revenue/Profit Sharing']; missed ['Exclusivity', 'Non-Compete']
- `LeadersonlineInc_20000427_S-1A_EX-10.8_4991089_EX-10.8_Co-Branding Agreement`
  - clauses: extra ['Change Of Control', 'Exclusivity', 'Post-Termination Services']; missed ['Non-Compete', 'Uncapped Liability']
- `LejuHoldingsLtd_20140121_DRS (on F-1)_EX-10.26_8473102_EX-10.26_Content License Agreement1`
  - clauses: extra ['Non-Disparagement', 'Price Restrictions']; missed ['Affiliate License-Licensee', 'Exclusivity', 'Most Favored Nation']
- `LejuHoldingsLtd_20140121_DRS (on F-1)_EX-10.26_8473102_EX-10.26_Content License Agreement2`: all fields match
- `N2KINC_10_16_1997-EX-10.16-SPONSORSHIP AGREEMENT`
  - expiration_date: extra -; missed ['1999-09-23']
  - clauses: extra ['Post-Termination Services']; missed ['Cap On Liability', 'Uncapped Liability']
- `NETGROCERINC_07_31_1998-EX-10.15-SPONSORSHIP AGREEMENT`
  - expiration_date: extra -; missed ['1999-12-15']
  - clauses: extra ['Change Of Control', 'Post-Termination Services']; missed ['Audit Rights', 'Cap On Liability', 'Competitive Restriction Exception', 'Non-Compete']
- `NeoformaInc_19991202_S-1A_EX-10.26_5224521_EX-10.26_Co-Branding Agreement`
  - expiration_date: extra -; missed ['2001-11-19']
  - clauses: extra ['Price Restrictions', 'Rofr/Rofo/Rofn']; missed ['Ip Ownership Assignment', 'Uncapped Liability', 'Volume Restriction']
- `PaperexchangeComInc_20000322_S-1A_EX-10.4_5202103_EX-10.4_Co-Branding Agreement`
  - agreement_date: extra ['1999-09-30']; missed -
  - expiration_date: extra -; missed ['2003-09-30']
  - clauses: extra -; missed ['Ip Ownership Assignment', 'Minimum Commitment', 'Uncapped Liability', 'Volume Restriction']
- `SIBANNAC,INC_12_04_2017-EX-2.1-Strategic Alliance Agreement`
  - expiration_date: extra -; missed ['2018-11-30']
  - clauses: extra -; missed ['Minimum Commitment']
- `VERTICALNETINC_04_01_2002-EX-10.19-MAINTENANCE AND SUPPORT AGREEMENT`
  - parties: extra ['verticalnet enterprises']; missed ['vertical enterprises llc formerly known as tradeum inc which d b a verticalnet solutions']
  - expiration_date: extra -; missed ['2003-03-31']
  - clauses: extra ['Ip Ownership Assignment', 'Post-Termination Services', 'Uncapped Liability']; missed ['Cap On Liability', 'Change Of Control', 'Unlimited/All-You-Can-Eat-License', 'Volume Restriction', 'Warranty Duration']
- `VITAMINSHOPPECOMINC_09_13_1999-EX-10.26-SPONSORSHIP AGREEMENT`
  - agreement_date: extra -; missed ['1998-09-23']
  - clauses: extra ['Exclusivity', 'Post-Termination Services', 'Revenue/Profit Sharing']; missed -
