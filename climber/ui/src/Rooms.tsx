import { useState } from 'react'
import { Info, Room, num, pct, roomName } from './data'

export type Pair = { before: number[]; after: number[] } | null
export type Kind = 'stays' | 'won' | 'lost' | 'missed' | 'never'
export const KINDS: { id: Kind; name: string }[] = [{ id: 'won', name: 'Won' }, { id: 'stays', name: 'Right before and now' }, { id: 'lost', name: 'Lost' }, { id: 'missed', name: 'Still missed' }, { id: 'never', name: 'Out of reach' }]
export const kind = (r: Room, p: Pair, i: number): Kind => !r.reach[i] ? 'never' : p!.after[i] <= 10 ? (p!.before[i] <= 10 ? 'stays' : 'won') : p!.before[i] <= 10 ? 'lost' : 'missed'
const share = (x: number[]) => x.filter(v => v <= 10).length / x.length

function Dots({ room, pair }: { room: Room; pair: Pair }) {
  const cols = 40, s = 10, d: Record<string, string> = {}
  room.questions.forEach((_, i) => { const k = pair ? kind(room, pair, i) : 'dark'; d[k] = (d[k] ?? '') + `M${i % cols * s},${Math.floor(i / cols) * s}h8v8h-8z` })
  return <svg className="dots" viewBox={`0 0 ${cols * s - 2} ${Math.ceil(room.questions.length / cols) * s - 2}`} role="img" aria-label={`${room.questions.length} questions`}>{Object.entries(d).map(([k, path]) => <path key={k} className={k} d={path} />)}</svg>
}

export function Rooms({ info, group, pairs, open }: { info: Info; group: 'dev' | 'test'; pairs: Record<string, Pair>; open: (room: string) => void }) {
  return <div className="rooms">{info.rooms.filter(r => r.group === group).map(r => {
    const p = pairs[r.room]
    return <section key={r.room} className="room"><header><button className="plain" onClick={() => open(r.room)}>{roomName(r.room)}</button><span>{p ? <>{pct(share(p.before), 0)} → <strong>{pct(share(p.after), 0)}</strong></> : 'not scored'}</span></header>
      <Dots room={r} pair={p} /><small className="soft">{num(r.questions.length)} questions, {num(r.files)} files, {num(r.passages)} passages</small></section>
  })}</div>
}

export function Key({ info, pairs, group }: { info: Info; pairs: Record<string, Pair>; group: 'dev' | 'test' }) {
  const n: Record<string, number> = {}
  info.rooms.filter(r => r.group === group).forEach(r => { const p = pairs[r.room]; if (p) r.questions.forEach((_, i) => { const k = kind(r, p, i); n[k] = (n[k] ?? 0) + 1 }) })
  return <p className="key">{KINDS.map(k => <span key={k.id}><i className={`k ${k.id}`} />{k.name}{Object.keys(n).length > 0 && <> <b>{num(n[k.id] ?? 0)}</b></>}</span>)}</p>
}

const place = (v: number) => v > 100 ? 'not in the first 100' : `place ${v}`
export function Questions({ info, pairs, room, pick }: { info: Info; pairs: Record<string, Pair>; room: string; pick: (r: string) => void }) {
  const [show, setShow] = useState<Kind | 'all'>('all'), [word, setWord] = useState(''), [more, setMore] = useState(50)
  const r = info.rooms.find(x => x.room === room)!, p = pairs[room]
  const rows = r.questions.map((q, i) => ({ ...q, i, k: p ? kind(r, p, i) : null })).filter(q => (show === 'all' || !p || q.k === show) && (q.q + ' ' + q.a).toLowerCase().includes(word.toLowerCase()))
  return <>
    <p>Each question comes from a grading point of the benchmark. The known answer tells which passages are right. The search only gets the question.</p>
    <div className="row"><label>Room <select value={room} onChange={e => { pick(e.target.value); setMore(50) }}>{(['dev', 'test'] as const).map(g => <optgroup key={g} label={g === 'dev' ? 'Dev rooms' : 'Test rooms'}>{info.rooms.filter(x => x.group === g).map(x => <option key={x.room} value={x.room}>{roomName(x.room)}</option>)}</optgroup>)}</select></label>
      <label>Show <select value={p ? show : 'all'} disabled={!p} onChange={e => { setShow(e.target.value as Kind); setMore(50) }}><option value="all">All questions</option>{KINDS.map(k => <option key={k.id} value={k.id}>{k.name}</option>)}</select></label>
      <label>Find <input type="search" value={word} onChange={e => setWord(e.target.value)} /></label><span className="soft">{num(rows.length)} questions</span></div>
    {!p && <p className="soft">{r.group === 'test' ? 'This is a test room. Its results appear after you score the test rooms.' : 'Results appear after a climb.'}</p>}
    <div className="wide"><table><thead><tr><th>Question</th><th>Known answer</th><th>Right passages</th>{p && <><th>At the start</th><th>Now</th></>}</tr></thead>
      <tbody>{rows.slice(0, more).map(q => <tr key={q.id}><td>{q.q}</td><td>{q.a}</td><td className="n">{q.right}</td>{p && <><td>{place(p.before[q.i])}</td><td><i className={`k ${q.k}`} /> {place(p.after[q.i])}</td></>}</tr>)}</tbody></table></div>
    {!rows.length && <p className="soft">No questions match.</p>}
    {rows.length > more && <button onClick={() => setMore(more + 100)}>Show more</button>}
  </>
}
