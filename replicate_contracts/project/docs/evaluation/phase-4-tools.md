# Phase 4: the tools on the full graph

Written by `uv run python -m contract_graphrag.chat.tools.check`: the questions of spec 5.2, each through its tool path, on the 30 contracts in Neo4j and OpenArch. Size is the JSON the LLM would read (about 4 characters per token).

| # | Tool | Arguments | Shape (spec 5) | Size (chars) |
|---|---|---|---|---|
| 1 | `search_chunks` | query='Who owns the user data in the Vitamin Shoppe agreement?', k=5 | ok | 6,879 |
| 2 | `get_graph_context` | chunk_ids=[5 ids], hops=2 | ok | 6,030 |
| 3 | `filter_contracts` | party='Excite', clause_category='Anti-Assignment', side='BINDS' | ok | 2,387 |
| 4 | `filter_contracts` | party='Excite', jurisdiction='California' | ok | 1,868 |
| 5 | `get_contract_details` | doc_id='461a7f79-4ccc-48c2-b40c-e7c09e45b4a9' | ok | 4,038 |
| 6 | `get_contract_details` | doc_id='5d055f3c-2cb5-410d-8ae7-1f32f9a99df3' | ok | 3,384 |
| 7 | `search_chunks` | query='Which agreement caps liability for damages?', k=5 | ok | 5,684 |
| 8 | `get_graph_context` | chunk_ids=[5 ids], hops=1 | ok | 2,084 |
| 9 | `get_contract_details` | doc_id='0380386b-222d-4c04-bd7c-645c9f8360b2' | ok | 6,460 |

## Who owns the user data in the Vitamin Shoppe agreement?

**1. `search_chunks`**

```json
{
 "chunks": [
  {
   "text": "EXHIBIT 10.26\n\nSPONSORSHIP AGREEMENT This agreement (\"Agreement\") is entered into as of th…",
   "chunk_id": "a4d5c206-2a7f-52c0-9682-76936e062823",
   "doc_id": "461a7f79-4ccc-48c2-b40c-e7c09e45b4a9",
   "score": 0.032786883
  },
  {
   "text": "EXHIBIT D\nCLIENT'S COMPETITORS\n\n| Acta Pharmacal | Nutritional Warehouse |\n|---|---|\n| All…",
   "chunk_id": "6319995b-414b-596f-a4d5-fc0b10c945de",
   "doc_id": "461a7f79-4ccc-48c2-b40c-e7c09e45b4a9",
   "score": 0.032258064
  },
  {
   "text": "EXHIBIT C\nANNUAL IMPRESSION DELIVERY SCHEDULE\n\nVitamin Shoppe Industries\nWC/Excite Placeme…",
   "chunk_id": "07dc566c-1863-546d-9db6-1d4ee9872de2",
   "doc_id": "461a7f79-4ccc-48c2-b40c-e7c09e45b4a9",
   "score": 0.03076923
  },
  {
   "text": " Counterparts. This Agreement may be executed in counterparts, each of which will serve to…",
   "chunk_id": "04d3d343-7f68-565b-b885-c4a8f3220105",
   "doc_id": "461a7f79-4ccc-48c2-b40c-e7c09e45b4a9",
   "score": 0.030076887
  },
  "…"
 ]
}
```

**2. `get_graph_context`**

```json
{
 "statements": [
  "Excite, Inc. -PARTY_TO (as Excite)-> Contract 'Sponsorship Agreement' (doc_id 461a7f79-4cc…",
  "Vitamin Shoppe Industries Inc. -PARTY_TO (as Client)-> Contract 'Sponsorship Agreement' (d…",
  "Contract 'E-Centives - Excite@Home Co-Branding Agreement' (doc_id 0380386b-222d-4c04-bd7c-…",
  "Contract 'E-Centives - Excite@Home Co-Branding Agreement' (doc_id 0380386b-222d-4c04-bd7c-…",
  "…"
 ],
 "truncated": false,
 "chunks_without_facts": [
  "6319995b-414b-596f-a4d5-fc0b10c945de",
  "07dc566c-1863-546d-9db6-1d4ee9872de2",
  "04d3d343-7f68-565b-b885-c4a8f3220105"
 ],
 "hint": "No graph facts for the chunks in chunks_without_facts. Use get_contract_details with the d…"
}
```

## How many contracts bind Excite to an anti-assignment clause?

**3. `filter_contracts`**

