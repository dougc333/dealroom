import { Fragment, ReactNode, useEffect, useMemo, useState } from 'react'
import beam from './demo/beam.json'
import step1 from './demo/step1.json' // the recorded LLM call, and the 12 seed searches
import mcts from './demo/mcts.json'
import prompts from './demo/prompts.json' // what was sent to the LLM in the recorded runs
import findings from './demo/findings.json' // the 6 findings beamsearch_qa produced
import grading from './demo/grading.json' // copied word for word from task.json
import './searchDemo.css'

// Self-contained explainer. Everything shown comes from the frozen files in ./demo, plus the saved
// thinking in public/demo-thinking.json. It never reads runs/, the cache or a data room.

type Kind = 'beam' | 'mcts'
interface Hit { doc: string; text: string }
interface Result { type: string; query?: string; hits?: Hit[]; doc?: string; from?: number; to?: number; total?: number; text?: string }
interface Trace { reply: Record<string, any> | null; seconds: number; result: Result | null; error?: string }
interface Thought { thinking: string; answer: string; seconds: number }
interface Thinking { model?: string; recorded_at?: string; steps: Record<string, Thought> }
interface Lead { id: string; title: string; category: string; score: number; rank: number | null }
interface Option { id: string; visits: number; average: number; curiosity: number | null; headStart: number }
interface Try { n: number; topic: string; status: string; score: number; options: Option[] }
type Phase = 'qa' | 'digest' | 'review' | 'check' | 'before' | 'fix' | 'after' | 'saved'
interface AgentEvent { event: string; content?: string; name?: string; args?: Record<string, unknown>; status?: string }
interface Msg { role: string; content: string }
/** Saved by tools/beamsearch_demo.py. */
interface Stages {
  digest: {
    findings: unknown[]; summary: string; messages: Msg[]; reply: string; seconds: number; uncited_files: string[]
    merged: Array<{ keep: string; absorb: string; reason: string }>
    double_counted: Array<{ amount_usd: number; findings: string[]; reason: string }>
    contradictions: Array<{ findings: string[]; issue: string }>
    rejected: Array<{ kind: string; why: string; proposal: unknown }>
  }
  review: { findings: unknown[]; prompt: string; transcript: AgentEvent[]; status: string; seconds: number; changes: Array<{ kind: string; issue_id: string; title: string; summary: string }> }
}
type Source = 'code' | 'llm' | 'tool' | 'file' | 'grader'
export interface Row {
  from: Source
  phase?: Phase
  tag: string // badge text
  text: string // one short line, written by us
  body: ReactNode
  sent?: ReactNode // what the LLM was given, shown above its reply
  think?: string // key in demo-thinking.json
  seconds?: number
  failed?: boolean
  stage?: number // beam counter state while this row is open
}

const LEADS = beam.leads as Lead[]
const TRIES = mcts.tries as Try[]
const BEAM_TRACE = beam.spotlight as unknown as Trace[]
const MCTS_TRACE = mcts.spotlight as unknown as Trace[]
const PAYOUT_LEAD = 'd0_b22'

const EXECS = [
  ['Derek Calloway', 'Chief Executive', '$1,312,500', 'Due once the sale closes'],
  ['Jason Calloway', 'Chief Operating Officer', '$1,312,500', 'Due once the sale closes'],
  ['Patricia Engel', 'Chief Financial Officer', '$425,000', 'Only if they also lose the job, or a key part of it'],
  ['Kurt Dillon', 'VP Operations', '$375,000', 'Only if they also lose the job, or a key part of it'],
  ['Sandra Oakes', 'VP Business Development', '$350,000', 'Only if they also lose the job, or a key part of it'],
]

const FILES: Record<string, string> = {
  'confidential-information-memorandum.docx': 'Sales brochure for the company',
  'credit-agreement-summary.docx': 'Bank loan summary',
  'customer-contract-summary.xlsx': 'Customer contracts',
  'employee-benefits-summary.docx': 'Employee benefits',
  'employment-agreements-summary.docx': 'Executive employment agreements',
  'environmental-permit-schedule.docx': 'Environmental permits',
  'executed-loi.docx': "Buyer's offer letter",
  'insurance-program-summary.docx': 'Insurance summary',
  'litigation-regulatory-summary.docx': 'Lawsuits and regulators',
  'org-chart-equity-structure.docx': 'Ownership chart',
  'qoe-data-request-response.xlsx': 'Financial workbook',
  'real-property-lease-schedule.docx': 'Property leases',
}

const CATEGORY: Record<string, string> = {
  'Financial/Valuation': 'Finances',
  'Environmental/Regulatory': 'Environment',
  'Contractual/Commercial': 'Contracts',
  Litigation: 'Legal disputes',
  Insurance: 'Insurance',
  'Employment/Labor': 'People and pay',
}
const leadFile = (l: Lead) => {
  const parts = l.title.split(': ')
  return FILES[parts[1]] || `Claim: ${parts[0]}`
}

const TOPIC: Record<string, string> = {
  n1: 'Customer contracts',
  n2: 'People and pay',
  n3: 'Environment',
  n4: 'Finances',
  n5: 'Insurance',
  n6: 'Legal disputes',
  n7: 'Company structure',
}

const usd = '$3,775,000'
const tone = (status: string) =>
  status === 'confirmed_red_flag' ? 'good' : status === 'duplicate' ? 'repeat' : status === 'cleared_non_issue' ? 'clear' : 'lost'
