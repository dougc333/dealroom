import { useEffect, useMemo, useState } from 'react'
import { api } from './api'

type Bit = { file: string; text: string }
type Row = { id: string; question: string; known: string; search: boolean; cause: string; note: string; place: number | null; reply: string | null; same_file: boolean; cap: boolean; beside: boolean; good: Bit; first: Bit }
type Data = { n: number; found: number; checked: number; rows: Row[]; fixed?: Row[]; cap: { won: number; lost: number; verdict: string; tried: Record<string, number> }; beside: number; models: { answer: string } }
type Kind = [string, string, string, string]
const SEARCH: Kind[] = [
  ['key', 'Not a real failure', 'The answer was in the first 10 passages, but in a passage the test didn’t count as right. Now it does.', 'Done, the test is corrected'],
  ['missing', 'Asks about something that isn’t there', '“No consent exists”, “the schedule leaves this out”. A passage rarely says that, so there is little to find.', 'Check against a list'],
  ['words', 'The files use other words', 'The question says “RIF”, the file says “terminations”. Matching words fails, and the embedding didn’t make the link either.', 'Add other words'],
  ['conclude', 'Needs a judgment or several facts', 'Two numbers to subtract, two contracts to compare, or a legal conclusion. One search finds one piece at best.', 'Search in steps'],
  ['alike', 'A look-alike came first', 'The right topic, but another year, country or table: the European trademark record instead of the American one.', 'Fewer per file, read the neighbors'],
  ['vague', 'The question is too vague', '“Mandatory fee” could be any fee in 2,600 files.', 'Ask full questions']]
const ANSWER: Kind[] = [
  ['title', 'Answered another part of the short title', 'For “London proposed rent uplift” the model gave the increase. The test wanted the new rent.', 'Ask full questions'],
  ['number', 'Took a wrong figure', 'The right passage was there, but the model picked a neighboring line, another period or another total.', 'A bigger model, or the Excel tools'],
  ['blind', 'Said it isn’t there', 'The passage has the answer, but the model didn’t see it.', 'A bigger model']]

