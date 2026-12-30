import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from './api'

type Add = { words: string[]; place: number | null; before: number | null; holds: number; must: boolean; shown?: boolean }
type Row = { id: string; title: string; full: string; known: string; add?: Add }
type Out = { words: { word: string; passages: number; in: boolean }[]; dropped: string[]; place: number | null; deep: number; known: boolean; hits: { place: number; file: string; folder: string; text: string; right: boolean; answer: boolean }[] }
const num = (n: number) => n.toLocaleString('en-US'), ok = (p: number | null | undefined) => !!p && p <= 10
const What = ({ a }: { a: Add }) => !ok(a.place) ? <span className="hit">No sensible words found, best place {a.place}</span> : a.holds ? <b className="yes">Yes, that passage has the answer</b> : a.must ? <span className="mid1">No, it is only one piece</span> : <span>You have to judge it: there is no figure to check</span>

/** The search box. With a question it also says where the right passage is. */
export function TryIt({ row, start }: { row?: Row; start?: string }) {
  const [q, setQ] = useState(start ?? row?.title ?? ''), [out, setOut] = useState<Out | null>(null), [err, setErr] = useState(''), [busy, setBusy] = useState(false), last = useRef(0)
  const run = (text: string) => { if (!text.trim()) return; const n = ++last.current; setBusy(true); setErr(''); api<Out>(`/api/try?q=${encodeURIComponent(text)}&id=${row?.id ?? ''}`).then(d => { if (n === last.current) setOut(d) }).catch(e => { if (n === last.current) setErr(e.message) }).finally(() => { if (n === last.current) setBusy(false) }) }
  useEffect(() => { const t = start ?? row?.title ?? ''; setQ(t); setOut(null); if (t) run(t) }, [row?.id, start])
  const full = row?.add && ok(row.add.place) ? [row.title, ...row.add.words].join(' ') : ''
  return <div className="tryit">
    <form onSubmit={e => { e.preventDefault(); run(q) }}><label className="wide">Search with BM25<input type="text" value={q} onChange={e => setQ(e.target.value)} placeholder="NSO reclassification shares nonqualified" /></label><button className="solid" disabled={busy || !q.trim()}>Search</button></form>
    {row && <p className="row"><button type="button" onClick={() => { setQ(row.title); run(row.title) }}>Only the title</button><button type="button" onClick={() => { setQ(row.full); run(row.full) }}>The full question</button>{full && !!row.add!.words.length && <button type="button" onClick={() => { setQ(full); run(full) }}>Title + {row.add!.words.join(', ')}</button>}</p>}
    {err && <p className="note bad" role="alert">{err}</p>}
    {out && <div aria-live="polite">
      {out.known && <p className="verd">{ok(out.place) ? <b className="yes">Found: a right passage is at place {out.place}</b> : <b className="no">{out.place ? `Not in the first 10: the right passage is at place ${num(out.place)}` : `Not found in the first ${num(out.deep)}`}</b>}</p>}
      <p>{out.words.map(w => <span key={w.word} className="chip wd"><b>{w.word}</b> {w.passages ? `${num(w.passages)} passages` : 'nowhere'}{out.known && (w.in ? ', in the right passage' : ', not in the right passage')}</span>)}</p>
      {!!out.dropped.length && <p className="soft">Ignored, because they are too short or too common: {out.dropped.join(', ')}</p>}
      <ol className="found">{out.hits.map(h => <li key={h.place} className={h.right ? 'good' : ''}><b>{h.file}</b> {h.right && <span className="chip top">{h.answer ? 'Right, has the answer' : 'Right passage'}</span>}<br /><small>{h.folder}</small><br />{h.text}</li>)}</ol>{!out.hits.length && <p className="soft">No passage has any of these words.</p>}</div>}
  </div>
}

