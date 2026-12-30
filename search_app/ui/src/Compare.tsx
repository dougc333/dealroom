import { useCallback, useEffect, useMemo, useState } from 'react'
import { api } from './api'
import { Calls } from './Calls'

type Score = { place: number | null; right: boolean | null; n: number }
type Head = { id: string; kind: string; system: string; model: string; embed: string; rerank: string; open: number; answer_k: number; n: number; done: number; cap: number; status: string; error: string; spent: number; calls: number; cached: number; seconds: number }
type LabRun = Head & { scores: Record<string, Score> }
type Q = { id: string; question: string; answer: string; half: string; checkable: boolean }
type Lab = { index: { path: string; ready: boolean; bytes: number; built: string; files: number; passages: number }; key: boolean; systems: Record<string, { name: string; about: string; uses: string[]; elsewhere?: boolean }>; models: Record<string, { in: number; out: number }>; model: string
  meaning: { model: string; parts: number; done: number; ready: boolean; cost: number }[]; sizes: number[]; ks: number[]; job: Head | null; runs: LabRun[]; labels: number; labels_path: string; questions: Q[] }
type Hit = { id: number; path: string; file: string; text: string; holds: boolean; marked: boolean | null }
type Detail = { question: Q; hits: Hit[]; known: Hit[]; known_total: number; answer: string | null; place: number | null; right: boolean | null }

const usd = (n: number) => (!n ? 'no cost' : n < .01 ? 'under $0.01' : '$' + n.toFixed(2)), tail = (s: string) => s.split('/').at(-1) ?? s
const where = (p: number | null) => (p === null ? 'out' : p <= 10 ? 'top' : 'deep') as 'top' | 'deep' | 'out'
const PLACE = { top: 'In the top 10', deep: 'Only in the top 100', out: 'Not in the top 100' }

