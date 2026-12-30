import { useCallback, useEffect, useRef, useState } from 'react'

export type Dot<R, B extends string> = { row: R; x: number; y: number; way: [number, number][]; bin: B; wait: number; there: boolean }

/** Moves the dots. It only works while something moves: it stops when all have arrived, on pause, and when you switch to another tab. */
export function useDots<R extends { id: string }, B extends string>(color: Record<B, string>, turn: number) {
  const dots = useRef(new Map<string, Dot<R, B>>()), layer = useRef<SVGGElement>(null), frame = useRef(0)
  const [seen, setSeen] = useState<Partial<Record<B | 'moving', number>>>({}), [state, setState] = useState<'idle' | 'on' | 'paused' | 'done'>('idle')
  const halt = useCallback(() => { cancelAnimationFrame(frame.current); frame.current = 0 }, [])
  const count = useCallback(() => { const s: Partial<Record<string, number>> = { moving: 0 }; dots.current.forEach(o => { const k = o.there ? o.bin : 'moving'; s[k] = (s[k] ?? 0) + 1 }); setSeen(p => JSON.stringify(p) === JSON.stringify(s) ? p : s as typeof p) }, [])
  const go = useCallback(() => {
    halt(); setState('on'); let last = performance.now(), told = 0
    const step1 = (now: number) => {
      const dt = Math.min(60, now - last), g = layer.current, all = [...dots.current.values()]; last = now; let moving = false; if (!g) { frame.current = 0; return }
      while (g.childNodes.length > all.length) g.lastChild!.remove()
      while (g.childNodes.length < all.length) { const c = document.createElementNS('http://www.w3.org/2000/svg', 'circle'); c.setAttribute('r', '4.2'); g.append(c) }
      all.forEach((o, i) => {
        if (o.wait > 0) o.wait -= dt; else { let step = dt * .42; while (step > 0 && o.way.length) { const [tx, ty] = o.way[0], dx = tx - o.x, dy = ty - o.y, far = Math.hypot(dx, dy); if (far <= step) { o.x = tx; o.y = ty; o.way.shift(); step -= far } else { o.x += dx / far * step; o.y += dy / far * step; step = 0 } } o.there = !o.way.length }
        moving ||= !o.there; const c = g.childNodes[i] as SVGCircleElement; c.setAttribute('cx', o.x.toFixed(1)); c.setAttribute('cy', o.y.toFixed(1)); c.style.fill = o.there || o.y > turn ? color[o.bin] : 'var(--ink)'; c.style.opacity = o.wait > 0 ? '0' : '1'; c.dataset.id = o.row.id
      })
      if (now - told > 160 || !moving) { told = now; count() }
      if (moving) frame.current = requestAnimationFrame(step1); else { frame.current = 0; setState('done') }
    }
    frame.current = requestAnimationFrame(step1)
  }, [color, turn, halt, count])
  const pause = useCallback(() => { if (frame.current) { halt(); setState('paused') } }, [halt])
  const clear = useCallback(() => { halt(); dots.current.clear(); layer.current?.replaceChildren(); setSeen({}); setState('idle') }, [halt])
  useEffect(() => { const f = () => { if (document.hidden) pause() }; document.addEventListener('visibilitychange', f); return () => { document.removeEventListener('visibilitychange', f); halt() } }, [pause, halt])
  return { dots, layer, seen, state, go, pause, clear }
}
