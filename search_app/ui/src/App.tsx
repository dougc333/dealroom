import { keep, recall } from './keep'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Trajectory } from './Trajectory'
import { api } from './api'
import { Calls, Preview } from './Calls'
import { moves } from './tree'
import { Why } from './Why'
import { METHODS, NAME, type Method, type Bench, type Run, type State } from './types'

const usd = (n: number) => (!n ? 'no cost' : n < .001 ? 'under $0.001' : '$' + n.toFixed(3))

const left = recall<{ run: string; method: Method; step: number; fine: boolean }>('search')

export default function App() {
  const [st, setSt] = useState<State | null>(null), [run, setRun] = useState<Run | null>(null), [err, setErr] = useState('')
  const [q, setQ] = useState('WGA settlement amount'), [budget, setBudget] = useState(40), [cap, setCap] = useState(.1), [model, setModel] = useState(''), [mode, setMode] = useState<'rules' | 'fireworks'>('rules')
  const [method, setMethod] = useState<Method>(left.method ?? 'beam'), [step, setStepOnly] = useState(1), [sub, setSub] = useState(0), [fine, setFineOnly] = useState(!!left.fine), [live, setLive] = useState(true), [playing, setPlaying] = useState(false), [picked, setPicked] = useState<number | null>(null)
  const [bench, setBench] = useState<Bench | null>(null), top = useRef<HTMLHeadingElement>(null)
  const setStep = useCallback((n: number) => { setStepOnly(n); setSub(0) }, [])
  const refresh = useCallback(() => api<State>('/api/state').then(s => { setSt(s); return s }), [])
  const load = useCallback(async (id: string, follow = false) => { const r = await api<Run>('/api/run/' + id); setRun(r); setLive(follow || r.status === 'running'); setPlaying(false); setPicked(null); setStep(Math.max(1, r.methods.beam?.log.length ?? 1)); return r }, [setStep])
  useEffect(() => { api<Bench>('/api/benchmark').then(b => b.rows.length && setBench(b)).catch(() => {}) }, [])
  useEffect(() => { refresh().then(s => { setModel(m => m || s.model); const id = s.current ?? s.runs.find(r => r.id === left.run)?.id ?? s.runs[0]?.id; if (id) return load(id).then(r => { if (id === left.run && r.status !== 'running' && left.step) setStep(left.step); setQ(r.question); setBudget(r.budget); setMode(r.mode); if (r.model) setModel(r.model.split('/').at(-1)!) }) }).catch(e => setErr(e.message)) }, [refresh, load])

  useEffect(() => { if (run) keep('search', { run: run.id, method, step, fine }) }, [run?.id, method, step, fine])
  const going = run?.status === 'running'
  useEffect(() => { // follow a run while it is going
    if (!going || !run) return
    let off = false
    const t = setTimeout(() => api<Run>('/api/run/' + run.id).then(r => { if (off) return; setErr(''); setRun(r); if (r.status !== 'running') refresh().catch(() => {}) }).catch(e => { if (!off) { setErr(e.message); setRun({ ...run }) } }), 700)
    return () => { off = true; clearTimeout(t) }
  }, [run, going, refresh])

  const trip = run?.methods[method], total = trip?.log.length ?? 0, at = live ? Math.max(1, total) : Math.min(step, Math.max(1, total))
  const small = trip && fine ? moves(method, trip, at) : [], here = Math.min(sub, Math.max(0, small.length - 1)), end = at >= total && (!fine || here >= small.length - 1)
  const go = (by: number) => { // one move, or one whole step
    setLive(false)
    if (!fine) return setStep(at + by)
    if (small[here + by]) { setStepOnly(at); setSub(here + by) } else if (at + by >= 1 && at + by <= total) { setStepOnly(at + by); setSub(by > 0 ? 0 : 1e6) }
  }
  useEffect(() => { if (!playing) return; if (end) { setPlaying(false); return } const t = setTimeout(() => go(1), fine ? 1300 : method === 'mcts' ? 1500 : 2400); return () => clearTimeout(t) }, [playing, at, here, total, method, fine])

  const start = async () => { setErr(''); try { const { id } = await api<{ id: string }>('/api/run', { question: q, budget, mode, cap, model: model || undefined }); await load(id, true) } catch (e) { setErr((e as Error).message) } }
  const most = st ? budget * 3 * (st.models[model]?.each ?? 0) : 0
  return <>
    <form onSubmit={e => { e.preventDefault(); start() }}>
      <label className="wide">Question<input list="known" value={q} maxLength={300} onChange={e => setQ(e.target.value)} placeholder="Type any question" /></label>
      <datalist id="known">{st?.questions.map(x => <option key={x.question} value={x.question} />)}</datalist>
      <label>Passages each<input type="number" min={5} max={100} value={budget} onChange={e => setBudget(+e.target.value)} /></label>
      <fieldset><legend>Who guides the search</legend>
        <label><input type="radio" checked={mode === 'rules'} onChange={() => setMode('rules')} />Rules only, free</label>
        <label><input type="radio" checked={mode === 'fireworks'} onChange={() => setMode('fireworks')} />Fireworks AI</label></fieldset>
      {mode === 'fireworks' && st && <label className="mid">Model<select value={model} onChange={e => setModel(e.target.value)}>{Object.entries(st.models).map(([k, v]) => <option key={k} value={k}>{k} (${v.in} in, ${v.out} out)</option>)}</select></label>}
      {mode === 'fireworks' && <label>Stop at (USD)<input type="number" min={.01} max={1} step={.01} value={cap} onChange={e => setCap(+e.target.value)} /></label>}
      {going ? <button type="button" className="solid stop" onClick={() => api('/api/stop', {}).catch(e => setErr(e.message))}>Stop</button>
        : <button className="solid" disabled={!st?.ready || !q.trim() || (mode === 'fireworks' && !st.key)}>{mode === 'fireworks' ? `Run, about ${'$' + most.toFixed(2)}` : 'Run'}</button>}
    </form>
    {mode === 'fireworks' && st && (st.key ? <p className="soft">The model reads each opened passage, rates it, and picks what to look up next. It never sees the answer key. Prices are per million tokens.{most > cap && <b className="hit"> This will probably reach your limit of ${cap.toFixed(2)} and stop early.</b>}</p>
      : <p className="note">No Fireworks key yet. Put it in <code>search_app/.env</code> as <code>FIREWORKS_API_KEY=…</code>, then reload this page. You can review the site with “Rules only” now.</p>)}
    {mode === 'fireworks' && st?.ready && q.trim() && <Preview question={q} />}
    {st && !st.ready && <p className="note">The index is missing. Run <code>python3 search_app/build.py</code>, then reload this page.</p>}
    {(err || run?.error) && <p className="note bad" role="alert">{err || run?.error}</p>}

    {run && <>
      <h2 ref={top} tabIndex={-1}>“{run.question}”</h2>
      <p className="soft">{run.mode === 'fireworks' ? <>Guided by {run.model.split('/').at(-1)}. {going ? 'Running: ' : ''}{run.calls} calls{run.cached > 0 && `, ${run.cached} from the cache`}, {usd(run.spent)}{run.spent > 0 && ' estimated'}, {Math.round(run.seconds)} s</> : <>Guided by rules, {run.seconds} s, no cost{run.seeds && '. One of the test questions behind the results table'}</>}{run.status === 'stopped' && '. Stopped early.'}</p>
      <div className="cards" role="group" aria-label="Method">{METHODS.map(m => { const t = run.methods[m]; if (!t) return null; const files = new Set(t.opened.map(p => run.pages[p]?.path)).size
        return <button key={m} aria-pressed={m === method} onClick={() => { setMethod(m); setPlaying(false); setPicked(null); if (!live) setStep(t.log.length || 1) }}><b>{NAME[m]}</b><span>{t.opened.length} passages, {files} files</span>{run.facts.length > 0 && <span>{count(run, m, 999)} of {run.facts.length} facts</span>}<span>{t.state === 'searching' ? 'Searching…' : t.state === 'writing' ? 'Writing the answer…' : t.state === 'failed' ? 'Failed' : ''}</span></button> })}</div>
      <p className="idea">{IDEA[method]}</p>
      {run.seeds && method === 'mcts' && <div className="row" role="group" aria-label="MCTS run"><span>MCTS uses chance, so it ran {run.seeds.length} times:</span>{run.seeds.map((s, i) => <button key={i} aria-pressed={run.methods.mcts === s} onClick={() => { setRun({ ...run, methods: { ...run.methods, mcts: s } }); setPicked(null); setPlaying(false); setLive(false); setStep(s.log.length) }}>Run {i + 1}</button>)}</div>}
      <div className="view">
        <section aria-label="Trajectory"><Trajectory run={run} method={method} step={at} sub={here} fine={fine} go={go} setFine={b => { setLive(false); setFineOnly(b); setStepOnly(at); setSub(0) }} setStep={n => { setLive(false); setStep(n) }} playing={playing} setPlaying={b => { setLive(false); if (b && end) setStep(1); else setStepOnly(at); setPlaying(b) }} picked={picked} pick={setPicked} /><Why run={run} method={method} step={at} move={small[here]} pick={setPicked} /></section>
        <aside><PassageView run={run} method={method} pid={picked} pick={setPicked} /></aside>
      </div>
      {run.mode === 'fireworks' && <section><h2>Prompts and replies</h2><p>Every call of this run is stored, word for word. {run.calls + run.cached} so far. <a href={`/api/calls/runs/${run.id}?save=1`}>Download them all</a></p><Calls folder="runs" run={run.id} method={method} size={run.calls + run.cached} title={`${NAME[method]}: all prompts and replies`} /></section>}
      {run.facts.length > 0 && <Race run={run} />}
    </>}

    {bench ? <Tested b={bench} now={run?.id} busy={going} open={(id, m) => load(id).then(r => { r.methods.mcts = r.seeds?.[0] ?? r.methods.mcts; if (m !== 'bm25') setMethod(m as Method); setStep(Math.max(1, r.methods[m === 'bm25' ? method : m].log.length)); setErr(''); setTimeout(() => { top.current?.scrollIntoView(); top.current?.focus({ preventScroll: true }) }) }).catch(e => setErr(e.message))} /> : st?.results && <Results r={st.results} />}
    {st && st.runs.length > 0 && <section><h2>Stored runs</h2><p>Every run is saved as a file in <code>{st.folder}</code>. Pick one to open it again.</p><ul className="runs">{st.runs.map(r => <li key={r.id}><button disabled={going} onClick={() => load(r.id).then(x => { setQ(x.question); setBudget(x.budget); setMode(x.mode); if (x.model) setModel(x.model.split('/').at(-1)!); setErr(''); scrollTo({ top: 0 }) }).catch(e => setErr(e.message))}><b>{r.question}</b><span>{r.mode === 'fireworks' ? `${r.model}, ${usd(r.spent)}` : 'Rules only'}, {r.budget} passages{r.facts > 0 && `. Facts of ${r.facts}: ${METHODS.map(m => `${NAME[m]} ${r.found[m] ?? 0}`).join(', ')}`}{r.status !== 'done' ? `, ${r.status}` : ''}</span></button></li>)}</ul></section>}
  </>
}