/** What helps one question, for the panel under the moving dots. */
export function Helps({ id }: { id: string }) {
  const [rows, setRows] = useState<Row[] | null>(null)
  useEffect(() => { api<{ rows: Row[] }>('/api/try/questions').then(d => setRows(d.rows)).catch(() => setRows([])) }, [])
  const r = rows?.find(x => x.id === id)
  if (!r) return null
  return <>{r.add && <p><b>Words that help:</b> {r.add.words.length ? <><b className="yes">+ {r.add.words.join(', ')}</b>, from place {r.add.before ? num(r.add.before) : 'none'} to place {r.add.place}.</> : 'none needed since the test was corrected.'} Is that 1 hop? <What a={r.add} /></p>}<details className="why"><summary>Test your own words with BM25</summary><TryIt row={r} /></details></>
}

export default function Tryout() {
  const [rows, setRows] = useState<Row[] | null>(null), [err, setErr] = useState(''), [show, setShow] = useState('shown'), [id, setId] = useState(''), [start, setStart] = useState<string | undefined>(), box = useRef<HTMLDivElement>(null)
  useEffect(() => { api<{ rows: Row[] }>('/api/try/questions').then(d => { setRows(d.rows); setId(d.rows.find(r => r.add?.shown && r.add.words.length)?.id ?? d.rows[0]?.id ?? '') }).catch(e => setErr(e.message)) }, [])
  const list = useMemo(() => (rows ?? []).filter(r => show === 'all' || (r.add && (show === 'lost' || r.add.shown))), [rows, show])
  if (!rows) return <p className={err ? 'note' : 'soft'}>{err || 'Loading…'}</p>
  const row = rows.find(r => r.id === id), a41 = rows.filter(r => r.add?.shown), n = (f: (a: Add) => boolean) => a41.filter(r => f(r.add!)).length
  const go = (r: Row, words: boolean) => { setId(r.id); setStart(words ? [r.title, ...r.add!.words].join(' ') : r.title); box.current?.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }) }
  return <>
    {!!a41.length && <div className="paper versus"><b className="ok1">{n(a => ok(a.place))} of the {a41.length} “other words” questions can reach the first 10</b><span>For {n(a => ok(a.place) && a.holds > 0)} of them, one passage then has the answer, so they are solved in 1 hop. {n(a => ok(a.place) && !a.holds && a.must)} find only one piece. The other {n(a => ok(a.place) && !a.holds && !a.must)} have no figure to check, mostly because they ask about something that isn’t there.</span><span>Claude picked the words with the right passage open, so this is the best case.</span></div>}
    <div ref={box} className="paper"><h2 style={{ marginTop: 0 }}>Search box</h2><div className="pick3"><label>Question <select value={id} onChange={e => { setStart(undefined); setId(e.target.value) }}><option value="">No question, just search</option>{(list.some(r => r.id === id) || !row ? list : [row, ...list]).map(r => <option key={r.id} value={r.id}>{r.title}</option>)}</select></label></div>
      {row && <p>{row.full}<br /><small>Known answer: {row.known}</small></p>}<TryIt row={row} start={start} /></div>
    <h2>Words that work</h2><div className="pick3"><label>Show <select value={show} onChange={e => setShow(e.target.value)}><option value="shown">The {a41.length} “other words” questions</option><option value="lost">All questions that were not in the first 100</option><option value="all">All 370 questions</option></select></label><span className="soft">{list.length} questions</span></div>
    <div className="scroll"><table className="allq"><thead><tr><th>Question</th><th>Words to add</th><th>Place before</th><th>Place after</th><th>Solved in 1 hop?</th><th>Test it</th></tr></thead><tbody>{list.map(r => <tr key={r.id}><td><small>{r.id} · {r.title}</small><br />{r.full}</td>{r.add ? <><td>{r.add.words.length ? <b>+ {r.add.words.join(', ')}</b> : 'None, the test was corrected'}</td><td>{r.add.before ? num(r.add.before) : 'Not found'}</td><td><b className={ok(r.add.place) ? 'yes' : 'no'}>{r.add.place}</b></td><td><What a={r.add} /></td></> : <td colSpan={4} className="soft">It was in the first 100</td>}<td><button onClick={() => go(r, !!r.add?.words.length)}>Test</button></td></tr>)}</tbody></table></div>
    <p className="soft">Places are for BM25 alone, without semantic search and without the reranker.</p>
  </>
}