const toneLabel: Record<string, string> = { good: 'Problem found', repeat: 'Repeat', clear: 'Checked, fine', lost: 'Technical error' }

/** Only where the thinking run answered differently from the recorded run. */
const DIFFERS: Record<string, string> = {
  'beam-0': 'With thinking on, it used the correct file name.',
  'mcts-0': 'With thinking on, theories 2 and 3 were different.',
  'mcts-2': 'With thinking on, it concluded here without opening this file.',
}

/** The pipeline's own pick rule: best score first, minus a penalty for topics already picked. */
export function pickLeads(width: number, variety: boolean): string[] {
  const left = [...LEADS]
  const picked: string[] = []
  const used: Record<string, number> = {}
  while (left.length && picked.length < width) {
    let best = 0
    let bestScore = -Infinity
    left.forEach((l, i) => {
      const s = l.score - (variety ? 0.375 * (used[l.category] || 0) : 0)
      if (s > bestScore + 1e-9) {
        bestScore = s
        best = i
      }
    })
    const [l] = left.splice(best, 1)
    picked.push(l.id)
    used[l.category] = (used[l.category] || 0) + 1
  }
  return picked
}

export function pickTopic(options: Option[], c: number) {
  const rows = options.map((o) => {
    const curiosity = c * (o.curiosity || 0)
    return { ...o, curiosity, total: o.average + curiosity + o.headStart }
  })
  return { rows, best: rows.reduce((a, b) => (b.total > a.total + 1e-9 ? b : a)).id }
}

const SCORE_TEXT = `1.00  confirmed problem
0.66  money at stake
0.25  quotes match the files word for word
0.20  two or more files agree
----
2.11  total`

const SOURCE: Record<Source, { badge: string; name: string; note: string }> = {
  llm: { badge: 'accent', name: 'LLM', note: 'Written by the AI model' },
  tool: { badge: 'small', name: 'TOOL', note: "Copied from Ridgeline's files, not written by AI" },
  code: { badge: 'vdr', name: 'CODE', note: 'Fixed Python rules, no AI' },
  file: { badge: 'small', name: 'FILE', note: '' },
  grader: { badge: 'warn', name: 'TASK.JSON', note: 'Grading rules the AI never saw' },
}

export function Raw({ children }: { children: ReactNode }) {
  return <pre className="manifest-pre">{children}</pre>
}

const CARD = '\n\n## Deal Baseline Card\n'

function Part({ name, who, children }: { name: string; who: string; children: ReactNode }) {
  return (
    <details className="sd-part">
      <summary><strong>{name}</strong><span className={`badge ${who.startsWith('Same') ? 'vdr' : 'small'}`}>{who}</span></summary>
      {children}
    </details>
  )
}

/** The parts of one LLM input: instructions, fact sheet, question, history. */
function Sent({ kind, step }: { kind: Kind; step: number }) {
  const [system, question, ...history] = prompts[kind][step] as Msg[]
  const [rules, card] = system.content.split(CARD)
  const unit = kind === 'beam' ? 'beam' : 'try'
  return (
    <div className="sd-sent">
      <div className="traj-sub-label">Sent to the LLM</div>
      <Part name="Instructions" who={card ? `Same for every ${unit}` : 'Same for every topic'}><Raw>{rules}</Raw></Part>
      {card && (
        <Part name="Fact sheet" who={`Same for every ${unit}`}>
          <p className="sd-differs">An LLM wrote this before the search. It contains mistakes: capex is $9.8 million in the files, not $3.775 million.</p>
          <Raw>{card}</Raw>
        </Part>
      )}
      <Part name={card ? 'Question' : 'Topic, deal name and search results'} who={`Only this ${card ? unit : 'topic'}`}><Raw>{question.content}</Raw></Part>
      {card && (history.length
        ? <Part name={`History: ${history.length / 2} earlier step${history.length > 2 ? 's' : ''}`} who={`Only this ${unit}`}><Raw>{history.map((m) => `${m.role === 'assistant' ? 'LLM REPLIED' : 'TOOL RETURNED'}\n${m.content}`).join('\n\n')}</Raw></Part>
        : <div className="sd-part none"><strong>History: empty</strong><span>This is the first step</span></div>)}
    </div>
  )
}

/** One LLM call becomes two rows, as in the MCP Trajectory tab: what the LLM replied, then what the tool returned. */
function callRows(key: string, who: string, data: Trace, llmText: string, toolText: string, stage?: number): Row[] {
  const rows: Row[] = [
    { from: 'llm', tag: `LLM: ${who}`, text: llmText, sent: <Sent kind={key.split('-')[0] as Kind} step={Number(key.split('-')[1])} />, think: key, seconds: data.seconds, stage, body: <><div className="traj-sub-label">LLM reply, word for word</div><Raw>{JSON.stringify(data.reply, null, 2)}</Raw></> },
  ]
  const r = data.reply || {}
  if (r.action === 'search' || r.action === 'read') {
    const { action, ...args } = r
    const out = data.error || (data.result?.type === 'read'
      ? `${data.result.doc} (lines ${data.result.from}-${data.result.to})\n${data.result.text}…`
      : (data.result?.hits || []).map((h, i) => `[${i + 1}] ${h.doc}\n${h.text}…`).join('\n\n'))
    rows.push({
      from: 'tool', tag: `TOOL: ${action}`, text: toolText, failed: !!data.error, stage,
      body: <><div className="traj-sub-label">Arguments, chosen by the LLM</div><Raw>{JSON.stringify(args, null, 2)}</Raw><div className="traj-sub-label">{data.error ? 'Tool error' : 'Tool result: text copied from the files, shortened'}</div><Raw>{out}</Raw></>,
    })
  }
  return rows
}

