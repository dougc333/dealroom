import { useState } from 'react'
import { KNOB, Run, pct, points } from './data'

const W = 1000, H = 400, L = 52, R = 14, T = 26, B = 44

/** The climb: every try is a dot, the line is the best score so far, the top line is the most any order could reach. */
export function Hill({ run, n, max }: { run: Run; n: number; max: number }) {
  const [over, setOver] = useState<number | null>(null), [near, setNear] = useState(false)
  const all = run.steps, low = near ? Math.min(...all.map(s => s.score)) - .008 : Math.floor((Math.min(...all.map(s => s.score)) - .02) * 20) / 20, high = near ? Math.max(...all.map(s => s.score)) + .015 : 1, count = Math.max(60, all.length)
  const x = (i: number) => L + (W - L - R) * i / (count - 1), y = (v: number) => T + (H - T - B) * (1 - (v - low) / (high - low))
  const seen = all.slice(0, n); let best = seen[0].score, line = `M${x(0)},${y(best)}`
  seen.forEach((s, i) => { if (i && s.kept) { line += `H${x(i)}V${y(s.score)}`; best = s.score } }); line += `H${x(n - 1)}`
  const gap = near ? .02 : .1, ticks = Array.from({ length: Math.round((high - low) / gap) + 1 }, (_, i) => (Math.ceil(low / gap) + i) * gap).filter(t => t <= high + .0001)
  const tip = over !== null && over < n ? all[over] : null
  const find = (e: React.PointerEvent<SVGSVGElement>) => { const b = e.currentTarget.getBoundingClientRect(), i = Math.round(((e.clientX - b.left) / b.width * W - L) / (W - L - R) * (count - 1)); setOver(i >= 0 && i < n ? i : null) }
  const text = (i: number) => { const s = all[i]; return s.knob ? `${KNOB[s.knob].name}: ${KNOB[s.knob].show(s.from!)} → ${KNOB[s.knob].show(s.to!)}` : 'The starting point' }
  return <figure className="hill">
    <div className="pick zoom" role="group" aria-label="Height of the chart"><button aria-pressed={!near} onClick={() => setNear(false)}>Up to the maximum</button><button aria-pressed={near} onClick={() => setNear(true)}>Zoom in on the climb</button></div>
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Climb score over ${n} tries: from ${pct(seen[0].score)} to ${pct(best)}. The most possible is ${pct(max)}.`} onPointerMove={find} onPointerDown={find} onPointerLeave={() => setOver(null)}>
      {ticks.map(t => <g key={t}><line className="grid" x1={L} x2={W - R} y1={y(t)} y2={y(t)} /><text className="axis" x={L - 8} y={y(t) + 5} textAnchor="end">{pct(t, 0)}</text></g>)}
      {Array.from({ length: Math.floor((count - 1) / 10) + 1 }, (_, i) => i * 10).map(i => <text key={i} className="axis" x={x(i)} y={H - B + 22} textAnchor="middle">{i}</text>)}
      <text className="axis" x={W - R} y={H - 4} textAnchor="end">settings tried</text>
      <path className="area" d={`${line}V${y(low)}H${x(0)}Z`} />
      {!near && <><line className="max" x1={L} x2={W - R} y1={y(max)} y2={y(max)} /><text className="label strong" x={L + 6} y={y(max) + 20}>Maximum {pct(max)}: a right passage first for every question that has one in reach</text></>}
      <line className="first" x1={L} x2={W - R} y1={y(seen[0].score)} y2={y(seen[0].score)} /><text className="label" x={W - R - 4} y={y(seen[0].score) + 18} textAnchor="end">Start {pct(seen[0].score)}</text>
      {seen.map((s, i) => !s.kept && <circle key={i} className={s.blocked ? 'no blocked' : 'no'} cx={x(i)} cy={y(s.score)} r={4} />)}
      <path className="best" d={line} />
      {seen.map((s, i) => s.kept && <circle key={i} className="yes" cx={x(i)} cy={y(s.score)} r={6} />)}
      <text className="label strong" x={Math.min(x(n - 1) + 10, W - R - 110)} y={y(best) - 12}>Now {pct(best)}</text>
      {tip && <line className="cross" x1={x(over!)} x2={x(over!)} y1={T} y2={H - B} />}
    </svg>
    {tip && <div className="tip" style={x(over!) > W * .6 ? { right: `${100 - x(over!) / W * 100 + 1}%` } : { left: `${x(over!) / W * 100 + 1}%` }}><strong>{text(over!)}</strong><br />Try {over}: {pct(tip.score)}, {over === 0 ? 'start' : tip.kept ? 'kept' : tip.blocked ? 'refused' : 'not kept'}</div>}
    <figcaption className="key"><span><i className="k yes" />Kept: the score went up</span><span><i className="k no" />Tried, not better</span>{run.guard && <span><i className="k no blocked" />Better, but refused by a guardrail</span>}</figcaption>
    <p className="last">{n > 1 ? <><strong>{text(n - 1)}</strong> gave {pct(all[n - 1].score)}. {all[n - 1].kept ? 'Better, so it stays.' : all[n - 1].blocked === 'room' ? 'Better overall, but one room got worse. Refused.' : all[n - 1].blocked === 'lost' ? 'Better overall, but it loses too many questions. Refused.' : 'Not better, so it goes back.'}</> : 'The climb starts here.'}</p>
  </figure>
}

/** The settings as rows of steps. Numbers show what a neighbouring step did to the score from where we stand. */
export function Knobs({ run, steps, settings, since, best, on, toggle, locked }: { run: Run | null; steps: Record<string, number[]>; settings: Record<string, number>; since: Run['steps']; best: number; on: string[]; toggle: (k: string) => void; locked: boolean }) {
  return <div className="knobs">{Object.values(KNOB).map(k => {
    const live = since.length && since[since.length - 1].knob === k.id
    return <div key={k.id} className={`knob${live ? ' live' : ''}`}>
      <label><input type="checkbox" checked={on.includes(k.id)} disabled={locked} onChange={() => toggle(k.id)} /><span><strong>{k.name}</strong>{k.miss && <em className="tag">from misses</em>}<small>{k.does}</small></span></label>
      <ol>{steps[k.id].map(v => {
        const tried = since.find(s => s.knob === k.id && s.to === v), here = settings[k.id] === v, first = run && run.start[k.id] === v && !here
        return <li key={v} className={here ? 'here' : tried ? 'tried' : first ? 'was' : ''}><b>{k.show(v)}</b><small>{here ? 'now' : tried ? points(tried.score - best) : first ? 'start' : '\u00a0'}</small></li>
      })}</ol>
    </div>
  })}</div>
}