```json
{
 "count": 4,
 "contracts": [
  {
   "doc_id": "1687e23c-2633-4f28-af38-f8dc7c4db812",
   "title": "Sponsorship Agreement",
   "counterparties": [
    "CyberShop"
   ],
   "jurisdiction": "New York",
   "chunk_ids": [
    "c33d7fe5-839f-5915-90a5-82fe0b1c5331"
   ],
   "quotes": [
    {
     "chunk_id": "c33d7fe5-839f-5915-90a5-82fe0b1c5331",
     "text": "Neither party may assign this Agreement, in whole or in part, without the other party's wr…"
    }
   ]
  },
  {
   "doc_id": "461a7f79-4ccc-48c2-b40c-e7c09e45b4a9",
   "title": "Sponsorship Agreement",
   "counterparties": [
    "Vitamin Shoppe Industries Inc."
   ],
   "jurisdiction": "California",
   "chunk_ids": [
    "60e0caa2-6f15-5582-9d8d-ce4573ca80ce"
   ],
   "quotes": [
    {
     "chunk_id": "60e0caa2-6f15-5582-9d8d-ce4573ca80ce",
     "text": "Neither party may assign this Agreement, in whole or in part, without the other party's wr…"
    }
   ]
  },
  {
   "doc_id": "5d055f3c-2cb5-410d-8ae7-1f32f9a99df3",
   "title": "Sponsorship Agreement",
   "counterparties": [
    "NetGrocer, Inc."
   ],
   "jurisdiction": "California",
   "chunk_ids": [
    "83605a41-bf25-50f3-8889-20ad1e653a97"
   ],
   "quotes": [
    {
     "chunk_id": "83605a41-bf25-50f3-8889-20ad1e653a97",
     "text": "Neither party may assign this Agreement, in whole or in part, without the other party's wr…"
    }
   ]
  },
  {
   "doc_id": "73d6a746-522e-4dd2-ad20-d2a4c2d248b7",
   "title": "Sponsorship Agreement",
   "counterparties": [
    "N2K Inc."
   ],
   "jurisdiction": "New York",
   "chunk_ids": [
    "f99b62c4-89cd-5d1f-84b7-a01b8dd1b1e7"
   ],
   "quotes": [
    {
     "chunk_id": "f99b62c4-89cd-5d1f-84b7-a01b8dd1b1e7",
     "text": "Neither party may assign this Agreement, in whole or in part, without the other party's wr…"
    }
   ]
  }
 ],
 "hint": null
}
```

## What obligations does Excite have in contracts governed by California law?

**4. `filter_contracts`**

```json
{
 "count": 2,
 "contracts": [
  {
   "doc_id": "461a7f79-4ccc-48c2-b40c-e7c09e45b4a9",
   "title": "Sponsorship Agreement",
   "counterparties": [
    "Vitamin Shoppe Industries Inc."
   ],
   "jurisdiction": "California",
   "chunk_ids": [
    "a4d5c206-2a7f-52c0-9682-76936e062823",
    "60e0caa2-6f15-5582-9d8d-ce4573ca80ce"
   ],
   "quotes": [
    {
     "chunk_id": "a4d5c206-2a7f-52c0-9682-76936e062823",
     "text": "This agreement (\"Agreement\") is entered into as of the 23rd day of September 1998 (\"Effect…"
    },
    {
     "chunk_id": "60e0caa2-6f15-5582-9d8d-ce4573ca80ce",
     "text": "This Agreement will be governed by and construed in accordance with the laws of the State …"
    }
   ]
  },
  {
   "doc_id": "5d055f3c-2cb5-410d-8ae7-1f32f9a99df3",
   "title": "Sponsorship Agreement",
   "counterparties": [
    "NetGrocer, Inc."
   ],
   "jurisdiction": "California",
   "chunk_ids": [
    "b1cab95b-ec4d-53f0-860a-cf7546e7a72e",
    "83605a41-bf25-50f3-8889-20ad1e653a97"
   ],
   "quotes": [
    {
     "chunk_id": "b1cab95b-ec4d-53f0-860a-cf7546e7a72e",
     "text": "This agreement (\"Agreement\") is entered into as of the 15th day of December, 1997 (\"Effect…"
    },
    {
     "chunk_id": "83605a41-bf25-50f3-8889-20ad1e653a97",
     "text": "This Agreement will be governed by and construed in accordance with the laws of the State …"
    }
   ]
  }
 ],
 "hint": null
}
```

**5. `get_contract_details`**