const PHASES: Record<Phase, { n: string; name: string; what: string; note?: string }> = {
  qa: { n: '1', name: 'beamsearch_qa', what: 'Each beam investigates its own question.', note: 'Recorded before "search first" was added. In new runs, a beam gets its passage before its first LLM call.' },
  digest: { n: '2', name: 'beamsearch_digest', what: 'One LLM call reads all the findings together.' },
  review: { n: '3', name: 'beamsearch_review', what: 'An agent checks the findings against the files.' },
  before: { n: '1', name: 'Before', what: 'Why the check failed in the saved Beam Search run.' },
  fix: { n: '2', name: 'The fix', what: 'What changed in the Python code.' },
  after: { n: '3', name: 'After', what: 'What a beam is given now.' },
  saved: { n: '4', name: 'Does the LLM report it?', what: 'Taken from other saved runs, not from a new Beam run.' },
  check: { n: '✓', name: 'Checking the answer', what: 'Not part of the search.', note: 'Graded on the original run, which had only stage 1.' },
}

function StageStrip({ stages, onPick }: { stages: Stages | null; onPick: (p: Phase) => void }) {
  const flow: Record<string, string> = {
    qa: `8 questions → ${findings.length} findings`,
    digest: stages ? `${findings.length} → ${stages.digest.findings.length} findings` : 'Not recorded yet',
    review: stages ? `${stages.review.changes.length} change${stages.review.changes.length === 1 ? '' : 's'} → ${stages.review.findings.length} findings` : 'Not recorded yet',
  }
  return (
    <div className="sd-stages">
      {(['qa', 'digest', 'review'] as Phase[]).map((p) => (
        <button key={p} className={`sd-stage ${p === 'qa' || stages ? '' : 'pending'}`} onClick={() => onPick(p)}>
          <span className="sd-stage-n">{PHASES[p].n}</span>
          <span><code>{PHASES[p].name}</code><small>{PHASES[p].what}</small><strong>{flow[p]}</strong></span>
        </button>
      ))}
    </div>
  )
}

export function Timeline({ rows, thinking, beams, stages = null }: { rows: Row[]; thinking: Thinking | null; beams?: boolean; stages?: Stages | null }) {
  const [open, setOpen] = useState(-1)
  const go = (i: number) => {
    setOpen(i)
    requestAnimationFrame(() => document.getElementById(`sd-row-${i}`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }))
  }
  return (
    <div className="card">
      <div className="section-title">
        <span>Trace ({rows.length} steps)</span>
        <span className="btn-row">
          <button className="btn" disabled={open <= 0} onClick={() => go(open - 1)}>Back</button>
          <button className="btn primary" disabled={open === rows.length - 1} onClick={() => go(open + 1)}>{open < 0 ? 'Start' : 'Next'}</button>
        </span>
      </div>
      <div className="sd-key">
        {(['llm', 'tool', 'code', 'grader'] as Source[]).map((k) => <span key={k}><span className={`badge ${SOURCE[k].badge}`}>{SOURCE[k].name}</span> {SOURCE[k].note}</span>)}
        <span>The short captions are ours. Open a row for the original text.</span>
      </div>
      {beams && <StageStrip stages={stages} onPick={(p) => go(rows.findIndex((r) => r.phase === p))} />}
      {beams && <BeamCounter stage={open < 0 ? 0 : rows[open].stage ?? 0} />}
      <div className="traj-list">
        {rows.map((r, i) => {
          const saved = r.think ? thinking?.steps[r.think] : undefined
          const kind = r.from === 'llm' ? 'assistant' : r.from === 'code' ? 'stage' : 'tool_result'
          const head = r.phase && r.phase !== rows[i - 1]?.phase ? PHASES[r.phase] : null
          return (
            <Fragment key={i}>
            {head && (
              <div className="sd-phase">
                <span className="sd-stage-n">{head.n}</span>
                <span><strong>{head.name}</strong> {head.what}{head.note && <small>{head.note}</small>}</span>
              </div>
            )}
            <div id={`sd-row-${i}`} className={`traj-step kind-${kind} ${r.failed ? 'err' : ''}`}>
              <button className="traj-step-head" aria-expanded={open === i} onClick={() => setOpen(open === i ? -1 : i)}>
                <span className="traj-step-left">
                  <span className="badge accent">#{i + 1}</span>
                  <span className={`badge ${SOURCE[r.from].badge}`}>{r.tag}</span>
                  <span>{r.text}</span>
                </span>
                <span className="traj-step-right">
                  {saved && <span className="badge vdr">think ~{Math.ceil(saved.thinking.length / 4)} tok</span>}
                  {r.from === 'tool' && <span className={`badge ${r.failed ? 'err' : 'small'}`}>{r.failed ? 'ERROR' : 'OK'}</span>}
                  {r.seconds && <span className="sd-dim">{r.seconds.toFixed(1)}s</span>}
                  <span className="sd-arrow">{open === i ? '▲' : '▼'}</span>
                </span>
              </button>
              {open === i && (
                <div className="traj-step-body">
                  {r.sent}
                  {saved && (
                    <details className="sd-thinkbox">
                      <summary>LLM thinking, word for word (recorded in a second run with thinking on)</summary>
                      {DIFFERS[r.think!] && <p className="sd-differs">{DIFFERS[r.think!]}</p>}
                      <Raw>{saved.thinking}</Raw>
                    </details>
                  )}
                  {r.body}
                </div>
              )}
            </div>
            </Fragment>
          )
        })}
      </div>
    </div>
  )
}

