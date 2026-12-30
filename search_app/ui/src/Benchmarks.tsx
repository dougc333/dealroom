import { useEffect, useState } from 'react'
import { api } from './api'

type Score = { place: number | null }
type Run = { id: string; system: string; model: string; embed: string; rerank: string; n: number; status: string; seconds: number; scores: Record<string, Score> }
type Lab = { runs: Run[]; questions: { id: string; half: string }[] }
type Line = { name: string; k: Record<1 | 5 | 10 | 100, number>; held: number; won: number; lost: number; verdict: string; seconds: number; base?: boolean }

// Read off the table of the first Colab run (Dec 27, 2026), until the results file is loaded: shares in percent
const SHOT: Line[] = ([['BM25 alone', 27, 55, 65, 64, 0, 0, '', 0], ['ms-marco-MiniLM-L6-v2', 29, 59, 67, 69, 23, 17, 'Can’t tell', .06], ['bge-reranker-v2-m3', 38, 63, 71, 72, 33, 12, 'Better', .18], ['Qwen3-Reranker-0.6B', 33, 57, 66, 66, 28, 24, 'Can’t tell', .64], ['mxbai-rerank-large-v2', 35, 62, 69, 71, 32, 17, 'Better', .88], ['Qwen3-Reranker-4B', 38, 62, 71, 70, 37, 16, 'Better', 2.43], ['Qwen3-Reranker-8B', 37, 62, 70, 71, 35, 19, 'Better', 3.77]] as [string, number, number, number, number, number, number, string, number][])
  .map(([name, a, b, c, held, won, lost, verdict, seconds]) => ({ name, k: { 1: a, 5: b, 10: c, 100: 81 }, held, won, lost, verdict, seconds, base: !seconds }))
const tail = (s: string) => s.split('/').at(-1) ?? s

function lines(lab: Lab, systems: string[], top: 10 | 100, name: (r: Run) => string): Line[] {
  const qs = lab.questions, held = qs.filter(q => q.half !== 'practice'), base = lab.runs.find(r => r.system === 'bm25' && r.n === qs.length), pick = new Map<string, Run>()
  if (!base) return []
  lab.runs.filter(r => systems.includes(r.system) && r.n === qs.length && r.status === 'done').forEach(r => { if (!pick.has(name(r))) pick.set(name(r), r) })
  const hit = (r: Run, id: string, k: number) => { const p = r.scores[id]?.place; return !!p && p <= k }, share = (r: Run, k: number, list = qs) => 100 * list.filter(q => hit(r, q.id, k)).length / list.length
  const one = (r: Run, label: string): Line => { const won = qs.filter(q => hit(r, q.id, top) && !hit(base, q.id, top)).length, lost = qs.filter(q => !hit(r, q.id, top) && hit(base, q.id, top)).length, n = qs.length, d = (won - lost) / n, e = 1.96 * Math.sqrt(Math.max(won + lost - (won - lost) ** 2 / n, 1)) / n
    return { name: label, k: { 1: share(r, 1), 5: share(r, 5), 10: share(r, 10), 100: share(r, 100) }, held: share(r, top, held), won, lost, verdict: r === base ? '' : d - e > 0 ? 'Better' : d + e < 0 ? 'Worse' : 'Can’t tell', seconds: r.system === 'colab' ? r.seconds / n : r.seconds, base: r === base } }
  return [one(base, 'BM25 alone'), ...[...pick.entries()].map(([k, r]) => one(r, k)).sort((a, b) => a.name.localeCompare(b.name))]
}