```json
{
 "doc_id": "461a7f79-4ccc-48c2-b40c-e7c09e45b4a9",
 "title": "Sponsorship Agreement",
 "contract_type": "Sponsorship",
 "agreement_date": null,
 "effective_date": "1998-09-23",
 "expiration_date": null,
 "term_text": "Client will be promoted as the preferred and dominant reseller of Vitamins in the Shopping…",
 "auto_renew": null,
 "notice_period_days": null,
 "jurisdiction": "California",
 "parties": [
  {
   "name": "Excite, Inc.",
   "role": "Excite"
  },
  {
   "name": "Vitamin Shoppe Industries Inc.",
   "role": "Client"
  }
 ],
 "clauses": [
  {
   "category": "Anti-Assignment",
   "text": "Neither party may assign this Agreement, in whole or in part, without the other party's wr…",
   "chunk_id": "60e0caa2-6f15-5582-9d8d-ce4573ca80ce",
   "binds": [
    "Vitamin Shoppe Industries Inc.",
    "Excite, Inc."
   ],
   "benefits": [
    "Vitamin Shoppe Industries Inc.",
    "Excite, Inc."
   ]
  },
  {
   "category": "Cap On Liability",
   "text": "EXCEPT UNDER SECTIONS 13(a) AND 13(b), THE LIABILITY OF EITHER PARTY FOR DAMAGES OR ALLEGE…",
   "chunk_id": "5e71f243-2fdc-58b6-b751-afadd92a21d9",
   "binds": [
    "Excite, Inc.",
    "Vitamin Shoppe Industries Inc."
   ],
   "benefits": [
    "Excite, Inc.",
    "Vitamin Shoppe Industries Inc."
   ]
  },
  {
   "category": "Exclusivity",
   "text": "Client will be promoted as the preferred and dominant reseller of Vitamins in the Health C…",
   "chunk_id": "7c8393e3-a503-5f16-8e19-331d843f7e4f",
   "binds": [
    "Vitamin Shoppe Industries Inc.",
    "Excite, Inc."
   ],
   "benefits": [
    "Excite, Inc.",
    "Vitamin Shoppe Industries Inc."
   ]
  },
  {
   "category": "License Grant",
   "text": "Each party hereby grants to the other a non-exclusive, limited license to use its trademar…",
   "chunk_id": "0eab1602-0b39-5b5a-9f06-56c04e314ffd",
   "binds": [
    "Vitamin Shoppe Industries Inc.",
    "Excite, Inc."
   ],
   "benefits": [
    "Vitamin Shoppe Industries Inc.",
    "Excite, Inc."
   ]
  },
  "…"
 ],
 "amends": [],
 "amended_by": [],
 "hint": "Not in the graph: agreement_date, expiration_date. This means the extraction did not find …"
}
```

**6. `get_contract_details`**

```json
{
 "doc_id": "5d055f3c-2cb5-410d-8ae7-1f32f9a99df3",
 "title": "Sponsorship Agreement",
 "contract_type": "Sponsorship",
 "agreement_date": "1997-12-15",
 "effective_date": "1997-12-15",
 "expiration_date": null,
 "term_text": "For the term of this Agreement, Excite will display a text and/or graphic link (consistent…",
 "auto_renew": null,
 "notice_period_days": null,
 "jurisdiction": "California",
 "parties": [
  {
   "name": "Excite, Inc.",
   "role": "Excite"
  },
  {
   "name": "NetGrocer, Inc.",
   "role": "NetGrocer"
  }
 ],
 "clauses": [
  {
   "category": "Anti-Assignment",
   "text": "Neither party may assign this Agreement, in whole or in part, without the other party's wr…",
   "chunk_id": "83605a41-bf25-50f3-8889-20ad1e653a97",
   "binds": [
    "NetGrocer, Inc.",
    "Excite, Inc."
   ],
   "benefits": [
    "NetGrocer, Inc.",
    "Excite, Inc."
   ]
  },
  {
   "category": "Change Of Control",
   "text": "except that no such consent will be required in connection with (i) a merger, reorganizati…",
   "chunk_id": "83605a41-bf25-50f3-8889-20ad1e653a97",
   "binds": [],
   "benefits": []
  },
  {
   "category": "License Grant",
   "text": "Each party hereby grants to the other a non-exclusive, limited license to use its trademar…",
   "chunk_id": "e15c6aa8-ff17-598f-8604-a59fef2e0cc2",
   "binds": [
    "NetGrocer, Inc.",
    "Excite, Inc."
   ],
   "benefits": [
    "NetGrocer, Inc.",
    "Excite, Inc."
   ]
  },
  {
   "category": "Minimum Commitment",
   "text": "Excite guarantees that it will deliver four million fifty thousand (4,050,000) \"Click-thro…",
   "chunk_id": "cf1bd0bd-980d-5a6b-9594-ab963ffb9327",
   "binds": [
    "Excite, Inc."
   ],
   "benefits": []
  },
  "…"
 ],
 "amends": [],
 "amended_by": [],
 "hint": "Not in the graph: expiration_date. This means the extraction did not find them, not that t…"
}
```

## Which agreement caps liability for damages?

**7. `search_chunks`**

