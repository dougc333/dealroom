import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api'

type Hit = { id: number; file: string; path: string; text: string; length: number; real: number; count: Record<string, [number, number]> }
type Found = { query: string; clue: string; ask: string; words: string[]; dropped: string[]; passages: number; average: number; k1: number; b: number; title: number; terms: { word: string; in: number; rare: number; first: number[] }[]; hits: Hit[] }
type Step = { clue: string; passage: number | null; found?: Found }
const COLORS = ['var(--s1)', 'var(--s2)', 'var(--s3)', 'var(--s4)', 'var(--s5)', 'var(--s6)', 'var(--s7)', 'var(--s8)', 'var(--s1)']
const n0 = (x: number) => x.toLocaleString('en-US'), n2 = (x: number) => x.toFixed(2), plain = (f: string) => f.replace(/\.\w+$/, '').replace(/[-_]+/g, ' ')

export default function Bm25() {
  const [typed, setTyped] = useState('WGA settlement amount'), [q, setQ] = useState(''), [steps, setSteps] = useState<Step[]>([]), [at, setAt] = useState(0), [k1, setK1] = useState(1.2), [b, setB] = useState(.75)
  const [clues, setClues] = useState<string[]>([]), [err, setErr] = useState(''), [busy, setBusy] = useState(false), [playing, setPlaying] = useState(false), [more, setMore] = useState(10), box = useRef<HTMLDivElement>(null)
  const look = (question: string, clue: string) => api<Found>(`/api/bm25?q=${encodeURIComponent(question)}&clue=${encodeURIComponent(clue)}`)
  const run = async (f: () => Promise<void>) => { setBusy(true); setErr(''); try { await f() } catch (e) { setErr((e as Error).message) } setBusy(false) }
  const begin = useCallback((question: string) => run(async () => { const found = await look(question, ''); setQ(question); setSteps([{ clue: '', passage: null, found }]); setAt(0); setMore(10); setPlaying(false) }), [])
  const trail = useCallback(() => run(async () => { const e = await api<{ question: string; steps: Step[] }>('/api/bm25/example'); const found = await Promise.all(e.steps.map(s => look(e.question, s.clue))); setTyped(e.question); setQ(e.question); setSteps(e.steps.map((s, i) => ({ ...s, found: found[i] }))); setAt(0); setMore(10) }), [])
  useEffect(() => { trail() }, [trail])
  const step = steps[at], f = step?.found, end = at >= steps.length - 1
  useEffect(() => { setClues([]); if (step?.passage) { let off = false; api<string[]>('/api/bm25/clues?p=' + step.passage).then(c => { if (!off) setClues(c) }).catch(() => {}); return () => { off = true } } }, [step?.passage])
  useEffect(() => { if (!playing) return; if (end) { setPlaying(false); return } const t = setTimeout(() => setAt(at + 1), 3000); return () => clearTimeout(t) }, [playing, at, end])
  const pickHit = (id: number) => { setPlaying(false); setSteps([...steps.slice(0, at), { ...steps[at], passage: steps[at].passage === id ? null : id }]) }
  const follow = (clue: string) => run(async () => { const found = await look(q, clue); setSteps([...steps.slice(0, at + 1), { clue, passage: null, found }]); setAt(at + 1); setMore(10); setPlaying(false); box.current?.scrollIntoView({ block: 'nearest' }) })
  const go = (i: number) => { setPlaying(false); setAt(i); setMore(10) }

  const color = (w: string) => COLORS[f ? f.words.indexOf(w) : 0]
  const part = (h: Hit, w: string) => { const t = f!.terms.find(x => x.word === w)!, c = h.count[w][0] * f!.title + h.count[w][1]; return t.rare * c * (k1 + 1) / (c + k1 * (1 - b + b * h.length / f!.average)) }
  const sum = (h: Hit) => f!.words.reduce((s, w) => s + part(h, w), 0), usual = k1 === 1.2 && b === .75
  const ranked = f ? [...f.hits].sort((x, y) => sum(y) - sum(x)) : [], top = ranked.length ? sum(ranked[0]) : 1, rarest = f ? Math.max(1e-6, ...f.terms.map(t => t.rare)) : 1
  const place = (s: Step) => s.found && s.passage ? s.found.hits.findIndex(h => h.id === s.passage) + 1 : 0

  return <div className="bm">
    <form onSubmit={e => { e.preventDefault(); begin(typed) }}><label className="wide">Words to look up<input value={typed} maxLength={200} onChange={e => setTyped(e.target.value)} /></label><button className="solid" disabled={busy || !typed.trim()}>Search</button><button type="button" disabled={busy} onClick={trail}>Load the example trail</button></form>
    <div className="row"><span className="soft">Try:</span>{['LEG-003', 'landlord consent', 'Junior Jam put liability', 'credential stuffing accounts'].map(x => <button key={x} disabled={busy} onClick={() => { setTyped(x); begin(x) }}>{x}</button>)}</div>
    {err && <p className="note bad" role="alert">{err}</p>}

    {f && <>
      <section ref={box}><h2>From start to end</h2>
        <p>{steps.length > 1 ? <>This trail is {steps.length} BM25 searches in a row. A clue in one passage becomes the next search.</> : <>One search is one step. Pick a result, then follow one of its clues, and the trail grows.</>} Beam search and MCTS build many trails like this and choose which ones to go on with.</p>
        <ol className="trail">{steps.map((s, i) => { const h = s.found?.hits.find(x => x.id === s.passage); return <li key={i}>
          <button className={i === at ? 'solid' : ''} aria-current={i === at ? 'step' : undefined} onClick={() => go(i)}><small>Search {i + 1}</small><b>{s.clue ? `“${s.clue}”` : q}</b>{s.clue && <small>with a word from the question</small>}</button>
          <span className="got">{h ? <><small>Took result {place(s)}</small>{plain(h.file)}</> : <small>No result picked yet</small>}</span></li> })}</ol>
        <div className="row"><button onClick={() => go(at - 1)} disabled={at < 1}>Back</button><button onClick={() => go(at + 1)} disabled={end}>Next</button><button className="solid" disabled={steps.length < 2} onClick={() => { if (end) setAt(0); setPlaying(!playing) }}>{playing ? 'Pause' : 'Play from start to end'}</button><span className="num">Search {at + 1} of {steps.length}</span></div></section>

      <section><h2>Step 1: split the search into words</h2>
        <div className="chips">{f.words.map(w => <span key={w} className="word" style={{ background: color(w) }}>{w}</span>)}{f.dropped.map(w => <s key={w}>{w}</s>)}</div>
        <p>{f.clue && <>The clue “{f.clue}” must be there as an exact phrase, with at least one of the other words. </>}{f.dropped.length > 0 ? 'Crossed-out words are too short or too common to help.' : ''} Upper and lower case don’t matter.</p></section>

      <section><h2>Step 2: look each word up in the index</h2><p>The index works like the one at the back of a book: for every word, a list of the passages that have it. The fewer passages, the more a word is worth.</p>
        <div className="scroll"><table><thead><tr><th>Word</th><th>Passages with it</th><th className="l">Weight for being rare</th><th className="l">Its list starts with</th></tr></thead><tbody>{f.terms.map(t => <tr key={t.word}><td><span className="word" style={{ background: color(t.word) }}>{t.word}</span></td><td>{n0(t.in)}</td><td className="l"><div className="rare"><i style={{ width: `${Math.max(2, 100 * t.rare / rarest)}%`, background: color(t.word) }} />{n2(t.rare)}</div></td><td className="l soft">{t.first.map(x => '#' + n0(x)).join(', ')}{t.in > t.first.length && ' …'}</td></tr>)}</tbody></table></div>
        <p className="soft">Weight = ln((N − n + 0.5) ÷ (n + 0.5)), where N is all {n0(f.passages)} passages and n is the number with this word.</p></section>

      <section><h2>Step 3: add up a score for every passage</h2>
        <p>Each bar is one passage and each colour one word. Click a passage to see its sum.</p>
        <details className="why"><summary>Try other settings</summary><div className="knobs"><label>Repeated words (k1): {k1.toFixed(1)}<input type="range" min={0} max={3} step={.1} value={k1} onChange={e => setK1(+e.target.value)} /><small>At 0, saying a word ten times counts no more than once.</small></label><label>Penalty for long passages (b): {b.toFixed(2)}<input type="range" min={0} max={1} step={.05} value={b} onChange={e => setB(+e.target.value)} /><small>At 0, length doesn’t matter.</small></label><button disabled={usual} onClick={() => { setK1(1.2); setB(.75) }}>Back to 1.2 and 0.75</button></div>{!usual && <p>These settings reorder the {f.hits.length} passages below. The real index uses 1.2 and 0.75.</p>}</details>
        {!ranked.length && <p className="note">No passage has these words.</p>}
        <ol className="bars">{ranked.slice(0, more).map((h, i) => { const on = step.passage === h.id; return <li key={h.id} className={on ? 'on' : ''}>
          <button aria-expanded={on} onClick={() => pickHit(h.id)}><span className="rank">{i + 1}</span><span className="what"><b>{plain(h.file)}</b><span className="stack" style={{ width: `${100 * sum(h) / top}%` }}>{f.words.filter(w => part(h, w) > 0).map(w => <i key={w} title={`${w}: ${n2(part(h, w))}`} style={{ flexGrow: part(h, w), background: color(w) }} />)}</span></span><span className="sum2">{n2(sum(h))}</span></button>
          {on && <div className="open"><table><thead><tr><th>Word</th><th>In the text</th><th>In the file name</th><th>Points</th></tr></thead><tbody>{f.words.map(w => <tr key={w}><td><span className="word" style={{ background: color(w) }}>{w}</span></td><td>{h.count[w][1]}</td><td>{h.count[w][0]}{h.count[w][0] > 0 && ' × 2'}</td><td><b>{n2(part(h, w))}</b></td></tr>)}<tr><td>Score</td><td></td><td></td><td><b>{n2(sum(h))}</b></td></tr></tbody></table>
            <p className="soft">This passage has {h.length} words; the average is {Math.round(f.average)}, so length {h.length > f.average * 1.05 ? 'costs it a little' : h.length < f.average * .95 ? 'helps it a little' : 'makes no real difference'}. Points = weight × count × (k1 + 1) ÷ (count + k1 × (1 − b + b × length ÷ average)).</p>
            <pre tabIndex={0}><Marked text={h.text} words={f.words} color={color} /></pre>
            <p><b>Follow a clue to the next search:</b></p><div className="row">{clues.length ? clues.map(c => <button key={c} disabled={busy} onClick={() => follow(c)}>{c}</button>) : <span className="soft">Looking for rare names, dates and figures in this passage…</span>}</div></div>}</li> })}</ol>
        {more < ranked.length && <button onClick={() => setMore(ranked.length)}>Show all {ranked.length}</button>}</section>

      <section><h2>What BM25 can’t do</h2><p>It only knows words, not meaning. “Landlord approval” doesn’t find “lessor consent”, and a high score means many matching words, not a correct answer. Semantic search and reranking on the <a href="/compare">Compare page</a> are two ways to fix that — and when retrieved top-k passages disagree, see the <a href="/guardrail">Prompt guardrail demo</a>.</p></section>
    </>}
  </div>
}

function Marked({ text, words, color }: { text: string; words: string[]; color: (w: string) => string }) {
  const safe = [...words].sort((a, b) => b.length - a.length).map(w => w.split(' ').map(x => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('[^A-Za-z0-9]+'))
  if (!safe.length) return <>{text}</>
  const parts = text.split(new RegExp(`(?<![A-Za-z0-9])(${safe.join('|')})(?![A-Za-z0-9])`, 'gi'))
  return <>{parts.map((s, i) => i % 2 ? <mark key={i} style={{ background: color(words.find(w => w.toLowerCase() === s.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim()) ?? words.find(w => w.toLowerCase() === s.toLowerCase()) ?? words[0]) }}>{s}</mark> : <span key={i}>{s}</span>)}</>
}
