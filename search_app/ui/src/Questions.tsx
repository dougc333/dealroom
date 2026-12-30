import { useEffect, useMemo, useState } from 'react'
import { api } from './api'

type Row = { id: string; title: string; full: string; known: string; hops: number; now: number | null; why: string; rewrite: string; by_rewrite: number | null; by_full: number | null; back?: { kind: string; words: string[]; place: number | null; feedback: string[]; feedback_place: number | null } }
const HOP: Record<number, [string, string]> = { 1: ['1 hop', 'h1'], 2: ['2 hops', 'h2'], 0: ['Check a list', 'h0'] }
const WHY: Record<string, string> = { wording: 'Other words', context: 'Context lost', crowded: 'Crowded out', low: 'Reranker put it too low' }
const good = (p: number | null) => !!p && p <= 10
const Place = ({ at, hops }: { at: number | null; hops: number }) => good(at) ? <b className="yes">{hops === 1 ? 'Solved' : hops ? 'One piece found' : 'Right place found'}, place {at}</b> : <span className="no">{at ? `No, place ${at}` : 'No, not in the first 100'}</span>

function Ways({ rows }: { rows: Row[] }) {
  if (!rows.length) return null
  const at = (f: (r: Row) => number | null | undefined, k: number) => rows.filter(r => { const p = f(r); return p && p <= k }).length, min = (r: Row) => Math.min(r.by_rewrite ?? 999, r.by_full ?? 999)
  const list: [string, string, string, string, (r: Row) => number | null | undefined][] = [
    ['Feedback from the files', 'Search once, take the words that stand out in the first 10 passages, and search again. No model.', 'mandatory fee + clearance, lower, programming…', 'Yes', r => r.back!.feedback_place],
    ['Full question', 'Ask a complete question instead of a short title.', 'How much is the mandatory Broadcast Recovery Fee per month?', 'Nearly: a model needs to know what is meant', r => r.by_full],
    ['Rewrite', 'Replace the title with the words that the document probably uses.', 'Broadcast Recovery Fee per month amount added to bill', 'Yes, with a model', r => r.by_rewrite],
    ['Full question or rewrite', 'Search with both. Counts if either one finds it.', 'Both of the above', 'Yes, with a model', min],
    ['Backwards from the right passage', 'Look at the right passage and pick up to 5 words from it that have a real link to the question. Never a word of the answer.', 'mandatory fee + recovery, pricing, checkout', 'No, it needs the solution. It shows the most that added words can do', r => r.back!.place]]
  return <section><h2>How many of the {rows.length} lost ones can added words fix?</h2><div className="scroll"><table className="allq"><thead><tr><th>Strategy</th><th>Example: “mandatory fee”</th><th>Usable in real life?</th><th>In the first 10</th><th>In the first 100</th></tr></thead><tbody>
    {list.map(([n, what, ex, real, f]) => <tr key={n}><td><b>{n}</b><br /><small>{what}</small></td><td className="rw">{ex}</td><td>{real}</td><td><b>{at(f, 10)}</b> <small>of {rows.length}</small></td><td>{at(f, 100)}</td></tr>)}</tbody></table></div>
    <p className="soft">Claude wrote the full questions and rewrites, and chose the backwards words, after seeing the answers. So all but the first row are best cases. The first row is a fair result: it works badly here because the first 10 passages are wrong, and it copies their words.</p></section>
}

