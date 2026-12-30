import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api } from './api'

type Cell = string | number | boolean | null | { value: string | number | null; formula: string }
type Hit = { place: number; book: string; folder: string; sheet: string; score: number; rows: number; found: { row: number; text: string }[]; right: boolean; right_book: boolean }
type Found = { sheets: number; words: { word: string; sheets: number }[]; hits: Hit[]; place: number | null; book_place: number | null; in_excel: boolean; known: boolean }
type Range = { sheet: string; total_rows: number; range: [number, number]; rows: { row: number; cells: Record<string, Cell> }[] }
type Audit = { total_sheets: number; total_formulas: number; total_mismatches: number; total_notes_flagged: number; sheets: { sheet: string; mismatches: { cell: string; formula: string; cached: number; computed: number; diff: number }[]; excel_errors: { cell: string; error: string }[]; notes_and_flags: { cell: string; text: string }[] }[] }
type Stage = 'S5' | 'S2' | 'S1' | 'S4' | 'S3'

type CorpPreset = {
  id: string
  issue: string
  criteria: string
  title: string
  summary: string
  workbook_name: string
  solved_by: Stage[]
  strategy: Stage
  label: string
  tool: string
  arguments: Record<string, unknown>
  result: Record<string, unknown> | null
}
type CorpTask = {
  issue: string
  criteria: string
  title: string
  summary: string
  workbook_name: string
  solved_by: Stage[]
  presets: CorpPreset[]
}

const STAGES: [Stage, string, string][] = [
  ['S5', 'Find the sheet', 'BM25 over all sheets. The sheet name counts 10 times, the column headings 5 times.'],
  ['S2', 'Read cells', 'List the sheets of a workbook and read rows.'],
  ['S1', 'SQL', 'Sum, average and filter. Every sheet is a table.'],
  ['S4', 'Python', 'Other math on one workbook, in a few lines.'],
  ['S3', 'Check formulas', 'Finds totals that don’t add up, error cells and warning notes.'],
]
const run = <T,>(tool: string, args: object) => api<{ ms: number; out: T }>('/api/xlsx/tool', { tool, args }), num = (n: number) => n.toLocaleString('en-US')
const text = (v: unknown): string => v === null || v === undefined ? '' : typeof v === 'number' ? (Number.isInteger(v) && Math.abs(v) >= 10000 ? num(v) : String(v)) : typeof v === 'object' ? JSON.stringify(v) : String(v)

function Table({ rows, heads }: { rows: Record<string, unknown>[]; heads: string[] }) {
  return <div className="scroll tall" tabIndex={0} aria-label="Result"><table className="grid"><thead><tr>{heads.map(h => <th key={h}>{h}</th>)}</tr></thead><tbody>{rows.map((r, i) => <tr key={i}>{heads.map(h => <td key={h}>{text(r[h])}</td>)}</tr>)}</tbody></table></div>
}
const same = (rows: unknown): rows is Record<string, unknown>[] => Array.isArray(rows) && rows.length > 0 && rows.every(r => r && typeof r === 'object' && !Array.isArray(r))

