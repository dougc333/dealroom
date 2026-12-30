import { useCallback, useEffect, useState } from 'react'
import { api } from './api'

type Vs = { won: number; lost: number; verdict: string }
type Line = { n: number; before: number; more: number; tools: number; vs: Vs; vs_more: Vs }
type Groups = Record<'all' | 'excel' | 'both' | 'none', Line>
type Change = { id: string; question: string; known: string; group: string; won: boolean; before: string; after: string; calls: { tool: string; arguments: string; ok: boolean; result: string }[] }
type Data = { workbooks: number; sheets: number; reach: Groups; answers: { model: string; gpu: string; made: string; minutes: Record<string, number>; groups: Groups; tools: Record<string, [number, number]>; used: number } | null; changed: Change[] }

const GROUP = { all: 'All questions', excel: 'Answer only in Excel', both: 'In Excel and other files', none: 'Not in Excel' }, KEYS = ['all', 'excel', 'both', 'none'] as const
const TOOL: Record<string, string> = { list_sheets: 'S2 list sheets', read_range: 'S2 read cells', query_sql: 'S1 SQL', run_analysis: 'S4 Python', formula_audit: 'S3 formula check' }

function Results({ g }: { g: Groups }) {
  const cell = (v: Vs) => <td className={v.verdict === 'Better' ? 'top' : v.verdict === 'Worse' ? 'hit' : ''}>{v.verdict} <small>{v.won} won, {v.lost} lost</small></td>, pc = (x: number, n: number) => <>{x} <small>{n ? Math.round(100 * x / n) : 0}%</small></>
  return <div className="scroll"><table className="xl"><thead><tr><th>Questions</th><th>How many</th><th>Before</th><th>Control</th><th>After</th><th>After vs before</th><th>After vs control</th></tr></thead><tbody>{KEYS.map(k => { const r = g[k], m = Math.max(r.before, r.more, r.tools); return <tr key={k} className={k === 'all' ? 'here' : ''}><td>{GROUP[k]}</td><td>{r.n}</td>{([r.before, r.more, r.tools]).map((x, i) => <td key={i} className={x === m && r.before !== r.tools ? 'top' : ''}>{pc(x, r.n)}</td>)}{cell(r.vs)}{cell(r.vs_more)}</tr> })}</tbody></table></div>
}

