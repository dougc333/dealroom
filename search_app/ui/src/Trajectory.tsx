import { useEffect, useMemo, useRef } from 'react'
import { about, build, moves, type Move, type Node } from './tree'
import type { Method, Round, Run, Walk } from './types'
import { NAME } from './types'
import { Save } from './Save'

const H = 30, W = 268
const plain = (f: string) => f.replace(/\.\w+$/, '').replace(/[-_]+/g, ' ')
const cut = (s: string, n: number) => (s.length > n ? s.slice(0, n - 1).trimEnd() + '…' : s)

type Props = { run: Run; method: Method; step: number; sub: number; fine: boolean; setFine: (b: boolean) => void; go: (by: number) => void; setStep: (n: number) => void; playing: boolean; setPlaying: (b: boolean) => void; picked: number | null; pick: (p: number) => void }

export function Trajectory({ run, method, step, sub, fine, setFine, go, setStep, playing, setPlaying, picked, pick }: Props) {
  const trip = run.methods[method], total = trip.log.length, box = useRef<HTMLDivElement>(null)
  const { rows, count, depth } = useMemo(() => { // places come from the whole run, so nothing jumps between steps
    const all = build(method, trip, total), rows = new Map<string, number>(); let y = 0
    const place = (n: Node) => { rows.set(n.id, y); if (n.kids.length) n.kids.forEach(place); else y++ }
    all.roots.forEach(place)
    return { rows, count: y, depth: Math.max(1, ...[...all.nodes.values()].map(n => n.depth)) }
  }, [method, run.id, total])
  const small = useMemo(() => (fine ? moves(method, trip, step) : []), [fine, method, run.id, trip, total, step]), move: Move | undefined = small[Math.min(sub, small.length - 1)]
  const cur = useMemo(() => build(method, trip, step, move), [method, run.id, trip, total, step, move])
  const X = (n: Node) => 18 + (n.depth - 1) * W, Y = (n: Node) => 20 + (rows.get(n.id) ?? 0) * H
  const nodes = [...cur.nodes.values()]

  useEffect(() => {
    const el = box.current, now = nodes.filter(n => n.now); if (!el || !now.length) return
    const top = Math.min(...now.map(Y)), right = Math.max(...now.map(X)) + W
    if (top < el.scrollTop || top > el.scrollTop + el.clientHeight - 60) el.scrollTop = top - 60
    const left = Math.min(...now.map(X)) - 18
    if (right > el.scrollLeft + el.clientWidth || left < el.scrollLeft) el.scrollLeft = Math.max(0, right - el.clientWidth)
    const p = about(method, trip, step, move); if (fine && p !== undefined) pick(p)
  }, [step, sub, fine, method, run.id])

  if (!total) return <p className="empty">{trip.error || (trip.state === 'searching' ? 'Reading the first passages…' : 'Nothing was opened.')}</p>
  const seen = new Set(nodes.map(n => n.pid)), found = run.facts.filter(f => [...seen].some(p => run.pages[p]?.facts.includes(f)))
  return <>
    <div className="say" aria-live="polite">{move ? <MoveText run={run} method={method} step={step} move={move} n={small.length - 1} /> : method === 'mcts' ? <WalkText run={run} walk={trip.log[step - 1] as Walk} fresh={(cur.nodes.get((trip.log[step - 1] as Walk).path.join('/'))?.visits ?? 1) === 1} /> : <RoundText round={trip.log[step - 1] as Round} one={method === 'greedy'} />}
      <div className="soft">{seen.size} of {run.budget} passages opened{found.length > 0 && <>. <b className="hit">Facts found: {found.join(', ')}</b></>}</div></div>
    <div className="row">
      <button onClick={() => { setPlaying(false); go(-1) }} disabled={step < 2 && (!fine || sub < 1)}>Back</button>
      <button onClick={() => { setPlaying(false); go(1) }} disabled={step >= total && (!fine || sub >= small.length - 1)}>Next</button>
      <button className="solid" onClick={() => { setPlaying(!playing) }}>{playing ? 'Pause' : 'Play'}</button>
      <input type="range" min={1} max={total} value={step} aria-label="Step" onChange={e => { setPlaying(false); setStep(+e.target.value) }} />
      <span className="num">{method === 'mcts' ? 'Walk' : 'Round'} {step} of {total}{move && `, move ${Math.min(sub, small.length - 1) + 1} of ${small.length}`}</span>
    </div>
    <div className="row"><Save name={`search-${method}`} title={`${NAME[method]}: ${run.question}`} state={playing ? 'on' : 'done'} replay={() => { setStep(1); setPlaying(true) }} note={`${method === 'mcts' ? 'Walk' : 'Round'} ${step} of ${total}. ${seen.size} of ${run.budget} passages opened.`}
      rows={() => [['Opened as number', 'File', 'Folder', 'Facts found', 'Text'], ...trip.opened.filter(p => seen.has(p)).map((p, i) => [i + 1, run.pages[p]?.file, run.pages[p]?.folder, run.pages[p]?.facts.join('; '), run.pages[p]?.text])]} /></div>
    <label className="check"><input type="checkbox" checked={fine} onChange={e => { setPlaying(false); setFine(e.target.checked) }} />Go one passage at a time</label>
    <div className="tree" ref={box} tabIndex={0} aria-label="Tree of opened passages">
      <svg width={depth * W + 10} height={count * H + 14}>
        {nodes.filter(n => n.depth > 1).map(n => { const a = cur.nodes.get(n.path.slice(0, -1).join('/'))!; return <path key={'l' + n.id} d={`M${X(a) + 236} ${Y(a)}H${X(n) - 18}V${Y(n)}H${X(n) - 12}`} className="line" /> })}
        {nodes.map(n => {
          const pg = run.pages[n.pid], hit = !!pg?.facts.length, hollow = n.state === 'dropped' || n.state === 'look'
          const r = n.state === 'look' ? 4 : n.state === 'tree' ? Math.min(11, 4 + 2 * Math.sqrt(n.visits)) : 6
          return <g key={n.id} className={`node ${n.state} ${n.now ? 'now' : ''} ${hit ? 'fact' : ''}`} role="button" tabIndex={0} aria-label={pg?.file} onClick={() => pick(n.pid)} onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(n.pid) } }}>
            <title>{pg?.file}{n.score !== null ? `, score ${n.score.toFixed(2)}` : ''}</title>
            <rect x={X(n) - 12} y={Y(n) - 14} width={W - 22} height={28} rx={3} className={picked === n.pid ? 'on' : ''} />
            <circle cx={X(n)} cy={Y(n)} r={r} className={hollow ? 'hollow' : ''} />
            <text x={X(n) + 15} y={Y(n) + 4.5}>{cut(plain(pg?.file ?? '…'), 25)}</text>
            {n.score !== null && <text x={X(n) + 232} y={Y(n) + 4.5} textAnchor="end" className="score">{n.score.toFixed(2)}</text>}
          </g>
        })}
      </svg>
    </div>
    <div className="legend">{method === 'mcts' ? <><span><i className="d" />In the tree; bigger means visited more</span><span><i className="d h" />Quick look ahead</span></> : <>{fine && <span><i className="d o" />Opened, not decided yet</span>}<span><i className="d" />Kept</span><span><i className="d h" />Dropped for good</span></>}{run.facts.length > 0 && <span><i className="d f" />Holds a fact from the answer key, marked afterwards</span>}</div>
  </>
}