export default function Failures() {
  const [d, setD] = useState<Data | null>(null), [err, setErr] = useState(''), [pick, setPick] = useState('key'), [open, setOpen] = useState<string | null>(null)
  useEffect(() => { api<Data>('/api/failures').then(setD).catch(e => setErr(e.message)) }, [])
  const count = useMemo(() => { const c: Record<string, number> = {}; d && [...d.rows, ...d.fixed ?? []].forEach(r => { c[r.cause] = (c[r.cause] ?? 0) + 1 }); return c }, [d])
  if (!d) return <p className={err ? 'note' : 'soft'}>{err ? <>{err} <a href="/compare#colab">Go there</a></> : 'Loading…'}</p>
  const miss = d.rows.filter(r => r.search), bad = d.rows.filter(r => !r.search), n = (k: string) => count[k] ?? 0, real = miss.length, fixed = d.fixed ?? [], before = d.found - fixed.length, list = pick === 'key' ? fixed : d.rows.filter(r => r.cause === pick), now = [...SEARCH, ...ANSWER].find(x => x[0] === pick)!, files = miss.filter(r => r.same_file).length
  const card = ([k, name, what]: Kind) => <button key={k} className="why1" aria-pressed={pick === k} onClick={() => { setPick(k); setOpen(null) }}><b>{n(k)}</b><span><strong>{name}</strong>{what}</span></button>
  return <>
    <div className="paper versus"><b className="ok1">{fixed.length} of the {fixed.length + real} search failures weren’t real</b><span>The answer was in the first 10, but the test didn’t count that passage. The test is corrected now, so BM25 + embedding + reranker finds the right passage for <b>{d.found}</b> of {d.n} questions, not {before}.</span><span>Really missed: <b>{real}</b>. Of those, {n('missing')} ask about something that isn’t in the files, so a better search alone won’t fix them.</span></div>
    <div className="stack3" role="img" aria-label={`Found ${before}, found but not counted before ${fixed.length}, really missed ${real}`}><i className="a" style={{ flex: before }}><b>{before}</b> found</i><i className="b" style={{ flex: fixed.length }}><b>{fixed.length}</b></i><i className="c" style={{ flex: real }}><b>{real}</b> missed</i></div>
    <p className="legend"><span><i className="d" />Right passage in the first 10</span><span><i className="d m" />Also right, counted since the correction</span><span><i className="d f" />Really missed</span></p>
    <section><h2>Why the search fails</h2><p>Click a cause to see every question behind it.</p><div className="whys">{SEARCH.map(card)}</div></section>
    <section><h2>Why the answer is wrong, although the passage was found</h2><p>{bad.length} of the {d.checked} answers that can be checked, written by {d.models.answer.split('/').at(-1)}.</p><div className="whys">{ANSWER.map(card)}</div></section>
    <section aria-live="polite"><h2>{now[1]}: {list.length}</h2><p>{now[2]} <b>Fix: {now[3].toLowerCase()}.</b></p>
      {list.map(r => <div key={r.id} className="paper chg"><button className="link" aria-expanded={open === r.id} onClick={() => setOpen(open === r.id ? null : r.id)}>{r.question}</button><p>{r.note}</p>
        {open === r.id && <dl className="case"><dt>Known answer</dt><dd>{r.known}</dd><dt>Passage the test counts as right, {r.place ? `at place ${r.place}` : 'not in the first 100'}</dt><dd><b>{r.good.file}</b><br />{r.good.text}</dd>{r.search && <><dt>What came first</dt><dd><b>{r.first.file}</b><br />{r.first.text}</dd></>}{r.reply && <><dt>The model answered</dt><dd>{r.reply}</dd></>}{(r.cap || r.beside) && <><dt>Would a simple fix help?</dt><dd>{[r.cap && 'Yes, with at most 2 passages per file it is in the first 10', r.beside && 'Yes, it is right next to a passage in the first 10'].filter(Boolean).join('. ')}.</dd></>}</dl>}</div>)}</section>
    <section><h2>The fixes, explained</h2><div className="fixes">
      <article><h3>1. Correct the test</h3><p><b>Problem:</b> the same fact can stand in many files, and the test only knows some of them.</p><p><b>Fix:</b> a model or a person looks at each case and adds the passages that also hold the answer.</p><p><b>Effect:</b> done. {fixed.length} more, without changing the search. The first 10 passages of every setup were checked, so none got an unfair push.</p></article>
      <article><h3>2. Ask full questions</h3><p><b>Problem:</b> the questions are only titles, such as “mandatory fee”.</p><p><b>Fix:</b> name the company, the document and what you want: “How much is the Broadcast Recovery Fee per month?”</p><p><b>Effect:</b> aims at {n('vague')} search failures and {n('title')} wrong answers. The Colab run with the answering models will show the second part.</p></article>
      <article><h3>3. At most 2 passages per file</h3><p><b>Problem:</b> one long file can take half of the 10 places.</p><p><b>Fix:</b> keep its best 2, so other files get a chance.</p><p><b>Effect:</b> measured. {d.cap.tried[2]} instead of {d.found}: it gains {d.cap.won} and loses {d.cap.lost}. {d.cap.verdict === 'Better' ? 'That is more than luck here, but test it in other rooms.' : 'That could still be luck, so test it in other rooms.'} At most 1 gives {d.cap.tried[1]}, at most 3 gives {d.cap.tried[3]}.</p></article>
      <article><h3>4. Read the neighbors</h3><p><b>Problem:</b> files are cut into pieces. The search finds one piece, and the figure is in the next one. In {files} misses, the right file was already in the first 10.</p><p><b>Fix:</b> also give the model the piece before and after each hit.</p><p><b>Effect:</b> measured. Up to {d.beside} more, for up to 3 times as much text.</p></article>
      <article><h3>5. Add other words</h3><p><b>Problem:</b> “RIF” against “terminations”, “MFN” against “Most-Favored Terms”.</p><p><b>Fix:</b> a small model writes 3 or 4 versions of the question in other words. Search with all of them. CRAG does this too, but only after it sees that the first results are poor.</p><p><b>Effect:</b> aims at {n('words')} failures. Not tested yet.</p></article>
      <article><h3>6. Search in steps</h3><p><b>Problem:</b> the answer needs two documents.</p><p><b>Fix:</b> an agent finds the first, sees what is missing, and searches again. Beam search and MCTS try to do this by following clues.</p><p><b>Effect:</b> aims at {n('conclude')} failures. Not tested yet with an agent.</p></article>
      <article><h3>7. Check against a list</h3><p><b>Problem:</b> you can’t find a document that doesn’t exist.</p><p><b>Fix:</b> make a list of what should be there, such as one consent per lease. Look for each item, and report the ones not found.</p><p><b>Effect:</b> aims at {n('missing')} failures, and missing papers are often what a red flag report is about. Not tested yet.</p></article></div></section>
    <p className="soft">Claude read each case on December 27, 2026 and chose the main cause. Some have more than one, and a lawyer might sort a few differently. Fixes 3 and 4 are measured on these same {d.n} questions, so expect a bit less on new ones.</p>
  </>
}