export default function Excel() {
  const [d, setD] = useState<Data | null>(null), [err, setErr] = useState(''), [say, setSay] = useState(''), [bad, setBad] = useState(false), [show, setShow] = useState<'won' | 'lost'>('won'), [open, setOpen] = useState<string | null>(null)
  const load = useCallback(() => api<Data>('/api/excel').then(setD).catch(e => setErr(e.message)), [])
  useEffect(() => { load() }, [load])
  const take = async (f?: File) => {
    if (!f) return
    setSay('Checking the file…'); setBad(false)
    try { let x: unknown; try { x = JSON.parse(await f.text()) } catch { throw new Error('That isn’t a results file. Choose excel_results.json from the notebook.') }
      const r = await api<{ added: string[]; excel?: boolean }>('/api/lab/import', x); await load(); setSay(r.excel ? 'Saved. The results are in the tables above.' : `That file holds other results (${r.added.join(', ')}). They were saved for the Compare page.`) }
    catch (e) { setBad(true); setSay((e as Error).message) }
  }
  if (!d) return <p className={err ? 'note bad' : 'soft'}>{err || 'Loading…'}</p>
  const a = d.answers, r = d.reach.all, x = d.reach.excel, list = d.changed.filter(c => c.won === (show === 'won'))
  return <>
    <section><h2>The experiment</h2><p>The same 370 questions, three setups. Only one thing changes at a time. The control is there to see whether a gain comes from the tools, or just from reading more.</p>
      <div className="scroll"><table className="three"><thead><tr><th></th><th>Before</th><th>Control</th><th>After</th></tr></thead><tbody>
        <tr><td><b>Search</b></td><td>BM25</td><td>BM25</td><td>BM25</td></tr>
        <tr><td><b>Passages the model reads</b></td><td>First 10</td><td>First 20</td><td>First 10</td></tr>
        <tr><td><b>Excel</b></td><td>Rows as plain text</td><td>Rows as plain text</td><td>Rows as plain text, plus the 5 tools</td></tr>
        <tr><td><b>Semantic search</b></td><td>Off</td><td>Off</td><td>Off</td></tr><tr><td><b>Reranker</b></td><td>Off</td><td>Off</td><td>Off</td></tr>
        <tr><td><b>Answering model</b></td><td colSpan={3}>{a ? a.model.split('/').at(-1) : 'Qwen3-8B'} for all three, no randomness</td></tr></tbody></table></div>
      <details className="why"><summary>The 5 Excel tools</summary><ul className="fly"><li><b>S5 sheet search</b> runs first, for every question. It finds the 5 best of {d.sheets.toLocaleString('en-US')} sheets in {d.workbooks} workbooks.</li><li><b>S2 read cells</b> lists the sheets of a workbook and reads chosen rows.</li><li><b>S1 SQL</b> sums, averages and filters.</li><li><b>S4 Python</b> does other math on a workbook.</li><li><b>S3 formula check</b> finds totals that don’t add up. The media-recap workbooks have no formulas, so it can only find warning notes here.</li></ul><p>The model may use S1 to S4 up to 4 times per question.</p></details></section>

    <section><h2>Result 1: can the model reach the right passage?</h2><p>Measured without a model. Before and control count a right passage among those the model reads. After also counts the right sheet among the 5 that S5 finds.</p>
      <Results g={d.reach} />
      <p>The tools bring the right place within reach for <b>{r.tools - r.before} more questions</b> than before, {x.tools - x.before} of them with an answer only in Excel. Reading 20 passages gets {r.more - r.before} more without any tools, so overall the tools’ own advantage is {r.vs_more.verdict === 'Better' ? 'real but smaller' : 'too small to be sure of'}.{x.vs_more.verdict === 'Better' && d.reach.both.vs_more.verdict === 'Better' ? ' For answers that are in Excel, the tools do beat reading more. For the others, reading more is better.' : ''}</p>
      <p className="soft">Within reach isn’t the same as answered: the model still has to find the right row.</p></section>

    <section><h2>Result 2: does the model give more right answers?</h2>
      {a ? <><Results g={a.groups} /><p>{a.model.split('/').at(-1)} used a tool in {a.used} of 370 questions. Run on {a.gpu || 'Colab'}, {a.made}. Minutes: before {a.minutes.before}, control {a.minutes.more}, after {a.minutes.tools}.</p>
        <div className="scroll"><table><thead><tr><th>Tool the model chose</th><th>Times used</th><th>Worked</th></tr></thead><tbody>{Object.entries(a.tools).sort((p, q) => q[1][0] - p[1][0]).map(([k, [n, ok]]) => <tr key={k}><td>{TOOL[k] ?? k}</td><td>{n}</td><td>{n ? Math.round(100 * ok / n) : 0}%</td></tr>)}</tbody></table></div>
        <p className="soft">Right means that the answer states the expected figures. Only the {a.groups.all.n} questions with a figure, date or code can be checked this way.</p></>
        : <p className="note"><b>Not run yet.</b> This part needs a language model. Run it on Colab with the steps below, and the same table appears here with right answers.</p>}
      <ol className="fly"><li>Download <a href="/api/excel/notebook">the notebook</a> and <a href="/api/excel/files">the workbooks and questions</a> (24 MB).</li><li>Upload the notebook to <a href="https://colab.research.google.com/#create=false" target="_blank" rel="noreferrer">Colab</a>, choose a GPU, then Run all. Give it <code>excel_experiment.zip</code> when it asks.</li><li>Load <code>excel_results.json</code> here:</li></ol>
      <label className="pick1">Results file<input type="file" accept=".json,application/json" onChange={e => { take(e.target.files?.[0]); e.target.value = '' }} /></label>{say && <p className={bad ? 'note bad' : 'note'} role="status">{say}</p>}</section>

    {a && <section><h2>What changed, question by question</h2><div className="row" role="group" aria-label="Which changes">{(['won', 'lost'] as const).map(k => <button key={k} aria-pressed={show === k} onClick={() => { setShow(k); setOpen(null) }}>{k === 'won' ? 'Now right' : 'Now wrong'}: {d.changed.filter(c => c.won === (k === 'won')).length}</button>)}</div>
      {list.length === 0 && <p className="soft">None.</p>}
      {list.map(c => <div key={c.id} className="paper chg"><button className="link" aria-expanded={open === c.id} onClick={() => setOpen(open === c.id ? null : c.id)}>{c.question}</button> <small>{GROUP[c.group as 'excel']}{c.calls.length ? `, ${c.calls.length} tool ${c.calls.length === 1 ? 'use' : 'uses'}` : ', no tool used'}</small>
        {open === c.id && <><p><b>Known answer:</b> {c.known}</p><p><b>Before:</b> {c.before || 'No answer.'}</p>{c.calls.map((t, i) => <div key={i}><p><b>{TOOL[t.tool] ?? t.tool}</b>{t.ok ? '' : ', failed'}</p><pre>{t.arguments}</pre><pre>{t.result}</pre></div>)}<p><b>After:</b> {c.after || 'No answer.'}</p></>}</div>)}</section>}
  </>
}
