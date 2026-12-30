import { useState } from 'react'
import data from './demo/fixing.json' // frozen from saved runs; nothing here calls a model
import { inPhase, Raw, Row, Timeline } from './SearchDemo'

type Example = 'loan' | 'petition'
interface Past { run: string; strategy: string; passed: boolean; score: number }

function Facts({ rows }: { rows: Array<[string, string, boolean]> }) {
  return (
    <div className="sd-scroll">
      <table className="data-table sd-questions">
        <thead><tr><th>Fact the check needs</th><th>Seen by</th><th>Result</th></tr></thead>
        <tbody>{rows.map(([fact, by, ok]) => <tr key={fact}><td>{fact}</td><td>{by}</td><td><span className={`badge ${ok ? 'small' : 'err'}`}>{ok ? 'have it' : 'missing'}</span></td></tr>)}</tbody>
      </table>
    </div>
  )
}

function History({ rows }: { rows: Past[] }) {
  return (
    <div className="sd-scroll">
      <table className="data-table">
        <thead><tr><th>Strategy</th><th>Run</th><th>This check</th><th>Whole task</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.run}><td>{r.strategy}</td><td><code>{r.run}</code></td><td><span className={`badge ${r.passed ? 'small' : 'err'}`}>{r.passed ? 'PASS' : 'FAIL'}</span></td><td>{r.score} of 50</td></tr>)}</tbody>
      </table>
    </div>
  )
}

const note = (text: string) => <div className="traj-sub-label">{text}</div>
const { loan, petition } = data

/** Show retrieved text with the words that matter picked out. */
function Passage({ text, marks, cut }: { text: string; marks: string[]; cut?: boolean }) {
  const parts = text.split(new RegExp(`(${marks.map((m) => m.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`))
  return <Raw>{parts.map((p, i) => (marks.includes(p) ? <mark key={i} className="sd-mark">{p}</mark> : p))}{cut && <span className="sd-cut"> ✂ cut here</span>}</Raw>
}

const loanRows = (): Row[] => [
  ...inPhase('before', [
    { from: 'grader', tag: 'TASK.JSON: C-027', text: 'Failed: the memo misses the $38.7M loan repayment', body: <>{note("The grader's reason, word for word")}<Raw>{loan.verdict.reason}</Raw></> },
    { from: 'llm', tag: 'LLM: beam 5', text: 'Searches for the executive agreements', body: <>{note('The search it asked for')}<Raw>{loan.query}</Raw></> },
    { from: 'tool', tag: 'TOOL: search', text: 'Finds the right loan paragraph, but cuts it off mid-word', body: <>{note('Exactly what the beam was given')}<Passage text={loan.before} marks={['five (5) business days']} cut /></> },
    { from: 'code', tag: 'CODE: check facts', text: 'Context assembly error: no beam had both facts', body: <Facts rows={[['Repay within 5 business days', 'Beam 5 and its follow-up', true], ['$38.7M owed', 'Only beam 3 and its follow-up', false]]} /> },
  ]),
  ...inPhase('fix', [
    { from: 'code', tag: 'CODE: room_index.py', text: 'Return the whole paragraph instead of cutting it at 150 tokens', body: <><Raw>{'if max_tokens < count_tokens(lines[best_idx]) <= MAX_PARAGRAPH_TOKENS:   # 150 and 400\n    return chunk.start_line + best_idx, lines[best_idx]'}</Raw>{note('This paragraph is 194 tokens long.')}</> },
  ]),
  ...inPhase('after', [
    { from: 'tool', tag: 'TOOL: search', text: 'The same search now returns the whole paragraph', body: <Passage text={loan.after} marks={['five (5) business days', '$12,400,000', '$26,300,000', '$38,700,000']} /> },
    { from: 'code', tag: 'CODE: check facts', text: 'Fixed: beam 5 now gets both facts', body: <Facts rows={[['Repay within 5 business days', 'Beam 5', true], ['$38.7M owed', 'Beam 5', true]]} /> },
  ]),
  ...inPhase('saved', [
    { from: 'llm', tag: 'LLM: saved MCTS run', text: 'Given the full text, it reports the repayment and the $38.7M', body: <>{note('LLM reply, word for word')}<Raw>{loan.saved}</Raw></> },
    { from: 'grader', tag: 'TASK.JSON: C-027', text: 'Passed in 5 of 6 saved runs. Only the Beam run failed.', body: <><History rows={loan.history} /><p className="sd-differs">Beam Search has not been run again since the fix, so its own pass is expected, not proven.</p></> },
  ]),
]

