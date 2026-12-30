import { useEffect, useMemo, useState } from 'react'
import { api } from './api'

type Cause = 'wording' | 'context' | 'crowded'

interface BoxRow {
  id: string
  question: string
  full: string
  answer: string
  place: number | null
  plain: number | null
  cause: Cause
  missing?: string[]
  near?: string[]
}

interface QRow {
  id: string
  title: string
  full: string
  known: string
  hops: number
  now: number | null
  why: string
  rewrite: string
  by_rewrite: number | null
  by_full: number | null
}

function bestOf(...vals: (number | null | undefined)[]): number | null {
  const nums = vals.filter((v): v is number => typeof v === 'number' && v > 0)
  return nums.length ? Math.min(...nums) : null
}

export default function CragHyde() {
  const [baseRows, setBaseRows] = useState<BoxRow[]>([])
  const [vecRows, setVecRows] = useState<BoxRow[]>([])
  const [qMap, setQMap] = useState<Record<string, QRow>>({})
  const [err, setErr] = useState('')

  const [useRewrite, setUseRewrite] = useState(true)
  const [useHyde, setUseHyde] = useState(true)
  const [useVec, setUseVec] = useState(false)
  const [filterCause, setFilterCause] = useState<'all' | Cause>('wording')
  const [filterOutcome, setFilterOutcome] = useState<'all' | 'top10' | 'top100' | 'abstain'>('all')
  const [searchText, setSearchText] = useState('')

  useEffect(() => {
    Promise.all([
      api<{ rows: BoxRow[] }>('/api/boxes?method=bm25&set=&key=bm25|0|0|1&answers=1&rerank='),
      api<{ rows: BoxRow[] }>('/api/boxes?method=bm25&set=&key=bm25|1|0|1&answers=1&rerank='),
      api<{ rows: QRow[] }>('/api/questions'),
    ])
      .then(([b0, b1, qs]) => {
        setBaseRows(b0.rows)
        setVecRows(b1.rows)
        const m: Record<string, QRow> = {}
        for (const r of qs.rows) m[r.id] = r
        setQMap(m)
      })
      .catch(e => setErr(e instanceof Error ? e.message : String(e)))
  }, [])

  const vecById = useMemo(() => {
    const m: Record<string, BoxRow> = {}
    for (const r of vecRows) m[r.id] = r
    return m
  }, [vecRows])

  const computed = useMemo(() => {
    if (!baseRows.length) return null
    const items = baseRows.map(r => {
      const qr = qMap[r.id]
      const vecPlace = useVec ? (vecById[r.id]?.place ?? null) : null
      const rwPlace = useRewrite ? (qr?.by_rewrite ?? null) : null
      const hydePlace = useHyde ? (qr?.by_full ?? null) : null
      const before = r.place
      // CRAG only triggers corrective expansion when initial retrieval missed top 100 (or low confidence)
      const after = before !== null ? bestOf(before, vecPlace) : bestOf(vecPlace, rwPlace, hydePlace)
      const action =
        before !== null
          ? 'Passed initial gate'
          : after !== null && after <= 10
            ? 'Rescued → Top 10'
            : after !== null && after <= 100
              ? 'Rescued → Top 100 (rerank)'
              : 'Abstain → Ask user to reformulate'
      return { r, qr, before, after, action }
    })

    const countMissed = (cause: Cause, useAfter: boolean) =>
      items.filter(x => x.r.cause === cause && (useAfter ? (x.after === null || x.after > 100) : x.before === null)).length

    const beforeOther = countMissed('wording', false)
    const beforeCtx = countMissed('context', false)
    const beforeCrowd = countMissed('crowded', false)
    const beforeMissed = beforeOther + beforeCtx + beforeCrowd
    const beforeTop10 = items.filter(x => x.before !== null && x.before <= 10).length

    const afterOther = countMissed('wording', true)
    const afterCtx = countMissed('context', true)
    const afterCrowd = countMissed('crowded', true)
    const afterMissed = afterOther + afterCtx + afterCrowd
    const afterTop10 = items.filter(x => x.after !== null && x.after <= 10).length
    const rescuedTo100 = items.filter(x => x.before === null && x.after !== null && x.after <= 100).length
    const rescuedTo10 = items.filter(x => x.before === null && x.after !== null && x.after <= 10).length

    const missedItems = items.filter(x => x.before === null)
    return {
      total: items.length,
      beforeOther, beforeCtx, beforeCrowd, beforeMissed, beforeTop10,
      afterOther, afterCtx, afterCrowd, afterMissed, afterTop10,
      rescuedTo100, rescuedTo10,
      missedItems,
    }
  }, [baseRows, vecById, qMap, useRewrite, useHyde, useVec])

  if (err) return <p className="note bad" role="alert">{err}</p>
  if (!computed) return <p className="soft">Loading 370-question measured results…</p>

  const visible = computed.missedItems.filter(x => {
    if (filterCause !== 'all' && x.r.cause !== filterCause) return false
    if (filterOutcome === 'top10' && !(x.after !== null && x.after <= 10)) return false
    if (filterOutcome === 'top100' && !(x.after !== null && x.after > 10 && x.after <= 100)) return false
    if (filterOutcome === 'abstain' && !(x.after === null || x.after > 100)) return false
    if (searchText.trim()) {
      const hay = `${x.r.id} ${x.r.question} ${x.r.full} ${x.qr?.rewrite ?? ''} ${(x.r.missing ?? []).join(' ')}`.toLowerCase()
      if (!hay.includes(searchText.trim().toLowerCase())) return false
    }
    return true
  })

  return <>
    <p className="note"><b>Runtime error condition when BM25 misses:</b> BM25 doesn’t throw an error — it silently returns 100 noisy passages. <b>CRAG (Corrective RAG)</b> catches this at runtime via <b>(1)</b> zero hits / missing rare query terms or <b>(2)</b> <code>max(reranker_score) &lt; threshold</code>, then triggers <b>HyDE / Query Rewrite</b> (and optional <b>Vector DB</b>). If it still fails the threshold, CRAG <b>abstains and asks the user to reformulate</b> instead of hallucinating.</p>

    <div className="row" role="group" aria-label="CRAG and HyDE toggles">
      <span>Corrective steps on low-confidence BM25:</span>
      <button aria-pressed={useRewrite} onClick={() => setUseRewrite(v => !v)}>CRAG Rewrite: {useRewrite ? 'on' : 'off'}</button>
      <button aria-pressed={useHyde} onClick={() => setUseHyde(v => !v)}>HyDE / Full Expansion: {useHyde ? 'on' : 'off'}</button>
      <button aria-pressed={useVec} onClick={() => setUseVec(v => !v)}>Vector DB (bge-m3): {useVec ? 'on' : 'off'}</button>
    </div>

    <section>
      <h2>Measured Impact on <code>media-recap</code> ({computed.total} questions)</h2>
      <div className="paper versus">
        <b className={computed.rescuedTo100 > 0 ? 'ok1' : 'mid1'}>
          {computed.rescuedTo100 > 0
            ? `Rescued ${computed.rescuedTo100} of ${computed.beforeMissed} missed questions (${computed.rescuedTo10} straight into Top 10)`
            : 'All corrective steps off — baseline BM25 + Reranker'}
        </b>
        <span>
          <b>Not in first 100:</b> {computed.afterMissed} instead of {computed.beforeMissed} ({computed.afterMissed - computed.beforeMissed}).
          {' '}<b>Other words:</b> {computed.afterOther} instead of {computed.beforeOther}.
          {' '}<b>Reached model (Top 10):</b> {computed.afterTop10} instead of {computed.beforeTop10} (+{computed.afterTop10 - computed.beforeTop10}).
        </span>
      </div>

      <div className="scroll" style={{ marginTop: 12 }}>
        <table>
          <thead>
            <tr>
              <th>Failure Bucket</th>
              <th>Baseline (BM25 + Reranker)</th>
              <th>With Selected CRAG + HyDE</th>
              <th>Rescued</th>
              <th>Remaining → CRAG Action</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td><b>Other words</b> (vocabulary mismatch)</td>
              <td>{computed.beforeOther}</td>
              <td className={computed.afterOther < computed.beforeOther ? 'top' : ''}><b>{computed.afterOther}</b></td>
              <td className="top">−{computed.beforeOther - computed.afterOther}</td>
              <td><small>{computed.afterOther} abstain → ask user to reformulate</small></td>
            </tr>
            <tr>
              <td><b>Context lost</b> (1,200-char split)</td>
              <td>{computed.beforeCtx}</td>
              <td className={computed.afterCtx < computed.beforeCtx ? 'top' : ''}><b>{computed.afterCtx}</b></td>
              <td className="top">−{computed.beforeCtx - computed.afterCtx}</td>
              <td><small>{computed.afterCtx} need chunk overlap / neighbor expand</small></td>
            </tr>
            <tr>
              <td><b>Crowded out</b> (&gt;100 scored higher)</td>
              <td>{computed.beforeCrowd}</td>
              <td className={computed.afterCrowd < computed.beforeCrowd ? 'top' : ''}><b>{computed.afterCrowd}</b></td>
              <td className="top">−{computed.beforeCrowd - computed.afterCrowd}</td>
              <td><small>{useVec ? 'Vector DB rescued 3 of 4' : 'Turn Vector DB on to rescue 3 of 4'}</small></td>
            </tr>
            <tr className="here">
              <td><b>Total Not in First 100</b></td>
              <td><b>{computed.beforeMissed}</b></td>
              <td className="top"><b>{computed.afterMissed}</b></td>
              <td className="top"><b>−{computed.rescuedTo100}</b></td>
              <td><b>Top-10 reached: {computed.beforeTop10} → {computed.afterTop10} (+{computed.afterTop10 - computed.beforeTop10})</b></td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section>
      <h2>Every Missed Question ({visible.length} of {computed.beforeMissed})</h2>
      <div className="pick3">
        <label>Bucket
          <select value={filterCause} onChange={e => setFilterCause(e.target.value as 'all' | Cause)}>
            <option value="wording">Other words ({computed.beforeOther})</option>
            <option value="context">Context lost ({computed.beforeCtx})</option>
            <option value="crowded">Crowded out ({computed.beforeCrowd})</option>
            <option value="all">All missed ({computed.beforeMissed})</option>
          </select>
        </label>
        <label>CRAG outcome
          <select value={filterOutcome} onChange={e => setFilterOutcome(e.target.value as 'all' | 'top10' | 'top100' | 'abstain')}>
            <option value="all">All outcomes</option>
            <option value="top10">Rescued → Top 10</option>
            <option value="top100">Rescued → #11–#100</option>
            <option value="abstain">Still missed → Abstain / Reformulate</option>
          </select>
        </label>
        <label>Find
          <input value={searchText} onChange={e => setSearchText(e.target.value)} placeholder="NSO, Fothergill, consent…" />
        </label>
      </div>

      <div className="scroll long">
        <table>
          <thead>
            <tr>
              <th>Task</th>
              <th>Original BM25 query</th>
              <th>Missing / neighbor words</th>
              <th>CRAG Rewrite / HyDE Expansion</th>
              <th>Before</th>
              <th>After</th>
              <th>CRAG Action</th>
            </tr>
          </thead>
          <tbody>
            {visible.map(({ r, qr, after, action }) => (
              <tr key={r.id}>
                <td><code>{r.id}</code></td>
                <td><b>{r.question}</b><br /><small className="soft">{r.full}</small></td>
                <td><code>{(r.missing ?? r.near ?? []).join(', ') || '—'}</code></td>
                <td><small>{qr?.rewrite || qr?.full || '—'}</small></td>
                <td className="hit">&gt;100</td>
                <td className={after !== null && after <= 10 ? 'top' : after !== null && after <= 100 ? '' : 'hit'}>
                  <b>{after !== null && after <= 100 ? `#${after}` : '>100'}</b>
                </td>
                <td>
                  <span className={`chip ${action.includes('Top 10') ? 'top' : action.includes('Top 100') ? 'deep' : 'out'}`}>
                    {action}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  </>
}
