import { useCallback, useEffect, useRef, useState } from 'react'
import { Hill, Knobs } from './Hill'
import { Key, Pair, Questions, Rooms } from './Rooms'
import { Info, KNOBS, Past, Run, at, call, num, pct, points } from './data'

const PAGES = [['climb', 'Climb'], ['questions', 'Questions'], ['past', 'Past climbs']] as const
type Page = typeof PAGES[number][0]
const page0 = () => (PAGES.find(p => '#' + p[0] === location.hash)?.[0] ?? 'climb') as Page

export function App() {
  const [info, setInfo] = useState<Info | null>(null), [run, setRun] = useState<Run | null>(null), [past, setPast] = useState<Past[]>([]), [error, setError] = useState(''), [lost, setLost] = useState('')
  const [page, setPage] = useState<Page>(page0), [on, setOn] = useState<string[]>(KNOBS.map(k => k.id)), [from, setFrom] = useState('now'), [slow, setSlow] = useState(false), [guard, setGuard] = useState(true), [step, setStep] = useState<number | null>(null), [room, setRoom] = useState('media-recap')
  const have = useRef<Run | null>(null)

  const load = useCallback(async () => {
    try {
      const r = await call<Run>(`/api/run?id=${have.current?.id ?? ''}&since=${have.current?.steps.length ?? 0}`)
      if (have.current?.id === r.id && r.since === have.current.steps.length) r.steps = r.steps.length ? [...have.current.steps, ...r.steps] : have.current.steps
      have.current = r; setRun(r); setLost(''); return r.busy
    } catch (e) { setLost((e as Error).message); return '' }
  }, [])
  useEffect(() => { call<Info>('/api/info').then(setInfo).catch(e => setLost(e.message)); const f = () => setPage(page0()); addEventListener('hashchange', f); return () => removeEventListener('hashchange', f) }, [])
  useEffect(() => { let on = true, t = 0; const go = async () => { const busy = await load(); if (on) t = window.setTimeout(go, busy ? 300 : 1500) }; go(); return () => { on = false; clearTimeout(t) } }, [load])
  useEffect(() => { call<Past[]>('/api/runs').then(setPast).catch(() => {}) }, [run?.state, run?.id, run?.test?.at])
  const act = (path: string, body: unknown = {}) => { setError(''); return call(path, body).then(() => { setStep(null); return load() }).catch(e => setError(e.message)) }

  if (!info || !run) return <main><h1>Hill climber</h1><p>{lost || 'Loading the questions…'}</p></main>
  const any = run.steps.length > 0, n = step === null ? run.steps.length : Math.min(step, run.steps.length), s = any ? at(run, n) : null, busy = run.busy, first = run.steps[0]
  const pairs: Record<string, Pair> = {}
  info.rooms.filter(r => r.group === 'dev').forEach((r, i) => { pairs[r.room] = s ? { before: first.places![i], after: s.places[i] } : null })
  info.rooms.filter(r => r.group === 'test').forEach((r, i) => { pairs[r.room] = run.test ? { before: run.test.now.places[i], after: run.test.best.places[i] } : null })
  const size = (g: string) => info.rooms.filter(r => r.group === g).reduce((a, r) => a + r.questions.length, 0)

  return <main>
    <h1>Hill climber</h1>
    <p>Change one search setting, ask all dev questions again, and keep the change only if the score goes up. Stop when no single change helps. It uses no model and costs nothing.</p>
    <nav aria-label="Pages">{PAGES.map(([id, name]) => <a key={id} href={'#' + id} aria-current={page === id ? 'page' : undefined}>{name}</a>)}</nav>
    <div aria-live="polite">{(error || lost || run.problem) && <p className="bad">{error || lost || run.problem}</p>}</div>

    {page === 'climb' && <>
      <div className="row controls">
        {busy === 'climb' ? <button className="stop" onClick={() => act('/api/stop')}>Stop</button> : <button className="solid" disabled={!!busy || !on.length} onClick={() => act('/api/start', { from, guard, knobs: on, pause: slow ? 1.5 : .3 })}>Start climbing</button>}
        <div className="pick" role="group" aria-label="Starting point">{[['now', 'From today’s settings'], ['random', 'From a random spot']].map(([id, name]) => <button key={id} aria-pressed={from === id} disabled={!!busy} onClick={() => setFrom(id)}>{name}</button>)}</div>
        <label><input type="checkbox" checked={slow} disabled={!!busy} onChange={e => setSlow(e.target.checked)} />Slowly</label>
        <label><input type="checkbox" checked={guard} disabled={!!busy} onChange={e => setGuard(e.target.checked)} />Guardrails</label>
        <span className="soft">{busy === 'climb' ? `Climbing, ${run.steps.length} tried` : run.state === 'done' ? 'At the top: no single change helps' : run.state === 'stopped' ? 'Stopped before the top' : ''}</span>
      </div>
      {!s ? <div className="card"><p>{busy ? 'Loading the search data…' : 'No climb yet. Press “Start climbing”. It takes about a minute.'}</p></div> : <>
        <dl className="tiles">
          <div><dt>Climb score</dt><dd>{pct(s.best.score)}</dd><small>{points(s.best.score - first.score)} points since the start</small></div>
          <div><dt>Right passage in the first 10</dt><dd>{pct(s.best.top10)}</dd><small>{pct(first.top10)} at the start</small></div>
          <div><dt>Right passage in the first 20</dt><dd>{pct(s.best.top20)}</dd><small>{pct(first.top20)} at the start</small></div>
          <div><dt>Maximum</dt><dd>{pct(info.max.dev)}</dd><small>{points(info.max.dev - s.best.score)} points above us</small></div>
        </dl>
        <Hill run={run} n={n} max={info.max.dev} />
        <label className="scrub">Go through the climb <input type="range" min={1} max={run.steps.length} value={n} onChange={e => setStep(+e.target.value === run.steps.length ? null : +e.target.value)} /><span>try {n - 1} of {run.steps.length - 1}</span></label>
        <details><summary>What the score and the maximum mean</summary>
          <p>The climb score is the average of three shares: right passage in the first 5, the first 10 and the first 20 results. Every room counts the same. A change must add more than {pct(info.gain)} to be kept.</p>
          <p>With guardrails, a change is refused if a room drops by more than {pct(info.drop)}, or if it loses more than one question for every two it wins. Both look at the first 10 results.</p>
          {run.ruler !== null && <p>Harness check before this climb: with the right passages pushed to the top, the same code gives {pct(run.ruler)}. The maximum is {pct(info.max.dev)}, so nothing gets lost on the way.</p>}
          <p>The maximum is the share of questions with a right passage among about 3,000 that share words with the question. Settings only change the order of those, so nothing here can beat it. No fixed settings will reach it either: what helps one question hurts another.</p>
          <p>If every question could use the best of the {num(n)} settings tried so far, {pct(s.now.any10)} would have a right passage in the first 10. That is what changing these settings can give at most, as far as we have seen.</p>
        </details>
      </>}
      <h2>What we adjust</h2>
      <p>Each row is one setting of the search. The filled step is where we stand. A number under a step is what it did to the score, in points, when we tried it from here. Untick a setting to leave it alone in the next climb. The rows marked “from misses” were added after reading 60 questions the search got wrong.</p>
      <Knobs run={s ? run : null} steps={info.steps} settings={s ? s.settings : info.now} since={s ? s.since : []} best={s ? s.best.score : 0} on={on} toggle={k => setOn(on.includes(k) ? on.filter(x => x !== k) : [...on, k])} locked={!!busy} />
      <h2>Dev rooms: the climb looks at these</h2>
      <p>{num(size('dev'))} questions with known answers from five data rooms. One square is one question. The percentages say how often a right passage is in the first 10.</p>
      <Key info={info} pairs={pairs} group="dev" /><Rooms info={info} group="dev" pairs={pairs} open={r => { setRoom(r); location.hash = 'questions' }} />
      <h2>Test rooms: the climb never sees these</h2>
      <p>{num(size('test'))} questions from five other rooms. They show if the new settings work in general, or only on the rooms they were made for. Choose settings by the dev rooms only. If you pick a climb because its test result is better, the test is no longer fair.</p>
      <div className="row"><button className={run.state === 'done' && !run.test ? 'solid' : ''} disabled={!!busy || !run.best || !!run.test} onClick={() => act('/api/test')}>{busy === 'test' ? 'Scoring…' : 'Score the test rooms'}</button>
        <span className="soft">{run.test ? `Scored. Today’s settings: ${pct(run.test.now.top10)} in the first 10. After the climb: ${pct(run.test.best.top10)}. Maximum: ${pct(info.max.test)}.` : run.best ? 'Compares today’s settings with the ones this climb found.' : 'Finish a climb first.'}</span></div>
      {run.test && <dl className="tiles"><div><dt>First 10, test rooms</dt><dd>{pct(run.test.best.top10)}</dd><small>{points(run.test.best.top10 - run.test.now.top10)} points against today’s settings</small></div><div><dt>First 20, test rooms</dt><dd>{pct(run.test.best.top20)}</dd><small>{points(run.test.best.top20 - run.test.now.top20)} points against today’s settings</small></div></dl>}
      <Key info={info} pairs={pairs} group="test" /><Rooms info={info} group="test" pairs={pairs} open={r => { setRoom(r); location.hash = 'questions' }} />
      <p className="soft">The gaming room is in neither group. It was used once, as the final test. The result is in climber/README.md.</p>
    </>}
    {page === 'questions' && <><h2>Questions</h2><Questions info={info} pairs={pairs} room={room} pick={setRoom} /></>}
    {page === 'past' && <><h2>Past climbs</h2>{!past.length ? <p>None yet.</p> : <div className="wide"><table><thead><tr><th>When</th><th>Start</th><th>Settings used</th><th>Guardrails</th><th>Tried</th><th>Dev score</th><th>Test, first 10</th><th></th></tr></thead><tbody>{past.map(r => <tr key={r.id}>
      <td>{r.id.replace(/(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d).*/, '$1-$2-$3 $4:$5')}</td><td>{r.from === 'now' ? 'today’s settings' : 'random spot'}</td><td>{r.knobs}</td><td>{r.guard ? 'on' : 'off'}</td><td>{r.tried}{r.state === 'stopped' && ', stopped'}</td><td>{pct(r.first)} → <strong>{pct(r.score)}</strong></td><td>{r.test ? <>{pct(r.test.now.top10)} → <strong>{pct(r.test.best.top10)}</strong></> : 'not scored'}</td>
      <td><button className="plain" disabled={!!busy} onClick={() => act('/api/open', { id: r.id }).then(() => { location.hash = 'climb' })}>Open</button></td></tr>)}</tbody></table></div>}</>}
  </main>
}
