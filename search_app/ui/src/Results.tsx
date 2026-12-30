import { useEffect, useState } from 'react'
import { api } from './api'

type Row = { key: string; name: string; first: Record<string, number>; before?: number; right: number; judged: number; against: string; verdict: string }
type Reply = { model: string; full: boolean; k: number; right: number; judged: number }
type Data = { n: number; models: { embed: string; rerank: string; answer: string }; made: string; ref: string; fixes?: number; fixed?: number; replies?: Reply[]; causes?: Record<string, number>; rows: Row[] }
const tail = (s: string) => s.split('/').at(-1) ?? s, TAB: Record<string, string> = { bm25: '/bm25-models', beam: '/beam-models', mcts: '/mcts-models' }
const BOXES = (key: string) => { const [, e, t, r] = key.split('|'); return [e === '1' && 'embedding', t === '1' && 'model rates', r === '1' && 'reranker'].filter(Boolean).join(' + ') || 'rules only' }

const GOAL = .8, need = (n: number) => Math.ceil(GOAL * n - 1e-9)

function Goal({ d, pick }: { d: Data; pick: Row }) {
  const reply = [...d.replies ?? []].sort((a, b) => b.right / b.judged - a.right / a.judged), top = reply[0], lost = d.n - pick.first[100], c = (k: string) => d.causes?.[k] ?? 0
  const bar = (what: string, x: number, n: number, note = '') => <tr key={what}><td>{what}{note && <small> {note}</small>}</td><td><div className="mini goal"><i style={{ width: `${100 * x / n}%` }} /><u /></div><b>{(100 * x / n).toFixed(1)}%</b></td><td>{x} <small>of {n}</small></td><td className={x >= need(n) ? 'top' : 'hit'}>{x >= need(n) ? 'Reached' : `${need(n) - x} missing`}</td></tr>
  return <section><h2>Are we at 80%?</h2><p>{top ? <>The search is. <b>The answers {top.right >= need(top.judged) ? 'are too' : 'aren’t yet'}</b>, and the answer is what a user sees.</> : 'The answers haven’t been checked yet.'} The line in each bar marks 80%.</p>
    <div className="scroll"><table className="sumup goals"><thead><tr><th>{pick.name}</th><th>Now</th><th>Questions</th><th>Goal: 80%</th></tr></thead><tbody>
      {bar('Right passage in the first 100', pick.first[100], d.n)}{bar('Right passage in the first 20', pick.first[20], d.n)}{bar('Right passage in the first 10', pick.first[10], d.n)}
      {reply.map(r => bar(`Right answer, ${tail(r.model)}`, r.right, r.judged, `reads ${r.k} passages, ${r.full ? 'full questions' : 'short titles'}`))}</tbody></table></div>
    <h3>What could close the gap</h3><div className="scroll"><table className="plan"><thead><tr><th>Step</th><th>Aims at</th><th>How to test it</th></tr></thead><tbody>
      <tr><td><b>Read 20 passages instead of 10</b></td><td>{pick.first[20] - pick.first[10]} more questions have the right passage</td><td rowSpan={3}>One Colab run: “Compare answering models” on the <a href="/compare#colab">Compare page</a></td></tr>
      <tr><td><b>Ask full questions, not titles</b></td><td>{c('title')} answers about another part of the title</td></tr>
      <tr><td><b>Use a larger answering model</b></td><td>{c('number')} wrong figures and {c('blind')} overlooked answers</td></tr>
      <tr><td><b>Let a model add search words</b></td><td>{lost} questions that the search never finds</td><td>Not built yet. <a href="/try">Test words by hand</a></td></tr></tbody></table></div>
    <p className="soft">Not every one of these will work. And this is one data room: with BM25 alone, the 11 rooms range from 64% to 74% in the first 10. See <a href="/rooms">Other rooms</a>.</p></section>
}