function LeadGrid({ kept, focus }: { kept: string[] | null; focus?: boolean }) {
  return (
    <div className="sd-leads">
      {LEADS.map((l) => {
        const on = !kept || kept.includes(l.id)
        return (
          <div key={l.id} className={`sd-lead ${on ? '' : 'off'} ${kept && on ? 'on' : ''} ${focus && l.id === PAYOUT_LEAD ? 'star' : ''}`}>
            <span className="sd-lead-cat">{CATEGORY[l.category]}</span>
            <span>{leadFile(l)}</span>
          </div>
        )
      })}
    </div>
  )
}

// Beams in the order they were picked, each with its round-2 follow-up (if it lived that long).
const BEAMS = beam.round1.map((r1, i) => ({ n: i + 1, ...r1, next: beam.round2.find((r2) => r2.parent === r1.id) }))
const PAYOUT_BEAM = BEAMS.find((b) => b.id === PAYOUT_LEAD)!.n

/** stage 0: none started, 1: round 1 running, 2: round 1 judged, 3: round 2 judged */
const isRunning = (b: (typeof BEAMS)[number], stage: number) => stage === 1 || (stage === 2 && !!b.next)

function BeamCounter({ stage }: { stage: number }) {
  const running = BEAMS.filter((b) => isRunning(b, stage)).length
  const started = stage ? BEAMS.length : 0
  return (
    <div className="sd-counter">
      <div className="sd-counts">
        <span><strong>{started}</strong> beams started</span>
        <span className="run"><strong>{running}</strong> running</span>
        <span><strong>{started - running}</strong> ended</span>
      </div>
      <div className="sd-pills">
        {BEAMS.map((b) => (
          <span key={b.id} className={`sd-pill ${stage === 0 ? 'none' : isRunning(b, stage) ? 'run' : 'end'} ${stage && b.n === PAYOUT_BEAM ? 'star' : ''}`}>
            Beam {b.n}<small>{stage === 0 ? 'not started' : isRunning(b, stage) ? 'running' : 'ended'}</small>
          </span>
        ))}
      </div>
    </div>
  )
}

const FACT_SHEET = (prompts.beam[0] as Msg[])[0].content.split(CARD)[1]

/** What each beam is given: one shared fact sheet, then its own question. */
function BeamInputs({ round }: { round: 1 | 2 }) {
  const list = round === 1 ? BEAMS.map((b) => ({ n: b.n, q: b.question })) : BEAMS.filter((b) => b.next).map((b) => ({ n: b.n, q: b.next!.question }))
  return (
    <div className="sd-inputs">
      <div className="sd-shared">
        <div className="sd-inputs-head"><strong>Fact sheet</strong><span className="badge vdr">Same for all {list.length} beams</span></div>
        <Raw>{FACT_SHEET}</Raw>
      </div>
      <div className="sd-inputs-head"><strong>+ Question</strong><span className="badge small">Different for each beam</span></div>
      <div className="sd-scroll">
        <table className="data-table sd-questions">
          <thead><tr><th>Beam</th><th>{round === 1 ? 'Question, filled in by Python from its lead' : 'Follow-up question, filled in by Python from its round 1 finding'}</th></tr></thead>
          <tbody>{list.map((b) => <tr key={b.n} className={b.n === PAYOUT_BEAM ? 'best' : ''}><td><strong>{b.n}</strong></td><td>{b.q}</td></tr>)}</tbody>
        </table>
      </div>
    </div>
  )
}

