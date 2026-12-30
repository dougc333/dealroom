import { Helps } from './TryIt'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { api } from './api'
import { useDots } from './dots'
import { keep, oneOf, recall } from './keep'
import { Save } from './Save'

type Method = 'bm25' | 'beam' | 'mcts'
type Cause = 'context' | 'wording' | 'crowded' | 'nolead' | 'dropped' | 'stopped'
type Row = { id: string; question: string; answer: string; place: number | null; bm25: number | null; plain: number | null; n: number; reply: string | null; right: boolean | null; every: boolean | null; full: string; cause: Cause; missing?: string[]; near?: string[]; turn?: number; clues?: string[]; trail?: { file: string; text: string }[] }
type Mix = { key: string; first: Record<string, number>; won: number; lost: number; verdict: string; answers: number; right: number; judged: number; every: number; every_of: number }
type Source = { id: string; source: string; made: string; models: { embed: string; rerank: string; answer: string } }
type Sims = { noise: number[]; mean: number; sd: number; questions: Record<string, (number | null)[]> }
type Data = { method: Method; budget: number; key: string; ask: boolean; set: string; sets: Source[]; table: Mix[]; rows: Row[]; parts: Record<Method, (number | null)[][]>; sims: Sims | null; rerank: string; rerankers: { name: string; ready: boolean }[] }
type Bin = Cause | 'cut' | 'ready' | 'right' | 'open' | 'wrong'
type Pt = [number, number]
type On = { e: boolean; t: boolean; r: boolean; a: boolean }

const TOP = [1, 5, 10, 20, 50, 100], LINE = 217, GAP = 11, FLOOR = 482, OFF: On = { e: false, t: false, r: false, a: false }
const LOST: Record<Method, [Cause, string][]> = { bm25: [['wording', 'Other words'], ['context', 'Context lost'], ['crowded', 'Crowded out']], beam: [['nolead', 'No clue led there'], ['dropped', 'Path was dropped'], ['stopped', 'Ran out of passages']], mcts: [['nolead', 'No clue led there'], ['stopped', 'Ran out of passages']] }
const SLOT: Pt[] = [[40, 165], [228, 130], [378, 130]], BOX = { cut: [600, 300], ready: [990, 370], right: [990, 180], open: [1185, 92], wrong: [1292, 92] } as Record<string, Pt>
const COLOR = Object.fromEntries([...['context', 'wording', 'crowded', 'nolead', 'dropped', 'stopped', 'wrong'].map(k => [k, 'var(--claret)']), ['cut', 'var(--amber)'], ['ready', 'var(--teal)'], ['right', 'var(--teal)'], ['open', 'var(--soft)']]) as Record<Bin, string>
const ROUND: Record<Method, Pt[]> = { bm25: [], beam: [[643, LINE], [625, 142], [330, 142], [292, 172], [503, LINE]], mcts: [[643, 142], [643, LINE], [503, LINE], [503, 142]] }
const NAME = { bm25: 'BM25', beam: 'Beam search', mcts: 'MCTS' }
const tail = (s: string) => s.split('/').at(-1) ?? s, keyOf = (m: Method, o: On) => `${m}|${+o.e}|${+o.t}|${+o.r}`
const say = (key: string) => { const [m, e, t, r] = key.split('|'); return [NAME[m as Method], e === '1' && 'semantic', t === '1' && 'model rates', r === '1' && 'reranker'].filter(Boolean).join(' + ') }