const IDEA: Record<Method, string> = {
  greedy: 'Greedy follows one lead. It opens 3 passages, keeps the single best, follows 3 clues from it, and after 4 rounds starts again from the next 3 matches. It is quick, but one wrong choice loses a whole chain.',
  beam: 'Beam search follows 4 leads side by side. It opens 12 passages, keeps the best 4, follows 3 clues from each, and after 4 rounds starts again. A good lead that looks weak at first can still survive in second, third or fourth place.',
  mcts: 'MCTS builds one tree over many short walks and never deletes a branch. Each walk goes where results were good so far, with a bonus for places seldom visited. It can come back to a branch that looked weak at first.',
}

function count(run: Run, m: string, n: number) { const seen = run.methods[m].opened.slice(0, n); return run.facts.filter(f => seen.some(p => run.pages[p]?.facts.includes(f))).length }

function PassageView({ run, method, pid, pick }: { run: Run; method: Method; pid: number | null; pick: (p: number | null) => void }) {
  const t = run.methods[method], pg = pid !== null ? run.pages[pid] : null
  if (!pg || pid === null) {
    if (run.mode === 'rules') return <div className="paper"><h3>Read a passage</h3><p>Pick any dot in the tree. Rules only finds passages; it doesn’t write an answer.</p></div>
    return <div className="paper"><h3>Answer from {NAME[method]}</h3>{t.answer ? <>
      <p className="answer">{t.answer.text.split(/(\[\d+\])/).map((s, i) => { const m = s.match(/^\[(\d+)\]$/), src = m ? t.answer!.sources[+m[1] - 1] : undefined; return src !== undefined ? <button key={i} className="cite" onClick={() => pick(src)} aria-label={'Open source ' + run.pages[src]?.file}>{m![1]}</button> : <span key={i}>{s}</span> })}</p>
      <p className="soft">Written by the model from the passages this method opened. Check the sources before relying on it.{t.unread > 0 && ` ${t.unread} passages got no usable reply, so the rules rated them.`}</p></> : <p>{t.error || (t.state === 'stopped' ? 'Stopped before the answer was written.' : 'The answer appears here when the search is done. Until then, pick a dot to read a passage.')}</p>}</div>
  }
  const read = t.reads[pid], why = Object.entries(t.why).find(([k]) => k.endsWith('>' + pid))?.[1], nth = t.opened.indexOf(pid) + 1
  const parts = why && pg.text.includes(why) ? pg.text.split(why) : [pg.text]
  return <div className="paper"><button className="link" onClick={() => pick(null)}>{run.mode === 'rules' ? 'Close' : 'Back to the answer'}</button>
    <h3>{pg.file}</h3><p className="soft">{pg.folder}{nth > 0 && `. Opened as number ${nth}`}{why ? `, reached by “${why}”` : ''}</p>
    {pg.facts.length > 0 && <p className="hit">Holds: {pg.facts.join(', ')}</p>}
    {read && <dl><dt>Rating</dt><dd>{read.relevance === null ? 'No usable reply' : `${read.relevance} of 10`}</dd>{read.finding && <><dt>Found</dt><dd>{read.finding}</dd></>}{read.look_up.length > 0 && <><dt>Look up next</dt><dd>{read.look_up.join('; ')}</dd></>}</dl>}
    <pre tabIndex={0}>{parts.map((s, i) => <span key={i}>{i > 0 && <mark>{why}</mark>}{s}</span>)}</pre>
    {run.mode === 'fireworks' && read && <Calls folder="runs" run={run.id} method={method} passage={pid} title="Prompt and reply for this passage" />}
    <a href={'/file/' + pg.path.split('/').map(encodeURIComponent).join('/')}>Download the file</a></div>
}

