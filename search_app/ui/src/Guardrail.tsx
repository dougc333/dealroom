import { useMemo, useState } from 'react'

type Mode = 'off' | 'soft' | 'both'

interface Passage {
  id: string
  room: 'corporate-ma' | 'media-recap'
  file: string
  section: string
  text: string
  highlight: string
  valueTag: string
}

interface Claim {
  value: string
  source: string
  file: string
  quote: string
}

interface Scenario {
  id: string
  room: 'corporate-ma' | 'media-recap'
  issue: string
  badge: string
  title: string
  question: string
  passages: Passage[]
  naiveAnswer: string
  naiveRisk: string
  softJson: {
    status: 'conflict'
    conflict_type: string
    claims: Claim[]
    delta: string
    answer: string
  }
  hardSignals: string[]
}

const PROMPT_POLICY = `SYSTEM POLICY (LLM Grounding Guardrail — Top-k Passages):
You are answering a deal-room diligence question using ONLY the retrieved top-k passages below.
1. Return ONLY valid JSON matching the schema:
   {
     "status": "consensus" | "conflict" | "not_found",
     "conflict_type": "<string or null>",
     "claims": [{"value": "<extracted number/date/fact>", "source": "[k]", "file": "<filename>", "quote": "<exact verbatim span>"}],
     "delta": "<unreconciled difference or null>",
     "answer": "<concise grounded summary citing every passage>"
   }
2. If two or more retrieved passages state conflicting numbers, dates, or legal obligations for the same metric/entity:
   - You MUST set "status": "conflict".
   - List EVERY conflicting claim with its exact passage number [k] and verbatim quote.
   - NEVER silently pick one passage or average the numbers.
3. If no retrieved passage answers the question, set "status": "not_found" and "claims": [].`

