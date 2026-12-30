import { useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'

export interface TraceEvent {
  step: number
  kind?: string
  source?: string
  turn?: number | null
  prompt_tokens?: number | null
  completion_tokens?: number | null
  thinking?: string
  tool: string
  args: Record<string, unknown>
  status?: string
  duration_ms: number
  is_error: boolean
  result_bytes: number
  preview?: string
  content?: string
  result_preview?: string
  result_text?: string
  start_s?: number
  cost_usd?: number | null
}
export interface TraceRun {
  run_id: string
  label: string
  client_name: string
  started_at: string
  error_count: number
  tool_calls?: number
  cost_usd?: number | null
  trajectory_file: string
  events: TraceEvent[]
}
type Kind = 'stage' | 'ask' | 'say' | 'look' | 'excel' | 'save' | 'pack'
type Lane = { id: string; name: string; from: number; to: number; cost: number | null; tools: number; findings: number; bad: boolean; steps: TraceEvent[] }

const KINDS: [Kind, string][] = [['stage', 'Pipeline step'], ['ask', 'Task'], ['say', 'What the model wrote'], ['look', 'Search or read'], ['excel', 'Excel'], ['save', 'Save a finding'], ['pack', 'Memory shortened']]
const EXCEL = ['list_sheets', 'search_sheets', 'query_sql', 'read_range', 'formula_audit', 'run_analysis'], SAVE = ['upsert_finding', 'record_cleared_item']
const AGENT_STAGES = ['part2_agent', 'beamsearch_review', 'confirmatory_agent'] // these pipeline steps are the agent itself, so they share its row
const NAMES: Record<string, string> = { manifest: 'Map of the room', manifest_turn0: 'Map of the room', room_index: 'Search index', anchor_digest: 'Main documents', strategy_router: 'Choice of search', flat_exhaustive: 'Read everything', beamsearch_qa: 'Beam search', beamsearch_digest: 'Join the findings', mcts_exploration: 'MCTS', matter_dossier_audit: 'Matter by matter', deliverable_compiler: 'Write the report' }

const kindOf = (e: TraceEvent): Kind => e.kind === 'stage' ? 'stage' : e.kind === 'user' ? 'ask' : e.kind === 'compaction' ? 'pack' : e.kind === 'assistant' || e.kind === 'error' ? 'say' : SAVE.includes(e.tool) ? 'save' : EXCEL.includes(e.tool) ? 'excel' : 'look'
const money = (n: number) => n === 0 ? '$0' : n < 0.01 ? `$${n.toFixed(4)}` : `$${n.toFixed(2)}`
const time = (s: number) => s < 60 ? `${s < 10 ? s.toFixed(1) : Math.round(s)} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`
const num = (n: number) => n.toLocaleString('en-US')
const body = (e: TraceEvent) => e.content || e.result_text || e.preview || e.result_preview || ''
const title = (e: TraceEvent) => e.kind === 'stage' ? NAMES[e.tool] ?? e.tool.replace(/_/g, ' ') : e.kind === 'user' ? 'Task for the agent' : e.kind === 'assistant' ? 'Model wrote' : e.kind === 'compaction' ? 'Memory shortened' : e.kind === 'error' ? 'Reply not understood' : e.tool
const args = (a?: Record<string, unknown>) => Object.entries(a ?? {}).map(([k, v]) => `${k}: ${typeof v === 'string' ? v : JSON.stringify(v)}`).join(' · ')
const agentRow = (e: TraceEvent) => e.kind !== 'stage' || AGENT_STAGES.includes(e.tool)

function Show({ v }: { v: unknown }): ReactNode {
  if (v === null || v === undefined || v === '') return <span className="tr-soft">empty</span>
  if (Array.isArray(v)) return v.length === 0 ? <span className="tr-soft">nothing</span> : v.every((x) => typeof x !== 'object') ? <>{v.join(', ')}</> : <ol>{v.map((x, i) => <li key={i}><Show v={x} /></li>)}</ol>
  if (typeof v === 'object') return <dl>{Object.entries(v).map(([k, x]) => <div key={k}><dt>{k}</dt><dd><Show v={x} /></dd></div>)}</dl>
  return <span className="tr-text">{String(v)}</span>
}
function Result({ text }: { text: string }) {
  let v: unknown = text
  if (/^\s*[{[]/.test(text)) try { v = JSON.parse(text) } catch { /* cut or plain text */ }
  return <div className="tr-box"><Show v={v} /></div>
}

/** Older runs have no times. Then the steps are put one after another, by how long each took. */
function place(run: TraceRun) {
  const timed = run.events.some((e) => e.start_s !== undefined), at: Record<number, number> = {}
  let t = 0
  for (const e of run.events) { at[e.step] = timed ? e.start_s ?? t : t; t = timed ? at[e.step] : t + e.duration_ms / 1000 }
  return { timed, at }
}

export default function Trace({ run }: { run: TraceRun }) {
  const [lane, setLane] = useState(''), [kind, setKind] = useState(''), [word, setWord] = useState(''), [sel, setSel] = useState<number | null>(null), side = useRef<HTMLElement>(null)
  const { timed, at } = useMemo(() => place(run), [run])
  const lanes = useMemo(() => {
    const out: Lane[] = [], add = (id: string, name: string, steps: TraceEvent[]) => {
      if (!steps.length) return
      const own = steps.filter((e) => e.kind === 'stage'), told = steps.filter((e) => e.cost_usd !== undefined && e.cost_usd !== null), paid = own.some((e) => e.cost_usd !== undefined && e.cost_usd !== null) ? own : told
      out.push({ id, name, steps, from: Math.min(...steps.map((e) => at[e.step])), to: Math.max(...steps.map((e) => at[e.step] + e.duration_ms / 1000)), cost: paid.length ? paid.reduce((a, e) => a + (e.cost_usd ?? 0), 0) : null, tools: steps.filter((e) => e.kind === 'tool_result').length, findings: steps.filter((e) => e.tool === 'upsert_finding' && !e.is_error).length, bad: steps.some((e) => e.is_error) })
    }
    run.events.filter((e) => !agentRow(e)).forEach((e) => add(`s${e.step}`, title(e), [e]))
    add('agent', 'Agent', run.events.filter(agentRow))
    return out.sort((a, b) => a.from - b.from)
  }, [run, at])
  const end = Math.max(0.1, ...lanes.map((l) => l.to)), laneOf = (e: TraceEvent) => agentRow(e) ? 'agent' : `s${e.step}`
  // Detect silent compaction drops (prompt_tokens drops >35% between consecutive assistant steps without an explicit compaction event)
  const silentDrop = useMemo(() => {
    const drops: Record<number, { prev: number; next: number; pct: number }> = {}
    let prevTok: number | null = null
    let sawExplicit = false
    for (const e of run.events) {
      if (e.kind === 'compaction') { sawExplicit = true; continue }
      if (e.kind === 'assistant' && e.prompt_tokens && e.prompt_tokens > 0) {
        if (prevTok !== null && !sawExplicit && e.prompt_tokens < prevTok * 0.65 && prevTok - e.prompt_tokens >= 1000) {
          drops[e.step] = { prev: prevTok, next: e.prompt_tokens, pct: Math.round((1 - e.prompt_tokens / prevTok) * 100) }
        }
        prevTok = e.prompt_tokens
        sawExplicit = false
      }
    }
    return drops
  }, [run.events])
  const steps = run.events.filter((e) => (!lane || laneOf(e) === lane) && (!kind || (kind === 'bad' ? e.is_error : kind === 'pack' ? (kindOf(e) === 'pack' || Boolean(silentDrop[e.step])) : kindOf(e) === kind)) && (!word || `${title(e)} ${args(e.args)} ${body(e)} ${silentDrop[e.step] ? 'compaction' : ''}`.toLowerCase().includes(word.toLowerCase()))).sort((a, b) => at[a.step] - at[b.step] || a.step - b.step)
  const one = run.events.find((e) => e.step === sel), i = steps.findIndex((e) => e.step === sel), used = KINDS.filter(([k]) => run.events.some((e) => kindOf(e) === k) || (k === 'pack' && Object.keys(silentDrop).length > 0))
  const pick = (n: number) => { setSel(n); if (matchMedia('(max-width: 1100px)').matches) setTimeout(() => side.current?.scrollIntoView({ block: 'nearest' }), 50) }

  return <div className="trace card">
    <p className="tr-sum"><b>{run.label || run.run_id}</b> <span className="tr-soft">{run.started_at.replace('T', ' ').replace('Z', ' UTC')} · {time(end)} · {run.events.length} steps · {run.tool_calls ?? 0} tool calls · {run.error_count} refused or failed · {run.cost_usd === undefined || run.cost_usd === null ? 'cost not saved' : money(run.cost_usd)}</span></p>
    {!timed && <p className="tr-note">This run is from before the times and costs were saved. The steps are in the right order, but their place on the line isn’t the real time.</p>}
    <div className="tr-scroll" tabIndex={0} aria-label="Steps over time"><table className="tr-lanes"><thead><tr><th>Step or agent</th><th>Time</th><th>Cost</th><th className="tr-line"><span>0 s</span><span>{time(end)}</span></th></tr></thead><tbody>{lanes.map((l) => <tr key={l.id} className={lane === l.id ? 'on' : ''}>
      <td><button className="tr-link" aria-pressed={lane === l.id} onClick={() => { setLane(lane === l.id ? '' : l.id); setSel(l.id !== 'agent' && lane !== l.id ? l.steps[0].step : null) }}>{l.name}</button>{l.id === 'agent' && <small>{l.tools} tool calls · {l.findings} {l.findings === 1 ? 'finding' : 'findings'} saved</small>}</td>
      <td>{time(l.to - l.from)}</td><td>{l.cost === null ? <span className="tr-soft">not saved</span> : money(l.cost)}</td>
      <td className="tr-line"><div><i style={{ left: `${100 * l.from / end}%`, width: `${Math.max(0.5, 100 * (l.to - l.from) / end)}%` }} />{l.steps.filter((e) => !(l.id === 'agent' && e.kind === 'stage')).map((e) => <button key={e.step} tabIndex={-1} className={`tr-tick t-${kindOf(e)}${e.is_error ? ' t-bad' : ''}${sel === e.step ? ' on' : ''}`} style={{ left: `${100 * at[e.step] / end}%` }} title={`${title(e)}: ${(args(e.args) || body(e)).slice(0, 90)}`} aria-label={`Step ${e.step}, ${title(e)}`} onClick={() => pick(e.step)} />)}</div></td></tr>)}</tbody></table></div>
    <p className="tr-legend">{used.map(([k, n]) => <span key={k}><i className={`t-${k}`} />{n}</span>)}<span><i className="t-bad" />Refused or failed</span></p>

    <div className="tr-pick"><label>Step or agent <select value={lane} onChange={(e) => { setLane(e.target.value); setSel(null) }}><option value="">All</option>{lanes.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}</select></label>
      <label>Kind <select value={kind} onChange={(e) => setKind(e.target.value)}><option value="">All</option>{used.map(([k, n]) => <option key={k} value={k}>{n}</option>)}<option value="bad">Refused or failed</option></select></label>
      <label>Find <input value={word} onChange={(e) => setWord(e.target.value)} placeholder="a file, a word, an amount" /></label><span className="tr-soft">{steps.length} of {run.events.length} steps</span></div>
    <div className="tr-view"><ol className="tr-steps">{steps.map((e) => {
        const drop = silentDrop[e.step]
        return <li key={e.step}><button aria-pressed={sel === e.step} className={`t-${drop ? 'pack' : kindOf(e)}${e.is_error ? ' t-bad' : ''}`} onClick={() => pick(e.step)}>
        <span className="tr-soft">{timed ? time(at[e.step]) : `#${e.step}`}</span><span><b>{title(e)}</b>{e.kind === 'compaction' && <span style={{ marginLeft: 8, padding: '1px 6px', borderRadius: 4, fontSize: 11, fontWeight: 700, background: 'rgba(245,158,11,0.2)', color: '#fbbf24' }}>COMPACTION</span>}{drop && <span style={{ marginLeft: 8, padding: '1px 6px', borderRadius: 4, fontSize: 11, fontWeight: 700, background: 'rgba(245,158,11,0.22)', color: '#fbbf24' }}>⚡ Silent compaction: {num(drop.prev)} → {num(drop.next)} tok (−{drop.pct}%)</span>}{e.kind === 'assistant' && e.prompt_tokens ? <span className="tr-soft" style={{ marginLeft: 8, fontSize: 11 }}>{num(e.prompt_tokens)} tok in{e.completion_tokens ? ` · ${num(e.completion_tokens)} out` : ''}</span> : null}{e.kind === 'tool_result' && <span className="tr-args">{args(e.args)}</span>}<span className="tr-brief">{e.is_error && <b className="tr-no">Refused or failed: </b>}{body(e).replace(/\s+/g, ' ').slice(0, 220)}</span></span></button></li>
      })}
        {!steps.length && <li className="tr-note">No steps match this choice.</li>}</ol>
      <aside ref={side} aria-live="polite">{one ? <div className="tr-side"><p className="tr-nav"><button className="btn" disabled={i <= 0} onClick={() => setSel(steps[i - 1].step)}>Back</button><button className="btn" disabled={i < 0 || i >= steps.length - 1} onClick={() => setSel(steps[i + 1].step)}>Next</button><button className="tr-link" onClick={() => setSel(null)}>Close</button></p>
          <h3>Step {one.step}: {title(one)}</h3>
          <p className="tr-soft">{[one.turn ? `Turn ${one.turn}` : '', timed ? `after ${time(at[one.step])}` : '', one.duration_ms > 0 ? `took ${one.duration_ms < 1000 ? `${num(Math.round(one.duration_ms))} ms` : time(one.duration_ms / 1000)}` : '', one.prompt_tokens && one.kind === 'assistant' ? `${num(one.prompt_tokens)} tokens in, ${num(one.completion_tokens ?? 0)} out` : '', one.cost_usd !== undefined && one.cost_usd !== null ? money(one.cost_usd) : ''].filter(Boolean).join(' · ')}</p>
          {one.thinking && <details><summary>What the model thought</summary><div className="tr-box"><span className="tr-text">{one.thinking}</span></div></details>}
          {one.kind === 'tool_result' && <><h4>What the model asked</h4><div className="tr-box"><Show v={one.args} /></div><h4>What came back{one.is_error && <span className="tr-no"> (refused or failed)</span>}</h4></>}
          {one.kind === 'compaction' && <h4>What the model still remembers</h4>}<Result text={body(one)} /></div>
        : <p className="tr-side tr-soft">Choose a step to see exactly what the model asked and what came back.</p>}</aside></div>
    <p className="tr-soft tr-file">{run.trajectory_file}</p>
  </div>
}