export default function Compare() {
  const [lab, setLab] = useState<Lab | null>(null), [err, setErr] = useState(''), [on, setOn] = useState(0), [half, setHalf] = useState('all')
  const [a, setA] = useState(() => new URLSearchParams(location.search).get('run') ?? ''), [b, setB] = useState(''), [show, setShow] = useState<'all' | 'top' | 'deep' | 'out' | 'wrong'>('all'), [open, setOpen] = useState<string | null>(() => new URLSearchParams(location.search).get('q'))
  const load = useCallback(() => api<Lab>('/api/lab').then(d => { setLab(d); setErr(''); return d }).catch(e => { setErr(e.message); return null }), [])
  useEffect(() => { load() }, [load])
  useEffect(() => { if (lab && new URLSearchParams(location.search).get('q')) setTimeout(() => document.querySelector('.one')?.scrollIntoView(), 700) }, [!lab])
  const going = lab?.job?.status === 'running'
  useEffect(() => { if (!going) return; const t = setInterval(load, 2000); return () => clearInterval(t) }, [going, load])
  const job = lab?.job, finished = job && job.kind === 'run' && job.status === 'done' ? job.id : ''
  const [last, setLast] = useState<string | null>(null)
  useEffect(() => { if (lab && last === null) setLast(finished || '-'); else if (finished && finished !== last) { setLast(finished); setOn(job!.n); setA(finished); setShow('all'); setOpen(null) } }, [finished, last, lab]) // a new run: show it, on the questions it did
  const size = on || lab?.sizes.at(-1) || 0
  const qs = useMemo(() => (lab?.questions ?? []).slice(0, size).filter(q => half === 'all' || q.half === half), [lab, size, half])
  if (!lab) return <p className={err ? 'note bad' : 'soft'}>{err || 'Loading…'}</p>

  const label = (r: Head) => [lab.systems[r.system]?.name ?? r.system, r.model && r.model, r.embed && tail(r.embed)].filter(Boolean).join(', ')
  const usable = lab.runs.filter(r => qs.length > 0 && qs.every(q => r.scores[q.id])), first = usable.find(r => r.id === a) ?? usable.find(r => r.system === 'bm25') ?? usable[0], second = usable.find(r => r.id === b && r !== first) ?? usable.find(r => r.system === 'bm25' && r !== first)
  const share = (r: LabRun, k: number) => qs.filter(q => { const p = r.scores[q.id].place; return p !== null && p <= k }).length / (qs.length || 1), pc = (x: number) => Math.round(100 * x) + '%'
  const base = usable.find(r => r.id === b) ?? usable.find(r => r.system === 'bm25') ?? usable[0]
  const change = (r: LabRun, k: number) => { // the same questions, one by one: how many did it win and lose?
    const hit = (x: LabRun, id: string) => { const p = x.scores[id].place; return p !== null && p <= k }, n = qs.length || 1
    const won = qs.filter(q => hit(r, q.id) && !hit(base!, q.id)).length, lost = qs.filter(q => !hit(r, q.id) && hit(base!, q.id)).length, d = (won - lost) / n, e = 1.96 * Math.sqrt(Math.max(won + lost - (won - lost) ** 2 / n, 1)) / n
    return { won, lost, d, lo: d - e, hi: d + e, say: d - e > 0 ? 'Better' : d + e < 0 ? 'Worse' : 'Can’t tell' } }
  const pt = (x: number) => (x > 0 ? '+' : x < 0 ? '−' : '') + Math.abs(100 * x).toFixed(1)
  const best = (k: number) => Math.max(...usable.map(r => Math.round(100 * share(r, k))))
  const ans = (r: LabRun) => { const s = qs.map(q => r.scores[q.id].right).filter(x => x !== null); return r.answer_k && s.length ? `${pc(s.filter(Boolean).length / s.length)} of ${s.length}` : '' }
  const groups = first ? { top: 0, deep: 0, out: 0 } : null; if (first && groups) qs.forEach(q => groups[where(first.scores[q.id].place)]++)
  const list = first ? qs.filter(q => show === 'all' || (show === 'wrong' ? first.scores[q.id].right === false : where(first.scores[q.id].place) === show)) : []

  return <>
    {err && <p className="note bad" role="alert">{err}</p>}
    <section><h2>1. The BM25 index</h2>
      {lab.index.ready ? <><p>Built {lab.index.built}: {lab.index.files.toLocaleString('en-US')} files cut into {lab.index.passages.toLocaleString('en-US')} short passages, {Math.round(lab.index.bytes / 1e6)} MB. Every system below searches these same passages.</p>
        <p className="path"><code>{lab.index.path}</code></p>
        <details className="why"><summary>Look inside it or build it again</summary><p>It is one SQLite file. The table <code>passages</code> holds the text, <code>docs</code> the file names, and <code>words</code> is the keyword index.</p>
          <pre>{`sqlite3 ${lab.index.path} \\\n  "select d.path, substr(p.text,1,200) from words w join passages p on p.id=w.rowid join docs d on d.id=p.doc\n   where words match 'guild AND accrual' order by bm25(words) limit 5"`}</pre><p>To build it again after the files change:</p><pre>python3 /Users/dc/dealroom/search_app/build.py</pre></details></>
        : <p className="note">It isn’t built yet. Run <code>python3 /Users/dc/dealroom/search_app/build.py</code>, then reload this page.</p>}
    </section>

    {groups && first && <section><h2>2. Is the right passage in the top k?</h2>
      <p>{qs.length} questions with known answers. For <b>{label(first)}</b>, the first right passage is:</p>
      <div className="split" role="group" aria-label="Filter the questions">{(['top', 'deep', 'out'] as const).map(g => <button key={g} aria-pressed={show === g} className={g} style={{ flexGrow: Math.max(groups[g] / (qs.length || 1), .16) }} onClick={() => setShow(show === g ? 'all' : g)}><b>{pc(groups[g] / (qs.length || 1))}</b><span>{PLACE[g]}</span><small>{groups[g]} questions</small></button>)}</div>
      <p className="soft"><b>Only in the top 100</b> is what reranking can fix: the passage is found, but too far down. <b>Not in the top 100</b> needs a better search, because reranking can’t add what isn’t there.</p>
    </section>}

    <RunBox lab={lab} going={going} reload={load} setErr={setErr} />

    <Colab reload={load} show={id => { setOn(0); setHalf('all'); setA(id); setOpen(null) }} />

    <section><h2>4. Compare systems and models</h2>
      <div className="row"><label className="pick1">Compare on<select value={size} onChange={e => { setOn(+e.target.value); setOpen(null) }}>{lab.sizes.map(n => <option key={n} value={n}>{n === lab.sizes.at(-1) ? `all ${n} questions` : `the first ${n} questions`}</option>)}</select></label>
        <label className="pick1">Which half<select value={half} onChange={e => { setHalf(e.target.value); setOpen(null) }}><option value="all">Both halves</option><option value="practice">Practice, for changing things</option><option value="held-out">Held out, for the final check</option></select></label></div>
      <p>Share of questions with a right passage in the first k. Only runs that did all {qs.length} of these questions are listed.</p>
      <div className="scroll"><table><thead><tr><th>System</th>{lab.ks.map(k => <th key={k}>k={k}</th>)}<th>Right answers</th><th>Cost</th></tr></thead><tbody>
        {usable.map(r => <tr key={r.id} className={r === first ? 'here' : ''}><td><button className="link" onClick={() => { setA(r.id); setOpen(null) }}>{label(r)}</button>{r.open < 100 && <small> opens {r.open}</small>}</td>
          {lab.ks.map(k => <td key={k} className={Math.round(100 * share(r, k)) === best(k) ? 'top' : ''}>{r.open < k ? '–' : pc(share(r, k))}</td>)}<td>{ans(r) && `${ans(r)}, from top ${r.answer_k}`}</td><td>{r.system === 'colab' ? `Colab, ${(r.seconds / r.n).toFixed(1)} s each` : r.system.startsWith('colab') ? `Colab, ${Math.round(r.seconds / 60)} min once` : usd(r.spent)}</td></tr>)}</tbody></table></div>
      {usable.length === 0 && <p className="note">No finished run covers these questions yet.</p>}
      <p className="soft">“Right answers” checks whether the model’s answer states the expected figures. Questions without a figure, date or code need your own judgement below, so they aren’t counted until you mark them.</p>
    </section>

    {base && usable.length > 1 && <section><h2>5. Did the change make a difference?</h2>
      <div className="row"><label className="pick1">Compared with<select value={base.id} onChange={e => setB(e.target.value)}>{usable.map(r => <option key={r.id} value={r.id}>{label(r)}</option>)}</select></label></div>
      <p>Both answered the same {qs.length} questions, so what counts is how many each one won and lost.</p>
      <div className="scroll"><table><thead><tr><th>Change</th><th>Top 10</th><th>Likely range</th><th>Won / lost</th><th>Verdict</th><th>Top 100</th><th>Verdict</th></tr></thead><tbody>{usable.filter(r => r !== base).map(r => { const x = change(r, 10), y = change(r, 100), c = (s: string) => (s === 'Better' ? 'top' : s === 'Worse' ? 'hit' : 'soft')
        return <tr key={r.id}><td><button className="link" onClick={() => { setA(r.id); setOpen(null) }}>{label(r)}</button></td><td>{pt(x.d)} points</td><td>{pt(x.lo)} to {pt(x.hi)}</td><td>{x.won} / {x.lost}</td><td className={c(x.say)}>{x.say}</td>{r.open < 100 || base.open < 100 ? <><td>–</td><td>–</td></> : <><td>{pt(y.d)} points</td><td className={c(y.say)}>{y.say}</td></>}</tr> })}</tbody></table></div>
      <p className="soft">“Can’t tell” means the likely range includes zero: it could be luck. With 25 questions only big changes show, so use all {lab.sizes.at(-1)} before you decide. If you try many changes, about 1 in 20 will look real by chance, so check a winner on the held-out half.</p>
    </section>}

    {first && <section><h2>6. Every question and its answer</h2>
      <div className="row"><label className="pick1">Run<select value={first.id} onChange={e => { setA(e.target.value); setOpen(null) }}>{usable.map(r => <option key={r.id} value={r.id}>{label(r)}</option>)}</select></label>
        <label className="pick1">Next to<select value={second?.id ?? ''} onChange={e => setB(e.target.value)}>{usable.filter(r => r !== first).map(r => <option key={r.id} value={r.id}>{label(r)}</option>)}</select></label>
        <label className="pick1">Show<select value={show} onChange={e => setShow(e.target.value as typeof show)}><option value="all">All questions</option><option value="top">{PLACE.top}</option><option value="deep">{PLACE.deep}</option><option value="out">{PLACE.out}</option>{first.answer_k > 0 && <option value="wrong">Wrong answers</option>}</select></label></div>
      <div className="scroll tall" tabIndex={0} aria-label="Questions"><table className="qs"><thead><tr><th>{list.length} questions</th><th>First right passage</th>{second && <th>{label(second)}</th>}{first.answer_k > 0 && <th>Answer</th>}</tr></thead><tbody>
        {list.map(q => { const s = first.scores[q.id], t = second?.scores[q.id]; return <tr key={q.id} className={open === q.id ? 'here' : ''}><td><button className="link" onClick={() => setOpen(q.id)}>{q.question}</button><small>{q.answer}</small></td><td><Place s={s} /></td>{t && <td><Place s={t} /></td>}{first.answer_k > 0 && <td>{s.right === null ? 'Your call' : s.right ? <b className="top">Right</b> : <b className="hit">Wrong</b>}</td>}</tr> })}</tbody></table></div>
      {open && <One run={first} id={open} reload={load} setErr={setErr} name={label(first)} />}
    </section>}

    <section><h2>7. Can this become a data flywheel?</h2>
      <p>Yes. Each time you check a result, that mark can make the next version better. You have made <b>{lab.labels}</b> {lab.labels === 1 ? 'mark' : 'marks'} so far, saved in <code>{lab.labels_path}</code>. Marks change the scores above at once.</p>
      <ol className="fly">
        <li><b>Search and look.</b> Open a question that is “not in the top 100” and read what came up instead.</li>
        <li><b>Mark it.</b> Say whether a passage holds the answer. The automatic matching misses passages with other wording, which is unfair to semantic search, so your marks fix the test first.</li>
        <li><b>Improve one thing.</b> Wording gaps go into the prompt that writes the searches. “Only in the top 100” cases go to a reranker. A few hundred marked pairs of question, right passage and wrong passage are enough to try training a small reranker or embedding model.</li>
        <li><b>Test on the held-out half.</b> Change things while looking at the practice half only. Keep a change if it also wins on the held-out half.</li>
        <li><b>Go round again,</b> with questions from other deals, so that it doesn’t just learn this one.</li>
      </ol>
      <p className="soft">What would break it: marking only the easy cases, letting a model mark its own answers without checks by you, or tuning on the held-out half.</p>
    </section>
  </>
}