export default function Boxes({ method }: { method: Method }) {
  const mem = useMemo(() => recall<{ n: number; ran: boolean; on: On; set: string; rerank: string }>(method + '-models'), [method])
  const [d, setD] = useState<Data | null>(null), [err, setErr] = useState(''), [note, setNote] = useState(''), [n, setN] = useState(() => oneOf(mem.n, TOP, 10)), [on, setOn] = useState<On>(OFF), [pick, setPick] = useState<string | null>(null)
  const [old, setOld] = useState(false)
  const { dots, layer, seen, state, go, pause } = useDots<Row, Bin>(COLOR, 335), still = useMemo(() => matchMedia('(prefers-reduced-motion: reduce)').matches, [])
  const asked = useRef(0) // only the answer to the latest click counts
  const model = useRef(mem.rerank ?? '') // the reranker picked from the list
  const load = useCallback((o: On, set = '') => { const me = ++asked.current; setOn(o); return api<Data>(`/api/boxes?${new URLSearchParams({ method, set, key: keyOf(method, o), answers: o.a ? '1' : '0', rerank: model.current })}`).then(x => { if (me !== asked.current) return; const [, e, t, r] = x.key.split('|'); setOld(!x.rerankers); setD({ ...x, rerankers: x.rerankers ?? [], rerank: x.rerank ?? x.sets.find(y => y.id === x.set)?.models.rerank ?? '' }); const now = { e: e === '1', t: t === '1', r: r === '1', a: x.ask }; setOn(now); keep(method + '-models', { on: now, set: x.set, rerank: model.current }); setErr('') }).catch(e => { if (me === asked.current) setErr(e.message) }) }, [method])
  useEffect(() => { load({ ...OFF, ...mem.on }, mem.set) }, [load, mem])
  useEffect(() => { keep(method + '-models', { n }) }, [method, n])
  const top = on.a ? 10 : n, binOf = useCallback((r: Row): Bin => (r.place === null ? r.cause : r.place > top ? 'cut' : !on.a ? 'ready' : r.right === null ? 'open' : r.right ? 'right' : 'wrong'), [top, on.a])

  /** Give every dot its place in its group, and the way there. `fresh`: from the start; otherwise straight from where it is. */
  const place = useCallback((x: Data, fresh: boolean, there = still) => {
    const all = dots.current, count: Partial<Record<Bin, number>> = {}, [, e] = x.key.split('|'); let line = 0; if (fresh) all.clear()
    for (const r of x.rows) {
      const bin = binOf(r), i = LOST[method].findIndex(l => l[0] === bin), [x0, w] = i >= 0 ? SLOT[method === 'mcts' && i ? 2 : i] : BOX[bin]
      const k = (count[bin] = (count[bin] ?? 0) + 1) - 1, per = Math.floor(w / GAP), end: Pt = [x0 + 5 + (k % per) * GAP, FLOOR + Math.floor(k / per) * GAP], down: Pt = [x0 + w / 2, 372], old = all.get(r.id)
      const leave: Pt[] = r.place === null ? [[573, 330], down, end] : bin === 'cut' ? [[797, LINE], [935, LINE], down, end] : x.ask ? [[797, LINE], [1225, LINE], down, end] : [[797, LINE], [1078, LINE], down, end]
      if (old) { old.row = r; if (old.bin === bin && old.there && Math.abs(old.x - end[0]) < 1 && Math.abs(old.y - end[1]) < 1) continue; old.way = old.way.length > 4 ? [...old.way.slice(0, -4), ...leave] : [end]; old.bin = bin; old.there = false; continue }
      const rounds = method === 'bm25' ? 1 : r.place === null ? 4 : Math.max(1, r.trail?.length ?? 0), // no path was saved for passages that were marked as right later
        start: Pt = method === 'mcts' ? [503, 142] : [503, LINE], hub: Pt[] = e === '1' && Number(r.id.slice(-1)) % 2 ? [[190, 262], [320, 262]] : [[150, LINE], [292, 172]]
      all.set(r.id, { row: r, x: 68, y: LINE, way: [...hub, start, ...Array(rounds - 1).fill(ROUND[method]).flat(), [643, LINE], ...leave], bin, wait: there ? 0 : ++line * 26, there: false })
    }
    if (there) all.forEach(o => { [o.x, o.y] = o.way.at(-1) ?? [o.x, o.y]; o.way = []; o.there = true })
    go()
  }, [method, still, dots, go, binOf])
  useEffect(() => { if (!d) return; if (dots.current.size) place(d, false); else place(d, true, Boolean(mem.ran) || still) }, [d, place, dots, mem, still])

  if (!d) return <p className={err ? 'note bad' : 'soft'}>{err || 'Loading…'}</p>
  const src = d.sets.find(x => x.id === d.set), m = src?.models ?? { embed: '', rerank: '', answer: '' }, line = (o: On) => d.table.find(x => x.key === keyOf(method, o)), can = (o: On) => { const l = line(o); return !!l && (!o.a || l.answers > 0) }
  const any = (w: keyof On) => d.table.some(x => { const [, e, t, r] = x.key.split('|'); return w === 'a' ? x.answers > 0 : (w === 'e' ? e : w === 't' ? t : r) === '1' })
  const WHAT = { e: 'Embedding + semantic search', t: 'Model rates them', r: 'Reranker', a: 'Model + answer' }, WHICH: Record<keyof On, string> = { e: tail(m.embed), t: tail(m.rerank), r: tail(d.rerank), a: tail(m.answer) }
  const flip = (w: keyof On) => {
    const o = { ...on, [w]: !on[w] }; setNote(''); setPick(null)
    if (can(o)) return void load(o, d.set)
    if (on[w]) { const alone = { ...o, a: false }; return void load(can(alone) ? alone : OFF, d.set) }
    setNote(!any(w) ? `“${WHAT[w]}” has no saved results yet. Fill it with the Colab notebook on the Compare page.` : `This mix isn’t saved in this source. ${WHAT[w]} is saved for: ${d.table.filter(x => { const [, e, t, r] = x.key.split('|'); return w === 'a' ? x.answers > 0 : (w === 'e' ? e : w === 't' ? t : r) === '1' }).map(x => say(x.key)).join('; ')}.`)
  }
  /** Another reranker: switch the box on, so the change can be seen. */
  const choose = (name: string) => { model.current = name; setPick(null); const l = { ...on, r: true }, o = can(l) ? l : can({ ...l, a: false }) ? { ...l, a: false } : can({ ...OFF, r: true }) ? { ...OFF, r: true } : on
    setNote(o.r && (o.e !== on.e || o.t !== on.t) ? 'In this source the reranker is only saved without the other model boxes, so those are off now.' : ''); load(o, d.set) }
  /** This mix next to all boxes off, for the chosen number of passages. */
  const inTop = (p: number | null, k: number) => p !== null && p <= k, count = (f: (r: Row) => boolean) => d.rows.filter(f).length, modelsOn = on.e || on.t || on.r
  const now = count(r => inTop(r.place, top)), was = count(r => inTop(r.plain, top)), won = count(r => inTop(r.place, top) && !inTop(r.plain, top)), lost = count(r => !inTop(r.place, top) && inTop(r.plain, top)), sure = Math.abs(won - lost) > 1.96 * Math.sqrt(Math.max(won + lost - (won - lost) ** 2 / d.rows.length, 1))
  const found = count(r => inTop(r.place, 100)), foundWas = count(r => inTop(r.plain, 100)), change = (x: number) => (x > 0 ? `${x} more` : x < 0 ? `${-x} fewer` : 'the same')
  const s = (k: Bin) => seen[k] ?? 0, num = (x: number) => (state === 'idle' ? '' : `: ${x}`), me = NAME[method], total = d.rows.length, r0 = pick ? d.rows.find(r => r.id === pick) : null, best = Math.max(...d.table.map(x => x.first[10]))
  const box = (x: number, y: number, w: number, h: number, a: string, b = '') => <g className="bx"><rect x={x} y={y} width={w} height={h} rx={5} /><text x={x + w / 2} y={y + h / 2 + (b ? -3 : 5)} textAnchor="middle" className="t1">{a}</text>{b && <text x={x + w / 2} y={y + h / 2 + 15} textAnchor="middle" className="t2">{b}</text>}</g>
  const sw = (which: keyof On, x: number, y: number, w: number, h: number, a: string) => { const cut = Math.floor(w / 8.8), name = WHICH[which], sub = on[which] ? (name.length > cut ? name.slice(0, cut - 1) + '…' : name) : any(which) ? (w < 100 ? 'turn on' : 'click to turn on') : (w < 100 ? 'no results' : 'no results yet')
    return <g className={'bx sw1' + (on[which] ? ' lit' : ' off')} role="button" tabIndex={0} aria-pressed={on[which]} aria-label={`${a}: ${on[which] ? 'on' : 'off'}`} onClick={() => flip(which)} onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); flip(which) } }}><rect x={x} y={y} width={w} height={h} rx={5} /><text x={x + w / 2} y={y + h / 2 - 3} textAnchor="middle" className="t1">{a}</text><text x={x + w / 2} y={y + h / 2 + 15} textAnchor="middle" className="t2">{sub}</text></g> }
  const zone = (x: number, y: number, w: number, h: number, t: string, tx = x + w / 2) => <><rect x={x} y={y} width={w} height={h} rx={10} className="zone" /><text x={tx} y={y - 8} textAnchor="middle" className="zt">{t}</text></>
  const arrow = (p: string, live = true) => <path d={p} className={'ar' + (live ? '' : ' dim')} markerEnd="url(#tip)" />
  const pile = (x: number, t: string, c: number, cls: string) => <><text x={x} y={450} className={'p1 ' + cls}>{state === 'idle' ? '' : c}</text><text x={x} y={468} className="t2">{t}</text></>
  const again = () => { setPick(null); layer.current?.closest('.flow')?.scrollIntoView({ block: 'nearest', behavior: still ? 'auto' : 'smooth' }); place(d, true); keep(method + '-models', { ran: true }) }

  return <>
    {old && <p className="note bad" role="alert">The page is newer than the server. Restart the server to get the list of rerankers.</p>}
    {err && <p className="note bad" role="alert">{err}</p>}
    <div className="row">{state === 'idle' ? <button className="solid" onClick={again}>Run the animation</button> : <><button className={state === 'done' ? 'solid' : ''} onClick={again}>Run it again</button>{state !== 'done' && <button className="solid" onClick={state === 'paused' ? go : pause}>{state === 'paused' ? 'Go on' : 'Stop'}</button>}</>}
      <label className="pick1 wide1">Model results from<select value={d.set} disabled={!d.sets.length} onChange={e => { setNote(''); setPick(null); load(OFF, e.target.value) }}>{!d.sets.length && <option value="">Nothing saved yet</option>}{d.sets.map(x => <option key={x.id} value={x.id}>{[x.source, ...[x.models.embed, x.models.rerank, x.models.answer].filter(Boolean).map(tail), x.made].filter(Boolean).join(', ')}</option>)}</select></label></div>
    <div className="row"><Save name={`${method}-models`} title={`${me} with model boxes`} state={state} replay={again} note={`${say(d.key)}${on.a ? ' + answers' : ''}. First ${top} passages.${Object.values(on).some(Boolean) ? ' Models: ' + [on.e && m.embed, on.t && m.rerank, on.r && d.rerank, on.a && m.answer].filter((x, i, all) => x && all.indexOf(x) === i).map(x => tail(x as string)).join(', ') + '.' : ''} ${total} questions, media-recap.`}
      rows={() => [['Question', 'Known answer', 'Result', 'Place of the right passage', 'Place with all boxes off', ...(on.a ? ['Model answer'] : [])], ...d.rows.map(r => { const b = binOf(r); return [r.question, r.answer, LOST[method].find(l => l[0] === b)?.[1] ?? { cut: `After the first ${top}`, ready: 'Would reach the model', right: 'Right', open: 'Not checked', wrong: 'Wrong' }[b as 'cut'], r.place, r.plain, ...(on.a ? [r.reply] : [])] })]} /></div>
    <div className="row" role="group" aria-label="Model boxes"><span>Model boxes:</span>{(['e', ...(method === 'bm25' ? [] : ['t']), 'r', 'a'] as (keyof On)[]).map(w => <button key={w} aria-pressed={on[w]} className={any(w) ? '' : 'none'} onClick={() => flip(w)}>{WHAT[w]}: {on[w] ? 'on' : any(w) ? 'off' : 'no results yet'}</button>)}{Object.values(on).some(Boolean) && <button className="link" onClick={() => { setNote(''); load(OFF, d.set) }}>All off</button>}</div>
    <div className="row"><label className="pick1">Reranker model<select value={d.rerank} disabled={!d.rerankers.some(x => x.ready)} onChange={e => choose(e.target.value)}>{!d.rerank && <option value="">No results yet</option>}{d.rerankers.map(x => <option key={x.name} value={x.name} disabled={!x.ready}>{tail(x.name)}{x.ready ? '' : ' (not run in this source)'}</option>)}</select></label>{method !== 'bm25' && on.t && d.rerank !== m.rerank && <span className="soft">“Model rates them” always uses {tail(m.rerank)}.</span>}</div>
    <p className="note" role="note"><b>The live models are disabled on this page.</b> Clicking a box reads saved results from a file, made earlier on Colab. Nothing is installed, no model is called, and it costs nothing.</p>
    <div className="row" role="group" aria-label="How many passages the model gets"><span>Passages given to the model:</span>{TOP.map(k => <button key={k} aria-pressed={top === k} disabled={on.a} onClick={() => setN(k)}>First {k}</button>)}{on.a && <span className="soft">The saved answers used the first 10.</span>}</div>
    {note && <p className="note" role="status">{note}{!d.sets.length || note.includes('Compare page') ? <> <a href="/compare#colab">Go there</a></> : null}</p>}
    {modelsOn && (d.key !== keyOf(method, on) || (model.current && on.r && model.current !== d.rerank && d.rerankers.some(x => x.ready && x.name === model.current)) ? <div className="paper versus" role="status"><b>Loading…</b></div> : <div className="paper versus" role="status"><b className={now === was || !sure ? 'mid1' : now > was ? 'ok1' : 'bad1'}>{now === was ? 'No difference' : `${sure ? '' : 'Slightly '}${sure ? (now > was ? 'Better' : 'Worse') : now > was ? 'better' : 'worse'}${sure ? '' : ', but it could be luck'}`}</b>
      <span>In the first {top}: <b>{now}</b> instead of <b>{was}</b> with all boxes off ({change(now - was)}). It gained {won} and lost {lost}.</span>{top < 100 && <span>In the first 100: <b>{found}</b> instead of <b>{foundWas}</b> ({change(found - foundWas)}).{found > foundWas && now <= was ? ' It finds more, but too far down. A reranker can move those up.' : ''}</span>}</div>)}
    <div className="tree flow wideflow" tabIndex={0} aria-label={`Animated diagram of ${me}`}><svg viewBox="0 0 1400 660" role="group" onClick={e => { const id = (e.target as SVGElement).dataset?.id; if (id) setPick(id) }}>
      <defs><marker id="tip" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L8 4L0 8z" fill="var(--soft)" /></marker></defs>
      {arrow('M150 62H186')}{arrow('M336 62H372', on.e)}{arrow('M262 88V146')}{arrow('M402 88V228Q402 272 386 272', on.e)}{arrow('M116 212Q184 212 228 180')}{arrow('M116 222Q128 226 134 248', on.e)}{arrow('M234 262H254', on.e)}
      {zone(178, 26, 336, 74, 'Contextual embedding')}{method !== 'bm25' && zone(430, 112, 286, 212, `${me} loop`, 625)}{zone(730, 172, 420, 92, 'Context assembly')}{zone(1166, 172, 118, 92, 'Answer completeness', 1240)}
      {box(20, 36, 130, 52, 'Documents', '2,600 files')}{box(188, 36, 148, 52, 'Chunking', '186,769 passages')}{sw('e', 374, 36, 130, 52, 'Embedding')}{box(20, 190, 96, 54, 'Question')}{box(230, 148, 124, 48, 'BM25', 'looks up words')}{sw('e', 136, 238, 98, 48, 'Embedding')}{sw('e', 256, 238, 128, 48, 'Vector DB')}<text x={185} y={304} textAnchor="middle" className="t2">same model as above</text><text x={320} y={304} textAnchor="middle" className="t2">semantic search</text>
      {method === 'bm25' && <>{arrow('M354 178Q400 178 442 210')}{arrow('M384 254Q414 254 442 226', on.e)}{arrow('M702 217H740')}{box(444, 190, 258, 54, on.e ? 'Merge the two lists' : 'One list', on.e ? 'by the place in each' : 'only BM25')}</>}
      {method === 'beam' && <>{arrow('M354 178Q400 178 442 210')}{arrow('M384 254Q414 254 442 226', on.e)}{arrow('M562 217H582')}{arrow('M625 190V166')}{arrow('M527 142H352Q332 142 332 146')}{arrow('M702 217H740')}
        {box(444, 190, 118, 54, 'Open, score', on.t ? 'by the model' : 'by a rule')}{box(584, 190, 118, 54, 'Keep best 4', 'drop the rest')}{box(529, 120, 116, 44, 'Follow 3 clues', 'from each')}{sw('t', 503, 272, 142, 44, 'Model rates them')}{arrow('M540 272L520 247', on.t)}</>}
      {method === 'mcts' && <>{arrow('M354 172Q400 172 428 172')}{arrow('M384 254Q410 254 428 234', on.e)}{arrow('M562 142H582')}{arrow('M643 164V190')}{arrow('M584 217H564')}{arrow('M503 190V166')}{arrow('M702 217H740')}
        {box(444, 120, 118, 44, '1 Select', 'a good branch')}{box(584, 120, 118, 44, '2 Expand', 'open a passage')}{box(584, 192, 118, 50, '3 Play', 'look one ahead')}{box(444, 192, 118, 50, '4 Update', 'scores above')}{sw('t', 503, 272, 142, 44, 'Model rates them')}{arrow('M610 272L630 245', on.t)}</>}
      {arrow('M68 244V338Q68 348 78 348H925Q935 348 935 338V247', on.r)}{arrow('M935 348H1215Q1225 348 1225 338V247', on.a)}<text x={300} y={342} className="t2">the question goes to the reranker and the model too</text>
      {arrow('M852 217H878')}{arrow('M990 217H1016')}{arrow('M1138 217H1178', on.a)}{arrow('M1270 217H1308', on.a)}
      {box(742, 190, 110, 54, method === 'bm25' ? 'Found' : 'Opened', `${d.budget} passages`)}{sw('r', 880, 190, 110, 54, 'Reranker')}{box(1018, 190, 120, 54, `First ${top}`, 'for the model')}{sw('a', 1180, 190, 90, 54, 'Model')}{sw('a', 1310, 190, 80, 54, 'Answer')}
      <path d="M30 400H520M590 400H910M980 400H1370" className="shelf" />
      <text x={30} y={391} className="b1 bad1">{method === 'bm25' ? 'Not in the first 100' : 'Never opened'}{num(LOST[method].reduce((t, l) => t + s(l[0]), 0))}</text><text x={590} y={391} className="b1 mid1">Found, but after the first {top}{num(s('cut'))}</text><text x={980} y={391} className="b1 ok1">{on.a ? 'Reached the model' : 'Would reach the model'}{num(s('ready') + s('right') + s('open') + s('wrong'))}</text>
      {LOST[method].map(([k, t], i) => <g key={k}>{pile(SLOT[method === 'mcts' && i ? 2 : i][0], t, s(k), 'bad1')}</g>)}{pile(600, 'Too far down', s('cut'), 'mid1')}{on.a ? <>{pile(990, 'Right', s('right'), 'ok1')}{pile(1185, 'Not checked', s('open'), '')}{pile(1292, 'Wrong', s('wrong'), 'bad1')}</> : pile(990, 'Ready to be answered', s('ready'), 'ok1')}
      <g ref={layer} className="dots" /></svg></div>
    <p className="soft" aria-live="polite">{state === 'idle' ? 'Press “Run the animation” to send the 370 questions through.' : state === 'paused' ? 'Stopped.' : (seen.moving ?? 0) > 0 ? `${seen.moving} questions on their way.` : `All ${total} questions have arrived.`} {state !== 'idle' && 'Click a dot to see what happened to it.'}</p>
    <p className="legend"><span><i className="sw" />Always used</span><span><i className="sw on" />Model box, on</span><span><i className="sw no" />Model box, off. Click it in the picture or use the buttons</span></p>
    <details className="why"><summary>Bi-encoder, Vector DB, and cross-encoder: which box is which?</summary><p><b>Embedding is the bi-encoder.</b> It turns the question and each of the 186,769 passages into vectors separately, so all passages can be embedded once.</p><p><b>Vector DB (semantic search)</b> stores those 186,769 passage vectors and finds the top 100 closest to the question vector by cosine similarity (stored locally as flat <code>.npy</code> vector files rather than a separate DB server).</p><p><b>Reranker is the cross-encoder.</b> It has two inputs, the question and one passage, reads them together and gives one score. It does that for each of the 100 passages.</p></details>

    {r0 && <div className="paper one"><button className="link" onClick={() => setPick(null)}>Close</button><h3>{r0.full || r0.question}</h3>{r0.full && <p className="soft">Searched with: {r0.question}</p>}<p><b>Known answer:</b> {r0.answer}</p>{r0.reply !== null && <p><b>Model’s answer:</b> {r0.reply} <span className={'chip ' + (r0.right ? 'top' : r0.right === false ? 'out' : 'deep')}>{r0.right ? 'Right' : r0.right === false ? 'Wrong' : 'Not checked'}</span>{r0.right && r0.every === false && <span className="soft"> It leaves out a figure or date that the grading point also names.</span>}</p>}
      <p><b>With this mix</b> the right passage is {r0.place === null ? 'not found' : `at place ${r0.place}`}. <b>With all boxes off</b> it is {r0.plain === null ? 'not found' : `at place ${r0.plain}`}.{r0.place === null && r0.cause === 'context' ? ` Cutting the file into passages lost ${r0.near!.join(', ')}.` : r0.place === null && r0.cause === 'wording' ? ` It doesn’t have the ${r0.missing!.length === 1 ? 'word' : 'words'} ${r0.missing!.join(', ')}.` : ''}</p>
      {method !== 'bm25' && r0.place !== null && !r0.trail?.length && <p className="soft">The path to this passage isn’t saved: it was marked as right after the search was made.</p>}
      {!!r0.trail?.length && <ol className="trail">{r0.trail.map((t, i) => <li key={i}>{i > 0 && <p className="soft">Followed the clue <b>“{r0.clues![i - 1]}”</b> to:</p>}<b>{t.file}</b>{i === r0.trail!.length - 1 && <> <span className={'chip ' + (r0.place !== null ? 'top' : 'out')}>{r0.place !== null ? 'Holds the answer' : 'Holds the answer, never opened'}</span></>}<br />{t.text}…</li>)}</ol>}{r0.place === null || r0.place > 10 ? <Helps key={r0.id} id={r0.id} /> : null}</div>}

    {method === 'bm25' && (() => {
      const otherRows = d.rows.filter(r => r.place === null && r.cause === 'wording')
      const contextRows = d.rows.filter(r => r.place === null && r.cause === 'context')
      const crowdedRows = d.rows.filter(r => r.place === null && r.cause === 'crowded')
      const cutRows = d.rows.filter(r => r.place !== null && r.place > top).sort((a, b) => a.place! - b.place!)
      const reachedRows = d.rows.filter(r => r.place !== null && r.place <= top)
      const rightRows = reachedRows.filter(r => r.right === true)
      const openRows = reachedRows.filter(r => r.right === null)
      const wrongRows = reachedRows.filter(r => r.right === false)
      return <>
        <section><h2>What causes “Other words”? ({otherRows.length})</h2>
          <p>The right passage <b>uses different wording or synonyms</b> than the search query — one or more query words never appear in the passage at all, so exact-word BM25 cannot match it. {on.e ? <>With <b>Embedding + Vector DB</b> on, semantic search rescued the synonym matches it could recognize, leaving <b>{otherRows.length}</b> still outside the top 100.</> : <>Turning <b>Embedding + Vector DB</b> on matches by meaning instead of exact words and cuts this group from <b>44</b> down to <b>35</b>.</>}</p>
          <ul className="fly">
            <li><b>Vocabulary gap:</b> legal and financial terms often appear as synonyms or abbreviations (e.g. <i>“landlord approval”</i> vs. <i>“lessor consent”</i>, or a conclusion inferred from facts rather than stated verbatim).</li>
            <li><b>Why Vector DB helps partially:</b> dense embeddings bridge common synonyms, but domain-specific legal phrasing or implicit conclusions still need query rewrites or multi-hop search.</li>
          </ul>
          {otherRows.length > 0 && <div className="scroll long"><table><thead><tr><th>Task</th><th>Search query</th><th>Missing words</th><th>Full question</th><th>Known answer</th></tr></thead>
            <tbody>{otherRows.map(r => <tr key={r.id}><td><code>{r.id}</code></td><td><button className="link" onClick={() => setPick(r.id)}>{r.question}</button></td><td><code>{(r.missing ?? []).join(', ')}</code></td><td>{r.full}</td><td><small>{r.answer}</small></td></tr>)}</tbody>
          </table></div>}
        </section>

        <section><h2>What causes “Context lost”? ({contextRows.length})</h2>
          <p>Every word of the query is in the right document, but <b>cutting the file into ~1,200-char passages with no overlap</b> split a query word into a neighboring chunk while the answer landed in the next chunk. {on.e ? <>With <b>Embedding + Vector DB</b> on, merging the two ranked lists pushes <code>C-038</code> past #100, bringing this group from <b>9</b> to <b>{contextRows.length}</b>.</> : <>With <b>BM25 only</b>, <b>{contextRows.length}</b> questions are missed this way (and turning <b>Embedding + Vector DB</b> on adds <code>C-038</code>, making <b>10</b>).</>}</p>
          <ul className="fly">
            <li><b>Zero-overlap chunking (<code>SIZE = 1,200</code> chars):</b> headings, defined terms, or section context at the top of a section stay in chunk <i>N</i> while the actual number or clause sits in chunk <i>N+1</i>.</li>
            <li><b>How to fix it:</b> add chunk overlap, prepend section/document headers to every chunk (contextual embedding), or expand to neighboring passages.</li>
          </ul>
          {contextRows.length > 0 && <div className="scroll"><table><thead><tr><th>Task</th><th>Search query</th><th>Word in neighbor chunk</th><th>Full question</th><th>Known answer</th></tr></thead>
            <tbody>{contextRows.map(r => <tr key={r.id}><td><code>{r.id}</code></td><td><button className="link" onClick={() => setPick(r.id)}>{r.question}</button></td><td><code>{(r.near ?? []).join(', ')}</code></td><td>{r.full}</td><td><small>{r.answer}</small></td></tr>)}</tbody>
          </table></div>}
        </section>

        <section><h2>What causes “Crowded out”? ({crowdedRows.length})</h2>
          <p>The right passage <b>contains every single query word</b> (so it is neither a vocabulary mismatch nor a chunk-boundary split), but <b>more than 100 other passages scored higher</b> and pushed it out of the top 100 before the reranker ever sees it. {on.e ? <>With <b>Embedding + Vector DB</b> on, semantic search rescued 3 of the 4 into the top 100, leaving only <b>{crowdedRows.length}</b>.</> : <>Turning <b>Embedding + Vector DB</b> on rescues 3 of these 4 into the top 100 (down to <b>1</b>).</>}</p>
          <ul className="fly">
            <li><b>High-frequency / generic terms</b> (e.g. <code>notice</code>, <code>covenant</code>, <code>reserve</code>, <code>royalty</code>) repeat across summaries, tables of contents, emails, and boilerplate in the 2,600 files.</li>
            <li><b>BM25 TF + length bias</b> scores shorter or repetitive passages (or title matches) higher than the denser answer passage — which is why <b>Hill climber</b> tunes <code>cap</code> (passages per file), <code>b</code> (length penalty), and <code>title</code> weight.</li>
          </ul>
          {crowdedRows.length > 0 && <div className="scroll"><table><thead><tr><th>Task</th><th>Search query</th><th>Full question</th><th>Known answer</th></tr></thead>
            <tbody>{crowdedRows.map(r => <tr key={r.id}><td><code>{r.id}</code></td><td><button className="link" onClick={() => setPick(r.id)}>{r.question}</button></td><td>{r.full}</td><td><small>{r.answer}</small></td></tr>)}</tbody>
          </table></div>}
        </section>

        <section><h2>What causes “Too far down”? ({cutRows.length})</h2>
          <p>The right passage <b>was found in the top 100</b>, but ranked between <b>#{top + 1}</b> and <b>#100</b> — so it was cut off before reaching the answering model (which only receives the first <b>{top}</b> passages). {on.r ? <>Even with the <b>Reranker</b> on, <b>{cutRows.length}</b> passages stayed below #{top}.</> : <>Turning the <b>Reranker</b> on reads each of the 100 passages with the question and promotes many of these into the first {top}.</>}</p>
          <ul className="fly">
            <li><b>Retrieval succeeded, ranking fell short:</b> the right passage is already in the candidate pool, so no new search is needed — only better ranking (reranker or higher `First N` cutoff).</li>
            <li><b>Why they sit at #{top + 1}–#100:</b> competing passages share more surface keywords or higher bi-encoder similarity without actually containing the specific answer number or clause.</li>
          </ul>
          {cutRows.length > 0 && <div className="scroll long"><table><thead><tr><th>Task</th><th>Rank</th><th>BM25 rank</th><th>Search query</th><th>Full question</th><th>Known answer</th></tr></thead>
            <tbody>{cutRows.map(r => <tr key={r.id}><td><code>{r.id}</code></td><td><b>#{r.place}</b></td><td>{r.plain ? `#${r.plain}` : '—'}</td><td><button className="link" onClick={() => setPick(r.id)}>{r.question}</button></td><td>{r.full}</td><td><small>{r.answer}</small></td></tr>)}</tbody>
          </table></div>}
        </section>

        {on.a ? <>
          <section><h2>Recall vs. reading precision vs. grading ({total} questions)</h2>
            <ul className="fly">
              <li><b>Actual recall problems ({otherRows.length + contextRows.length + crowdedRows.length + cutRows.length}):</b> <code>Not in the first 100</code> ({otherRows.length + contextRows.length + crowdedRows.length}) + <code>Too far down</code> ({cutRows.length}) — the right passage never reached the first {top} passages sent to the model.</li>
              <li><b>Model reading / precision failures ({wrongRows.length} “Wrong”):</b> <i>not a recall problem</i> — the right passage was in the first {top} and the answer was a checkable number or name, yet the model still pulled the wrong value or hedged.</li>
              <li><b>Grading limitation ({openRows.length} “Not checked”):</b> <i>neither a recall problem nor a model error</i> — the right passage reached the model and it wrote an answer, but the fast regex grader only checks exact numbers/dates/names; qualitative legal conclusions and “document missing” checks need an LLM judge or lawyer to score.</li>
            </ul>
          </section>

          <section><h2>Reached the model: “Right” ({rightRows.length})</h2>
            <p>The right passage landed in the <b>first {top}</b> passages sent to the answering model, and the model’s answer <b>matched the known number or entity</b> checked by the automated regex grader ({rightRows.filter(r => r.every === true).length} also included every supporting number/date in the grading rubric).</p>
            <ul className="fly">
              <li><b>End-to-end success:</b> both retrieval (top {top}) and reading comprehension (extracting the right answer from the {top} passages) succeeded.</li>
              <li><b>How it’s graded:</b> automated regex matching on objective facts (dollar amounts, dates, counts, named parties) against the answer key.</li>
            </ul>
            {rightRows.length > 0 && <div className="scroll long"><table><thead><tr><th>Task</th><th>Rank</th><th>Search query</th><th>Known answer</th><th>Model’s answer</th></tr></thead>
              <tbody>{rightRows.map(r => <tr key={r.id}><td><code>{r.id}</code></td><td>#{r.place}</td><td><button className="link" onClick={() => setPick(r.id)}>{r.question}</button></td><td><small>{r.answer}</small></td><td><small>{r.reply}</small></td></tr>)}</tbody>
            </table></div>}
          </section>

          <section><h2>Reached the model: “Not checked” ({openRows.length})</h2>
            <p>The right passage landed in the <b>first {top}</b> passages and the model wrote an answer, but <b>the automated regex grader did not score it</b> because the question asks for a qualitative or legal judgment rather than a single number, date, or name.</p>
            <ul className="fly">
              <li><b>No single deterministic target:</b> legal conclusions, risk summaries, and “absence of document” checks cannot be verified by a simple number/string regex match.</li>
              <li><b>Needs judge or lawyer review:</b> these {openRows.length} answers are present in the table below and require a rubric judge or human reviewer to mark right or wrong.</li>
            </ul>
            {openRows.length > 0 && <div className="scroll long"><table><thead><tr><th>Task</th><th>Rank</th><th>Search query</th><th>Known answer</th><th>Model’s answer</th></tr></thead>
              <tbody>{openRows.map(r => <tr key={r.id}><td><code>{r.id}</code></td><td>#{r.place}</td><td><button className="link" onClick={() => setPick(r.id)}>{r.question}</button></td><td><small>{r.answer}</small></td><td><small>{r.reply}</small></td></tr>)}</tbody>
            </table></div>}
          </section>

          <section><h2>Reached the model: “Wrong” ({wrongRows.length})</h2>
            <p>The right passage <b>was in the first {top} passages given to the model</b>, so retrieval succeeded — yet the answering model still produced the <b>wrong number, wrong entity, or said it could not find it</b>.</p>
            <ul className="fly">
              <li><b>Context-reading / synthesis failure:</b> with {top} passages in context, a smaller model (e.g. <code>{tail(m.answer) || 'Qwen3-8B'}</code>) can pick a number from a distracting passage, misread a table row, or hedge instead of committing.</li>
              <li><b>Fix is on the model side, not retrieval:</b> a stronger answering model, cleaner table formatting, or structured extraction tools (like the Excel SQL/Python tools) directly targets these {wrongRows.length} errors.</li>
            </ul>
            {wrongRows.length > 0 && <div className="scroll long"><table><thead><tr><th>Task</th><th>Rank</th><th>Search query</th><th>Known answer</th><th>Model’s answer</th></tr></thead>
              <tbody>{wrongRows.map(r => <tr key={r.id}><td><code>{r.id}</code></td><td>#{r.place}</td><td><button className="link" onClick={() => setPick(r.id)}>{r.question}</button></td><td><small>{r.answer}</small></td><td><small>{r.reply}</small></td></tr>)}</tbody>
            </table></div>}
          </section>
        </> : <section><h2>Would reach the model: “Ready to be answered” ({reachedRows.length})</h2>
          <p>These <b>{reachedRows.length}</b> questions have their right passage in the <b>first {top}</b> results. Turn on the <b>Model / Answer</b> box above to split them into <b>Right</b>, <b>Not checked</b>, and <b>Wrong</b>.</p>
        </section>}
      </>
    })()}

    <section><h2>Compare the mixes</h2><p>Every mix that is saved in this source. Click one to see it above. The verdict compares the first 10 with all boxes off.</p>
      <div className="scroll"><table><thead><tr><th>Mix</th><th>First 1</th><th>First 10</th><th>First 100</th><th>Won / lost</th><th>Verdict</th><th>Right answers</th><th>With every detail</th></tr></thead><tbody>{d.table.map(x => { const [, e, t, r] = x.key.split('|'); return <tr key={x.key} className={x.key === d.key ? 'here' : ''}><td><button className="link" onClick={() => { setNote(''); setPick(null); load({ e: e === '1', t: t === '1', r: r === '1', a: on.a && x.answers > 0 }, d.set) }}>{say(x.key)}</button></td><td>{x.first[1]}</td><td className={x.first[10] === best && d.table.length > 1 ? 'top' : ''}>{x.first[10]}</td><td>{x.first[100]}</td><td>{x.verdict ? `${x.won} / ${x.lost}` : ''}</td><td className={x.verdict === 'Better' ? 'top' : x.verdict === 'Worse' ? 'hit' : ''}>{x.verdict || 'All off'}</td><td>{x.judged ? `${x.right} of ${x.judged}` : 'not run'}</td><td>{x.every_of ? `${x.every} of ${x.every_of}` : ''}</td></tr> })}</tbody></table></div>
      <p className="soft">Of {total} questions. “Can’t tell” means it could be luck. “Right answers” checks only what the question asks for, in questions with a figure or a name to check. “With every detail” wants every figure and date of the grading point, which a finished report needs to pass it. With many mixes, the best one is partly luck too, so check it on new questions before you rely on it.</p>
      {d.table.length === 1 && <p className="note">Only the mix without models is there so far. <a href="/compare#colab">Fill the boxes with Colab</a>. The results are saved, so each model runs only once.</p>}</section>
    {d.sims && <Gap sims={d.sims} name={tail(m.embed)} />}
  </>
}

/** Does the right passage stand out? Similarities of a question with all passages (noise) next to those with the right passage. */
function Gap({ sims, name }: { sims: Sims; name: string }): ReactNode {
  const got = Object.values(sims.questions).filter(x => x[0] !== null) as number[][], mid = (v: number[]) => [...v].sort((a, b) => a - b)[Math.floor(v.length / 2)], z = (v: number) => (v - sims.mean) / Math.max(sims.sd, 1e-9), drowned = got.filter(x => x[0] < x[2]).length
  const right = sims.noise.map(() => 0); got.forEach(x => { right[Math.max(0, Math.min(119, Math.floor((x[0] + .2) * 100)))]++ })
  const last = (v: number[]) => v.reduce((l, x, i) => (x > 0 ? i : l), 0), lo = Math.max(0, Math.min(sims.noise.findIndex(x => x > 0), right.findIndex(x => x > 0)) - 2), hi = Math.min(119, Math.max(last(sims.noise), last(right)) + 2), w = 1000 / (hi - lo + 1), a = Math.max(...sims.noise), b = Math.max(...right), at = (i: number) => (i - lo) * w, X = (v: number) => ((v + .2) * 100 - lo) * w
  const ticks = Array.from({ length: 13 }, (_, i) => i / 10 - .2).filter(v => X(v) >= 0 && X(v) <= 1000)
  return <section><h2>Does the right passage stand out from the noise?</h2>
    <p>The similarity number alone says little: 0.8 can be a good match for one model and noise for another. What counts is how far the right passage stands above all the others. For <b>{name}</b>:</p>
    <div className="scroll"><svg viewBox="-10 0 1020 230" className="gap" role="img" aria-label="Similarity of all passages and of the right passages">{sims.noise.map((c, i) => c > 0 && <rect key={i} x={at(i) + 1} y={90 - 80 * c / a} width={Math.max(1, w - 2)} height={80 * c / a} className="g1"><title>{`Similarity ${(i / 100 - .2).toFixed(2)}: ${c.toLocaleString('en-US')} pairs`}</title></rect>)}{right.map((c, i) => c > 0 && <rect key={i} x={at(i) + 1} y={195 - 80 * c / b} width={Math.max(1, w - 2)} height={80 * c / b} className="g2"><title>{`Similarity ${(i / 100 - .2).toFixed(2)}: ${c} questions`}</title></rect>)}
      <path d="M0 90H1000M0 195H1000" className="shelf" />{ticks.map(v => <text key={v} x={X(v)} y={214} textAnchor="middle">{v.toFixed(1)}</text>)}</svg></div>
    <p className="legend"><span><i className="d h2" />Top: every passage, mostly noise</span><span><i className="d" />Bottom: the right passage of each question</span><span>Across: similarity</span></p>
    <ul className="fly"><li>Noise is around <b>{sims.mean.toFixed(2)}</b>, with a usual spread of {sims.sd.toFixed(3)}.</li><li>A typical right passage has <b>{mid(got.map(x => x[0])).toFixed(2)}</b>. That is {z(mid(got.map(x => x[0]))).toFixed(1)} spreads above the noise. The 100th passage is {z(mid(got.map(x => x[2]))).toFixed(1)} above it.</li><li>In <b>{drowned} of {got.length}</b> questions the right passage drowns: 100 others are more similar.</li></ul>
    <p className="soft">With 186,769 passages, some wrong ones are always close by chance. So use the order and a reranker, not a fixed limit such as “above 0.7”.</p></section>
}