function Bars({ rows, top, limit, what }: { rows: Line[]; top: 10 | 100; limit?: number; what: string }) {
  const best = Math.max(...rows.map(r => r.k[top])), x = (v: number) => `${v}%`
  return <div className="bench" role="img" aria-label={`${what}: ${rows.map(r => `${r.name} ${Math.round(r.k[top])}%`).join(', ')}`}>{rows.map(r => <div key={r.name} title={`${r.name}: ${r.k[top].toFixed(1)}%`}><span>{r.name}</span><div className="tr"><i className={r.base ? 'g' : ''} style={{ width: x(r.k[top]) }} />{limit && <em style={{ left: x(limit) }} />}</div><b>{Math.round(r.k[top])}%{!r.base && r.k[top] === best ? ' best' : ''}</b></div>)}
    {limit && <p className="soft">The line is the limit, {Math.round(limit)}%: a reranker can only reorder what BM25 found.</p>}</div>
}

function Numbers({ rows, top, unit }: { rows: Line[]; top: 10 | 100; unit: string }) {
  return <div className="scroll"><table><thead><tr><th>Model</th><th>Top 1</th><th>Top 10</th><th>Top 100</th><th>Top {top}, held out</th><th>Won / lost</th><th>Verdict</th><th>{unit}</th></tr></thead><tbody>{rows.map(r => <tr key={r.name}><td>{r.name}</td><td>{Math.round(r.k[1])}%</td><td>{Math.round(r.k[10])}%</td><td>{Math.round(r.k[100])}%</td><td>{Math.round(r.held)}%</td><td>{r.base ? '' : `${r.won} / ${r.lost}`}</td><td className={r.verdict === 'Better' ? 'top' : r.verdict === 'Worse' ? 'hit' : ''}>{r.verdict}</td><td>{r.base ? '' : unit.startsWith('Seconds') ? r.seconds.toFixed(2) : (r.seconds / 60).toFixed(1)}</td></tr>)}</tbody></table></div>
}

