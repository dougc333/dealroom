let staticMode = false
const cache = new Map<string, unknown>()

async function loadStatic<T>(file: string): Promise<T> {
  if (cache.has(file)) return cache.get(file) as T
  const r = await fetch(`/static/${file}`)
  if (!r.ok) throw new Error(`Static snapshot not available (${file}). Run python3 search_app/server.py for live queries.`)
  const data = await r.json()
  cache.set(file, data)
  return data as T
}

function stableStringify(v: unknown): string {
  if (v === null || typeof v !== 'object') return JSON.stringify(v)
  if (Array.isArray(v)) return '[' + v.map(stableStringify).join(',') + ']'
  const obj = v as Record<string, unknown>
  const keys = Object.keys(obj).sort()
  return '{' + keys.map((k) => JSON.stringify(k) + ':' + stableStringify(obj[k])).join(',') + '}'
}

async function staticApi<T>(url: string, body?: unknown): Promise<T> {
  const u = new URL(url, location.origin)
  const p = u.pathname

  if (body !== undefined) {
    if (p === '/api/xlsx/tool') {
      const b = body as { tool?: string; args?: Record<string, unknown> }
      const tool = b.tool || ''
      const args = b.args || {}
      const tools = await loadStatic<Record<string, unknown>>('xlsx_tools.json')
      const target = stableStringify(args)
      for (const [k, val] of Object.entries(tools)) {
        const idx = k.indexOf('::')
        if (idx > 0 && k.slice(0, idx) === tool) {
          try {
            if (stableStringify(JSON.parse(k.slice(idx + 2))) === target) return val as T
          } catch { /* ignore */ }
        }
      }
      throw new Error('Static demo mode — custom workbook/SQL calls require the local server: python3 search_app/server.py')
    }
    throw new Error('Static demo mode — live runs and tool calls require the local server: python3 search_app/server.py')
  }

  if (p === '/api/state') return loadStatic<T>('state.json')
  if (p === '/api/benchmark') return loadStatic<T>('benchmark.json')
  if (p === '/api/summary') return loadStatic<T>('summary.json')
  if (p === '/api/failures') return loadStatic<T>('failures.json')
  if (p === '/api/questions') return loadStatic<T>('questions.json')
  if (p === '/api/extraction') return loadStatic<T>('extraction.json')
  if (p === '/api/rooms') return loadStatic<T>('rooms.json')
  if (p === '/api/excel') return loadStatic<T>('excel.json')
  if (p === '/api/lab') return loadStatic<T>('lab.json')
  if (p === '/api/agent') return loadStatic<T>('agent.json')
  if (p === '/api/try/questions') return loadStatic<T>('try_questions.json')
  if (p === '/api/xlsx/books') return loadStatic<T>('xlsx_books.json')
  if (p === '/api/xlsx/queries') return loadStatic<T>('xlsx_queries.json')
  if (p === '/api/xlsx/search') {
    const q = (u.searchParams.get('q') || '').trim()
    const id = (u.searchParams.get('id') || '').trim()
    const map = await loadStatic<Record<string, unknown>>('xlsx_search.json')
    const hit = map[`${q}|${id}`]
      ?? Object.entries(map).find(([k]) => k.startsWith(`${q}|`) || (id && k.endsWith(`|${id}`)))?.[1]
    if (hit) return hit as T
    throw new Error('Static demo mode — pick a question from the dropdown above, or run python3 search_app/server.py for custom queries.')
  }
  if (p === '/api/bm25/example') return loadStatic<T>('bm25_example.json')

  if (p === '/api/bm25') {
    const q = u.searchParams.get('q') || ''
    const clue = u.searchParams.get('clue') || ''
    const steps = await loadStatic<Record<string, unknown>>('bm25_steps.json')
    const hit = steps[`${q}|${clue}`]
    if (hit) return hit as T
    throw new Error('Static demo mode — custom BM25 queries require the local server: python3 search_app/server.py')
  }
  if (p === '/api/bm25/clues') {
    const pid = u.searchParams.get('p') || ''
    const clues = await loadStatic<Record<string, unknown>>('bm25_clues.json')
    return (clues[pid] ?? []) as T
  }

  if (p === '/api/boxes') {
    const method = u.searchParams.get('method') || 'bm25'
    const key = u.searchParams.get('key') || `${method}|0|0|0`
    const answers = u.searchParams.get('answers') === '1'
    const idx = await loadStatic<Record<string, { keys: { key: string; answers: boolean; file: string }[] }>>('boxes/index.json')
    const entries = idx[method]?.keys ?? []
    const exact = entries.find(e => e.key === key && e.answers === answers)
      ?? entries.find(e => e.key === key)
      ?? entries[0]
    if (exact) return loadStatic<T>(`boxes/${exact.file}`)
    throw new Error('Static snapshot missing for this model combination.')
  }

  const runMatch = p.match(/^\/api\/run\/([\w-]+)$/)
  if (runMatch) {
    return loadStatic<T>(`runs/${runMatch[1]}.json`)
  }

  throw new Error('Static demo mode — this endpoint requires the local server: python3 search_app/server.py')
}

export async function api<T>(url: string, body?: unknown): Promise<T> {
  if (staticMode) return staticApi<T>(url, body)
  let r: Response
  try {
    r = await fetch(url, body === undefined ? undefined : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  } catch {
    staticMode = true
    return staticApi<T>(url, body)
  }
  const ct = r.headers.get('content-type') || ''
  if (!ct.includes('application/json')) {
    staticMode = true
    return staticApi<T>(url, body)
  }
  const d = await r.json().catch(() => ({ error: `The server answered ${r.status}.` }))
  if (!r.ok) {
    if (r.status === 404 || r.status === 405) {
      staticMode = true
      return staticApi<T>(url, body)
    }
    throw new Error(d.error ?? `The server answered ${r.status}.`)
  }
  return d
}