function Place({ s }: { s: Score }) { const w = where(s.place); return <span className={'chip ' + w}>{s.place === null ? `Not in ${s.n < 100 ? `the ${s.n} it opened` : 'top 100'}` : `Place ${s.place}`}</span> }

function Colab({ reload, show }: { reload: () => Promise<unknown>; show: (id: string) => void }) {
  const [say, setSay] = useState(''), [bad, setBad] = useState(false), [busy, setBusy] = useState(false)
  const take = async (f?: File) => {
    if (!f) return
    setBusy(true); setSay('Checking the file…'); setBad(false)
    try { let d: unknown; try { d = JSON.parse(await f.text()) } catch { throw new Error('That isn’t a results file. Choose reranker_results.json, embedding_results.json or box_results.json.') }
      const r = await api<{ added: string[]; id: string; boxes?: boolean }>('/api/lab/import', d); await reload(); if (!r.boxes) show(r.id); setSay(r.boxes ? `Saved the results of ${r.added.join(', ')}. The boxes on the three “+ models” tabs can now be switched on.` : `Added ${r.added.join(', ')}. See the tables below.`) }
    catch (e) { setBad(true); setSay((e as Error).message) } finally { setBusy(false) }
  }
  return <section id="colab"><h2>Compare Hugging Face models on a Colab GPU</h2>
    <p>Test one step at a time, always with the same 370 questions, then run the winners together. No Fireworks key is needed.</p>
    <div className="scroll"><table className="three"><thead><tr><th>Step</th><th>What it’s for</th><th>What to look at</th><th>Files</th></tr></thead><tbody>
      <tr><td><b>Embedding models</b></td><td>Find the right passage, even when the words differ</td><td>Is it in the top 100?</td><td><a href="/api/lab/notebook2">Notebook</a>, <a href="/api/lab/passages">passages</a> (about 30 MB)</td></tr>
      <tr><td><b>Rerankers</b></td><td>Move the right passage up</td><td>Is it in the top 10?</td><td><a href="/api/lab/notebook">Notebook</a>, <a href="/api/lab/candidates">candidates</a> (6 MB)</td></tr>
      <tr><td><b>Fill the grey boxes</b></td><td>Run the winners once, together with an answering model, and save everything</td><td>The three “+ models” tabs</td><td><a href="/api/lab/notebook3">Notebook</a>, <a href="/api/lab/everything">everything</a> (32 MB)</td></tr>
      <tr><td><b>Compare answering models</b></td><td>Full questions, the same passages, two models: Qwen3-8B and 14B. For the best search also with 20 passages instead of 10. Needs the results of the step above</td><td>The “+ models” tabs, as new sources</td><td><a href="/api/lab/notebook4">Notebook</a>, <a href="/api/lab/answers">passages and questions</a> (2 to 5 MB)</td></tr></tbody></table></div>
    <ol className="fly"><li>Download the two files of a step. The passages take about half a minute.</li>
      <li>Open <a href="https://colab.research.google.com/#create=false" target="_blank" rel="noreferrer">Colab</a> and upload the notebook. Choose a GPU under Runtime, then Run all. Give it the other file when it asks.</li>
      <li>It downloads a results file when it’s done. Load it here:</li></ol>
    <label className="pick1">Results file<input type="file" accept=".json,application/json" disabled={busy} onChange={e => { take(e.target.files?.[0]); e.target.value = '' }} /></label>
    {say && <p className={bad ? 'note bad' : 'note'} role="status">{say}</p>}</section>
}