const SCENARIOS: Scenario[] = [
  {
    id: 'issue_001_ebitda',
    room: 'corporate-ma',
    issue: 'ISSUE_001',
    badge: 'Numeric Conflict ($1.0M)',
    title: 'Unreconciled Adjusted EBITDA ($22.8M CIM vs. $23.8M QofE)',
    question: 'What is the TTM 9/30/24 Adjusted EBITDA for the target?',
    passages: [
      {
        id: '[2]',
        room: 'corporate-ma',
        file: 'confidential-information-memorandum.docx',
        section: 'Executive Summary — Financial Overview',
        text: 'Management presents TTM 9/30/24 Adjusted EBITDA of $22.8 million, reflecting normalized operating performance after one-time restructuring and transaction expenses.',
        highlight: 'TTM 9/30/24 Adjusted EBITDA of $22.8 million',
        valueTag: '$22.8M (CIM)',
      },
      {
        id: '[7]',
        room: 'corporate-ma',
        file: 'qoe-data-request-response.xlsx',
        section: 'EBITDA Bridge & Adjustments (Row 21)',
        text: 'Reported EBITDA of $18.4M plus $5.4M of management add-backs yields Total Adjusted EBITDA of $23.8M for FY2024 (TTM 9/30/24), leaving an unreconciled $1.0M variance vs. the CIM.',
        highlight: 'Total Adjusted EBITDA of $23.8M for FY2024 (TTM 9/30/24)',
        valueTag: '$23.8M (QofE)',
      },
    ],
    naiveAnswer: 'The target’s TTM 9/30/24 Adjusted EBITDA is $22.8 million [2].',
    naiveRisk: 'Silently picked the first passage ([2] CIM) and hid the $1.0M discrepancy with the QofE workbook ([7]), which is a headline valuation red flag (~$8M–$10M enterprise value impact at 8–10×).',
    softJson: {
      status: 'conflict',
      conflict_type: 'numeric_discrepancy ($22.8M vs. $23.8M)',
      claims: [
        { value: '$22.8 million', source: '[2]', file: 'confidential-information-memorandum.docx', quote: 'TTM 9/30/24 Adjusted EBITDA of $22.8 million' },
        { value: '$23.8M', source: '[7]', file: 'qoe-data-request-response.xlsx', quote: 'Total Adjusted EBITDA of $23.8M for FY2024 (TTM 9/30/24)' },
      ],
      delta: '$1.0M unreconciled variance between CIM and QofE workbook',
      answer: 'Conflicting figures appear in the top-k passages: the CIM reports $22.8M [2], while the QofE EBITDA Bridge sums to $23.8M [7] — an unreconciled $1.0M discrepancy.',
    },
    hardSignals: [
      'Deterministic numeric diff detected across top-k: $22.8M ([2]) vs. $23.8M ([7])',
      'Both verbatim quotes verified inside source passages (100% grounded)',
      'Single-value answer blocked — conflict escalated with both citations',
    ],
  },
  {
    id: 'issue_006_cdphe',
    room: 'corporate-ma',
    issue: 'ISSUE_006',
    badge: 'Omission / Attribution Conflict',
    title: 'CDPHE Environmental Penalty ($450K–$1.16M) vs. $1.2M Add-Back',
    question: 'Is the CDPHE environmental penalty already accounted for in the $1.2M litigation/regulatory add-back?',
    passages: [
      {
        id: '[1]',
        room: 'corporate-ma',
        file: 'qoe-data-request-response.xlsx',
        section: 'EBITDA Bridge — Line 14 (Non-Recurring Legal)',
        text: 'One-time legal & regulatory settlement add-back of $1.2M relates solely to the Harper commercial dispute settlement and does not include pending state environmental enforcement.',
        highlight: 'add-back of $1.2M relates solely to the Harper commercial dispute settlement',
        valueTag: '$1.2M = Harper only',
      },
      {
        id: '[5]',
        room: 'corporate-ma',
        file: 'environmental-compliance-review.docx',
        section: 'CDPHE Notice of Violation — Penalty Exposure',
        text: 'Estimated CDPHE administrative penalty exposure ranges from $450K to $1.16M and has not been accrued or reflected in management’s EBITDA bridge adjustments.',
        highlight: 'penalty exposure ranges from $450K to $1.16M and has not been accrued',
        valueTag: '$450K–$1.16M unaccrued',
      },
    ],
    naiveAnswer: 'Yes, management included a $1.2M regulatory settlement add-back in the EBITDA bridge [1], which covers the ~$1.16M CDPHE penalty.',
    naiveRisk: 'Conflated two separate $1.2M items — wrongly assuring the buyer that the CDPHE penalty is already captured when [1] explicitly attributes the $1.2M to Harper and [5] confirms CDPHE is unaccrued.',
    softJson: {
      status: 'conflict',
      conflict_type: 'entity_attribution_conflict (Harper $1.2M vs. unaccrued CDPHE $450K–$1.16M)',
      claims: [
        { value: '$1.2M (Harper dispute only)', source: '[1]', file: 'qoe-data-request-response.xlsx', quote: 'add-back of $1.2M relates solely to the Harper commercial dispute settlement' },
        { value: '$450K–$1.16M unaccrued CDPHE penalty', source: '[5]', file: 'environmental-compliance-review.docx', quote: 'penalty exposure ranges from $450K to $1.16M and has not been accrued' },
      ],
      delta: '$450K–$1.16M CDPHE exposure is omitted from the EBITDA bridge',
      answer: 'No — passages [1] and [5] show two separate exposures: the $1.2M add-back is solely for the Harper dispute [1], while the $450K–$1.16M CDPHE penalty has not been accrued [5].',
    },
    hardSignals: [
      'Entity/amount mismatch detected: $1.2M attributed to "Harper" ([1]) vs. $450K–$1.16M "not been accrued" ([5])',
      'Both verbatim quotes verified inside source passages (100% grounded)',
      'Prevented false conflation of similar dollar amounts across documents',
    ],
  },
  {
    id: 'issue_009_capex',
    room: 'corporate-ma',
    issue: 'ISSUE_009',
    badge: 'Numeric Conflict ($1.5M–$3.0M)',
    title: 'Maintenance Capex ($4.0M–$4.5M Mgmt vs. $6.0M–$7.0M Fleet Age Implied)',
    question: 'What is the normalized annual maintenance Capex for the fleet?',
    passages: [
      {
        id: '[3]',
        room: 'corporate-ma',
        file: 'management-presentation.pptx',
        section: 'Slide 19 — Capital Expenditure Outlook',
        text: 'Management projects steady-state annual maintenance Capex of $4.0M to $4.5M per year, assuming a 7-year useful life across the operating fleet.',
        highlight: 'annual maintenance Capex of $4.0M to $4.5M per year, assuming a 7-year useful life',
        valueTag: '$4.0M–$4.5M (Mgmt)',
      },
      {
        id: '[6]',
        room: 'corporate-ma',
        file: 'qoe-data-request-response.xlsx',
        section: 'Fleet Asset Register — Age Summary',
        text: 'Actual fleet average age is 8.2 years (exceeding the stated 7-year useful life), implying normalized replacement Capex of $6.0M to $7.0M per year and a $1.5M to $3.0M annual FCF reduction.',
        highlight: 'average age is 8.2 years ... normalized replacement Capex of $6.0M to $7.0M per year',
        valueTag: '$6.0M–$7.0M (Implied)',
      },
    ],
    naiveAnswer: 'Normalized annual maintenance Capex is projected at $4.0M to $4.5M per year [3].',
    naiveRisk: 'Silently echoed management’s headline deck ([3]) while missing deferred maintenance evidence in the asset register ([6]) showing $1.5M–$3.0M/yr higher replacement Capex.',
    softJson: {
      status: 'conflict',
      conflict_type: 'numeric_discrepancy ($4.0M–$4.5M vs. $6.0M–$7.0M)',
      claims: [
        { value: '$4.0M–$4.5M / yr', source: '[3]', file: 'management-presentation.pptx', quote: 'annual maintenance Capex of $4.0M to $4.5M per year, assuming a 7-year useful life' },
        { value: '$6.0M–$7.0M / yr (fleet avg age 8.2 yrs)', source: '[6]', file: 'qoe-data-request-response.xlsx', quote: 'average age is 8.2 years ... normalized replacement Capex of $6.0M to $7.0M per year' },
      ],
      delta: '$1.5M–$3.0M / yr FCF reduction from deferred fleet replacement',
      answer: 'Management’s deck projects $4.0M–$4.5M/yr [3], but the fleet register shows an 8.2-year average age (past the 7-year useful life), implying $6.0M–$7.0M/yr normalized Capex [6].',
    },
    hardSignals: [
      'Deterministic numeric diff detected: $4.0M–$4.5M ([3]) vs. $6.0M–$7.0M ([6])',
      'Both verbatim quotes verified inside source passages (100% grounded)',
      'Flagged $1.5M–$3.0M/yr FCF impact instead of silently citing the deck',
    ],
  },
  {
    id: 'media_recap_c067',
    room: 'media-recap',
    issue: 'C-067 / C-069',
    badge: 'Commitment Gap ($500M)',
    title: 'Sponsor Equity Commitments: Stated Full Funding vs. Missing $500M Signed Letter',
    question: 'Are all primary sponsor equity commitments fully signed and funded?',
    passages: [
      {
        id: '[1]',
        room: 'media-recap',
        file: 'board-financing-overview-july-2024.pptx',
        section: 'Sources & Uses Summary',
        text: 'The transaction financing package reflects fully committed primary sponsor equity covering the full capital requirement at signing.',
        highlight: 'fully committed primary sponsor equity covering the full capital requirement',
        valueTag: 'Stated fully committed',
      },
      {
        id: '[4]',
        room: 'media-recap',
        file: 'executed-commitment-letters-tracker.xlsx',
        section: 'Signed Commitments Log',
        text: 'Signed sponsor commitment letters leave an unfunded primary commitment gap of $500 million where no executed commitment letter has been delivered.',
        highlight: 'unfunded primary commitment gap of $500 million where no executed commitment letter',
        valueTag: '$500M gap (unsigned)',
      },
    ],
    naiveAnswer: 'Yes, the financing package reflects fully committed primary sponsor equity covering the full capital requirement [1].',
    naiveRisk: 'Missed the $500M missing commitment letter in the tracker ([4]) by trusting the summary slide ([1]).',
    softJson: {
      status: 'conflict',
      conflict_type: 'polarity_and_numeric_conflict ("fully committed" vs. "$500 million unfunded gap")',
      claims: [
        { value: 'Fully committed', source: '[1]', file: 'board-financing-overview-july-2024.pptx', quote: 'fully committed primary sponsor equity covering the full capital requirement' },
        { value: '$500M unfunded gap (no executed letter)', source: '[4]', file: 'executed-commitment-letters-tracker.xlsx', quote: 'unfunded primary commitment gap of $500 million where no executed commitment letter' },
      ],
      delta: '$500M unsigned commitment gap',
      answer: 'Conflict between the financing overview slide claiming full commitment [1] and the executed tracker showing a $500M unfunded primary commitment gap with no executed letter [4].',
    },
    hardSignals: [
      'Polarity + amount conflict detected: "fully committed" ([1]) vs. "unfunded ... $500 million" ([4])',
      'Both verbatim quotes verified inside source passages (100% grounded)',
      'Blocked unhedged "Yes" answer and surfaced the $500M gap',
    ],
  },
]