function MoveText({ run, method, step, move, n }: { run: Run; method: Method; step: number; move: Move; n: number }) {
  const trip = run.methods[method], p = about(method, trip, step, move), file = p === undefined ? '' : `“${cut(plain(run.pages[p]?.file ?? '…'), 60)}”`
  if (move.kind === 'open') { const r = trip.log[step - 1] as Round, path = r.tried[move.at][1]; return <><b>Open {move.at + 1} of {n}.</b> Layer {path.length}: {file}.</> }
  if (move.kind === 'decide') { const r = trip.log[step - 1] as Round; return r.kept ? <><b>Decide.</b> The layer is complete. Keep the best {r.kept.length}, drop the other {n - r.kept.length}.</> : <><b>Stop.</b> The budget ran out before the layer was complete.</> }
  if (move.kind === 'fork') return <><b>Select.</b> Layer {move.at + 1}: go to {file}, the highest total here.</>
  if (move.kind === 'expand') return <><b>Expand.</b> Now at {file}.</>
  if (move.kind === 'play') return <><b>Play.</b> A quick random look at {file}.</>
  return <><b>Update.</b> Pass the result back up the branch.</>
}

function RoundText({ round, one }: { round: Round; one: boolean }) {
  const n = round.tried.length, k = round.kept?.length ?? 0
  return <><b>{round.level === 0 ? 'Start.' : 'Follow the leads.'}</b> {round.level === 0 ? `Opened ${n} starting passages.` : `The kept ${one ? 'passage' : 'passages'} led to ${n} more.`} {round.kept ? `Kept the best ${k} and dropped ${n - k} for good.` : 'The budget ran out here.'}</>
}

function WalkText({ run, walk, fresh }: { run: Run; walk: Walk; fresh: boolean }) {
  const name = (p: number) => `“${cut(plain(run.pages[p]?.file ?? '…'), 56)}”`, last = walk.path.at(-1), from = walk.path.at(-2)
  if (last === undefined) return <>Nothing left to add.</>
  const why = from !== undefined ? run.methods.mcts.why[`${from}>${last}`] : ''
  return <>{!fresh ? <><b>Select:</b> back to {name(last)}. </> : from !== undefined ? <><b>Select:</b> down to {name(from)}. <b>Expand:</b> {why ? `“${why}” leads to ` : 'add '}{name(last)}. </> : <><b>Expand:</b> new starting passage {name(last)}. </>}
    {walk.played.length > 0 && <><b>Play:</b> a quick look ahead at {name(walk.played[0])}. </>}<b>Update:</b> result {walk.result.toFixed(2)}, passed up the branch.</>
}
