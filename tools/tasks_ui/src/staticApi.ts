const origFetch = window.fetch.bind(window)
let staticMode = false
const cache = new Map<string, unknown>()

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

async function loadStatic(file: string): Promise<Response> {
  if (cache.has(file)) return jsonResponse(cache.get(file))
  const r = await origFetch(`/static/${file}`)
  if (!r.ok) return jsonResponse({ error: `Static snapshot missing: ${file}` }, 404)
  const data = await r.json()
  cache.set(file, data)
  return jsonResponse(data)
}

async function handleStatic(urlStr: string, init?: RequestInit): Promise<Response> {
  const method = (init?.method || 'GET').toUpperCase()
  const u = new URL(urlStr, location.origin)
  const p = u.pathname

  if (method !== 'GET') {
    return jsonResponse(
      { error: 'Static demo mode — live runs require the local server: python3 tools/tasks_server.py' },
      400,
    )
  }

  if (p === '/api/health') return jsonResponse({ ok: true, ledger_total_usd: 0, engine: { mode: 'static' } })
  if (p === '/api/tasks') return loadStatic('tasks.json')
  if (p === '/api/workers') return loadStatic('workers.json')
  if (p === '/api/mcp/trajectories') return loadStatic('trajectories.json')
  if (p === '/api/triage/runs') return jsonResponse({ runs: [], engine: { mode: 'static' } })

  if (p === '/api/eval/runs') {
    const slug = u.searchParams.get('slug')
    const r = await loadStatic('eval_runs.json')
    if (!r.ok || !slug) return r
    const d = await r.json()
    return jsonResponse({
      ...d,
      runs: (d.runs || []).filter((x: { slug?: string }) => x.slug === slug),
    })
  }

  let m = p.match(/^\/api\/tasks\/([^/]+)\/detail$/)
  if (m) return loadStatic(`task_detail/${decodeURIComponent(m[1])}.json`)

  m = p.match(/^\/api\/eval\/runs\/([^/]+)$/)
  if (m) return loadStatic(`eval_run/${decodeURIComponent(m[1])}.json`)

  m = p.match(/^\/api\/mcp\/trajectories\/([^/]+)$/)
  if (m) return loadStatic(`trajectory/${decodeURIComponent(m[1])}.json`)

  m = p.match(/^\/api\/triage\/runs\/([^/]+)$/)
  if (m) return loadStatic(`triage_run/${decodeURIComponent(m[1])}.json`)

  return jsonResponse(
    { error: 'Static demo mode — this endpoint requires the local server: python3 tools/tasks_server.py' },
    404,
  )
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