```json
{
 "chunks": [
  {
   "text": "20. LIMITATION OF LIABILITY Except as provided by Sections 19(a)(iii)(2), (a)(iii)(3), (b)…",
   "chunk_id": "20d490b8-b644-5755-8a1c-989487cee417",
   "doc_id": "0380386b-222d-4c04-bd7c-645c9f8360b2",
   "score": 0.03201844
  },
  {
   "text": "14. LIMITATION OF LIABILITY EXCEPT UNDER SECTIONS 13(a) AND 13(b), IN NO EVENT WILL EITHER…",
   "chunk_id": "b560c58a-8c02-52a8-9259-d40ee1dccb55",
   "doc_id": "1687e23c-2633-4f28-af38-f8dc7c4db812",
   "score": 0.031280547
  },
  {
   "text": "e Updates, Converge-Requested Enhancements or associated Documentation, or the performance…",
   "chunk_id": "6801e50a-e79e-5d7c-845a-90c766fd0c02",
   "doc_id": "0edd760f-bb59-4aa2-ae88-8e26e7964075",
   "score": 0.031054404
  },
  {
   "text": "14. LIMITATION OF LIABILITY EXCEPT UNDER SECTIONS 13(a) AND 13(b), IN NO EVENT WILL EITHER…",
   "chunk_id": "5e71f243-2fdc-58b6-b751-afadd92a21d9",
   "doc_id": "461a7f79-4ccc-48c2-b40c-e7c09e45b4a9",
   "score": 0.0305789
  },
  "…"
 ]
}
```

**8. `get_graph_context`**

```json
{
 "statements": [
  "Contract 'E-Centives - Excite@Home Co-Branding Agreement' (doc_id 0380386b-222d-4c04-bd7c-…",
  "Contract 'Maintenance and Support Agreement' (doc_id 0edd760f-bb59-4aa2-ae88-8e26e7964075)…",
  "Contract 'Sponsorship Agreement' (doc_id 1687e23c-2633-4f28-af38-f8dc7c4db812) -HAS_CLAUSE…",
  "Contract 'Sponsorship Agreement' (doc_id 461a7f79-4ccc-48c2-b40c-e7c09e45b4a9) -HAS_CLAUSE…",
  "…"
 ],
 "truncated": false,
 "chunks_without_facts": [
  "4706d3ff-a4b0-50da-ac9f-2f88b3f05744"
 ],
 "hint": "No graph facts for the chunks in chunks_without_facts. Use get_contract_details with the d…"
}
```

**9. `get_contract_details`**

```json
{
 "doc_id": "0380386b-222d-4c04-bd7c-645c9f8360b2",
 "title": "E-Centives - Excite@Home Co-Branding Agreement",
 "contract_type": "Co-Branding Agreement",
 "agreement_date": "2000-02-16",
 "effective_date": "2000-02-16",
 "expiration_date": null,
 "term_text": "e-centives will pay Excite@Home $***** in payments for these Qualified Program Member User…",
 "auto_renew": null,
 "notice_period_days": null,
 "jurisdiction": "California",
 "parties": [
  {
   "name": "At Home Corporation",
   "role": "Excite@Home"
  },
  {
   "name": "e-centives, Inc.",
   "role": "Application Provider"
  }
 ],
 "clauses": [
  {
   "category": "Audit Rights",
   "text": "A party obligated to make payments and/or provide User Data hereunder shall keep for 3 yea…",
   "chunk_id": "991908fb-6eb3-5830-91b0-86f87f8c88e6",
   "binds": [],
   "benefits": []
  },
  {
   "category": "Cap On Liability",
   "text": "Neither party will have liability for any damages other than direct damages.",
   "chunk_id": "20d490b8-b644-5755-8a1c-989487cee417",
   "binds": [
    "At Home Corporation",
    "e-centives, Inc."
   ],
   "benefits": [
    "At Home Corporation",
    "e-centives, Inc."
   ]
  },
  {
   "category": "Change Of Control",
   "text": "In the event that a majority of Application Provider's assets are merged, acquired or sold…",
   "chunk_id": "a1893674-6abe-5cac-a1ef-799bbf306ae0",
   "binds": [
    "e-centives, Inc."
   ],
   "benefits": [
    "At Home Corporation"
   ]
  },
  {
   "category": "Exclusivity",
   "text": "Application Provider will not feature non-Excite@Home Community Products on the Co-Branded…",
   "chunk_id": "16fe1878-c2e2-572b-afe5-91d8417fc34a",
   "binds": [
    "At Home Corporation",
    "e-centives, Inc."
   ],
   "benefits": [
    "At Home Corporation",
    "e-centives, Inc."
   ]
  },
  "…"
 ],
 "amends": [],
 "amended_by": [],
 "hint": "Not in the graph: expiration_date. This means the extraction did not find them, not that t…"
}
```