function RunBox({ lab, going, reload, setErr }: { lab: Lab; going: boolean; reload: () => Promise<unknown>; setErr: (s: string) => void }) {
  const [system, setSystem] = useState('queries'), [model, setModel] = useState(lab.model), [embed, setEmbed] = useState(lab.meaning[0]?.model ?? ''), [n, setN] = useState(lab.sizes[0]), [open, setOpen] = useState(40), [answer, setAnswer] = useState(0), [cap, setCap] = useState(1), [source, setSource] = useState('colab'), [cost, setCost] = useState<number | null>(null)
  useEffect(() => { if (location.hash === '#colab') document.getElementById('colab')?.scrollIntoView() }, [])
  const s = lab.systems[system], models = s.uses.includes('embed') || s.uses.includes('rerank'), colab = models && source === 'colab', chat = s.uses.includes('chat') || answer > 0, m = lab.meaning.find(x => x.model === embed), needs = s.uses.includes('embed') && m && !m.ready, paid = s.uses.length > 0 || answer > 0, j = lab.job
  useEffect(() => { let off = false; api<{ usd: number }>('/api/lab/estimate', { system, model, questions: n, open, answer }).then(d => { if (!off) setCost(d.usd) }).catch(() => { if (!off) setCost(null) }); return () => { off = true } }, [system, model, n, open, answer])
  const send = (url: string, body: unknown) => api(url, body).then(() => reload()).catch(e => setErr(e.message))
  return <section><h2>3. Run a system on the questions</h2>
    <form onSubmit={e => { e.preventDefault(); send('/api/lab/run', { system, model, embed, questions: n, open, answer, cap }) }}>
      <label className="wide">System<select value={system} onChange={e => setSystem(e.target.value)}>{Object.entries(lab.systems).filter(([, v]) => !v.elsewhere).map(([k, v]) => <option key={k} value={k}>{v.name}</option>)}</select></label>
      {models && <label className="mid">Run the models on<select value={source} onChange={e => setSource(e.target.value)}><option value="colab">Colab, your own GPU</option><option value="fireworks">Fireworks, paid per use</option></select></label>}
      {!colab && <>{chat && <label className="mid">Model<select value={model} onChange={e => setModel(e.target.value)}>{Object.entries(lab.models).map(([k, v]) => <option key={k} value={k}>{k} (${v.in} in, ${v.out} out)</option>)}</select></label>}
      {s.uses.includes('embed') && <label className="mid">Embedding model<select value={embed} onChange={e => setEmbed(e.target.value)}>{lab.meaning.map(x => <option key={x.model} value={x.model}>{tail(x.model)}{x.ready ? '' : ', not built'}</option>)}</select></label>}
      {(system === 'beam' || system === 'agent') && <label>May open<select value={open} onChange={e => setOpen(+e.target.value)}>{[20, 40, 100].map(k => <option key={k} value={k}>{k} passages</option>)}</select></label>}
      <label>Questions<select value={n} onChange={e => setN(+e.target.value)}>{lab.sizes.map(k => <option key={k} value={k}>{k}</option>)}</select></label>
      <label className="mid2">Also answer from<select value={answer} onChange={e => setAnswer(+e.target.value)}><option value={0}>No answers</option><option value={10}>the top 10</option><option value={100}>the top 100</option></select></label>
      {paid && <label>Stop at (USD)<input type="number" min={.01} max={20} step={.01} value={cap} onChange={e => setCap(+e.target.value)} /></label>}</>}
      {going ? <button type="button" className="solid stop" onClick={() => send('/api/lab/stop', {})}>Stop</button> : colab ? <a className="solid btn" href="#colab">Go to the Colab steps</a> : <button className="solid" disabled={!lab.index.ready || !!needs || (paid && !lab.key)}>{paid ? `Run, ${(cost ?? 0) < .01 ? 'under $0.01' : 'about $' + cost!.toFixed(2)}` : 'Run, free'}</button>}
    </form>
    <p>{s.about}</p>
    {paid && !colab && !lab.key && <p className="note">This needs your Fireworks key in <code>search_app/.env</code> as <code>FIREWORKS_API_KEY=…</code>. Then reload this page.</p>}
    {needs && !colab && m && <div className="note"><p>Semantic search first needs every passage turned into numbers by <b>{tail(m.model)}</b>, once. {m.done > 0 && `${m.done} of ${m.parts} parts are done. `}About ${m.cost.toFixed(2)}. It can stop and go on later. The numbers go into plain files in <code>search_app/meaning</code>, so no separate vector database is needed.</p><button disabled={going || !lab.key} onClick={() => send('/api/lab/meaning', { embed, cap: Math.max(cap, m.cost * 1.5) })}>{m.done > 0 ? 'Go on building' : 'Build the semantic index'}, stop at ${Math.max(cap, m.cost * 1.5).toFixed(2)}</button></div>}
    {j && (going || j.error || j.status === 'stopped') && <div className="note" role="status">{going ? <><b>{j.kind === 'meaning' ? `Building the semantic index, ${tail(j.embed)}` : lab.systems[j.system].name}</b>: {j.done} of {j.n} {j.kind === 'meaning' ? 'parts' : 'questions'}, {usd(j.spent)}, {Math.round(j.seconds)} s<div className="bar"><i style={{ width: `${100 * j.done / Math.max(1, j.n)}%` }} /></div></> : <span className={j.error ? 'hit' : ''}>{j.error || 'Stopped.'} {j.done} of {j.n} were done, {usd(j.spent)}.{j.kind === 'run' && ' Run it again to go on: finished calls come from the cache.'}</span>}</div>}
  </section>
}