function Race({ run }: { run: Run }) {
  const n = Math.max(1, ...Object.values(run.methods).map(t => t.opened.length)), F = run.facts.length, marks = [5, 10, 20, 30, 40, 60, 80, 100].filter(x => x < n).concat(n)
  return <section><h2>Facts found as passages are opened</h2><p>This question has {F} facts in the answer key. They were matched to passages by rule, after the search.</p><div className="scroll"><table><thead><tr><th>Passages opened</th>{marks.map(x => <th key={x}>{x}</th>)}</tr></thead><tbody>
    {['bm25', ...METHODS].filter(m => run.methods[m]).map(m => <tr key={m}><td>{NAME[m]}</td>{marks.map(x => { const c = count(run, m, x); return <td key={x} className={c === F ? 'top' : ''}>{c}</td> })}</tr>)}</tbody></table></div></section>
}

function Results({ r }: { r: Record<string, any> }) {
  const B = ['5', '10', '20', '30', '60', '100'], pc = (m: string, b: string) => Math.round(100 * r[m][b])
  return <section><h2>All {r.issues} test questions, rules only</h2><p>Share of {r.facts} answer-key facts found. Fireworks hasn’t been measured this way yet.</p><div className="scroll"><table><thead><tr><th>Passages opened</th>{B.map(b => <th key={b}>{b}</th>)}</tr></thead><tbody>
    {['bm25', ...METHODS].map(m => <tr key={m}><td>{NAME[m]}</td>{B.map(b => <td key={b} className={pc(m, b) === Math.max(...['bm25', ...METHODS].map(x => pc(x, b))) ? 'top' : ''}>{pc(m, b)}%</td>)}</tr>)}</tbody></table></div></section>
}