const petitionRows = (): Row[] => [
  ...inPhase('before', [
    { from: 'grader', tag: 'TASK.JSON: C-019', text: 'Failed: the memo misses the union petition', body: <>{note("The grader's reason, word for word")}<Raw>{petition.verdict.reason}</Raw></> },
    {
      from: 'tool', tag: 'TOOL: search', text: 'One search covers five topics. The petition comes 8th.',
      body: (
        <>
          {note('The search, written in the code')}
          <Raw>{petition.query}</Raw>
          <div className="sd-scroll">
            <table className="data-table">
              <thead><tr><th>Place</th><th>File</th><th>Result</th></tr></thead>
              <tbody>{petition.rank.map((r) => <tr key={r.rank} className={r.hit ? 'best' : ''}><td>{r.rank}</td><td>{r.doc}, line {r.line}{r.hit && ' ← the petition'}</td><td>{r.rank <= 6 ? 'kept' : 'dropped'}</td></tr>)}</tbody>
            </table>
          </div>
        </>
      ),
    },
    { from: 'code', tag: 'CODE: check facts', text: 'Retrieval error: no beam ever saw the petition', body: <Facts rows={[['Union petition (a footnote in the benefits summary)', 'No beam', false], ['Brochure says "entirely non-unionized"', 'No beam', false]]} /> },
  ]),
  ...inPhase('fix', [
    { from: 'code', tag: 'CODE: beamsearch_cover.py', text: 'Give every section its own beam, so nothing depends on search words', body: <Raw>{'everything = [s for d in docs_by_id.values() for s in split_sections(d, cfg.section_chars)]\nround1 = run_all(sections, read)   # one beam per section'}</Raw> },
  ]),
  ...inPhase('after', [
    { from: 'tool', tag: 'TOOL: read section', text: 'A beam now reads the footnote', body: <>{note(petition.section)}<Passage text={petition.footnote} marks={['NLRB election petition', '62 field technicians']} /></> },
    { from: 'code', tag: 'CODE: check facts', text: 'Retrieval fixed. The brochure’s claim still has to reach the same beam.', body: <><Facts rows={[['Union petition', 'The beam for this section', true], ['Brochure says "entirely non-unionized"', 'Other beams', false]]} />{note("The missing half, from the brochure. Round 2 adds it only if the LLM asks to look it up.")}<Passage text={petition.claim} marks={['entirely non-unionized']} /></> },
  ]),
  ...inPhase('saved', [
    { from: 'llm', tag: 'LLM: saved flat run', text: 'Given the footnote, it notices the petition', body: <>{note('One item from the LLM reply, word for word')}<Raw>{petition.saved}</Raw></> },
    { from: 'grader', tag: 'TASK.JSON: C-019', text: 'Still failed in all 6 saved runs', body: <><p className="sd-differs">In that flat run the LLM noticed the petition, but a later step dropped it before the memo. So finding it is only half the job.</p><History rows={petition.history} /></> },
  ]),
]

const COPY: Record<Example, { tab: string; line: string; answer: string }> = {
  loan: { tab: 'Context assembly: the bank loan', line: 'The search found the right paragraph, but cut off the part that mattered.', answer: 'If Ridgeline is sold, how much of the bank loan must be repaid, and how fast?' },
  petition: { tab: 'Retrieval: the union petition', line: 'The fact was in a footnote that no beam ever read.', answer: 'What is happening with the workforce that the sales brochure leaves out?' },
}

export default function FixingDemo() {
  const [ex, setEx] = useState<Example>('loan')
  return (
    <div className="sd">
      <header className="sd-hero">
        <h1>Fixing two kinds of error</h1>
        <div className="btn-row" style={{ margin: '12px 0' }}>
          {(Object.keys(COPY) as Example[]).map((k) => <button key={k} className={`btn ${k === ex ? 'primary' : ''}`} aria-pressed={k === ex} onClick={() => setEx(k)}>{COPY[k].tab}</button>)}
        </div>
        <p>{COPY[ex].line}</p>
        <p className="sd-case">The question: <strong>{COPY[ex].answer}</strong></p>
      </header>
      <Timeline key={ex} rows={ex === 'loan' ? loanRows() : petitionRows()} thinking={null} />
    </div>
  )
}