export default function Results() {
  const [d, setD] = useState<Data | null>(null), [err, setErr] = useState('')
  useEffect(() => { api<Data>('/api/summary').then(setD).catch(e => setErr(e.message)) }, [])
  if (!d) return <p className={err ? 'note' : 'soft'}>{err ? <>{err} <a href="/compare#colab">Go there</a></> : 'Loading…'}</p>
  const pick = d.rows.find(r => r.key === d.ref)!, plain = d.rows[0], trees = d.rows.filter(r => !r.key.startsWith('bm25')), better = trees.filter(r => r.verdict === 'Better'), answers = d.rows.some(r => r.judged)
  return <>
    <div className="paper versus">{pick.verdict === 'Better' ? <b className="ok1">Use {pick.name}</b> : <b className="mid1">No clear winner yet</b>}<span>{pick.name} puts the right passage in the first 10 for <b>{pick.first[10]}</b> of {d.n} questions. Plain BM25: <b>{plain.first[10]}</b>.</span>
      <span>{better.length ? `${better.map(r => r.name).join(' and ')} did better.` : 'Beam search and MCTS end up a little higher or lower, but that could be luck, and they take many more steps.'}</span></div>
    <div className="scroll"><table className="sumup"><thead><tr><th>Setup</th><th>Right passage in the first 10</th>{!!d.fixes && <th>Before the correction</th>}<th>In the first 100</th><th>Is it really better?</th>{answers && <th>Right answers</th>}</tr></thead><tbody>
      {d.rows.map(r => <tr key={r.key} className={r.key === d.ref ? 'here' : ''}><td><a href={TAB[r.key.split('|')[0]]}>{r.name}</a>{!r.key.startsWith('bm25') && <small> {BOXES(r.key)}</small>}</td><td><div className="mini"><i style={{ width: `${100 * r.first[10] / d.n}%` }} /></div><b>{r.first[10]}</b> <small>{Math.round(100 * r.first[10] / d.n)}%</small></td>{!!d.fixes && <td>{r.before}</td>}<td>{r.first[100]}</td>
        <td className={r.verdict === 'Better' ? 'top' : r.verdict === 'Worse' ? 'hit' : ''}>{r.verdict ? <>{r.verdict === 'Better' ? 'Yes' : r.verdict === 'Worse' ? 'No, worse' : 'Could be luck'} <small>than {r.against === d.ref && r.key !== d.ref && !r.key.startsWith('bm25') ? 'the setup above' : 'BM25'}</small></> : ''}</td>{answers && <td>{r.judged ? <>{r.right} <small>of {r.judged}</small></> : 'not run'}</td>}</tr>)}</tbody></table></div>
    <p className="soft">{d.n} questions on media-recap that each need one fact. Models: {[d.models.embed, d.models.rerank, d.models.answer].filter(Boolean).map(tail).join(', ')}. {answers && 'Right answers counts only questions with a figure or a name to check.'} Click a setup to see its animation.</p>
    <Goal d={d} pick={pick} />
    {!!d.fixes && <section><h2>The test was corrected</h2><p>The same fact often stands in many files, and the test only knew some of them. On December 27, 2026 a script took the first 10 passages of every setup, not just the best one, and picked those that hold the answer. Claude read examples for each question and decided which ones count, so a few may be wrong. This changed the right passages of {d.fixed} questions. Every setup went up, and the order stayed almost the same, so the choice doesn’t change. The changes are in <code>key_fixes.jsonl</code>. Your own marks win over them.</p></section>}
    <section><h2>What the names mean</h2><ul className="fly"><li><b>BM25</b> finds passages that share words with the question.</li><li><b>Embedding</b> adds passages with a similar meaning, even with other words.</li><li><b>Reranker</b> reads the question with each of the 100 passages found, and puts the best first.</li><li><b>Beam search and MCTS</b> follow clues from one passage to the next. They are meant for questions that need several facts, which this table doesn’t test.</li></ul></section>
  </>
}
