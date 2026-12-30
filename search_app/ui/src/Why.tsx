import { forks, type Move } from './tree'
import type { Method, Parts, Round, Run, Trip, Walk } from './types'

const plain = (f?: string) => (f ?? '…').replace(/\.\w+$/, '').replace(/[-_]+/g, ' ')
const n2 = (x: number) => x.toFixed(2)

export function Why({ run, method, step, move, pick }: { run: Run; method: Method; step: number; move?: Move; pick: (p: number) => void }) {
  const trip = run.methods[method], x = trip.log[step - 1]
  if (!x) return null
  return <details className="why" open><summary>The numbers behind this step</summary>{method === 'mcts' ? <WhyWalk run={run} trip={trip} step={step} move={move} pick={pick} /> : move?.kind === 'open' ? <WhyOne run={run} trip={trip} round={x as Round} at={move.at} pick={pick} /> : <WhyRound run={run} trip={trip} round={x as Round} one={method === 'greedy'} pick={pick} />}</details>
}

function made(p?: Parts) {
  if (!p) return 'not recorded in this older run'
  const rule = p.new === undefined ? `${n2(p.match)} match` : `0.6 × ${n2(p.match)} match${p.new ? ' + 0.2 new file' : ''}${p.links ? ` + ${n2(.2 * p.links)} links` : ''}${p.copy ? ' − 0.5 near copy' : ''}`
  return p.rating !== undefined ? `0.85 × ${n2(p.rating / 10)} model rating + 0.15 × ${n2(p.rule ?? 0)} rules` : rule
}

function WhyOne({ run, trip, round, at, pick }: { run: Run; trip: Trip; round: Round; at: number; pick: (p: number) => void }) {
  const [s, p] = round.tried[at], pid = p.at(-1)!, from = p.at(-2), sofar = round.tried.slice(0, at + 1).map(t => t[0]).sort((a, b) => b - a)
  return <><p>{from === undefined ? 'A direct match for the question.' : <>Came from <button className="link" onClick={() => pick(from)}>{plain(run.pages[from]?.file)}</button> by the clue “{trip.why[`${from}>${pid}`]}”.</>}</p>
    <p className="sum">Score = {made(trip.parts?.[p.join('/')])} = <b>{n2(s)}</b></p><p>Place {sofar.indexOf(s) + 1} of {at + 1} opened so far in this round. Nothing is kept or dropped until the whole round is open.</p></>
}

function WhyRound({ run, trip, round, one, pick }: { run: Run; trip: Trip; round: Round; one: boolean; pick: (p: number) => void }) {
  const kept = new Set((round.kept ?? []).map(p => p.join('/'))), rows = [...round.tried].sort((a, b) => b[0] - a[0]), low = Math.min(...rows.filter(([, p]) => kept.has(p.join('/'))).map(r => r[0]))
  return <><p>{one ? 'Greedy keeps only the top row.' : 'Beam search keeps up to 4 rows, and at most 2 from the same file.'} Everything else is dropped and never comes back on this pass.</p>
    <div className="scroll long"><table><thead><tr><th>Passage</th><th>Score</th><th>How it was made</th><th></th></tr></thead><tbody>{rows.map(([s, p]) => { const k = kept.has(p.join('/')), pid = p.at(-1)!
      return <tr key={p.join('/')}><td><button className="link" onClick={() => pick(pid)}>{plain(run.pages[pid]?.file)}</button></td><td><b>{n2(s)}</b></td><td>{made(trip.parts?.[p.join('/')])}</td><td className={k ? 'top' : ''}>{!round.kept ? '' : k ? 'Kept' : !one && s > low ? 'Dropped, file already kept twice' : 'Dropped'}</td></tr> })}</tbody></table></div></>
}

function WhyWalk({ run, trip, step, move, pick }: { run: Run; trip: Trip; step: number; move?: Move; pick: (p: number) => void }) {
  const w = trip.log[step - 1] as Walk, f = forks(trip, step), fresh = f.length < w.path.length, last = w.path.at(-1)
  if (last === undefined) return null
  const name = (p: number) => <button className="link" onClick={() => pick(p)}>{plain(run.pages[p]?.file)}</button>, look = w.look?.[0]
  const show = (k: Move['kind']) => !move || move.kind === k
  return <ol className={move ? 'single' : ''}>
    {(show('fork') || (move?.kind === 'expand' && !f.length)) && <li><b>Select.</b> {f.length === 0 ? 'The top of the tree still had room for a new starting passage, so there was nothing to choose between.' : 'At each fork, take the highest total of average result plus bonus.'}
      {f.filter((_, i) => !move || move.kind !== 'fork' || i === move.at).map(k => <div key={k.depth} className="scroll long"><table><thead><tr><th>{k.depth ? `Fork ${k.depth + 1}` : 'Starting passages'}</th><th>Average</th><th>Visits</th><th>Bonus</th><th>Total</th></tr></thead><tbody>{[...k.options].sort((a, b) => b.avg + b.bonus - a.avg - a.bonus).map(o => <tr key={o.id} className={o.chosen ? 'here' : ''}><td>{name(o.pid)}</td><td>{n2(o.avg)}</td><td>{o.visits}</td><td>{n2(o.bonus)}</td><td className={o.chosen ? 'top' : ''}>{n2(o.avg + o.bonus)}{o.chosen && ' chosen'}</td></tr>)}</tbody></table>
        {k.depth === 0 && <p className="soft">Bonus = 0.3 × √(ln({k.seen} walks so far + 1) ÷ visits). A branch visited rarely gets a bigger bonus.</p>}</div>)}</li>}
    {show('expand') && <li><b>Expand.</b> {fresh ? <>Add {name(last)}. Its score is <b>{w.value !== undefined ? n2(w.value) : '?'}</b> = {made(trip.parts?.[w.path.join('/')])}.</> : <>Nothing new could be added here, so the same passage counts again: {w.value !== undefined && n2(w.value)}.</>}</li>}
    {show('play') && <li><b>Play.</b> {w.played.length ? <>One random step further: {name(w.played[0])}, score <b>{look !== undefined ? n2(look) : '?'}</b> = {made(trip.parts?.[[...w.path, ...w.played].join('/')])}.</> : 'No step further was possible.'}</li>}
    {show('update') && <li><b>Update.</b> Result = 0.7 × {w.value !== undefined ? n2(w.value) : '?'} + 0.3 × {n2(look ?? w.value ?? 0)} = <b>{n2(w.result)}</b>. It is added to the average of {w.path.length === 1 ? 'this passage' : `all ${w.path.length} passages on this branch`}.</li>}
  </ol>
}
