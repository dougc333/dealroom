import { useEffect, useState } from 'react'
import { api } from './api'

type Tool = { failed: number; body: number; text: number | null; table: number | null; edge: number | null; rows: number | null; pairs: number; ins: [number, number]; ms: number; extra: number; worst: number }
type Kind = { files: number; words: Record<'text' | 'table' | 'edge' | 'ins', number>; table_rows: number; edge_new: number; tools: Record<string, Tool>; rooms: { room: string; files: number; words: number; kept: number }[] }
type Data = { made: string; per_room: number; rooms: number; kinds: Record<'.docx' | '.pptx', Kind> }

const NAME: Record<string, [string, string]> = { ours: ['This search app', 'search_app/build.py, used for all searches here'], older: ['Your older index', 'tools/bm25_docs.py'], library: ['python-docx / python-pptx', 'text and tables, in order'], simple: ['python-docx, paragraphs only', 'the usual short example from the web'], pandoc: ['pandoc', 'to Markdown'], markitdown: ['markitdown', 'Microsoft, to Markdown'] }
const CONTEXT_LOST: { id: string; q: string; near: string; file: string; bm25: string; merged: string }[] = [
  { id: 'C-350', q: 'sweepstakes legal conclusion', near: 'legal', file: 'junior-jam-kaiju-legion-toy-drop-landing-page-and-entry-flow-capture.docx', bm25: 'Missed (>100)', merged: 'Missed (>100)' },
  { id: 'C-436', q: 'controller-litigation legal conclusion', near: 'litigation, legal', file: 'post-signing-claims-and-regulatory-inquiry-matter-log-august-2024.xlsx', bm25: 'Missed (>100)', merged: 'Missed (>100)' },
  { id: 'C-492', q: 'top talent consents absence', near: 'consents', file: 'special-committee-preliminary-halcyon-indication-review-may-31-2024.pptx', bm25: 'Missed (>100)', merged: 'Missed (>100)' },
  { id: 'C-114', q: 'MBN FCC authorization requirement', near: 'requirement', file: 'meridian-broadcast-network-llc-amended-and-restated-limited-liability-.docx', bm25: 'Missed (>100)', merged: 'Missed (>100)' },
  { id: 'C-469', q: 'updated reserve absence', near: 'reserve', file: 'post-signing-claims-and-regulatory-inquiry-matter-log-august-2024.xlsx', bm25: 'Missed (>100)', merged: 'Missed (>100)' },
  { id: 'C-086', q: 'additional side economics', near: 'economics', file: 'meridian-special-committee-minutes-july-6-2024.docx', bm25: 'Missed (>100)', merged: 'Missed (>100)' },
  { id: 'C-403', q: 'Washington tax legal conclusion', near: 'legal', file: 'streamone-fy2022-prepaid-subscription-and-gift-card-deferred-revenue-p.docx', bm25: 'Missed (>100)', merged: 'Missed (>100)' },
  { id: 'C-384', q: 'transfer-pricing legal conclusion', near: 'transfer, pricing', file: 'palisade-networks-contingent-consideration-tax-memorandum.docx', bm25: 'Missed (>100)', merged: 'Missed (>100)' },
  { id: 'C-165', q: 'UK worker-status legal conclusion', near: 'legal', file: 'priya-shah-digital-content-ops-freelance-services-agreement.docx', bm25: 'Missed (>100)', merged: 'Missed (>100)' },
  { id: 'C-038', q: 'guild residuals debt-like total', near: 'residuals', file: 'debt-covenant-and-financing-obligation-support-june-30-2024.xlsx', bm25: '#91 (found)', merged: 'Missed (>100)' },
]
const num = (x: number) => x.toLocaleString('en-US'), pc = (x: number | null) => (x === null ? 'none here' : x === 1 ? '100%' : x > .9995 ? 'over 99.9%' : `${(100 * x).toFixed(1)}%`), tone = (x: number | null) => (x === null ? 'soft' : x >= .999 ? 'top' : x < .9 ? 'hit' : '')

