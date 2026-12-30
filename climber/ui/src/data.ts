export type Knob = 'k1' | 'b' | 'title' | 'stem' | 'idf' | 'cover' | 'pairs' | 'file' | 'cap' | 'short' | 'abbr' | 'lead' | 'note'
export type Settings = Record<Knob, number>
export type Question = { id: string; q: string; a: string; right: number }
export type Room = { room: string; group: 'dev' | 'test'; files: number; passages: number; points: number; questions: Question[]; reach: boolean[] }
export type Info = { rooms: Room[]; steps: Record<Knob, number[]>; now: Settings; gain: number; drop: number; max: { dev: number; test: number } }
export type Step = { knob: Knob | null; from: number | null; to: number | null; score: number; top10: number; top20: number; any10: number; kept: boolean; blocked?: '' | 'room' | 'lost'; places?: number[][] }
export type Side = { score: number; top10: number; top20: number; places: number[][] }
export type Run = { id: string; from: 'now' | 'random'; knobs: Knob[]; guard: boolean; ruler: number | null; start: Settings; steps: Step[]; since: number; state: 'none' | 'running' | 'done' | 'stopped' | 'failed'; best: Settings | null; test: { now: Side; best: Side; at: string } | null; busy: '' | 'climb' | 'test'; problem: string }
export type Past = { id: string; from: string; state: string; tried: number; knobs: number; guard: boolean; first: number; score: number; test: { now: { top10: number; top20: number }; best: { top10: number; top20: number } } | null }

export const KNOBS: { id: Knob; name: string; does: string; miss?: true; show: (v: number) => string }[] = [
  { id: 'k1', name: 'Repeated words', does: 'How much more a passage counts when it uses a word many times', show: v => String(v) },
  { id: 'b', name: 'Length penalty', does: 'How much long passages are marked down', show: v => String(v) },
  { id: 'title', name: 'File name', does: 'How much a word in the file name counts, next to 1 in the text', show: v => String(v) },
  { id: 'stem', name: 'Word forms', does: 'Treat “consent”, “consents” and “consented” as the same word', show: v => v === 0 ? 'no' : v === 1 ? 'fully' : `${v * 100}%` },
  { id: 'idf', name: 'Rare words', does: 'How much more a rare word counts than a common one', show: v => String(v) },
  { id: 'cover', name: 'All words', does: 'Mark down passages that miss some of the question’s words', show: v => v === 0 ? 'off' : String(v) },
  { id: 'pairs', name: 'Words side by side', does: 'A bonus when two words of the question stand next to each other', show: v => v === 0 ? 'off' : String(v) },
  { id: 'file', name: 'Same file', does: 'A bonus when another passage of the file matches too', show: v => v === 0 ? 'off' : String(v) },
  { id: 'cap', name: 'Passages per file', does: 'The most passages one file may put in the results', show: v => v === 0 ? 'no limit' : String(v) },
  { id: 'short', miss: true, name: 'Short words', does: 'Search for UK, EU, IP or 10 too. Until now, words of two letters were dropped', show: v => v === 0 ? 'off' : String(v) },
  { id: 'abbr', miss: true, name: 'Abbreviations', does: 'MFH also finds “Marchetti Family Holdings”', show: v => v === 0 ? 'off' : String(v) },
  { id: 'lead', miss: true, name: 'File opening', does: 'Count the words at the start of a file for all its passages', show: v => v === 0 ? 'off' : String(v) },
  { id: 'note', miss: true, name: 'Column descriptions', does: 'Mark down passages that only describe the columns of a spreadsheet', show: v => v === 0 ? 'off' : `−${v * 100}%` },
]
export const KNOB = Object.fromEntries(KNOBS.map(k => [k.id, k])) as Record<Knob, typeof KNOBS[number]>
export const pct = (x: number, d = 1) => `${(100 * x).toFixed(d)}%`
export const points = (x: number, d = 1) => `${x < 0 ? '−' : '+'}${Math.abs(100 * x).toFixed(d)}`
export const roomName = (s: string) => { const t = s.replace(/-/g, ' ').replace(/\bpe\b/, 'PE'); return t[0].toUpperCase() + t.slice(1) }
export const num = (n: number) => n.toLocaleString('en-US')

let staticMode = false
let staticActiveId = ''
const staticCache = new Map<string, unknown>()

async function staticJson<T>(file: string): Promise<T> {
  if (staticCache.has(file)) return staticCache.get(file) as T
  const r = await fetch(`/static/${file}`)
  if (!r.ok) throw new Error(`Static snapshot missing: ${file}`)
  const data = await r.json()
  staticCache.set(file, data)
  return data as T
}

async function staticCall<T>(path: string, body?: unknown): Promise<T> {
  const [route, query = ''] = path.split('?')
  if (route === '/api/info') return staticJson<T>('info.json')
  if (route === '/api/runs') return staticJson<T>('runs.json')
  if (route === '/api/run') {
    const runs = await staticJson<Past[]>('runs.json')
    const id = staticActiveId || runs[0]?.id || ''
    if (!id) return { id: '', steps: [], since: 0, state: 'none', test: null, busy: '', problem: '' } as unknown as T
    const run = await staticJson<Run>(`run_${id}.json`)
    const params = new URLSearchParams(query)
    const reqId = params.get('id') || ''
    const since = reqId === run.id ? Number(params.get('since') || '0') : 0
    return { ...run, steps: run.steps.slice(since), since, busy: '', problem: '' } as unknown as T
  }
  if (route === '/api/open') {
    const id = (body as { id?: string } | undefined)?.id || ''
    if (!id) throw new Error('That run is not there.')
    await staticJson<Run>(`run_${id}.json`)
    staticActiveId = id
    return { ok: true } as unknown as T
  }
  throw new Error('Static demo mode — live climbing and testing require the local server: python3 climber/server.py')
}

export async function call<T>(path: string, body?: unknown): Promise<T> {
  if (staticMode) return staticCall<T>(path, body)
  let r: Response
  try { r = await fetch(path, body === undefined ? undefined : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) }
  catch {
    staticMode = true
    return staticCall<T>(path, body)
  }
  const ct = r.headers.get('content-type') || ''
  if (!ct.includes('application/json')) {
    staticMode = true
    return staticCall<T>(path, body)
  }
  const x = await r.json().catch(() => ({}))
  if (!r.ok) {
    if (r.status === 404 || r.status === 405) {
      staticMode = true
      return staticCall<T>(path, body)
    }
    throw new Error(x.error || `Error ${r.status}`)
  }
  return x
}

/** Everything the page shows after the first n tries. */
export function at(run: Run, n: number) {
  const s: Settings = { ...run.start }; let best = run.steps[0], places = best.places!, last = 0
  for (let i = 1; i < n; i++) { const x = run.steps[i]; if (x.kept && x.knob) { s[x.knob] = x.to!; best = x; places = x.places ?? places; last = i } }
  return { settings: s, best, places, since: run.steps.slice(last + 1, n), now: run.steps[n - 1] }
}