export default function Benchmarks() {
  const [lab, setLab] = useState<Lab | null>(null), [err, setErr] = useState('')
  useEffect(() => { api<Lab>('/api/lab').then(setLab).catch(e => setErr(e.message)) }, [])
  if (!lab) return <p className={err ? 'note bad' : 'soft'}>{err || 'Loading…'}</p>
  const n = lab.questions.length, loaded = lines(lab, ['colab'], 10, r => tail(r.rerank || r.model)), real = loaded.length > 1, rr = real ? loaded : SHOT, em = lines(lab, ['colab_meaning', 'colab_both'], 100, r => (r.system === 'colab_both' ? 'BM25 + ' : '') + tail(r.embed)), has = em.length > 1
  const winner = [...rr].filter(r => !r.base && r.k[10] >= Math.max(...rr.map(x => x.k[10])) - 1.05).sort((a, b) => a.seconds - b.seconds)[0], found = rr[0].k[100], finder = [...em].sort((a, b) => b.k[100] - a.k[100])[0], count = (p: number) => Math.round(p * n / 100)
  const gapR = winner ? count(found - winner.k[10]) : 0, gapE = has ? count(100 - finder.k[100]) : 0

  return <>
    <section><h2>Should we fine-tune now?</h2>
      <p><b>Not yet.</b> The models as they come already help, and two free steps come first. Here is what fine-tuning could win at most, out of {n} questions:</p>
      <div className="scroll"><table className="three"><thead><tr><th>Step</th><th>Best so far</th><th>Still missing</th><th>What fine-tuning would teach</th></tr></thead><tbody>
        {has && <tr><td><b>Embedding</b>: find it</td><td>{finder.name}: {Math.round(finder.k[100])}% in the top 100</td><td><b className="hit">{gapE} questions</b> not found</td><td>That a question and a passage belong together, even with other words</td></tr>}
        {winner && <tr><td><b>Reranker</b>: move it up</td><td>{winner.name}: {Math.round(winner.k[10])}% in the top 10</td><td><b className="mid2t">About {gapR} questions</b> found, but below the top 10</td><td>Which of 100 similar passages really answers the question</td></tr>}</tbody></table></div>
      <h3>Do this first</h3>
      <ol className="fly"><li><b>Run the winners together.</b> {has && winner ? `${finder.name.replace('BM25 + ', '')} finds more, then ${winner.name} sorts it.` : 'The best embedding finds more, then the best reranker sorts it.'} Use “Fill the grey boxes” on the <a href="/compare#colab">Compare page</a>.</li>
        <li><b>Check 20 misses by hand.</b> The right passages were matched by a rule. If some “misses” are really correct, fine-tuning would teach the model a mistake.</li>
        <li><b>Then decide.</b> If the first 10 still miss many real answers, fine-tune the step with the larger gap.</li></ol></section>

    <section><h2>Embedding models: is the right passage in the top 100?</h2>
      {has ? <><Bars rows={em} top={100} what="Right passage in the top 100" /><Numbers rows={em} top={100} unit="Minutes to read all" /><p className="soft">Verdicts compare the top 100 with BM25 alone. The known answers were matched by words, which favors BM25 a little.</p></> : <p className="note">No embedding results are loaded yet. Load <code>embedding_results.json</code> on the <a href="/compare#colab">Compare page</a>.</p>}</section>

    <section><h2>Rerankers: is the right passage in the top 10?</h2>
      <Bars rows={rr} top={10} limit={found} what="Right passage in the top 10" /><Numbers rows={rr} top={10} unit="Seconds per question" />
      {winner && <p><b>{winner.name}</b> is the one to use: no other model is more than about a point better, and it is the fastest of the best.</p>}
      {!real && <p className="note">These numbers were copied from your Colab screenshot. Load <code>reranker_results.json</code> on the <a href="/compare#colab">Compare page</a> to use the exact ones.</p>}</section>

    <section id="tuning"><h2>How is this fine-tuning different from the two in geha?</h2>
      <p>Same idea three times: show a model examples until it does one job better. The job, the examples and the model differ.</p>
      <div className="scroll"><table className="three ft"><thead><tr><th></th><th>geha/finetuning</th><th>geha/finetuning_LLM_LORA</th><th>Here, the deal rooms (proposed)</th></tr></thead><tbody>
        <tr><td><b>Job</b></td><td>Find the right passage</td><td>Write the answer</td><td>Find the passage, or put it in the first 10</td></tr>
        <tr><td><b>Kind of model</b></td><td>Embedding: BGE base</td><td>Language model: Qwen2.5 1.5B</td><td>Embedding (BGE m3) or reranker (BGE reranker v2 m3)</td></tr>
        <tr><td><b>One example</b></td><td>A question and its right passage</td><td>Passages, a question and a good answer</td><td>A question, its right passage, and a wrong passage that looks right</td></tr>
        <tr><td><b>What changes</b></td><td>The whole model</td><td>A small add-on (LoRA), about 1% of the weights</td><td>The whole model for the embedding. A reranker this small can also be trained whole</td></tr>
        <tr><td><b>How it learns</b></td><td>Pull the pair together, push the other passages in the batch away</td><td>Guess the next word of the good answer</td><td>Score the right passage above the wrong ones that BM25 also found</td></tr>
        <tr><td><b>Data</b></td><td>78 questions for training, from 1 PDF, written by a model</td><td>The same 78 questions, used in 2 forms</td><td>Questions from several deal rooms, plus your marks. 11 rooms hold about 7,400 grading points</td></tr>
        <tr><td><b>Tested on</b></td><td>41 questions on another brochure</td><td>The same 41 questions</td><td>Whole rooms the model never saw</td></tr>
        <tr><td><b>Result</b></td><td>Right passages in the top 5: 65% to 69%. Too small a test to be sure</td><td>Answer overlap: 0.51 to 0.57. Real but small, and it got worse after 1 round</td><td>Not done yet</td></tr></tbody></table></div>
      <p>The main lesson from geha: 78 examples from one document were too few. Here the wrong passages are the hard part, because deal files repeat the same words many times. So the training examples must include wrong passages that look right.</p>
      <p className="soft">The grading points are the answer key. Rooms used for training can’t be used to test any more, so set the test rooms aside first.</p></section>
  </>
}
