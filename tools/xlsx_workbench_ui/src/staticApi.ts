const origFetch = window.fetch.bind(window)
let staticMode = false
const cache = new Map<string, unknown>()

function stableStringify(v: unknown): string {
  if (v === null || typeof v !== 'object') return JSON.stringify(v)
  if (Array.isArray(v)) return '[' + v.map(stableStringify).join(',') + ']'
  const obj = v as Record<string, unknown>
  const keys = Object.keys(obj).sort()
  return '{' + keys.map((k) => JSON.stringify(k) + ':' + stableStringify(obj[k])).join(',') + '}'
}

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

async function loadStatic<T>(file: string): Promise<T> {
  if (cache.has(file)) return cache.get(file) as T
  const r = await origFetch(`/static/${file}`)
  if (!r.ok) throw new Error(`Static snapshot missing: ${file}`)
  const d = await r.json()
  cache.set(file, d)
  return d as T
}

async function handleStatic(urlStr: string, init?: RequestInit): Promise<Response> {
  const u = new URL(urlStr, location.origin)
  const p = u.pathname

  if (p === '/api/info') {
    return jsonResponse(await loadStatic('info.json'))
  }

  if (p === '/api/mcp-call') {
    const body = JSON.parse(String(init?.body || '{}')) as { tool?: string; arguments?: Record<string, unknown> }
    const tool = body.tool || ''
    const args = body.arguments || {}
    const key = `${tool}::${stableStringify(args)}`
    const calls = await loadStatic<Record<string, unknown>>('mcp_calls.json')
    if (calls[key]) return jsonResponse(calls[key])
    // Fallback: match by JSON.stringify(args) with sorted keys loosely (Python json.dumps uses ", " and ": ")
    for (const [k, val] of Object.entries(calls)) {
      const idx = k.indexOf('::')
      if (idx > 0 && k.slice(0, idx) === tool) {
        try {
          if (stableStringify(JSON.parse(k.slice(idx + 2))) === stableStringify(args)) {
            return jsonResponse(val)
          }
        } catch {
          // ignore
        }
      }
    }
    return jsonResponse(
      { error: 'Static demo mode — click any preset button (S1–S5) to inspect pre-computed tool calls, or run python3 tools/xlsx_workbench_server.py locally for custom queries.' },
      400,
    )
  }

  if (p === '/api/search-docx') {
    const body = JSON.parse(String(init?.body || '{}')) as { query?: string }
    const q = (body.query || '').trim()
    const searches = await loadStatic<Record<string, unknown>>('docx_searches.json')
    if (searches[q]) return jsonResponse(searches[q])
    const first = Object.values(searches)[0]
    if (first) return jsonResponse(first)
    return jsonResponse({ error: 'Static demo mode — custom docx searches require the local server.' }, 400)
  }

  return jsonResponse({ error: 'Not found' }, 404)
}

export function installStaticFetchFallback(): void {
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const urlStr = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url
    const isApi = urlStr.startsWith('/api/') || urlStr.startsWith(`${location.origin}/api/`)
    if (!isApi) return origFetch(input, init)

    if (staticMode) return handleStatic(urlStr, init)

    try {
      const r = await origFetch(input, init)
      const ct = r.headers.get('content-type') || ''
      if (!ct.includes('application/json') || r.status === 404 || r.status === 405) {
        staticMode = true
        return handleStatic(urlStr, init)
      }
      return r
    } catch {
      staticMode = true
      return handleStatic(urlStr, init)
    }
  }
}