export default function Questions() {
  const [d, setD] = useState<Row[] | null>(null), [err, setErr] = useState(''), [hop, setHop] = useState('all'), [show, setShow] = useState('missed'), [find, setFind] = useState('')
  useEffect(() => { api<{ rows: Row[] }>('/api/questions').then(x => setD(x.rows)).catch(e => setErr(e.message)) }, [])
  const list = useMemo(() => (d ?? []).filter(r => (hop === 'all' || r.hops === +hop) && (show === 'all' || (show === 'solved' ? good(r.now) : !good(r.now) && (show === 'missed' || (show === 'rewrite' ? good(r.by_rewrite) : show === 'left' ? !good(r.by_rewrite) && !good(r.by_full) : r.why === show)))) && `${r.id} ${r.title} ${r.full} ${r.rewrite}`.toLowerCase().includes(find.toLowerCase())).sort((a, b) => (a.hops || 9) - (b.hops || 9)), [d, hop, show, find])
  if (!d) return <p className={err ? 'note' : 'soft'}>{err || 'Loading…'}</p>
  const miss = d.filter(r => !good(r.now)), n = (f: (r: Row) => boolean) => miss.filter(f).length, lost = n(r => !r.now)
  return <>
    <div className="paper versus"><b className="ok1">The query rewrite finds {n(r => good(r.by_rewrite))} of the {miss.length} missed questions</b><span>“Finds” means that the right passage is in the first 10, with BM25 only and no model. Asking the full question, without a rewrite, finds {n(r => good(r.by_full))}. One of the two finds {n(r => good(r.by_rewrite) || good(r.by_full))}.</span><span>This is a best case: Claude wrote the rewrites and the full questions after seeing the answers. A fair test needs a model that hasn’t seen them.</span></div>
    <div className="scroll"><table className="sumup"><thead><tr><th>Hops</th><th>Missed now</th><th>Found with the rewrite</th><th>Found with the full question</th><th>Found with either</th><th>Still missed</th></tr></thead><tbody>
      {[1, 2, 0].map(h => { const m = miss.filter(r => r.hops === h), w = m.filter(r => good(r.by_rewrite)).length, e = m.filter(r => good(r.by_rewrite) || good(r.by_full)).length; return <tr key={h}><td><span className={`hop ${HOP[h][1]}`}>{HOP[h][0]}</span> <small>{h === 1 ? 'one passage answers it' : h ? 'needs passages from two places, so this is only one piece' : 'asks about something that isn’t there'}</small></td><td>{m.length}</td><td><b>{w}</b></td><td>{m.filter(r => good(r.by_full)).length}</td><td>{e}</td><td>{m.length - e}</td></tr> })}</tbody></table></div>
    <p className="soft">{lost} of the {miss.length} never reached the first 100: {n(r => r.why === 'wording')} other words, {n(r => r.why === 'context')} context lost, {n(r => r.why === 'crowded')} crowded out. All three are retrieval problems. In the other {miss.length - lost}, the passage was there and the reranker put it too low.</p>
    <Ways rows={miss.filter(r => r.back)} />
    <h2>Every question</h2>
    <div className="pick3"><label>Hops <select value={hop} onChange={e => setHop(e.target.value)}><option value="all">All</option><option value="1">1 hop</option><option value="2">2 hops</option><option value="0">Check a list</option></select></label>
      <label>Show <select value={show} onChange={e => setShow(e.target.value)}><option value="missed">Missed now</option><option value="rewrite">Found with the rewrite</option><option value="left">Still missed</option><option value="wording">Other words</option><option value="context">Context lost</option><option value="crowded">Crowded out</option><option value="low">Reranker put it too low</option><option value="solved">Solved now</option><option value="all">All questions</option></select></label>
      <label>Find <input value={find} onChange={e => setFind(e.target.value)} placeholder="Cablecrest, lease…" /></label><span className="soft" aria-live="polite">{list.length} questions</span></div>
    <div className="scroll"><table className="allq"><thead><tr><th>Question</th><th>Hops</th><th>Now</th><th>Query rewrite</th><th>With the rewrite</th><th>With the full question</th><th>Words from the right passage</th></tr></thead><tbody>
      {list.map(r => <tr key={r.id}><td><small>{r.id} · {r.title}</small><br />{r.full}</td><td><span className={`hop ${HOP[r.hops][1]}`}>{HOP[r.hops][0]}</span></td><td>{good(r.now) ? <b className="yes">Solved, place {r.now}</b> : <><span className="no">Missed</span><br /><small>{WHY[r.why]}{r.now ? `, place ${r.now}` : ''}</small></>}</td>{good(r.now) ? <td colSpan={4} className="soft">Not needed</td> : <><td className="rw">{r.rewrite || 'None written'}</td><td><Place at={r.by_rewrite} hops={r.hops} /></td><td><Place at={r.by_full} hops={r.hops} /></td><td>{r.back ? r.back.words.length ? <><span className="rw">+ {r.back.words.join(', ')}</span><br /><Place at={r.back.place} hops={r.hops} /></> : 'No sensible word leads there' : <small>Not tried: it was in the first 100</small>}</td></>}</tr>)}</tbody></table>{!list.length && <p className="soft">No questions match.</p>}</div>
    <p className="soft">“Now” is BM25 + embedding + reranker with the short title. Questions that are solved now count as 1 hop, because one search was enough. Claude chose the hops of the missed ones.</p>
  </>
}
