import { useEffect, useState } from 'react'
import { api } from './api'
import { NAME, type Call } from './types'

const STEP: Record<string, string> = { plan: 'Choose the first searches', read: 'Read a passage', answer: 'Write the answer' }

/** The stored prompts and replies of a run, newest filter first. `size` makes it load again while a run goes on. */
export function Calls({ folder, run, method, question, passage, size, title, open = false }: { folder: 'runs' | 'lab_runs'; run: string; method?: string; question?: string; passage?: number; size?: number; title: string; open?: boolean }) {
  const [on, setOn] = useState(open), [list, setList] = useState<Call[] | null>(null), [err, setErr] = useState(''), [more, setMore] = useState(20)
  const ask = new URLSearchParams(Object.entries({ method, question, passage: passage === undefined ? undefined : String(passage) }).filter((x): x is [string, string] => !!x[1])).toString()
  useEffect(() => { setList(null) }, [run, ask])
  useEffect(() => { if (!on) return; let off = false; api<Call[]>(`/api/calls/${folder}/${run}?${ask}`).then(d => { if (!off) { setList(d); setErr('') } }).catch(e => { if (!off) setErr(e.message) }); return () => { off = true } }, [on, folder, run, ask, size])
  return <details className="why" open={on} onToggle={e => setOn(e.currentTarget.open)}><summary>{title}</summary>
    {err && <p className="hit">{err}</p>}{!err && !list && <p className="soft">Loading…</p>}
    {list && !list.length && <p className="soft">Nothing stored. Only Fireworks runs have prompts, and only runs made since this was added.</p>}
    {list?.slice(0, more).map((c, i) => <details key={c.at + i} className="call" open={list.length === 1}><summary><b>{STEP[c.step] ?? c.step}</b> <span>{[c.method && NAME[c.method], c.file, c.error ? 'failed' : c.cached ? 'from the cache, no cost' : `${c.tokens_in} tokens in, ${c.tokens_out} out, ${c.seconds} s`].filter(Boolean).join(' · ')}</span></summary>
      <p className="soft">{c.model.split('/').at(-1)}, {c.at.replace('T', ' ')}{c.usd ? `, $${c.usd.toFixed(5)}` : ''}</p>
      <h4>Instructions</h4><pre tabIndex={0}>{c.system}</pre><h4>Prompt</h4><pre tabIndex={0}>{c.prompt}</pre>{c.thinking && <><h4>Thinking</h4><pre tabIndex={0}>{c.thinking}</pre></>}
      <h4>Reply</h4><pre tabIndex={0} className={c.error ? 'hit' : ''}>{c.error || c.reply || 'Empty.'}</pre>{c.finish === 'length' && <p className="hit">The reply was cut off at {c.tokens_out} tokens.</p>}</details>)}
    {list && list.length > more && <button onClick={() => setMore(more + 100)}>Show more of {list.length}</button>}</details>
}

type Sent = { step: string; times: string; system: string; prompt: string; back: string; use: string }
/** What a run would send, before anything is sent. */
export function Preview({ question }: { question: string }) {
  const [on, setOn] = useState(false), [list, setList] = useState<Sent[] | null>(null), [err, setErr] = useState('')
  useEffect(() => { if (!on) return; let off = false; const t = setTimeout(() => api<Sent[]>('/api/preview?q=' + encodeURIComponent(question)).then(d => { if (!off) { setList(d); setErr('') } }).catch(e => { if (!off) setErr(e.message) }), 400); return () => { off = true; clearTimeout(t) } }, [on, question])
  return <details className="why" open={on} onToggle={e => setOn(e.currentTarget.open)}><summary>See what will be sent to the model, before you run anything</summary>
    <p>A run makes three kinds of calls. These are the real prompts for your question. Opening this sends nothing and costs nothing.</p>{err && <p className="hit">{err}</p>}
    {list?.map((c, i) => <details key={c.step} className="call"><summary><b>{i + 1}. {STEP[c.step]}</b> <span>{c.times}</span></summary><h4>Instructions</h4><pre tabIndex={0}>{c.system}</pre><h4>Prompt</h4><pre tabIndex={0}>{c.prompt}</pre><h4>What it should send back</h4><pre>{c.back}</pre><p><b>What happens with it:</b> {c.use}</p></details>)}</details>
}
