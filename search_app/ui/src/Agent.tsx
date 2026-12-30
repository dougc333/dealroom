import { useCallback, useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { api } from './api'

type State = 'working' | 'done' | 'limit' | 'failed' | 'stopped'
type Tool = { name: string; about: string; args: Record<string, { type: string | string[]; description?: string }>; need: string[] }
type Head = { id: string; kind: string; text: string; status: string; spent: number; cap: number; seconds: number; findings: number; steps: number; worker_model: string; lead_model: string }
type Info = { claude: boolean; rg: boolean; limit: number; spent: number; models: string[]; worker_model: string; lead_model: string; at_once: number; shares: Record<string, number>; tools: Tool[]; save: string; current: string | null; runs: Head[] }
type One = { id: string; role: string; name: string; model: string; state: State; why: string; share: number; usd: number | null; guess: boolean; tokens: number; calls: number; findings: number; from: number; to: number | null; said: string; prompt: string; system: string }
type Step = { n: number; agent: string; at: number; kind: 'tool' | 'say'; tool?: string; args?: Record<string, unknown>; ok?: boolean; ms?: number; size?: number; brief: string }
type Finding = { id: string; agent: string; topic: string; kind: 'fact' | 'missing'; claim: string; importance: string; quote: string; file: number; name: string; path: string; part: number; looked_for: { phrase: string; passages: number }[]; supported: string; reason: string }
type Run = Omit<Head, 'findings' | 'steps'> & { topics: number; error: string; agents: One[]; steps: Step[]; findings: Finding[]; answer: { answer: string; found: boolean } | null; report: string; notes: string[] }
type Q = { id: string; title: string; full: string; known: string }

const KIND: Record<string, string> = { search: 'text', find_exact: 'text', read: 'read', word_tables: 'read', room_map: 'text', folder_files: 'text', search_sheets: 'excel', list_sheets: 'excel', read_range: 'excel', query_sql: 'excel', formula_audit: 'excel', save_finding: 'save' }
const KINDS: [string, string][] = [['text', 'Search text'], ['excel', 'Excel'], ['read', 'Read'], ['save', 'Save a finding'], ['say', 'Claude’s own words']]
const SAYS: Record<string, string> = { working: 'Working', done: 'Done', limit: 'Money used up', failed: 'Failed', stopped: 'Stopped', running: 'Running', 'broken off': 'Broken off' }
const usd = (n: number) => { const v = Number(n ?? 0); return v > 0 && v < .01 ? '< $0.01' : `$${v.toFixed(2)}` }, num = (n: number) => (n ?? 0).toLocaleString('en-US')
const time = (s: number) => s < 60 ? `${s < 10 ? s.toFixed(1) : Math.round(s)} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`
const kindOf = (s: Step) => s.kind === 'say' ? 'say' : KIND[s.tool!] ?? 'text'
const short = (a?: Record<string, unknown>) => Object.entries(a ?? {}).map(([k, v]) => `${k}: ${typeof v === 'string' ? v : JSON.stringify(v)}`).join(' · ')

/** Shows any result: text as text, lists as lists, fields with their names. */
function Show({ v }: { v: unknown }): ReactNode {
  if (v === null || v === undefined || v === '') return <span className="soft">empty</span>
  if (Array.isArray(v)) return v.length === 0 ? <span className="soft">nothing</span> : v.every(x => typeof x !== 'object') ? <>{v.join(', ')}</> : <ol className="vals">{v.map((x, i) => <li key={i}><Show v={x} /></li>)}</ol>
  if (typeof v === 'object') return <dl className="vals">{Object.entries(v).map(([k, x]) => <div key={k}><dt>{k}</dt><dd><Show v={x} /></dd></div>)}</dl>
  return <span className="txt">{String(v)}</span>
}
function Result({ text }: { text: string }) {
  let v: unknown = text; try { v = JSON.parse(text) } catch { /* plain text, or cut */ }
  return <div className="res" tabIndex={0} aria-label="What came back"><Show v={v} /></div>
}

/** The few Markdown forms a report uses. [F3] becomes a button. */
function Report({ text, open }: { text: string; open: (id: string) => void }) {
  const line = (s: string) => s.split(/(\*\*[^*]+\*\*|\[F\d+(?:[,;\s]+F\d+)*\])/g).map((x, i) => x.startsWith('**') && x.length > 4 ? <b key={i}>{x.slice(2, -2)}</b> : /^\[F\d/.test(x) ? <span key={i}>{x.match(/F\d+/g)!.map(f => <button key={f} className="cite" onClick={() => open(f)}>{f}</button>)}</span> : x)
  return <div className="paper rep">{text.split('\n').map((l, i) => { const h = l.match(/^(#{1,4})\s+(.*)/), b = l.match(/^(\s*)(?:[-*]|\d+\.)\s+(.*)/)
    return h ? h[1].length < 3 ? <h2 key={i}>{line(h[2])}</h2> : <h3 key={i}>{line(h[2])}</h3> : b ? <p key={i} className="li" style={{ marginLeft: 18 + b[1].length * 8 }}>{line(b[2])}</p> : l.trim() && !/^-{3,}$/.test(l) ? <p key={i}>{line(l)}</p> : null })}</div>
}

function TryTool({ tools }: { tools: Tool[] }) {
  const [name, setName] = useState('search'), [args, setArgs] = useState<Record<string, string>>({ query: 'landlord consent change of control' }), [got, setGot] = useState<{ ok: boolean; ms: number; text: string } | null>(null), [busy, setBusy] = useState(false), [err, setErr] = useState(''), t = tools.find(x => x.name === name)
  if (!t) return null
  const go = async () => { setBusy(true); setErr(''); try { setGot(await api('/api/agent/tool', { name, args: Object.fromEntries(Object.entries(args).filter(([k, v]) => k in t.args && v.trim()).map(([k, v]) => { const ty = t.args[k].type; return [k, ty === 'integer' ? Number(v) : ty === 'boolean' ? v === 'true' : v] })) })) } catch (e) { setErr((e as Error).message) } finally { setBusy(false) } }
  return <><p>This is what Claude gets to see. No model, no cost. </p>
    <form onSubmit={e => { e.preventDefault(); go() }}><label className="mid">Tool<select value={name} onChange={e => { setName(e.target.value); setGot(null) }}>{tools.map(x => <option key={x.name}>{x.name}</option>)}</select></label>
      {Object.entries(t.args).map(([k, a]) => <label key={k} className={['query', 'pattern', 'sql'].includes(k) ? 'wide' : 'mid2'}>{k}{t.need.includes(k) ? '' : ' (optional)'}{a.type === 'boolean' ? <select value={args[k] ?? 'false'} onChange={e => setArgs({ ...args, [k]: e.target.value })}><option value="false">no</option><option value="true">yes</option></select> : <input type={a.type === 'integer' ? 'number' : 'text'} value={args[k] ?? ''} onChange={e => setArgs({ ...args, [k]: e.target.value })} />}</label>)}
      <button className="solid" disabled={busy || t.need.some(k => !args[k]?.trim())}>{busy ? 'Running…' : 'Run tool'}</button></form>
    <p className="soft">{t.about}</p>{err && <p className="note bad" role="alert">{err}</p>}
    {got && <><p>{got.ok ? <b className="yes">Worked</b> : <b className="no">Refused</b>}, {num(got.ms)} ms, {num(got.text.length)} characters (about {num(Math.round(got.text.length / 4))} tokens for Claude)</p><div className="paper"><Result text={got.text} /></div></>}</>
}

function NewRun({ info, started }: { info: Info; started: (id: string) => void }) {
  const [kind, setKind] = useState<'ask' | 'review'>('ask'), [text, setText] = useState(''), [cap, setCap] = useState('0.25'), [topics, setTopics] = useState(3), [worker, setWorker] = useState(info.worker_model), [lead, setLead] = useState(info.lead_model), [qs, setQs] = useState<Q[]>([]), [busy, setBusy] = useState(false), [err, setErr] = useState('')
  useEffect(() => { api<{ rows: Q[] }>('/api/try/questions').then(d => setQs(d.rows)).catch(() => {}) }, [])
  const left = Math.max(0, info.limit - info.spent), n = Number(cap), low = kind === 'ask' ? .05 : .5, bad = !(n >= low && n <= left + 1e-9), rest = 1 - Object.values(info.shares).reduce((a, b) => a + b, 0)
  const swap = (k: 'ask' | 'review') => { setKind(k); setErr(''); setCap(String(Math.min(k === 'ask' ? .25 : 2, Math.floor(left * 100) / 100))); setText(k === 'review' ? 'Find the red flags that the buyer of this company must know about before signing.' : '') }
  const go = async () => { setBusy(true); setErr(''); try { started((await api<{ id: string }>('/api/agent/start', { kind, text, cap: n, topics, worker_model: worker, lead_model: lead })).id) } catch (e) { setErr((e as Error).message) } finally { setBusy(false) } }
  const models = (v: string, f: (x: string) => void) => <select value={v} onChange={e => f(e.target.value)}>{info.models.map(m => <option key={m} value={m}>{m[0].toUpperCase() + m.slice(1)}</option>)}</select>
  return <section aria-label="New run">
    <fieldset className="stages"><legend>What should Claude do?</legend>
      <label className={kind === 'ask' ? 'on' : ''}><input type="radio" name="kind" checked={kind === 'ask'} onChange={() => swap('ask')} /><span><b>Answer one question</b><small>One Claude searches until it has the answer and the proof.</small></span></label>
      <label className={kind === 'review' ? 'on' : ''}><input type="radio" name="kind" checked={kind === 'review'} onChange={() => swap('review')} /><span><b>Review the room</b><small>A lead makes topics, one worker per topic, then a check and a report.</small></span></label></fieldset>
    <form onSubmit={e => { e.preventDefault(); go() }}>
      {kind === 'ask' && qs.length > 0 && <label className="mid">Test question<select value={qs.find(q => q.full === text)?.id ?? ''} onChange={e => setText(qs.find(q => q.id === e.target.value)?.full ?? '')}><option value="">Your own question</option>{qs.map(q => <option key={q.id} value={q.id}>{q.title}</option>)}</select></label>}
      <label className="wide">{kind === 'ask' ? 'Question' : 'Assignment'}<input type="text" value={text} onChange={e => setText(e.target.value)} placeholder="How many shares are in the retention grant?" /></label></form>
    <form onSubmit={e => { e.preventDefault(); go() }}>
      <label className="mid2">{kind === 'ask' ? 'Model' : 'Workers’ model'}{models(worker, setWorker)}</label>
      {kind === 'review' && <><label className="mid2">Lead, check, report{models(lead, setLead)}</label><label>Topics<select value={topics} onChange={e => setTopics(Number(e.target.value))}>{[1, 2, 3, 4, 5, 6, 7, 8].map(x => <option key={x}>{x}</option>)}</select></label></>}
      <label>Limit in dollars<input type="number" min={low} max={left} step="0.05" value={cap} onChange={e => setCap(e.target.value)} /></label>
      <button className="solid" disabled={busy || bad || !text.trim() || !info.claude || !!info.current}>{busy ? 'Starting…' : `Run, at most ${bad ? '…' : usd(n)}`}</button></form>
    {bad ? <p className="bad">{left < low ? `Only ${usd(left)} is left of the ${usd(info.limit)}.` : `Choose a limit between ${usd(low)} and ${usd(left)}.`}</p> : kind === 'review' && <p className="soft">Each of the {topics} workers gets {usd(n * rest / topics)}. The lead gets {usd(n * info.shares.lead)}, the check {usd(n * info.shares.check)} and the report {usd(n * info.shares.report)}.</p>}
    {!info.claude && <p className="note bad">Claude Code wasn’t found on this computer. Install it, run <code>claude</code> once to sign in, and restart the server. The tools further down work without it.</p>}
    {err && <p className="note bad" role="alert">{err}</p>}
    <p className="soft">What Claude reads goes to Anthropic. With a client’s real data room, check first that this is allowed.</p></section>
}

function Trace({ run, agent, setAgent, sel, setSel }: { run: Run; agent: string; setAgent: (a: string) => void; sel: number | null; setSel: (n: number | null) => void }) {
  const [kind, setKind] = useState(''), [word, setWord] = useState(''), [full, setFull] = useState<(Step & { result: string }) | null>(null), [err, setErr] = useState(''), side = useRef<HTMLElement>(null)
  const end = Math.max(run.seconds, ...run.agents.map(a => a.to ?? 0), 1), one = run.agents.find(a => a.id === agent), names = Object.fromEntries(run.agents.map(a => [a.id, a.name]))
  const steps = run.steps.filter(s => (!agent || s.agent === agent) && (!kind || (kind === 'bad' ? s.ok === false : kindOf(s) === kind)) && (!word || `${s.tool ?? ''} ${short(s.args)} ${s.brief}`.toLowerCase().includes(word.toLowerCase())))
  useEffect(() => { if (sel === null) { setFull(null); return } let on = true; setErr(''); api<Step & { result: string }>(`/api/agent/run/${run.id}/step/${sel}`).then(d => on && setFull(d)).catch(e => on && setErr(e.message)); return () => { on = false } }, [sel, run.id])
  const pick = (n: number) => { setSel(n); if (matchMedia('(max-width: 900px)').matches) setTimeout(() => side.current?.scrollIntoView({ block: 'start' }), 50) }
  const at = steps.findIndex(s => s.n === sel), shown = full && full.n === sel ? full : null
  return <>
    <div className="lanes scroll" tabIndex={0} aria-label="Agents over time"><table><thead><tr><th>Agent</th><th>State</th><th>Cost</th><th className="lane">0 s<span>{time(end)}</span></th></tr></thead><tbody>{run.agents.map(a => <tr key={a.id} className={a.id === agent ? 'here' : ''}>
      <td><button className="link" aria-pressed={a.id === agent} onClick={() => { setAgent(a.id === agent ? '' : a.id); setSel(null) }}>{a.name}</button><small>{a.model} · {a.calls} {a.calls === 1 ? 'step' : 'steps'}{a.findings ? ` · ${a.findings} ${a.findings === 1 ? 'finding' : 'findings'}` : ''}</small></td>
      <td><span className={`st ${a.state}`}>{SAYS[a.state]}</span></td><td className="num">{a.usd === null ? <span className="soft">up to {usd(a.share)}</span> : <>{a.guess ? 'at most ' : ''}{usd(a.usd)}<small>of {usd(a.share)}</small></>}</td>
      <td className="lane"><div><i className={a.state} style={{ left: `${100 * a.from / end}%`, width: `${Math.max(.6, 100 * ((a.to ?? end) - a.from) / end)}%` }} />{run.steps.filter(s => s.agent === a.id).map(s => <button key={s.n} className={`tick k-${kindOf(s)}${s.ok === false ? ' refused' : ''}${s.n === sel ? ' on' : ''}`} style={{ left: `${100 * s.at / end}%` }} title={`${s.tool ?? 'Claude says'}: ${s.brief.slice(0, 90)}`} aria-label={`Step ${s.n + 1}, ${s.tool ?? 'Claude says'}`} tabIndex={-1} onClick={() => pick(s.n)} />)}</div></td></tr>)}</tbody></table></div>
    <div className="legend">{KINDS.map(([k, n]) => <span key={k}><i className={`sq k-${k}`} />{n}</span>)}<span><i className="sq refused" />Refused</span></div>

    <div className="pick3"><label>Agent <select value={agent} onChange={e => { setAgent(e.target.value); setSel(null) }}><option value="">All agents</option>{run.agents.map(a => <option key={a.id} value={a.id}>{a.name}</option>)}</select></label>
      <label>Kind <select value={kind} onChange={e => setKind(e.target.value)}><option value="">All steps</option>{KINDS.map(([k, n]) => <option key={k} value={k}>{n}</option>)}<option value="bad">Refused</option></select></label>
      <label>Find <input value={word} onChange={e => setWord(e.target.value)} placeholder="consent, SQL, a file…" /></label><span className="soft">{steps.length} of {run.steps.length} steps</span></div>
    <div className="view trace"><ol className="steps">{steps.map(s => <li key={s.n}><button aria-pressed={s.n === sel} onClick={() => pick(s.n)} className={`k-${kindOf(s)}${s.ok === false ? ' refused' : ''}`}>
        <span className="when num">{time(s.at)}</span><span><b>{s.kind === 'say' ? 'Claude says' : s.tool}</b>{!agent && run.agents.length > 1 && <small> {names[s.agent]}</small>}{s.kind === 'tool' && <span className="ar">{short(s.args)}</span>}<span className="br">{s.ok === false && <b className="no">Refused: </b>}{s.brief}</span></span></button></li>)}
        {!steps.length && <li className="empty">{run.steps.length ? 'No steps match this choice.' : one && one.state !== 'working' ? 'This agent has no steps: it gets no tools, only text.' : 'No steps yet.'}</li>}</ol>
      <aside ref={side} aria-live="polite">{sel !== null ? <div className="paper"><div className="row"><button disabled={at <= 0} onClick={() => setSel(steps[at - 1].n)}>Back</button><button disabled={at < 0 || at >= steps.length - 1} onClick={() => setSel(steps[at + 1].n)}>Next</button><button className="link" onClick={() => setSel(null)}>Close</button></div>
          {err && <p className="bad">{err}</p>}{!shown && !err && <p className="soft">Loading…</p>}
          {shown && <><h3>Step {shown.n + 1}: {shown.tool ?? 'Claude says'}</h3><p className="soft">{names[shown.agent]} · after {time(shown.at)}{shown.ms !== undefined && ` · took ${num(shown.ms)} ms`}{shown.size !== undefined && ` · about ${num(Math.round(shown.size / 4))} tokens`}</p>
            {shown.args && <><h4>What Claude asked</h4><div className="res small"><Show v={shown.args} /></div><h4>What came back{shown.ok === false && <b className="no"> (refused)</b>}</h4></>}<Result text={shown.result} /></>}</div>
        : one ? <div className="paper"><h3>{one.name}</h3><p>{SAYS[one.state]}{one.why && !['limit', 'stopped'].includes(one.why) && `: ${one.why}`}. {num(one.tokens)} tokens.</p>{one.said && <><h4>Its last words</h4><div className="res"><span className="txt">{one.said}</span></div></>}<details><summary>What it was told</summary><h4>Rules</h4><div className="res"><span className="txt">{one.system}</span></div><h4>Task</h4><div className="res"><span className="txt">{one.prompt}</span></div></details></div>
        : <div className="paper soft">Choose a step to see exactly what Claude asked and what it got back. Choose an agent above to see its task and its rules.</div>}</aside></div></>
}

function Findings({ run, mark, trace }: { run: Run; mark: string; trace: (n: number) => void }) {
  useEffect(() => { if (mark) document.getElementById(mark)?.scrollIntoView({ block: 'center' }) }, [mark])
  const order = ['high', 'medium', 'low'], rows = [...run.findings].sort((a, b) => order.indexOf(a.importance) - order.indexOf(b.importance)), step = (id: string) => run.steps.find(s => s.tool === 'save_finding' && s.ok && s.brief === `Saved as ${id}`)
  if (!rows.length) return <p className="empty">No findings{run.status === 'running' ? ' yet' : ''}. Claude saves one as soon as it has a quote that proves it.</p>
  return <><p>The code found every quote word for word in its file. {run.kind === 'review' && 'Then another Claude checked whether the text really supports the claim.'}</p>
    <div className="finds">{rows.map(f => <article key={f.id} id={f.id} className={`paper${f.id === mark ? ' marked' : ''}`}><p className="chips"><b>{f.id}</b><span className={`chip ${f.importance === 'high' ? 'out' : f.importance === 'medium' ? 'deep' : 'top'}`}>{f.importance[0].toUpperCase() + f.importance.slice(1)}</span>{f.kind === 'missing' && <span className="chip">Missing</span>}<span className="soft">{f.topic}</span></p>
      <p>{f.claim}</p><blockquote>{f.quote}</blockquote><p><a href={'/file/' + f.path.split('/').map(encodeURIComponent).join('/')}>{f.name}</a> <span className="soft">part {f.part}</span></p>
      {f.looked_for.length > 0 && <p className="soft">Searched the whole room again: {f.looked_for.map(x => `“${x.phrase}” ${x.passages ? `in ${num(x.passages)} passages` : 'nowhere'}`).join(', ')}.</p>}
      {f.supported && <p><b className={f.supported === 'yes' ? 'yes' : 'no'}>{f.supported === 'yes' ? 'Supported' : f.supported === 'partly' ? 'Partly supported' : 'Not supported, left out of the report'}</b>: {f.reason}</p>}
      {step(f.id) && <button className="link" onClick={() => trace(step(f.id)!.n)}>Show in the trace</button>}</article>)}</div></>
}

export default function Agent() {
  const [info, setInfo] = useState<Info | null>(null), [err, setErr] = useState(''), [id, setId] = useState(() => location.hash.slice(1)), [run, setRun] = useState<Run | null>(null), [tab, setTab] = useState<'trace' | 'findings' | 'report'>('trace'), [agent, setAgent] = useState(''), [sel, setSel] = useState<number | null>(null), [mark, setMark] = useState(''), [qs, setQs] = useState<Q[]>([]), view = useRef<HTMLElement>(null)
  const load = useCallback(() => api<Info>('/api/agent').then(d => { setInfo(d); setErr(''); setId(x => x || d.current || d.runs[0]?.id || '') }).catch(e => setErr(e.message)), [])
  useEffect(() => { load(); api<{ rows: Q[] }>('/api/try/questions').then(d => setQs(d.rows)).catch(() => {}) }, [load])
  useEffect(() => {
    if (!id) return
    history.replaceState(null, '', '#' + id); let on = true, timer = 0
    const get = () => api<Run>('/api/agent/run/' + id).then(d => { if (!on) return; setRun(d); setErr(''); if (d.status === 'running') timer = window.setTimeout(get, 1000); else load() }).catch(e => { if (on) { setErr(e.message); timer = window.setTimeout(get, 4000) } })
    get(); return () => { on = false; clearTimeout(timer) }
  }, [id, load])
  const open = (x: string) => { setId(x); setRun(null); setAgent(''); setSel(null); setMark(''); setTab('trace'); setTimeout(() => view.current?.scrollIntoView({ block: 'start' }), 50) }
  if (!info) return err ? <p className="note bad" role="alert">{err}</p> : <p className="soft">Loading…</p>
  const known = run && qs.find(q => q.full === run.text)?.known, r = run && run.id === id ? run : null, live = r?.status === 'running', share = Math.min(100, 100 * info.spent / info.limit)
  return <div className="agent">
    <div className="purse"><p><b>{usd(info.spent)}</b> of {usd(info.limit)} {info.current ? 'spent or set aside' : 'spent'}</p><div className="bar" role="img" aria-label={`${usd(info.spent)} of ${usd(info.limit)}`}><i style={{ width: `${share}%` }} /></div><small>All runs together. At {usd(info.limit)} nothing starts any more.</small></div>
    <NewRun info={info} started={x => { load(); open(x) }} />
    {err && <p className="note bad" role="alert">{err}</p>}

    {r && <section ref={view} aria-label="Run"><div className="runhead"><div><h2>{r.text}</h2><p><span className={`st ${r.status}`}>{SAYS[r.status] ?? r.status}</span> {usd(r.spent)} of {usd(r.cap)} · {time(r.seconds)} · {r.steps.length} steps · {r.findings.length} findings</p></div>{live && <button className="stop" onClick={() => api('/api/agent/stop', {}).catch(e => setErr(e.message))}>Stop</button>}</div>
      {r.error && <p className="note bad">{r.error}</p>}
      {r.answer && <div className="paper"><h3>{r.answer.found ? 'Answer' : 'Not found in the room'}</h3><p className="answer">{r.answer.answer}</p>{known && <p className="soft">Known answer: {known}</p>}</div>}
      <div className="row tabs" role="group" aria-label="View">{([['trace', 'Trace'], ['findings', `Findings (${r.findings.length})`], ...(r.kind === 'review' ? [['report', 'Report']] : [])] as ['trace' | 'findings' | 'report', string][]).map(([k, n]) => <button key={k} aria-pressed={tab === k} onClick={() => setTab(k)}>{n}</button>)}
        {!live && r.steps.length > 0 && <a href={`/api/agent/run/${r.id}/trace.jsonl`}>Download trace</a>}{r.report && <a href={`/api/agent/run/${r.id}/report.md`}>Download report</a>}</div>
      {tab === 'trace' && <Trace run={r} agent={agent} setAgent={setAgent} sel={sel} setSel={setSel} />}
      {tab === 'findings' && <Findings run={r} mark={mark} trace={n => { setAgent(''); setSel(n); setTab('trace') }} />}
      {tab === 'report' && (r.report ? <>{r.notes.map(n => <p key={n} className="note">{n}</p>)}<Report text={r.report} open={f => { setMark(f); setTab('findings') }} /></> : <p className="empty">{live ? 'The report comes last, after the check.' : 'This run has no report.'}</p>)}
    </section>}

    <h2>Runs</h2>{info.runs.length ? <ul className="runs">{info.runs.map(x => <li key={x.id}><button aria-current={x.id === id} onClick={() => open(x.id)}><b>{x.text}</b><span>{x.kind === 'ask' ? 'Question' : 'Review'} · {x.worker_model}{x.kind === 'review' && ` + ${x.lead_model}`} · {SAYS[x.status] ?? x.status} · {x.steps} steps · {x.findings} findings · {usd(x.spent)}</span></button></li>)}</ul> : <p className="empty">No runs yet. Start with one question: it shows best how Claude uses the tools.</p>}
    <details className="why"><summary>Try Claude’s tools yourself, free</summary><TryTool tools={info.tools} />{!info.rg && <p className="soft">rg isn’t installed, so find_exact only takes exact text. For patterns: <code>brew install ripgrep</code>, then restart the server.</p>}</details>
  </div>
}
