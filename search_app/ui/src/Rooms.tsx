import { useCallback, useEffect, useState } from 'react'
import { api } from './api'

type Key = 'bm25' | 'embed' | 'rerank' | 'all'
type Room = { room: string; files: number; passages: number; points: number; n: number; setups: Partial<Record<Key, Record<string, number>>>; why: Record<'wording' | 'context' | 'crowded', number>; packed: boolean; models: { embed: string; rerank: string } | null }
const SETUPS: [Key, string][] = [['bm25', 'BM25'], ['embed', '+ embedding'], ['rerank', '+ reranker'], ['all', 'All three']], TOP = [1, 5, 10, 20, 50, 100]

export default function Rooms() {
  const [d, setD] = useState<Room[] | null>(null), [err, setErr] = useState(''), [k, setK] = useState(10), [say, setSay] = useState(''), [bad, setBad] = useState(false)
  const load = useCallback(() => api<{ rooms: Room[] }>('/api/rooms').then(x => setD(x.rooms)).catch(e => setErr(e.message)), [])
  useEffect(() => { load() }, [load])
  const take = async (f?: File) => {
    if (!f) return
    setSay('Checking the file…'); setBad(false)
    try { let x: unknown; try { x = JSON.parse(await f.text()) } catch { throw new Error('That isn’t a results file. Choose the results file from the notebook.') }
      const r = await api<{ added: string[]; room?: boolean }>('/api/lab/import', x); await load(); setSay(r.room ? `Saved the results of ${r.added[0]}.` : 'That file holds other results. They were saved for the Compare page.') }
    catch (e) { setBad(true); setSay((e as Error).message) }
  }
  if (!d) return <p className={err ? 'note bad' : 'soft'}>{err || 'Loading…'}</p>
  if (!d.length) return <p className="note">No rooms yet. Run: <code>python3 search_app/rooms.py all</code></p>
  const pc = (r: Room, s: Key, t = k) => (r.setups[s] ? Math.round(100 * r.setups[s]![t] / r.n) : null), rooms = d.filter(r => !r.room.endsWith('-full')), sorted = [...d].sort((a, b) => pc(b, 'bm25')! - pc(a, 'bm25')!), base = rooms.map(r => pc(r, 'bm25')!), total = rooms.reduce((s, r) => s + r.n, 0), mean = Math.round(100 * rooms.reduce((s, r) => s + r.setups.bm25![k], 0) / total), packed = d.filter(r => r.packed && !r.models), done = rooms.filter(r => r.setups.all).length
  return <>
    <div className="paper versus"><b className="ok1">BM25 works about equally well in all {rooms.length} rooms</b><span>Right passage in the first {k}: {mean}% overall, from {Math.min(...base)}% to {Math.max(...base)}% per room. {total.toLocaleString('en-US')} questions.</span><span>{done < rooms.length ? `The embedding and the reranker have been tested in ${done === 1 ? 'one room' : `${done} rooms`} so far.` : 'All setups have been tested in every room.'}</span></div>
    <div className="row" role="group" aria-label="How many passages"><span>Right passage in the first:</span>{TOP.map(t => <button key={t} aria-pressed={k === t} onClick={() => setK(t)}>{t}</button>)}</div>
    <div className="scroll"><table><thead><tr><th>Room</th><th>Files</th><th>Questions</th>{SETUPS.map(([s, n]) => <th key={s}>{n}</th>)}</tr></thead><tbody>{sorted.map(r => { const m = Math.max(...SETUPS.map(([s]) => pc(r, s) ?? 0)); return <tr key={r.room}><td>{r.room.endsWith('-full') ? <><b>media-recap</b> <small>searched with full questions</small></> : r.room}</td><td>{r.files.toLocaleString('en-US')}</td><td>{r.n}</td>{SETUPS.map(([s]) => { const x = pc(r, s); return <td key={s} className={x === null ? 'soft' : x === m && r.setups.embed ? 'top' : ''}>{x === null ? 'not run' : `${x}%`}</td> })}</tr> })}</tbody></table></div>
    <p className="soft">The questions are made by rule from each room’s grading points, the same way as for media-recap. Points whose fact can’t be found in one passage are left out, so these numbers don’t say how well a full report would score.</p>

    <section><h2>Why passages are missed</h2><p>Questions where BM25 doesn’t have the right passage in its first 100.</p><div className="scroll"><table><thead><tr><th>Room</th><th>Missed</th><th>Other words</th><th>Context lost</th><th>Crowded out</th></tr></thead><tbody>{sorted.filter(r => rooms.includes(r)).map(r => { const s = r.why.wording + r.why.context + r.why.crowded; return <tr key={r.room}><td>{r.room}</td><td>{s} <small>{Math.round(100 * s / r.n)}%</small></td><td>{r.why.wording}</td><td>{r.why.context}</td><td>{r.why.crowded}</td></tr> })}</tbody></table></div>
      <p>“Other words” is the kind an embedding can fix.</p></section>

    <section><h2>Test the embedding and the reranker in another room</h2><ol className="fly"><li>Download <a href="/api/rooms/notebook">the notebook</a>{packed.map(r => <span key={r.room}> and <a href={`/api/rooms/${r.room}`}>the {r.room} file</a></span>)}.</li><li>Upload the notebook to <a href="https://colab.research.google.com/#create=false" target="_blank" rel="noreferrer">Colab</a>, choose a GPU, then Run all. Give it the room file when it asks.</li><li>Load the results file here:</li></ol>
      <label className="pick1">Results file<input type="file" accept=".json,application/json" onChange={e => { take(e.target.files?.[0]); e.target.value = '' }} /></label>{say && <p className={bad ? 'note bad' : 'note'} role="status">{say}</p>}
      <details className="why"><summary>Make the file for one more room</summary><p>Free. Put the name of the room at the end of both lines.</p><p><code>python3 /Users/dc/dealroom/search_app/rooms.py oil-gas-horizontal-merger</code></p><p><code>python3 /Users/dc/dealroom/search_app/rooms.py pack oil-gas-horizontal-merger</code></p></details></section>
  </>
}
