import type { Method, Round, Trip, Walk } from './types'

const EXPLORE = .3 // the same number as in search.py

export type Node = { id: string; path: number[]; pid: number; depth: number; kids: Node[]; visits: number; score: number | null; state: 'kept' | 'dropped' | 'tree' | 'look' | 'open'; now: boolean }

/** The small moves inside one step, for going through it one passage at a time. */
export type Move = { kind: 'open' | 'decide' | 'fork' | 'expand' | 'play' | 'update'; at: number }
export function moves(method: Method, trip: Trip, step: number): Move[] {
  const x = trip.log[step - 1]
  if (!x) return []
  if (method !== 'mcts') return [...(x as Round).tried.map((_, at) => ({ kind: 'open' as const, at })), { kind: 'decide', at: 0 }]
  const w = x as Walk
  return [...forks(trip, step).map((_, at) => ({ kind: 'fork' as const, at })), { kind: 'expand', at: 0 }, ...(w.played.length ? [{ kind: 'play' as const, at: 0 }] : []), { kind: 'update', at: 0 }]
}

/** The passage a small move is about. */
export function about(method: Method, trip: Trip, step: number, m?: Move): number | undefined {
  const x = trip.log[step - 1]
  if (!x || !m) return undefined
  if (method !== 'mcts') { const r = x as Round; return m.kind === 'open' ? r.tried[m.at][1].at(-1) : r.kept?.[0]?.at(-1) }
  const w = x as Walk; return m.kind === 'fork' ? w.path[m.at] : m.kind === 'play' ? w.played[0] : w.path.at(-1)
}

/** At every fork a walk passed: each branch's average, its bonus and which one won. Rebuilt from the walks before it. */
export function forks(trip: Trip, step: number) {
  const w = trip.log[step - 1] as Walk, before = build('mcts', trip, step - 1).nodes, out: { depth: number; seen: number; options: { id: string; pid: number; avg: number; visits: number; bonus: number; chosen: boolean }[] }[] = []
  for (let d = 0; d < w.path.length; d++) {
    const chosen = w.path.slice(0, d + 1).join('/')
    if (before.get(chosen)?.state !== 'tree') break // new here: this is the Expand move
    const parent = w.path.slice(0, d).join('/'), seen = d ? before.get(parent)!.visits : step - 1
    out.push({ depth: d, seen, options: [...before.values()].filter(x => x.depth === d + 1 && x.state === 'tree' && x.path.slice(0, d).join('/') === parent)
      .map(x => ({ id: x.id, pid: x.pid, avg: x.score!, visits: x.visits, bonus: EXPLORE * Math.sqrt(Math.log(seen + 1) / x.visits), chosen: x.id === chosen })) })
  }
  return out
}

/** Everything opened up to a step, as a tree. A node is a path, so one passage can show up on two branches.
 *  With `move`, the last step is only done up to that small move. */
export function build(method: Method, trip: Trip, upto: number, move?: Move) {
  const nodes = new Map<string, Node>(), roots: Node[] = []
  const add = (path: number[]) => {
    for (let i = 1; i <= path.length; i++) {
      const id = path.slice(0, i).join('/')
      if (nodes.has(id)) continue
      const n: Node = { id, path: path.slice(0, i), pid: path[i - 1], depth: i, kids: [], visits: 0, score: null, state: method === 'mcts' ? 'look' : 'dropped', now: false }
      nodes.set(id, n); (i > 1 ? nodes.get(path.slice(0, i - 1).join('/'))!.kids : roots).push(n)
    }
    return nodes.get(path.join('/'))!
  }
  trip.log.slice(0, upto).forEach((x, i) => {
    const now = i + 1 === upto, part = now ? move : undefined
    if (method === 'mcts') {
      const w = x as Walk
      if (!w.path.length) return
      if (part && part.kind !== 'update') {
        const to = part.kind === 'fork' ? part.at + 1 : w.path.length, n = add(w.path.slice(0, to))
        for (let j = 1; j <= to; j++) nodes.get(w.path.slice(0, j).join('/'))!.now = true
        if (part.kind !== 'fork' && !n.visits) { n.state = 'tree'; n.score = w.value ?? null }
        if (part.kind === 'play') { const p = add([...w.path, ...w.played]); p.now = true; p.score = w.look?.[0] ?? null }
        return
      }
      add(w.path)
      for (let j = 1; j <= w.path.length; j++) {
        const a = nodes.get(w.path.slice(0, j).join('/'))!
        a.score = ((a.score ?? 0) * a.visits + w.result) / (a.visits + 1); a.visits++; a.state = 'tree'; a.now ||= now
      }
      if (w.played.length) add([...w.path, ...w.played]).now ||= now
    } else {
      if (part?.kind === 'open') { (x as Round).tried.slice(0, part.at + 1).forEach(([s, p], k) => { const n = add(p); n.score = s; n.state = 'open'; n.now = k === part.at }); return }
      const r = x as Round, keep = new Set((r.kept ?? []).map(p => p.join('/')))
      r.tried.forEach(([s, p]) => { const n = add(p); n.score = s; n.now = now; n.state = keep.has(n.id) || !r.kept ? 'kept' : 'dropped' })
    }
  })
  return { nodes, roots }
}