export default function Extraction() {
  const [d, setD] = useState<Data | null>(null), [err, setErr] = useState('')
  useEffect(() => { api<Data>('/api/extraction').then(setD).catch(e => setErr(e.message)) }, [])
  if (!d) return <p className={err ? 'note bad' : 'soft'}>{err || 'Loading…'}</p>
  const w = d.kinds['.docx'], p = d.kinds['.pptx'], lost = (k: Kind) => Object.values(k.tools.ours ? [k.tools.ours] : []).reduce((s, t) => s + Math.round((k.words.text + k.words.table) * (1 - t.body)), 0)
  const table = (k: Kind, word: boolean) => <div className="scroll"><table className="xl three2"><thead><tr><th>Tool</th><th>{word ? 'Normal text' : 'Text on slides'}</th>{word && <><th>Words in tables</th><th>Table rows kept whole</th><th>Tracked insertions</th><th>Headers and footers</th></>}<th>Worst file</th><th>Time per file</th></tr></thead>
    <tbody>{Object.entries(k.tools).map(([n, t]) => <tr key={n} className={n === 'ours' ? 'here' : ''}><td><b>{NAME[n][0]}</b> <small>{NAME[n][1]}</small></td><td className={tone(t.text)}>{pc(t.text)}</td>{word && <><td className={tone(t.table)}>{pc(t.table)}</td><td className={tone(t.rows)}>{pc(t.rows)}</td><td className={tone(t.ins[0] / t.ins[1])}>{t.ins[0]} of {t.ins[1]}</td><td>{pc(t.edge)}</td></>}<td>{pc(t.worst)}</td><td>{t.ms < 1 ? 'under 1' : Math.round(t.ms)} ms</td></tr>)}</tbody></table></div>
  return <>
    <div className="paper versus"><b className="ok1">Nothing to fix: the reader used here keeps the text</b><span>{num(w.files)} Word and {num(p.files)} PowerPoint files from all {d.rooms} rooms, {num(w.words.text + w.words.table + p.words.text)} words. Lost: {num(lost(w) + lost(p))} words. No file failed.</span><span>So a wrong answer comes from the search or the model, not from reading these files.</span></div>

    <section><h2>Word files (.docx)</h2>{table(w, true)}
      <p>The big mistake to avoid is reading <b>paragraphs only</b>: it loses every table, {Math.round(100 * w.words.table / (w.words.table + w.words.text))}% of all words. The figures you search for are often there.</p>
      <p className="soft">A table row is kept whole if all its cells end up on one line, so that a label stays with its figure. pandoc and markitdown lose a few words because they put bold and italic marks in the middle of words. python-docx skips some text that was added with tracked changes.</p></section>

    <section><h2>PowerPoint files (.pptx)</h2>{table(p, false)}
      <p>Every tool reads these slides well, so take the fastest. These decks are easy, though: they only have titles and text. There are no tables, charts, pictures or speaker notes in them.</p></section>

    <section><h2>What is left out: headers and footers</h2><p>The reader skips them on purpose. {w.edge_new} of {num(w.files)} Word files have a word there that isn’t in the rest of the file. The ones we looked at were labels: “Confidential”, a page number, a folder name or a version. If a question ever depends on such a label, this is the thing to add.</p></section>

    <section><h2>How files are read and chunked (<code>search_app/build.py</code>)</h2>
      <ul className="fly">
        <li><b>Word (<code>.docx</code>):</b> reads <code>word/(document|footnotes|endnotes|comments).xml</code> and skips <code>header*.xml</code> / <code>footer*.xml</code> on purpose so repeated boilerplate doesn’t pollute BM25 or embeddings.</li>
        <li><b>PowerPoint (<code>.pptx</code>):</b> reads <code>ppt/slides/*.xml</code> and <code>ppt/notesSlides/*.xml</code>, skipping slide master/layout boilerplate.</li>
        <li><b>Chunk size (<code>SIZE = 1,200</code> chars):</b> ~250–300 tokens per passage (not 2k) — whole paragraphs and table rows are packed together until the next line would exceed 1,200 chars.</li>
        <li><b>Long paragraphs (&gt; 1,800 chars):</b> only split mid-paragraph at a space near 1,200 chars if a single paragraph exceeds <code>SIZE × 1.5</code>.</li>
        <li><b>No chunk overlap → “Context lost”:</b> because chunks don’t overlap, a query word can sit in a neighboring chunk while the answer sits in the next — the exact same <b>“Context lost”</b> bucket shown on <a href="/bm25-models">BM25 + models</a> (<b>9</b> with BM25 only, <b>10</b> when Vector DB is turned on and <code>C-038</code> drops past #100).</li>
      </ul>
      <details className="why" open><summary>Tasks &amp; documents in “Context lost” (9 with BM25 only · 10 with BM25 + Vector DB)</summary>
        <div className="scroll"><table><thead><tr><th>Task</th><th>Question</th><th>Word in neighbor chunk</th><th>Document</th><th>BM25 only</th><th>BM25 + Vector DB</th></tr></thead>
          <tbody>{CONTEXT_LOST.map(r => <tr key={r.id}><td><code>{r.id}</code></td><td>{r.q}</td><td><code>{r.near}</code></td><td><small>{r.file}</small></td><td className={r.bm25.startsWith('Missed') ? 'hit' : ''}>{r.bm25}</td><td className="hit">{r.merged}</td></tr>)}</tbody>
        </table></div>
      </details>
    </section>

    <section><h2>Room by room</h2><div className="scroll"><table><thead><tr><th>Room</th><th>Word files</th><th>Words kept</th><th>PowerPoint files</th><th>Words kept</th></tr></thead><tbody>{w.rooms.map(r => { const q = p.rooms.find(x => x.room === r.room); return <tr key={r.room}><td>{r.room}</td><td>{r.files}</td><td className={tone(r.kept / r.words)}>{pc(r.kept / r.words)}</td><td>{q?.files ?? 'none'}</td><td className={q ? tone(q.kept / q.words) : ''}>{q ? pc(q.kept / q.words) : ''}</td></tr> })}</tbody></table></div></section>

    <section><h2>How this was measured</h2><ul className="fly"><li>Up to {d.per_room} Word and {d.per_room} PowerPoint files per room, picked at random. {d.made}.</li><li>The truth is every piece of text stored inside the file. Each word a tool returns is checked off against it.</li><li>It counts words, not looks: headings, bold text and page layout aren’t scored.</li><li>Not tested: scanned pages, pictures and charts, because these rooms have none. Docling isn’t in the comparison either.</li></ul>
      <details className="why"><summary>Run it again</summary><p>Free, no model. Needs python-docx, python-pptx, markitdown and pandoc.</p><p><code>python3 /Users/dc/dealroom/search_app/extraction.py 60</code></p></details></section>
  </>
}