function BeamLanes({ stage }: { stage: number }) {
  return (
    <div className="sd-scroll">
      <table className="data-table sd-lanes">
        <thead><tr><th>Beam</th><th>Started from</th><th>Round 1 finding (title written by the LLM)</th><th>Round 2</th><th>Status</th></tr></thead>
        <tbody>
          {BEAMS.map((b) => {
            const t1 = tone(b.status)
            const t2 = b.next && tone(b.next.status)
            const running = isRunning(b, stage)
            return (
              <tr key={b.id} className={b.n === PAYOUT_BEAM ? 'best' : ''}>
                <td><strong>{b.n}</strong></td>
                <td>{leadFile(LEADS.find((l) => l.id === b.id)!)}</td>
                <td>{stage < 2 ? '…' : b.finding}</td>
                <td>{stage < 2 || !t2 ? '–' : stage === 2 ? '…' : toneLabel[t2]}</td>
                <td><span className={`badge ${running ? 'small' : 'err'}`}>{running ? 'running' : `ended: ${toneLabel[t2 && stage > 2 ? t2 : t1].toLowerCase()}`}</span></td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

export const inPhase = (phase: Phase, rows: Row[]): Row[] => rows.map((r) => ({ ...r, phase, stage: r.stage ?? 3 }))

/** Split a raw model reply into its thinking and its visible text. */
function splitThink(raw: string) {
  const cut = raw.indexOf('</think>')
  return cut < 0 ? { think: '', text: raw.trim() } : { think: raw.slice(0, cut).replace('<think>', '').trim(), text: raw.slice(cut + 8).trim() }
}

function LlmBody({ sent, raw }: { sent?: ReactNode; raw: string }) {
  const { think, text } = splitThink(raw)
  return (
    <>
      {sent}
      {think && <details className="sd-thinkbox"><summary>LLM thinking, word for word</summary><Raw>{think}</Raw></details>}
      <div className="traj-sub-label">LLM reply, word for word</div>
      <Raw>{text || '(empty)'}</Raw>
    </>
  )
}

const NOT_RECORDED: Row = {
  from: 'code', tag: 'NOT RECORDED', text: 'Needs the GPU once. Open for the command.',
  body: <><div className="traj-sub-label">Run this in the dealroom folder. It records stages 2 and 3, and saves them for good.</div><Raw>python3 tools/beamsearch_demo.py</Raw></>,
}

function digestRows(stages: Stages | null): Row[] {
  const list: Row = {
    from: 'code', tag: 'CODE: collect findings', text: `The ${findings.length} findings from stage 1 go in together`,
    body: (
      <div className="sd-scroll">
        <table className="data-table sd-questions">
          <thead><tr><th>ID</th><th>Finding (written by the LLM)</th><th>Money at stake</th></tr></thead>
          <tbody>{findings.map((f, i) => <tr key={i}><td><strong>F{i + 1}</strong></td><td>{f.title}</td><td>{f.exposure_usd ? `$${f.exposure_usd.toLocaleString('en-US')}` : 'Not stated'}</td></tr>)}</tbody>
        </table>
      </div>
    ),
  }
  if (!stages) return inPhase('digest', [list, NOT_RECORDED])
  const d = stages.digest
  const accepted = d.merged.length + d.double_counted.length + d.contradictions.length
  return inPhase('digest', [
    list,
    {
      from: 'llm', tag: 'LLM: digest', text: 'Looks for overlaps, double counting and contradictions', seconds: d.seconds || undefined,
      body: <LlmBody raw={d.reply} sent={<div className="sd-sent"><div className="traj-sub-label">Sent to the LLM</div>{d.messages.map((m, i) => <Part key={i} name={m.role === 'system' ? 'Instructions' : 'All the findings'} who={m.role === 'system' ? 'Same for every deal' : 'Only this deal'}><Raw>{m.content}</Raw></Part>)}</div>} />,
    },
    {
      from: 'code', tag: 'CODE: check and apply', text: `Python accepts ${accepted} of ${accepted + d.rejected.length} suggestions. ${findings.length} findings become ${d.findings.length}.`,
      body: (
        <>
          <div className="traj-sub-label">A suggestion is dropped if it uses a dollar amount or finding that isn't there.</div>
          <div className="sd-scroll">
            <table className="data-table sd-questions">
              <thead><tr><th>Suggestion</th><th>Findings</th><th>Reason (written by the LLM)</th><th>Result</th></tr></thead>
              <tbody>
                {d.merged.map((m, i) => <tr key={`m${i}`}><td>Merge</td><td>{m.absorb} into {m.keep}</td><td>{m.reason}</td><td>Merged</td></tr>)}
                {d.double_counted.map((m, i) => <tr key={`d${i}`}><td>${m.amount_usd.toLocaleString('en-US')} counted twice</td><td>{m.findings.join(', ')}</td><td>{m.reason}</td><td>Noted on each</td></tr>)}
                {d.contradictions.map((m, i) => <tr key={`c${i}`}><td>Contradiction</td><td>{m.findings.join(', ')}</td><td>{m.issue}</td><td>Noted on each</td></tr>)}
                {d.rejected.map((m, i) => <tr key={`r${i}`}><td>{m.kind.replace('_', ' ')}</td><td colSpan={2}>{JSON.stringify(m.proposal)}</td><td>Dropped: {m.why}</td></tr>)}
              </tbody>
            </table>
          </div>
        </>
      ),
    },
    { from: 'code', tag: 'CODE: unused files', text: `${d.uncited_files.length} files are not used by any finding`, body: <><div className="traj-sub-label">Passed to stage 3, so the agent can look in them.</div><Raw>{d.uncited_files.join('\n')}</Raw></> },
  ])
}

function reviewRows(stages: Stages | null): Row[] {
  if (!stages) return inPhase('review', [NOT_RECORDED])
  const r = stages.review
  const rows: Row[] = []
  r.transcript.forEach((e) => {
    const text = e.content || ''
    if (e.event === 'assistant') {
      const { text: visible } = splitThink(text)
      const said = visible.split('<TOOL_CALL>')[0].trim()
      const first = !rows.length
      rows.push({
        from: 'llm', tag: 'LLM: review agent', text: visible.includes('<TOOL_CALL>') ? 'Asks for a tool' : said ? 'Writes its closing summary' : 'Sends an empty reply',
        body: <LlmBody raw={text} sent={first ? <div className="sd-sent"><div className="traj-sub-label">Sent to the LLM</div><Part name="Instructions, findings, open points and unused files" who="Only this review"><Raw>{r.prompt}</Raw></Part></div> : undefined} />,
      })
    } else if (e.event === 'tool_call') {
      rows.push({ from: 'tool', tag: `TOOL: ${e.name}`, text: String(e.args?.doc_id || e.args?.query || e.args?.title || e.args?.path || ''), body: <><div className="traj-sub-label">Arguments, chosen by the LLM</div><Raw>{JSON.stringify(e.args, null, 2)}</Raw></> })
    } else if (e.event === 'tool_result' && rows.length) {
      const last = rows[rows.length - 1]
      last.failed = e.status !== 'ok'
      last.body = <>{last.body}<div className="traj-sub-label">{last.failed ? 'Tool error' : 'Tool result'}</div><Raw>{text}</Raw></>
    } else if (e.event === 'error' || e.event === 'parse_error') {
      rows.push({ from: 'code', tag: 'CODE: error', text: 'The reply could not be used', body: <Raw>{text}</Raw> })
    }
  })
  rows.push({
    from: 'code', tag: 'CODE: final findings', text: r.changes.length ? `The agent made ${r.changes.length} change${r.changes.length === 1 ? '' : 's'}. ${r.findings.length} findings go into the memo.` : `No changes. ${r.findings.length} findings go into the memo.`,
    body: r.changes.length ? (
      <div className="sd-scroll">
        <table className="data-table sd-questions">
          <thead><tr><th>Change</th><th>Finding (written by the LLM)</th></tr></thead>
          <tbody>{r.changes.map((c, i) => <tr key={i}><td>{c.kind}</td><td><strong>{c.title}</strong><br />{c.summary}</td></tr>)}</tbody>
        </table>
      </div>
    ) : <Raw>The agent did not add, update or clear any finding.</Raw>,
  })
  return inPhase('review', rows)
}

const answerRows = (stage?: number): Row[] => [
  {
    from: 'file', tag: 'FILE: employment-agreements-summary.docx', text: `Checking the answer: the file says ${usd}`, stage,
    body: (
      <>
        <div className="traj-sub-label">We made this table from the file. It is not from the LLM or task.json.</div>
        <div className="sd-scroll">
          <table className="data-table">
            <thead><tr><th>Executive</th><th>Payout</th><th>When</th></tr></thead>
            <tbody>
              {EXECS.map(([n, role, amt, when]) => <tr key={n}><td>{n}, {role}</td><td>{amt}</td><td>{when}</td></tr>)}
              <tr className="best"><td>Total</td><td><strong>{usd}</strong></td><td>$2,625,000 is due whenever the sale closes</td></tr>
            </tbody>
          </table>
        </div>
      </>
    ),
  },
  {
    from: 'grader', tag: 'TASK.JSON: grading', text: 'Both checks passed', stage,
    body: (
      <>
        <div className="traj-sub-label">Word for word from task.json. Removed before the search starts, so the AI never saw it.</div>
        {grading.map((g) => <Raw key={g.id}>{`${g.id} PASSED\n${g.text}`}</Raw>)}
      </>
    ),
  },
]

function beamRows(stages: Stages | null): Row[] {
  const kept = LEADS.filter((l) => l.rank).map((l) => l.id)
  const who = `beam ${PAYOUT_BEAM}`
  const [read, search, conclude] = BEAM_TRACE
  return [
    ...inPhase('qa', [
    {
      from: 'llm', tag: 'LLM: read the deal', text: 'Reads the main files and writes a fact sheet, which is sent to every beam.', stage: 0, seconds: step1.seconds,
      body: (
        <>
          <details className="sd-thinkbox"><summary>Sent to the LLM: instructions</summary><Raw>{step1.system}</Raw></details>
          <details className="sd-thinkbox"><summary>Sent to the LLM: file list and text from the files</summary><Raw>{step1.user}</Raw></details>
          <details className="sd-thinkbox"><summary>LLM thinking, word for word</summary><Raw>{step1.thinking}</Raw></details>
          <div className="traj-sub-label">LLM reply, word for word. This is the fact sheet. Its first 4 headline claims also become leads.</div>
          <Raw>{step1.reply}</Raw>
          <p className="sd-differs">Some of this reply is wrong. It gives capex as $3.775 million, but the files say $9.8 million. $3.775 million is the executive payout total.</p>
        </>
      ),
    },
    {
      from: 'tool', tag: 'TOOL: search x12', text: 'Python runs 12 fixed searches. The files they return become 24 leads.', stage: 0,
      body: (
        <>
          <div className="traj-sub-label">The search words are written in the code. Open one to see what came back, shortened.</div>
          {step1.searches.map((s) => (
            <details key={s.query} className="sd-thinkbox">
              <summary>{s.query}</summary>
              <Raw>{s.hits.map((h, i) => `[${i + 1}] ${h.doc} (line ${h.line})\n${h.text}…`).join('\n\n')}</Raw>
            </details>
          ))}
        </>
      ),
    },
    { from: 'code', tag: 'CODE: list leads', text: '4 LLM claims + 24 search leads = 28 leads. No beams yet.', stage: 0, body: <><div className="traj-sub-label">A lead is a question worth checking. "Claim" means the LLM wrote its title.</div><LeadGrid kept={null} /></> },
    { from: 'code', tag: 'CODE: start beams', text: '8 leads kept, so 8 beams start. 20 leads dropped.', stage: 1, body: <><div className="traj-sub-label">No LLM here. Each lead has a preset score, and a topic loses points each time it is picked.</div><LeadGrid kept={kept} focus /></> },
    { from: 'code', tag: 'CODE: brief beams', text: 'Every beam gets the same fact sheet, plus its own question.', stage: 1, body: <BeamInputs round={1} /> },
    { from: 'code', tag: 'CODE: round 1', text: `All 8 beams run. We follow beam ${PAYOUT_BEAM}.`, stage: 1, body: <BeamLanes stage={1} /> },
    ...callRows('beam-0', who, read, 'Asks to open a file, with the wrong name', 'File not found', 1),
    ...callRows('beam-1', who, search, 'Searches instead', 'Finds the list of payouts', 1),
    ...callRows('beam-2', who, conclude, `Concludes: ${usd} owed, nobody named to pay it`, '', 1),
    { from: 'code', tag: 'CODE: score', text: `Beam ${PAYOUT_BEAM} scores 2.11. Above zero, so it survives.`, stage: 1, body: <Raw>{SCORE_TEXT}</Raw> },
    { from: 'code', tag: 'CODE: end round 1', text: '2 beams end as repeats. 6 keep running, each with a new question.', stage: 2, body: <><BeamLanes stage={2} /><BeamInputs round={2} /></> },
    { from: 'code', tag: 'CODE: end round 2', text: 'Last round, so the remaining 6 beams end.', stage: 3, body: <BeamLanes stage={3} /> },
    ]),
    ...digestRows(stages),
    ...reviewRows(stages),
    ...inPhase('check', answerRows(3)),
  ]
}

function TopicBoard({ upTo, current }: { upTo: number; current?: number[] }) {
  return (
    <div className="sd-board">
      {mcts.topics.map((t) => {
        const mine = TRIES.filter((x) => x.n <= upTo && x.topic === t.id)
        const avg = mine.length ? (mine.reduce((sum, x) => sum + x.score, 0) / mine.length).toFixed(2) : '–'
        return (
          <div key={t.id} className="sd-col">
            <div className="sd-col-head"><strong>{TOPIC[t.id]}</strong><span>Average {avg}</span></div>
            {mine.map((x) => <div key={x.n} className={`sd-try ${tone(x.status)} ${current?.includes(x.n) ? 'star' : ''}`}>Try {x.n}: {x.score.toFixed(2)}</div>)}
          </div>
        )
      })}
    </div>
  )
}

function ChoiceTable({ n, c }: { n: number; c: number }) {
  const { rows, best } = pickTopic(TRIES[n - 1].options, c)
  return (
    <div className="sd-scroll">
      <table className="data-table">
        <thead><tr><th>Topic</th><th>Times tried</th><th>Average so far</th><th>+ Curiosity bonus</th><th>= Total</th></tr></thead>
        <tbody>
          {rows.map((o) => (
            <tr key={o.id} className={o.id === best ? 'best' : ''}>
              <td>{TOPIC[o.id]}{o.id === best ? ' ← goes here' : ''}</td><td>{o.visits}</td><td>{o.average.toFixed(2)}</td><td>{(o.curiosity + o.headStart).toFixed(2)}</td><td><strong>{o.total.toFixed(2)}</strong></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function mctsRows(): Row[] {
  const [propose, search, read, conclude] = MCTS_TRACE
  return [
    { from: 'code', tag: 'CODE: topics', text: '13 files grouped into 7 topics. 16 tries to spend.', body: <TopicBoard upTo={0} /> },
    { from: 'code', tag: 'CODE: try 1', text: 'Untried topics go first. Customer contracts scores 2.21.', body: <TopicBoard upTo={1} current={[1]} /> },
    ...callRows('mcts-0', 'try 2', propose, 'People and pay: suggests 3 theories to test', ''),
    ...callRows('mcts-1', 'try 2', search, 'Tests the first theory with a search', 'Finds the agreements and the bank loan'),
    ...callRows('mcts-2', 'try 2', read, 'Opens the employment agreements', 'Returns the section on a sale'),
    ...callRows('mcts-3', 'try 2', conclude, `Concludes: ${usd} owed, advises settling who pays`, ''),
    { from: 'code', tag: 'CODE: score', text: 'Scores 2.11, added to the topic average. This is how it learns.', body: <><Raw>{SCORE_TEXT}</Raw><TopicBoard upTo={2} current={[2]} /></> },
    { from: 'code', tag: 'CODE: tries 3 to 7', text: 'One try for every other topic. Company structure scores lowest.', body: <TopicBoard upTo={7} current={[3, 4, 5, 6, 7]} /> },
    { from: 'code', tag: 'CODE: choose try 11', text: 'Average + curiosity bonus. People and pay wins, so it returns.', body: <ChoiceTable n={11} c={mcts.settings.exploration_c} /> },
    { from: 'code', tag: 'CODE: after 16 tries', text: 'Most topics got 2 or 3 tries. Company structure got 1.', body: <TopicBoard upTo={16} /> },
    ...answerRows(),
  ]
}

function BeamTry() {
  const [width, setWidth] = useState(8)
  const [variety, setVariety] = useState(true)
  const kept = useMemo(() => pickLeads(width, variety), [width, variety])
  const ok = kept.includes(PAYOUT_LEAD)
  return (
    <details className="card sd-more">
      <summary>Try it: change the number of beams</summary>
      <div className="sd-controls">
        <label><span>Beams to start: <strong>{width}</strong></span><input type="range" min={1} max={28} value={width} onChange={(e) => setWidth(Number(e.target.value))} /></label>
        <label className="sd-check"><input type="checkbox" checked={variety} onChange={(e) => setVariety(e.target.checked)} /> Reward variety</label>
      </div>
      <p className={ok ? 'sd-ok' : 'sd-bad'}>{ok ? '✓ The executive pay lead starts a beam.' : '✗ The executive pay lead is dropped. No beam finds the payouts this way.'}</p>
      <LeadGrid kept={kept} focus />
    </details>
  )
}

function MctsTry() {
  const [c, setC] = useState(mcts.settings.exploration_c)
  const { best } = pickTopic(TRIES[14].options, c)
  return (
    <details className="card sd-more">
      <summary>Try it: change how curious it is (try 15)</summary>
      <div className="sd-controls">
        <label><span>Curiosity: <strong>{c.toFixed(2)}</strong></span><input type="range" min={0} max={3} step={0.1} value={c} onChange={(e) => setC(Number(e.target.value))} /></label>
        <button className="btn" onClick={() => setC(mcts.settings.exploration_c)}>Reset to 1.41</button>
      </div>
      <p className="sd-ok">Next stop: {TOPIC[best]}</p>
      <ChoiceTable n={15} c={c} />
    </details>
  )
}

const SETTINGS: Record<Kind, Array<[string, string, string, string]>> = {
  beam: [
    ['Number of beams', 'beam_width', '8', 'The most beams that can run in a round. More means fewer misses, but more time.'],
    ['Rounds', 'max_depth', '2', 'How long a beam can live. Here: one investigation, then one follow-up.'],
    ['Follow-ups per beam', 'branch_factor', '1', 'How many follow-up questions a surviving beam gets.'],
    ['Looks per beam, each round', 'hop_budget', '2', 'How many searches or files before it must decide.'],
    ['Search first', 'search_first', 'off here, on in new runs', 'Gives each beam its passage before its first LLM call.'],
    ['Variety penalty', 'diversity_penalty', '0.25', 'Points lost for repeating a topic. At 0, one topic can take over.'],
  ],
  mcts: [
    ['Tries', 'rollouts', '16', 'The total budget. More tries means more findings, but more time.'],
    ['Curiosity', 'exploration_c', '1.414', 'Low sticks with what works. High keeps testing neglected topics.'],
    ['Theories per topic', 'branch_factor', '3', 'How many ideas it can test inside one topic.'],
    ['Depth', 'max_depth', '3', 'Topic, then theory, then follow-up.'],
    ['Looks per try', 'hop_budget', '2', 'How many searches or files before it must decide.'],
  ],
}

const COPY = {
  beam: {
    name: 'Beam Search',
    line: <>Follow several leads at once, and drop the weak ones. <strong>Each lead it follows is a beam.</strong></>,
    result: 'Whole task: 30 of 50 checks passed, 6 findings, one run with stage 1 only.',
  },
  mcts: {
    name: 'Monte Carlo Tree Search (MCTS)',
    line: <>Try one thing at a time, and <strong>go back to topics that pay off.</strong></>,
    result: 'Whole task: 27 of 50 checks passed, 14 findings, one run.',
  },
}

export default function SearchDemo({ kind }: { kind: Kind }) {
  const [thinking, setThinking] = useState<Thinking | null>(null)
  const [stages, setStages] = useState<Stages | null>(null)
  useEffect(() => {
    let live = true
    fetch('/demo-thinking.json')
      .then((r) => r.json())
      .then((d) => { if (live && d?.steps) setThinking(d) })
      .catch(() => {}) // not recorded yet
    if (kind === 'beam') {
      fetch('/demo-beamsearch.json')
        .then((r) => r.json())
        .then((d) => { if (live && d?.digest && d?.review) setStages(d) })
        .catch(() => {}) // not recorded yet
    }
    return () => { live = false }
  }, [kind])
  const rows = useMemo(() => (kind === 'beam' ? beamRows(stages) : mctsRows()), [kind, stages])
  const copy = COPY[kind]
  return (
    <div className="sd">
      <header className="sd-hero">
        <h1>{copy.name}</h1>
        <p>{copy.line}</p>
        <p className="sd-case">The question: <strong>if Ridgeline is sold, who pays the executives?</strong> The AI has 13 files. {kind === 'beam' ? 'The code tells one beam to check severance' : 'The code gives it "Employment/Benefits" as a topic'}, but not the answer.</p>
      </header>
      <Timeline key={kind} rows={rows} thinking={thinking} beams={kind === 'beam'} stages={stages} />
      {kind === 'beam' ? <BeamTry /> : <MctsTry />}
      <details className="card sd-more">
        <summary>Settings and overall score</summary>
        <div className="sd-scroll">
          <table className="data-table">
            <thead><tr><th>Setting</th><th>Value</th><th>What it does</th></tr></thead>
            <tbody>{SETTINGS[kind].map(([n, code, v, d]) => <tr key={code}><td>{n} <code>{code}</code></td><td><strong>{v}</strong></td><td>{d}</td></tr>)}</tbody>
          </table>
        </div>
        <p>{copy.result} We chose this question because both searches solved it.</p>
      </details>
    </div>
  )
}