/** The results table, with the questions behind every number. */
function Tested({ b, now, busy, open }: { b: Bench; now?: string; busy: boolean; open: (id: string, method: string) => void }) {
  const [at, setAt] = useState<[string, number]>(['beam', b.budgets.length - 1]), [only, setOnly] = useState(false)
  const all = ['bm25', ...METHODS], [m, i] = at, sum = (k: string, j: number) => b.rows.reduce((s, r) => s + r.found[k][j], 0), pc = (k: string, j: number) => Math.round(100 * sum(k, j) / b.facts)
  const f = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1)), rows = b.rows.filter(r => !only || all.some(k => r.found[k][i] !== r.found.bm25[i]))
  return <section><h2>Where the results table comes from</h2><p>Each percentage is the facts found over all {b.rows.length} test questions, divided by all {b.facts} facts. These runs used rules only. Pick a number to see the questions behind it.</p>
    <div className="scroll"><table className="pick"><thead><tr><th>Passages opened</th>{b.budgets.map(x => <th key={x}>{x}</th>)}</tr></thead><tbody>
      {all.map(k => <tr key={k}><td>{NAME[k]}</td>{b.budgets.map((x, j) => <td key={x} className={pc(k, j) === Math.max(...all.map(o => pc(o, j))) ? 'top' : ''}><button aria-pressed={k === m && j === i} aria-label={`${NAME[k]}, ${x} passages`} onClick={() => setAt([k, j])}>{pc(k, j)}%</button></td>)}</tr>)}</tbody></table></div>
    <p className="sum"><b>{NAME[m]}, {b.budgets[i]} passages:</b> {f(sum(m, i))} of {b.facts} facts = {pc(m, i)}%.{m === 'mcts' && ` MCTS uses chance, so its count is the average of ${b.seeds} runs.`}</p>
    <label className="check"><input type="checkbox" checked={only} onChange={e => setOnly(e.target.checked)} />Only questions where a method differs from plain search</label>
    <div className="scroll long" tabIndex={0} aria-label="Questions"><table><thead><tr><th>{rows.length} questions</th><th>Facts</th>{all.map(k => <th key={k} className={k === m ? 'top' : ''}>{NAME[k]}</th>)}</tr></thead><tbody>
      {rows.map(r => <tr key={r.id} className={r.id === now ? 'here' : ''}><td><button className="link" disabled={busy} onClick={() => open(r.id, m)}>{r.question}</button></td><td>{r.facts}</td>{all.map(k => <td key={k} className={r.found[k][i] > r.found.bm25[i] ? 'top' : r.found[k][i] < r.found.bm25[i] ? 'hit' : ''}>{f(r.found[k][i])}</td>)}</tr>)}</tbody></table></div>
    <p className="soft">Teal found more than plain search, claret found less. Facts were matched to passages by rule, not by a lawyer.</p></section>
}