export default function Sheets() {
  const [stage, setStage] = useState<Stage>('S5')
  const [tasks, setTasks] = useState<CorpTask[]>([])
  const [presets, setPresets] = useState<CorpPreset[]>([])
  const [presetId, setPresetId] = useState('')
  const [q, setQ] = useState('')
  const [found, setFound] = useState<Found | null>(null)
  const [book, setBook] = useState('')
  const [range, setRange] = useState<Range | null>(null)
  const [sql, setSql] = useState('')
  const [table, setTable] = useState<{ columns: string[]; rows: Record<string, unknown>[]; row_count: number } | null>(null)
  const [code, setCode] = useState('')
  const [result, setResult] = useState<{ v: unknown } | null>(null)
  const [audit, setAudit] = useState<Audit | null>(null)
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  const opened = useRef('')

  const applyPreset = useCallback((p: CorpPreset) => {
    setPresetId(p.id)
    setStage(p.strategy)
    setErr('')
    setBook(p.workbook_name)
    opened.current = p.workbook_name
    const res = p.result
    if (p.strategy === 'S5' && res) {
      const qStr = String(p.arguments.query ?? res.query ?? '')
      setQ(qStr)
      const rawHits = (res.hits as Array<{ workbook_name: string; sheet: string; score: number; rows: number; matching_rows?: { row: number; text: string }[] }>) ?? []
      const terms = (res.terms as string[]) ?? []
      setFound({
        sheets: Number(res.searched_sheets ?? rawHits.length),
        words: terms.map(w => ({ word: w, sheets: rawHits.length })),
        hits: rawHits.map((h, i) => ({
          place: i + 1,
          book: h.workbook_name,
          folder: 'corporate-ma',
          sheet: h.sheet,
          score: Math.round(h.score * 10) / 10,
          rows: h.rows,
          found: (h.matching_rows ?? []).slice(0, 3),
          right: h.workbook_name === p.workbook_name,
          right_book: h.workbook_name === p.workbook_name,
        })),
        place: rawHits.length ? 1 : null,
        book_place: rawHits.length ? 1 : null,
        in_excel: true,
        known: true,
      })
    } else if (p.strategy === 'S2' && res) {
      const r = res as unknown as Range
      setRange(r)
    } else if (p.strategy === 'S1' && res) {
      setSql(String(p.arguments.sql ?? ''))
      setTable({
        columns: (res.columns as string[]) ?? [],
        rows: (res.rows as Record<string, unknown>[]) ?? [],
        row_count: Number(res.row_count ?? 0),
      })
    } else if (p.strategy === 'S4' && res) {
      setCode(String(p.arguments.code ?? ''))
      setResult({ v: res.result })
    } else if (p.strategy === 'S3' && res) {
      setAudit(res as unknown as Audit)
    }
  }, [])

  useEffect(() => {
    fetch('/static/corporate_ma_xlsx.json')
      .then(r => r.json() as Promise<{ tasks: CorpTask[]; presets: CorpPreset[] }>)
      .then(d => {
        setTasks(d.tasks)
        setPresets(d.presets)
        if (d.presets.length > 0) applyPreset(d.presets[0])
      })
      .catch(e => setErr(e instanceof Error ? e.message : String(e)))
  }, [applyPreset])

  const act = useCallback(async (say: string, f: () => Promise<void>) => { setBusy(say); setErr(''); try { await f() } catch (e) { setErr((e as Error).message) } finally { setBusy('') } }, [])
  const search = (t: string) => act('Searching…', async () => setFound(await api<Found>(`/api/xlsx/search?q=${encodeURIComponent(t)}&id=`)))

  const activePreset = useMemo(() => presets.find(p => p.id === presetId) ?? null, [presets, presetId])
  const idx = activePreset ? presets.findIndex(p => p.id === activePreset.id) : -1
  const ready = Boolean(activePreset)
  const cols = range ? [...new Set(range.rows.flatMap(r => Object.keys(r.cells).map(c => c.replace(/\d+/g, ''))))].sort((a, b) => a.length - b.length || a.localeCompare(b)) : []

  return <>
    <p className="note"><b>Note — Deal room: <code>corporate-ma</code> (not <code>media-recap</code>).</b> Almost every other tab on this site uses <b><code>media-recap</code></b> (370 questions across 2,600 files). This <b>Excel search</b> tab uses the 5 Excel issues from <b><code>corporate-ma/task.json</code></b> so all 5 Excel tools (<b>S5, S2, S1, S4, S3</b>) can be demonstrated.</p>
    <fieldset className="stages"><legend>Which tool? (auto-moves as you change task)</legend>{STAGES.map(([k, n, w]) => {
      const answered = activePreset?.strategy === k
      const alsoUsed = Boolean(activePreset && !answered && activePreset.solved_by.includes(k))
      return <label key={k} className={stage === k ? 'on' : ''}><input type="radio" name="stage" value={k} checked={stage === k} onChange={() => {
        const sibling = activePreset && presets.find(p => p.issue === activePreset.issue && p.strategy === k)
        if (sibling) applyPreset(sibling)
        else { setStage(k); setErr('') }
      }} /><span><b>{k} {n}</b>{answered && <small style={{ color: 'var(--teal)', fontWeight: 700, display: 'block' }}>Active MoE tool for this task</small>}{alsoUsed && <small style={{ color: 'var(--soft)', display: 'block' }}>Also used on {activePreset?.issue}</small>}<small>{w}</small></span></label>
    })}</fieldset>

    <section>
      <div className="pick3" style={{ alignItems: 'flex-end', gap: 8 }}>
        <label style={{ flex: 1 }}>Task from <b>corporate-ma/task.json</b> (17 presets across all 5 tools S5–S1)
          <select value={presetId} onChange={e => { const p = presets.find(x => x.id === e.target.value); if (p) applyPreset(p) }}>
            {tasks.map(t => <optgroup key={t.issue} label={`${t.issue} (${t.solved_by.join(', ')}) — ${t.title}`}>
              {t.presets.map(p => <option key={p.id} value={p.id}>[{p.strategy} {p.tool}] {p.issue}: {p.label}</option>)}
            </optgroup>)}
          </select>
        </label>
        <button type="button" disabled={idx <= 0} onClick={() => idx > 0 && applyPreset(presets[idx - 1])}>← Prev</button>
        <button type="button" disabled={idx < 0 || idx >= presets.length - 1} onClick={() => idx >= 0 && idx < presets.length - 1 && applyPreset(presets[idx + 1])}>Next →</button>
      </div>
      {activePreset && <div className="paper">
        <p style={{ margin: '0 0 6px' }}><b>{activePreset.issue} ({activePreset.criteria}):</b> {activePreset.title}</p>
        <p style={{ margin: '0 0 6px' }} className="soft">{activePreset.summary}</p>
        <p style={{ margin: 0 }}><small>Workbook: <code>{activePreset.workbook_name}</code> · Tool: <code>{activePreset.strategy} ({activePreset.tool})</code> · Tools for this issue: <b>{activePreset.solved_by.join(' → ')}</b></small></p>
      </div>}
    </section>

    {stage === 'S5' && <section>
      <form onSubmit={e => { e.preventDefault(); if (q.trim()) search(q) }}><label className="wide">Search the sheets<input type="text" value={q} onChange={e => setQ(e.target.value)} /></label><button className="solid" disabled={!!busy || !q.trim()}>Search</button></form>
    </section>}

    {busy && <p className="note" role="status">{busy}</p>}{err && <p className="note bad errs" role="alert">{err}</p>}

    {stage === 'S5' && found && <section aria-live="polite">
      <p className="verd"><b className="yes">S5 BM25 located the target sheet in {activePreset?.workbook_name ?? 'workbook'}</b></p>
      <p>{found.words.map(w => <span key={w.word} className="chip wd1"><b>{w.word}</b></span>)}</p>
      {found.hits.map(h => <div key={h.place} className={`paper sheethit${h.right ? ' good' : ''}`}><div><b>{h.place}. {h.sheet}</b> {h.right ? <span className="chip top">Target workbook</span> : null}<br /><small>{h.book} · score {h.score} · {h.rows} rows</small></div>
        <ul>{h.found.map(r => <li key={r.row}><small>Row {r.row}:</small> {r.text}</li>)}</ul></div>)}
      {!found.hits.length && <p className="soft">No sheet has any of these words.</p>}
    </section>}

    {ready && stage === 'S2' && range && <section><h2>{range.sheet} <small className="soft">({book})</small></h2>
      <div className="row"><span className="soft">Rows {range.range[0]} to {range.range[1]} of {range.total_rows}</span></div>
      <div className="scroll tall" tabIndex={0} aria-label="Cells"><table className="grid"><thead><tr><th></th>{cols.map(c => <th key={c}>{c}</th>)}</tr></thead><tbody>{range.rows.map(r => <tr key={r.row}><th>{r.row}</th>{cols.map(c => { const v = r.cells[c + r.row]; return <td key={c}>{v && typeof v === 'object' ? <>{text(v.value)}<br /><code>={v.formula}</code></> : text(v)}</td> })}</tr>)}</tbody></table></div></section>}

    {ready && stage === 'S1' && <section><label className="area">SQL, reading only<textarea rows={5} spellCheck={false} value={sql} onChange={e => setSql(e.target.value)} /></label>
      <p className="row"><button className="solid" disabled={!!busy || !sql.trim()} onClick={() => act('Running…', async () => setTable((await run<{ columns: string[]; rows: Record<string, unknown>[]; row_count: number }>('query_sql', { workbook: book, sql })).out))}>Run SQL</button></p>
      {table && <><p>{num(table.row_count)} {table.row_count === 1 ? 'row' : 'rows'}{table.row_count >= 200 && ', cut at 200'}</p><Table rows={table.rows} heads={table.columns} /></>}</section>}

    {ready && stage === 'S4' && <section><label className="area">Python: put what you want to see into “result”<textarea rows={8} spellCheck={false} value={code} onChange={e => setCode(e.target.value)} /></label>
      <p className="row"><button className="solid" disabled={!!busy || !code.trim()} onClick={() => act('Running…', async () => setResult({ v: (await run<{ result: unknown }>('run_analysis', { workbook: book, code })).out.result }))}>Run Python</button></p>
      {result && (same(result.v) ? <Table rows={result.v} heads={[...new Set(result.v.flatMap(r => Object.keys(r)))]} /> : <pre className="note">{typeof result.v === 'string' ? result.v : JSON.stringify(result.v, null, 2)}</pre>)}
      <p className="soft"><code>sheets["name"]</code> is a list of rows, each with its column headings.</p></section>}

    {ready && stage === 'S3' && <section>
      {!audit && <p className="row"><button className="solid" disabled={!!busy} onClick={() => act('Checking…', async () => setAudit((await run<Audit>('formula_audit', { workbook: book })).out))}>Check this workbook</button></p>}
      {audit && <><p className="verd">{audit.total_mismatches ? <b className="no">{audit.total_mismatches} totals don’t add up</b> : audit.total_formulas ? <b className="yes">All sums add up</b> : <b>This workbook has no formulas, so there are no sums to check</b>}</p><p>{num(audit.total_formulas)} formulas in {audit.total_sheets} sheets, {audit.total_notes_flagged} notes worth reading.</p>
        {audit.sheets.map(s => <div key={s.sheet} className="paper chg"><b>{s.sheet}</b><ul>{s.mismatches.map(m => <li key={m.cell}>{m.cell}: the file says {text(m.cached)}, the sum is {text(m.computed)} <code>={m.formula}</code></li>)}{s.excel_errors.map(e => <li key={e.cell}>{e.cell}: {e.error}</li>)}{s.notes_and_flags.map(n => <li key={n.cell}>{n.cell}: {n.text}</li>)}</ul></div>)}</>}</section>}
  </>
}