function One({ run, id, reload, setErr, name }: { run: LabRun; id: string; reload: () => Promise<unknown>; setErr: (s: string) => void; name: string }) {
  const [d, setD] = useState<Detail | null>(null), [k, setK] = useState(10)
  const load = useCallback(() => api<Detail>(`/api/lab/${run.id}/${id}`).then(setD).catch(e => setErr(e.message)), [run.id, id, setErr])
  useEffect(() => { setD(null); setK(10); load() }, [load])
  if (!d) return <p className="soft">Loading…</p>
  const mark = (body: object) => api('/api/lab/mark', { question: id, ...body }).then(() => Promise.all([load(), reload()])).catch(e => setErr(e.message))
  const card = (h: Hit, n?: number) => <li key={h.id} className={'found ' + (h.holds ? 'yes' : '')}><div className="cap"><b>{n ? `${n}. ` : ''}{h.file}</b>{h.holds && <span className="chip top">Holds the answer</span>}</div><pre tabIndex={0}>{h.text}</pre>
    <div className="marks"><button aria-pressed={h.marked === true} onClick={() => mark({ passage: h.id, right: true })}>Holds the answer</button><button aria-pressed={h.marked === false} onClick={() => mark({ passage: h.id, right: false })}>Doesn’t</button><a href={'/file/' + h.path.split('/').map(encodeURIComponent).join('/')}>Download the file</a></div></li>
  return <div className="paper one"><h3>{d.question.question}</h3><p><b>Known answer:</b> {d.question.answer}</p>
    {d.answer !== null && <div className="reply"><p><b>Model’s answer</b>, from the top {run.answer_k}: {d.answer || 'No reply.'}</p><div className="marks"><span>{d.right === null ? 'No figure to check. Your call:' : d.right ? 'Counted as right.' : 'Counted as wrong.'}</span><button aria-pressed={d.right === true} onClick={() => mark({ run: run.id, right: true })}>Right</button><button aria-pressed={d.right === false} onClick={() => mark({ run: run.id, right: false })}>Wrong</button></div></div>}
    <h3>What {name} returned</h3><p>{d.place === null ? `None of its ${d.hits.length} passages holds the answer.` : d.place <= k ? `The first right passage is at place ${d.place}.` : `Not in the first ${k}. Show more to see whether it is further down.`}</p>
    <div className="row">{[10, 20, 50, 100].filter(x => x <= Math.max(10, d.hits.length)).map(x => { const has = d.hits.slice(0, x).some(h => h.holds); return <button key={x} aria-pressed={k === x} onClick={() => setK(x)}>Top {x}: {has ? 'there' : 'not there'}</button> })}</div>
    <ol className="hits">{d.hits.slice(0, k).map((h, i) => card(h, i + 1))}</ol>
    {run.model && run.system !== 'colab' && <Calls folder="lab_runs" run={run.id} question={id} title="Prompts and replies for this question" />}
    <details className="why"><summary>Passages known to hold the answer ({d.known_total})</summary><ol className="hits">{d.known.map(h => card(h))}</ol></details></div>
}