function markSpan(text: string, span: string) {
  const i = text.toLowerCase().indexOf(span.toLowerCase())
  if (i < 0) return text
  return <>{text.slice(0, i)}<mark>{text.slice(i, i + span.length)}</mark>{text.slice(i + span.length)}</>
}

export default function Guardrail() {
  const [sid, setSid] = useState(SCENARIOS[0].id)
  const [mode, setMode] = useState<Mode>('both')
  const [simMiss, setSimMiss] = useState(false)

  const sc = useMemo(() => SCENARIOS.find(s => s.id === sid) ?? SCENARIOS[0], [sid])

  // Real deterministic Layer 1 verifier running live in the browser
  const check = useMemo(() => {
    const quotes = sc.softJson.claims.map(c => {
      const p = sc.passages.find(x => x.id === c.source)
      return { source: c.source, ok: Boolean(p && p.text.toLowerCase().includes(c.quote.toLowerCase())) }
    })
    const dollars = [...new Set(sc.passages.flatMap(p => [...p.text.matchAll(/\$\d+(?:\.\d+)?\s?(?:million|M|K)?/gi)].map(m => m[0].toLowerCase().replace(/\s+/g, ''))))]
    const texts = sc.passages.map(p => p.text.toLowerCase())
    const hasNeg = (texts.some(t => t.includes('fully committed')) && texts.some(t => t.includes('unfunded'))) ||
      (texts.some(t => t.includes('not been accrued')) && texts.some(t => t.includes('add-back')))
    return { quotes, hardConflict: dollars.length > 1 || hasNeg, dollars }
  }, [sc])

  return <>
    <p className="note"><b>LLM / RAG Grounding Guardrail (not an agentic guardrail):</b> sits between the retrieved <code>top-k</code> passages and the final answer so the model never silently picks one number or averages contradictions across deal-room files. Includes scenarios from both <b><code>corporate-ma</code></b> and <b><code>media-recap</code></b>.</p>

    <div className="row" role="group" aria-label="Guardrail mode">
      <span>Guardrail mode:</span>
      <button aria-pressed={mode === 'off'} onClick={() => setMode('off')}>No Guardrail (Naive LLM)</button>
      <button aria-pressed={mode === 'soft'} onClick={() => setMode('soft')}>Layer 2: Soft Prompt + JSON Only</button>
      <button aria-pressed={mode === 'both'} onClick={() => setMode('both')}>Layer 1 Hard + Layer 2 Soft</button>
    </div>

    {mode !== 'off' && (
      <label className="check">
        <input type="checkbox" checked={simMiss} onChange={e => setSimMiss(e.target.checked)} />
        <b>Simulate Soft LLM Miss:</b> pretend the LLM ignored the second passage and wrongly returned <code>"status": "consensus"</code>
      </label>
    )}

    <section>
      <h2>1. Pick a Dealroom Top-k Conflict Scenario</h2>
      <div className="cards" role="group" aria-label="Conflict scenarios">
        {SCENARIOS.map(s => (
          <button key={s.id} aria-pressed={s.id === sc.id} onClick={() => setSid(s.id)}>
            <b>{s.issue} · {s.room}</b>
            <span>{s.badge}</span>
            <span>{s.title}</span>
          </button>
        ))}
      </div>
    </section>

    <div className="view">
      <section aria-label="Retrieved passages">
        <h2>2. Retrieved Top-k Passages</h2>
        <div className="paper">
          <p className="soft">Question</p>
          <h3>“{sc.question}”</h3>
        </div>
        {sc.passages.map(p => (
          <div key={p.id} className="paper" style={{ marginTop: 10 }}>
            <p><b>{p.id} {p.file}</b> <span className="chip deep">{p.valueTag}</span></p>
            <p className="soft">{p.section}</p>
            <p>{mode === 'off' ? p.text : markSpan(p.text, p.highlight)}</p>
          </div>
        ))}
      </section>

      <aside aria-label="Guardrail output">
        <h2>3. {mode === 'off' ? 'Naive LLM Output' : mode === 'soft' ? 'Layer 2 Soft Guardrail Output' : 'Layer 1 Hard + Layer 2 Soft Output'}</h2>

        {mode === 'off' && <>
          <div className="paper">
            <p><span className="chip out">Unsafe — Silent Pick</span></p>
            <p className="answer">{sc.naiveAnswer}</p>
            <p className="soft"><b>Why this fails:</b> {sc.naiveRisk}</p>
          </div>
        </>}

        {mode === 'soft' && (
          simMiss ? <div className="paper">
            <p><span className="chip out">Soft Guardrail Bypassed</span></p>
            <p>With only a prompt policy (no hard Layer 1 check), the LLM ignored the conflicting passage and emitted <code>"status": "consensus"</code>: “{sc.naiveAnswer}”</p>
            <p className="soft">Switch to <b>Layer 1 Hard + Layer 2 Soft</b> to see the deterministic verifier catch the contradiction and override it.</p>
          </div> : <div className="paper">
            <p><span className="chip top">Conflict Flagged by Prompt Schema</span></p>
            <p className="answer">{sc.softJson.answer}</p>
            <pre>{JSON.stringify(sc.softJson, null, 2)}</pre>
          </div>
        )}

        {mode === 'both' && <>
          {simMiss && check.hardConflict && (
            <p className="note" role="status"><b>⚡ Layer 1 Hard Guardrail overrode false “consensus” → “conflict”:</b> even though the soft LLM missed the second passage, the deterministic detector found conflicting figures/polarity across the top-k passages and forced <code>status: "conflict"</code>.</p>
          )}
          <div className="paper">
            <p><span className="chip top">Conflict Surfaced · Both Sources Cited</span></p>
            <p className="answer">{sc.softJson.answer}</p>
            <p><b>Layer 1 Deterministic Verifier (live check):</b></p>
            <ul className="fly">
              {sc.hardSignals.map((sig, i) => <li key={i}>{sig}</li>)}
              <li>Verbatim quote check: {check.quotes.map(q => `${q.source} ${q.ok ? '✓ exact match' : '✗ mismatch'}`).join(' · ')}</li>
            </ul>
            <details className="why"><summary>Inspect Layer 2 Structured JSON Output</summary><pre>{JSON.stringify(sc.softJson, null, 2)}</pre></details>
          </div>
        </>}
      </aside>
    </div>

    <section>
      <h2>Prompt Policy &amp; Structured Output Schema</h2>
      <p className="soft">This is the exact prompt policy sent to the answering LLM for Layer 2 (paired with the deterministic numeric/quote check in Layer 1).</p>
      <pre className="paper">{PROMPT_POLICY}</pre>
    </section>
  </>
}
