import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

interface TaskSummary {
  slug: string
  task_id: string
  category: string
  title: string
  work_type: string
  tags: string[]
  instructions: string
  deliverables: string[]
  documents_dir: string
  doc_count: number
  total_mb: number
  extensions: Record<string, number>
  criteria_count: number
  issue_criteria: number
  distractor_criteria: number
  has_cached_manifest: boolean
  mode: 'single_tier' | 'two_tier_vdr'
  est_triggered_docs: number
  est_triage_usd: number
}

interface BatchRecord {
  batch_id: number
  doc_count: number
  windows: number
  est_usd: number
  actual_usd: number
  status: string
  cards_found: number
  red_flags: number
  cross_checks: number
  cleared: number
  heartbeat_note: string
  error: string
}

interface TriageEvent {
  ts: string
  type: string
  detail: string
}

interface TriageRunState {
  run_id: string
  task_id: string
  workflow_name: string
  engine: string
  temporalio_installed: boolean
  status: string
  total_docs: number
  candidate_docs: number
  skipped_routine_docs: number
  total_windows: number
  est_total_usd: number
  spent_usd: number
  remaining_budget_usd: number
  batches_total: number
  batches_completed: number
  batches_skipped_budget: number
  batches_cancelled: number
  cards_found: number
  red_flags: number
  cross_checks: number
  cleared: number
  config: {
    batch_size: number
    max_concurrency: number
    max_budget_usd: number
    use_trigger_filter: boolean
    dry_run: boolean
    model: string
  }
  batches: BatchRecord[]
  events: TriageEvent[]
  error: string
}

interface TaskDetail {
  slug: string
  task_id: string
  title: string
  instructions: string
  deliverables: string[]
  criteria_count: number
  criteria_preview: Array<{ id: string; title: string; deliverables: string[]; kind: string }>
  manifest: { compact_markdown: string; estimated_tokens: number; from_cache: boolean } | null
  runs: Array<Partial<TriageRunState>>
}

interface EstimateResult {
  total_docs: number
  use_trigger_filter: boolean
  candidate_count: number
  skipped_routine_count: number
  total_windows: number
  est_input_tokens: number
  est_output_tokens: number
  est_usd: number
}

interface McpTrajectorySummary {
  run_id: string
  trajectory_type?: 'full_reasoning' | 'mcp_wire'
  label: string
  client_name: string
  started_at: string
  updated_at: string
  step_count: number
  reasoning_steps?: number
  thinking_tokens?: number
  tool_calls?: number
  error_count: number
  total_duration_ms: number
  tools_used: string[]
  run_dir: string
  trajectory_file: string
}

interface McpTrajectoryEvent {
  step: number
  ts: string
  run_id: string
  kind?: 'stage' | 'user' | 'assistant' | 'compaction' | 'tool_call' | 'tool_result' | 'error'
  source?: string
  turn?: number | null
  prompt_tokens?: number | null
  completion_tokens?: number | null
  thinking_tokens?: number | null
  thinking?: string
  req_id?: unknown
  tool: string
  args: Record<string, unknown>
  status?: string
  duration_ms: number
  is_error: boolean
  result_bytes: number
  preview?: string
  content?: string
  result_preview?: string
  result_text?: string
}

interface McpTrajectoryDetail extends McpTrajectorySummary {
  events: McpTrajectoryEvent[]
}

interface WorkerProfile {
  worker_id: string
  name: string
  runtime: 'vllm' | 'llama.cpp' | 'api' | string
  hardware: string
  model: string
  alt_models: string[]
  task_queue: string
  endpoint_url: string
  max_concurrency: number
  enabled: boolean
  temporal_address: string
  temporal_namespace: string
  status: 'online' | 'configured' | 'stale' | 'drained' | string
  last_heartbeat: string | null
  vram_gb: number | null
  ram_gb: number | null
  batches_completed: number
  notes: string
}

interface LedgerEntry {
  timestamp: string
  cache_key?: string
  model: string
  tag: string
  prompt_tokens: number
  completion_tokens: number
  reasoning_tokens?: number
  has_thinking?: boolean
  finish_reason: string
  cost_usd: number
  elapsed_sec: number
}

interface LlmCallDetail {
  cache_key: string
  model: string
  tag: string
  prompt_tokens: number
  completion_tokens: number
  reasoning_tokens: number
  thinking: string
  visible: string
}

interface EvalRunRecord {
  run_id: string
  task_slug: string
  task_id: string
  status: 'running' | 'completed' | 'failed' | string
  mode?: string
  eval_slice?: number | null
  checks_passed: number
  checks_total: number
  summary?: {
    total?: number
    passed?: number
    pass_rate?: number
    issue_recall?: { passed: number; total: number }
    distractor_precision?: { passed: number; total: number }
  }
  verdicts?: Array<{ id: string; title: string; passed: boolean; evidence: string; reason: string }>
  checks?: Array<{ name: string; passed: boolean; detail: string }>
  new_usd?: number
  elapsed_seconds?: number
  current_stage?: string
  stages?: Array<{ stage: string; status: string; detail: string; duration_ms?: number }>
  error?: string
  recent_ledger?: LedgerEntry[]
}

type TabKey = 'triage' | 'manifest' | 'rubric' | 'trajectory' | 'workers'

export default function App() {
  const [tasks, setTasks] = useState<TaskSummary[]>([])
  const [engineInfo, setEngineInfo] = useState<{ active_engine: string; temporalio_installed: boolean } | null>(null)
  const [ledgerUsd, setLedgerUsd] = useState<number>(0)
  const [filterText, setFilterText] = useState('')
  const [selectedSlug, setSelectedSlug] = useState<string>('')
  const [detail, setDetail] = useState<TaskDetail | null>(null)
  const [tab, setTab] = useState<TabKey>('triage')

  // Triage Workflow Controls
  const [batchSize, setBatchSize] = useState(5)
  const [maxConcurrency, setMaxConcurrency] = useState(4)
  const [maxBudgetUsd, setMaxBudgetUsd] = useState(1.5)
  const [useTriggerFilter, setUseTriggerFilter] = useState(true)
  const [dryRun, setDryRun] = useState(true)
  const [modelName, setModelName] = useState('Qwen/Qwen3-32B-AWQ')
  const [taskQueue, setTaskQueue] = useState('dealroom-triage')

  // Worker Pool (Colab / Temporal) state
  const [workers, setWorkers] = useState<WorkerProfile[]>([])
  const [bootstrapScript, setBootstrapScript] = useState<{ worker_id: string; script: string } | null>(null)
  const [copiedId, setCopiedId] = useState<string>('')
  const [newWorkerId, setNewWorkerId] = useState('')
  const [newWorkerRuntime, setNewWorkerRuntime] = useState<'vllm' | 'llama.cpp' | 'api'>('vllm')
  const [newWorkerModel, setNewWorkerModel] = useState('Qwen/Qwen3-32B-AWQ')
  const [newWorkerQueue, setNewWorkerQueue] = useState('llm-colab-a100')
  const [newTemporalAddr, setNewTemporalAddr] = useState('quickstart-dougchang-c1d4bacb.jqhur.tmprl.cloud:7233')

  // Live Solve & Eval state
  const [evalSlice, setEvalSlice] = useState<number>(10)
  const [evalUseAgent, setEvalUseAgent] = useState<boolean>(true)
  const [evalRuns, setEvalRuns] = useState<EvalRunRecord[]>([])
  const [activeEval, setActiveEval] = useState<EvalRunRecord | null>(null)
  const [recentLedger, setRecentLedger] = useState<LedgerEntry[]>([])
  const [evalStarting, setEvalStarting] = useState<boolean>(false)
  const [expandedLedgerKey, setExpandedLedgerKey] = useState<string>('')
  const [ledgerDetailCache, setLedgerDetailCache] = useState<Record<string, LlmCallDetail | { error: string }>>({})

  const toggleLedgerCall = async (le: LedgerEntry, rowKey: string) => {
    if (expandedLedgerKey === rowKey) {
      setExpandedLedgerKey('')
      return
    }
    setExpandedLedgerKey(rowKey)
    if (ledgerDetailCache[rowKey]) return
    const params = new URLSearchParams()
    if (le.cache_key) params.set('key', le.cache_key)
    params.set('pt', String(le.prompt_tokens))
    params.set('ct', String(le.completion_tokens))
    try {
      const r = await fetch(`/api/llm/call?${params.toString()}`)
      const data = await r.json()
      setLedgerDetailCache((prev) => ({ ...prev, [rowKey]: r.ok ? data : { error: data.error || 'Not found in cache' } }))
    } catch (err) {
      setLedgerDetailCache((prev) => ({ ...prev, [rowKey]: { error: String(err) } }))
    }
  }

  const [estimate, setEstimate] = useState<EstimateResult | null>(null)
  const [estimating, setEstimating] = useState(false)
  const [activeRun, setActiveRun] = useState<TriageRunState | null>(null)
  const [manifestLoading, setManifestLoading] = useState(false)
  const [manifestData, setManifestData] = useState<{ compact_markdown: string; estimated_tokens: number; from_cache: boolean } | null>(null)
  const [errMsg, setErrMsg] = useState<string>('')

  // MCP Trajectory state
  const [trajectories, setTrajectories] = useState<McpTrajectorySummary[]>([])
  const [selectedRunId, setSelectedRunId] = useState<string>('')
  const [trajectoryDetail, setTrajectoryDetail] = useState<McpTrajectoryDetail | null>(null)
  const [livePoll, setLivePoll] = useState<boolean>(true)
  const [demoRunning, setDemoRunning] = useState<boolean>(false)
  const [expandedSteps, setExpandedSteps] = useState<Record<number, boolean>>({})

  const loadTasks = useCallback(async () => {
    const res = await fetch('/api/tasks')
    const data = await res.json()
    setTasks(data.tasks || [])
    setEngineInfo(data.engine || null)
    setLedgerUsd(data.ledger_total_usd || 0)
    if (!selectedSlug && data.tasks?.length) {
      setSelectedSlug(data.tasks[0].slug)
    }
  }, [selectedSlug])

  useEffect(() => {
    loadTasks().catch((e) => setErrMsg(String(e)))
  }, [loadTasks])

  useEffect(() => {
    if (!selectedSlug) return
    setErrMsg('')
    setEstimate(null)
    setDetail(null)
    setManifestData(null)
    setActiveRun(null)
    fetch(`/api/tasks/${encodeURIComponent(selectedSlug)}/detail`)
      .then((r) => r.json())
      .then((d: TaskDetail) => {
        setDetail(d)
        setManifestData(d.manifest || null)
        // Load latest run if present
        if (d.runs && d.runs.length > 0 && d.runs[0].run_id) {
          fetch(`/api/triage/runs/${encodeURIComponent(d.runs[0].run_id)}`)
            .then((rr) => rr.json())
            .then((rs) => setActiveRun(rs))
            .catch(() => {})
        }
      })
      .catch((e) => setErrMsg(String(e)))
  }, [selectedSlug])

  // Poll active workflow while scanning/running/paused
  useEffect(() => {
    if (!activeRun) return
    if (!['scanning', 'running', 'paused'].includes(activeRun.status)) return
    const timer = setInterval(() => {
      fetch(`/api/triage/runs/${encodeURIComponent(activeRun.run_id)}`)
        .then((r) => r.json())
        .then((rs: TriageRunState) => setActiveRun(rs))
        .catch(() => {})
    }, 600)
    return () => clearInterval(timer)
  }, [activeRun])

  const selectedTask = useMemo(
    () => tasks.find((t) => t.slug === selectedSlug) || null,
    [tasks, selectedSlug]
  )

  const filteredTasks = useMemo(() => {
    const q = filterText.trim().toLowerCase()
    if (!q) return tasks
    return tasks.filter(
      (t) =>
        t.task_id.toLowerCase().includes(q) ||
        t.title.toLowerCase().includes(q) ||
        t.category.toLowerCase().includes(q)
    )
  }, [tasks, filterText])

  const runEstimate = async () => {
    if (!selectedTask) return
    setEstimating(true)
    setErrMsg('')
    try {
      const res = await fetch(`/api/tasks/${encodeURIComponent(selectedTask.slug)}/estimate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ use_trigger_filter: useTriggerFilter }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.error || 'Estimate failed')
      setEstimate(data)
    } catch (e) {
      setErrMsg(String(e))
    } finally {
      setEstimating(false)
    }
  }

  const startWorkflow = async () => {
    if (!selectedTask) return
    setErrMsg('')
    try {
      const res = await fetch('/api/triage/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          slug: selectedTask.slug,
          batch_size: batchSize,
          max_concurrency: maxConcurrency,
          max_budget_usd: maxBudgetUsd,
          use_trigger_filter: useTriggerFilter,
          dry_run: dryRun,
          model: modelName,
          task_queue: taskQueue,
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.error || 'Start failed')
      setActiveRun(data)
    } catch (e) {
      setErrMsg(String(e))
    }
  }

  const sendSignal = async (action: 'pause' | 'resume' | 'cancel') => {
    if (!activeRun) return
    try {
      const res = await fetch(`/api/triage/runs/${encodeURIComponent(activeRun.run_id)}/signal`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action }),
      })
      const data = await res.json()
      if (res.ok) setActiveRun(data)
    } catch (e) {
      setErrMsg(String(e))
    }
  }

  const loadManifest = async (refresh = false) => {
    if (!selectedTask) return
    setManifestLoading(true)
    setErrMsg('')
    try {
      const res = await fetch(`/api/tasks/${encodeURIComponent(selectedTask.slug)}/manifest?refresh=${refresh ? '1' : '0'}`)
      const data = await res.json()
      if (!res.ok) throw new Error(data.error || 'Manifest failed')
      setManifestData(data)
    } catch (e) {
      setErrMsg(String(e))
    } finally {
      setManifestLoading(false)
    }
  }

  const loadTrajectories = useCallback(async (preferredRunId?: string) => {
    try {
      const res = await fetch('/api/mcp/trajectories')
      const data = await res.json()
      const list: McpTrajectorySummary[] = data.trajectories || []
      setTrajectories(list)
      const targetId = preferredRunId || selectedRunId || (list[0]?.run_id ?? '')
      if (targetId && targetId !== selectedRunId) {
        setSelectedRunId(targetId)
      }
      if (targetId) {
        const dRes = await fetch(`/api/mcp/trajectories/${encodeURIComponent(targetId)}`)
        if (dRes.ok) {
          setTrajectoryDetail(await dRes.json())
        }
      }
    } catch {
      // ignore transient poll errors
    }
  }, [selectedRunId])

  const loadWorkers = useCallback(async () => {
    try {
      const res = await fetch('/api/workers')
      if (!res.ok) return
      const data = await res.json()
      setWorkers(data.workers || [])
    } catch {
      // ignore transient errors
    }
  }, [])

  useEffect(() => {
    loadTrajectories()
    loadWorkers()
  }, [loadTrajectories, loadWorkers])

  const updateWorkerField = async (w: WorkerProfile, patch: Partial<WorkerProfile>) => {
    try {
      const res = await fetch('/api/workers', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...w, ...patch }),
      })
      const data = await res.json()
      if (res.ok && data.workers) setWorkers(data.workers)
    } catch (e) {
      setErrMsg(String(e))
    }
  }

  const toggleWorker = async (workerId: string) => {
    try {
      const res = await fetch(`/api/workers/${encodeURIComponent(workerId)}/toggle`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      })
      const data = await res.json()
      if (res.ok && data.workers) setWorkers(data.workers)
    } catch (e) {
      setErrMsg(String(e))
    }
  }

  const pingWorkerHeartbeat = async (w: WorkerProfile) => {
    try {
      const res = await fetch(`/api/workers/${encodeURIComponent(w.worker_id)}/heartbeat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          vram_gb: w.runtime === 'api' ? 0 : 40,
          ram_gb: w.runtime === 'llama.cpp' ? 83.5 : 51,
        }),
      })
      const data = await res.json()
      if (res.ok && data.workers) setWorkers(data.workers)
    } catch (e) {
      setErrMsg(String(e))
    }
  }

  const fetchBootstrapScript = async (workerId: string) => {
    try {
      const res = await fetch(`/api/workers/${encodeURIComponent(workerId)}/bootstrap`)
      const data = await res.json()
      if (res.ok) setBootstrapScript({ worker_id: workerId, script: data.script })
    } catch (e) {
      setErrMsg(String(e))
    }
  }

  const addCustomWorker = async () => {
    const cleanId = newWorkerId.trim().replace(/\s+/g, '-')
    if (!cleanId) return
    try {
      const res = await fetch('/api/workers', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          worker_id: cleanId,
          name: `${cleanId} (${newWorkerRuntime})`,
          runtime: newWorkerRuntime,
          hardware: newWorkerRuntime === 'llama.cpp' ? 'Colab A100 40GB + 83.5GB High-RAM' : newWorkerRuntime === 'vllm' ? 'Colab A100 40GB VRAM' : 'CPU API Worker',
          model: newWorkerModel,
          task_queue: newWorkerQueue,
          temporal_address: newTemporalAddr,
          max_concurrency: newWorkerRuntime === 'llama.cpp' ? 2 : 4,
          enabled: true,
        }),
      })
      const data = await res.json()
      if (res.ok && data.workers) {
        setWorkers(data.workers)
        setNewWorkerId('')
      }
    } catch (e) {
      setErrMsg(String(e))
    }
  }

  useEffect(() => {
    if (!selectedRunId) {
      setTrajectoryDetail(null)
      return
    }
    fetch(`/api/mcp/trajectories/${encodeURIComponent(selectedRunId)}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) setTrajectoryDetail(d)
      })
      .catch(() => {})
  }, [selectedRunId])

  useEffect(() => {
    if (tab !== 'trajectory' || !livePoll) return
    const timer = setInterval(() => {
      loadTrajectories()
    }, 1500)
    return () => clearInterval(timer)
  }, [tab, livePoll, loadTrajectories])

  const runDemoMcp = async (endpoint: '/api/mcp/demo-run' | '/api/mcp/demo-reasoning-run') => {
    if (!selectedTask) return
    setDemoRunning(true)
    setErrMsg('')
    try {
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ slug: selectedTask.slug }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.error || 'Demo run failed')
      setTrajectoryDetail(data)
      setSelectedRunId(data.run_id)
      setExpandedSteps({ 1: true, 3: true })
      await loadTrajectories(data.run_id)
    } catch (e) {
      setErrMsg(String(e))
    } finally {
      setDemoRunning(false)
    }
  }

  // The task and run on screen right now. Refs, so a slow response can tell it is out of date.
  const currentSlugRef = useRef('')
  const wantedRunRef = useRef('')

  const loadEvalRuns = useCallback(async (slug: string, selectRunId?: string) => {
    if (!slug || currentSlugRef.current !== slug) return
    if (selectRunId) wantedRunRef.current = selectRunId
    try {
      const res = await fetch(`/api/eval/runs?slug=${encodeURIComponent(slug)}`)
      if (!res.ok) return
      const data = await res.json()
      if (currentSlugRef.current !== slug) return
      const list: EvalRunRecord[] = data.runs || []
      setEvalRuns(list)
      setRecentLedger(data.recent_ledger || [])
      const targetId = wantedRunRef.current || list[0]?.run_id
      if (!targetId) return
      const dRes = await fetch(`/api/eval/runs/${encodeURIComponent(targetId)}`)
      if (!dRes.ok) return
      const det: EvalRunRecord = await dRes.json()
      // Drop the response if the user switched task or picked another run while it loaded.
      if (currentSlugRef.current !== slug || (wantedRunRef.current && wantedRunRef.current !== targetId)) return
      wantedRunRef.current = targetId
      setActiveEval(det)
      if (det.recent_ledger) setRecentLedger(det.recent_ledger)
    } catch {
      // ignore transient errors
    }
  }, [])

  useEffect(() => {
    currentSlugRef.current = selectedSlug
    wantedRunRef.current = ''
    setActiveEval(null)
    setEvalRuns([])
    if (selectedSlug) loadEvalRuns(selectedSlug)
  }, [selectedSlug, loadEvalRuns])

  useEffect(() => {
    if (tab !== 'rubric') return
    const timer = setInterval(() => {
      loadEvalRuns(selectedSlug)
    }, 2500)
    return () => clearInterval(timer)
  }, [tab, selectedSlug, loadEvalRuns])

  const startLiveEval = async () => {
    if (!selectedTask) return
    setEvalStarting(true)
    setErrMsg('')
    try {
      const res = await fetch('/api/eval/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          slug: selectedTask.slug,
          eval_slice: evalSlice,
          use_agent: evalUseAgent,
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.error || 'Failed to start eval')
      if (currentSlugRef.current !== selectedTask.slug) return
      wantedRunRef.current = data.run_id
      setActiveEval(data)
      if (data.recent_ledger) setRecentLedger(data.recent_ledger)
      await loadEvalRuns(selectedTask.slug, data.run_id)
    } catch (e) {
      setErrMsg(String(e))
    } finally {
      setEvalStarting(false)
    }
  }

  const rescoreSavedRun = async () => {
    if (!activeEval || !selectedTask) return
    setEvalStarting(true)
    setErrMsg('')
    try {
      const res = await fetch(`/api/eval/runs/${encodeURIComponent(activeEval.run_id)}/rescore`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ eval_slice: evalSlice }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.error || 'Failed to rescore run')
      if (currentSlugRef.current !== selectedTask.slug) return
      wantedRunRef.current = data.run_id
      setActiveEval(data)
      if (data.recent_ledger) setRecentLedger(data.recent_ledger)
      await loadEvalRuns(selectedTask.slug, data.run_id)
    } catch (e) {
      setErrMsg(String(e))
    } finally {
      setEvalStarting(false)
    }
  }

  const toggleStep = (step: number) => {
    setExpandedSteps((prev) => ({ ...prev, [step]: !prev[step] }))
  }

  const budgetPct = activeRun
    ? Math.min(100, (activeRun.spent_usd / Math.max(0.0001, activeRun.config.max_budget_usd)) * 100)
    : 0

  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="sidebar-header">
          <h1>Dealroom Tasks ({tasks.length})</h1>
          <div className="sub">
            Engine: {engineInfo?.active_engine || 'loading...'} · Ledger ${ledgerUsd.toFixed(4)}
          </div>
          <input
            className="search-input"
            placeholder="Filter 12 task.json benchmarks..."
            value={filterText}
            onChange={(e) => setFilterText(e.target.value)}
          />
        </div>
        <div className="task-list">
          {filteredTasks.map((t) => (
            <button
              key={t.slug}
              className={`task-item ${t.slug === selectedSlug ? 'active' : ''}`}
              onClick={() => setSelectedSlug(t.slug)}
            >
              <div className="tid">
                <span>{t.task_id.split('/')[1]}</span>
                <span className={`badge ${t.mode === 'single_tier' ? 'small' : 'vdr'}`}>
                  {t.mode === 'single_tier' ? '13-doc' : 'VDR'}
                </span>
              </div>
              <div className="tmeta">
                <span>{t.doc_count.toLocaleString()} docs</span>
                <span>{t.criteria_count} criteria</span>
                <span>est ${t.est_triage_usd.toFixed(2)}</span>
              </div>
            </button>
          ))}
        </div>
      </aside>

      <main className="main">
        {selectedTask ? (
          <>
            <header className="topbar">
              <div>
                <h2>{selectedTask.title}</h2>
                <div className="path">{selectedTask.task_id}/task.json · {selectedTask.total_mb} MB</div>
              </div>
              <div className="btn-row">
                <span className="badge accent">
                  {selectedTask.deliverables.join(' · ')}
                </span>
                {selectedTask.has_cached_manifest && (
                  <span className="badge small">manifest cached</span>
                )}
              </div>
            </header>

            <nav className="tabs">
              <button className={`tab-btn ${tab === 'triage' ? 'active' : ''}`} onClick={() => setTab('triage')}>
                Temporal Triage (Batch + Concurrency + $ Cap)
              </button>
              <button
                className={`tab-btn ${tab === 'manifest' ? 'active' : ''}`}
                onClick={() => {
                  setTab('manifest')
                  if (!manifestData && !manifestLoading) loadManifest(false)
                }}
              >
                Turn-0 Manifest Map
              </button>
              <button className={`tab-btn ${tab === 'rubric' ? 'active' : ''}`} onClick={() => setTab('rubric')}>
                Live Solve &amp; Eval ({selectedTask.criteria_count})
              </button>
              <button
                className={`tab-btn ${tab === 'trajectory' ? 'active' : ''}`}
                onClick={() => {
                  setTab('trajectory')
                  loadTrajectories()
                }}
              >
                MCP Trajectory ({trajectories.length})
              </button>
              <button
                className={`tab-btn ${tab === 'workers' ? 'active' : ''}`}
                onClick={() => {
                  setTab('workers')
                  loadWorkers()
                }}
              >
                Worker Pool ({workers.filter((w) => w.status === 'online').length}/{workers.length})
              </button>
            </nav>

            <div className="content">
              {errMsg && (
                <div className="card" style={{ borderColor: '#f87171', color: '#fca5a5' }}>
                  {errMsg}
                </div>
              )}

              <div className="kpi-grid">
                <div className="card" style={{ marginBottom: 0 }}>
                  <div className="kpi-label">Documents</div>
                  <div className="kpi-val">{selectedTask.doc_count.toLocaleString()}</div>
                </div>
                <div className="card" style={{ marginBottom: 0 }}>
                  <div className="kpi-label">Grading Criteria</div>
                  <div className="kpi-val">{selectedTask.criteria_count.toLocaleString()}</div>
                </div>
                <div className="card" style={{ marginBottom: 0 }}>
                  <div className="kpi-label">Est. Triggered Docs</div>
                  <div className="kpi-val">
                    {estimate ? estimate.candidate_count.toLocaleString() : `~${selectedTask.est_triggered_docs.toLocaleString()}`}
                  </div>
                </div>
                <div className="card" style={{ marginBottom: 0 }}>
                  <div className="kpi-label">Est. Triage Cost</div>
                  <div className="kpi-val" style={{ color: '#34d399' }}>
                    ${estimate ? estimate.est_usd.toFixed(4) : selectedTask.est_triage_usd.toFixed(2)}
                  </div>
                </div>
              </div>

              <div style={{ height: 14 }} />

              {tab === 'triage' && (
                <>
                  <div className="card">
                    <div className="section-title">
                      <span>TriageDealWorkflow Controls</span>
                      <span className="badge accent">
                        {engineInfo?.temporalio_installed ? 'temporalio active' : 'local_temporal_compatible'}
                      </span>
                    </div>
                    <div className="controls-grid">
                      <div className="field">
                        <label>Batch Size (docs / activity)</label>
                        <input
                          type="number"
                          min={1}
                          max={100}
                          value={batchSize}
                          onChange={(e) => setBatchSize(Math.max(1, Number(e.target.value) || 1))}
                        />
                      </div>
                      <div className="field">
                        <label>Max Concurrency (workers)</label>
                        <input
                          type="number"
                          min={1}
                          max={16}
                          value={maxConcurrency}
                          onChange={(e) => setMaxConcurrency(Math.max(1, Number(e.target.value) || 1))}
                        />
                      </div>
                      <div className="field">
                        <label>Per-Deal Dollar Cap ($ USD)</label>
                        <input
                          type="number"
                          min={0}
                          step={0.05}
                          value={maxBudgetUsd}
                          onChange={(e) => setMaxBudgetUsd(Math.max(0, Number(e.target.value) || 0))}
                        />
                      </div>
                      <div className="field">
                        <label>Model (Colab A100 / Fireworks / DeepSeek)</label>
                        <select value={modelName} onChange={(e) => setModelName(e.target.value)}>
                          <option value="Qwen/Qwen3-32B-AWQ">colab a100 vllm / Qwen3-32B-AWQ ($0.00)</option>
                          <option value="Qwen3-Next-80B-A3B-Instruct-Q4_K_M.gguf">colab high-ram llama.cpp / Qwen3-80B-A3B ($0.00)</option>
                          <option value="accounts/fireworks/models/qwen3-30b-a3b">fireworks / qwen3-30b-a3b ($0.15/$0.60)</option>
                          <option value="accounts/fireworks/models/qwen3-32b">fireworks / qwen3-32b ($0.20/$0.60)</option>
                          <option value="accounts/fireworks/models/qwen3-235b-a22b">fireworks / qwen3-235b-a22b ($0.22/$0.88)</option>
                          <option value="accounts/fireworks/models/deepseek-v3">fireworks / deepseek-v3 ($0.90/$0.90)</option>
                          <option value="accounts/fireworks/models/deepseek-r1">fireworks / deepseek-r1 ($3.00/$8.00)</option>
                          <option value="deepseek-chat">deepseek / deepseek-chat ($0.27/$1.10)</option>
                          <option value="deepseek-reasoner">deepseek / deepseek-reasoner ($0.55/$2.19)</option>
                        </select>
                      </div>
                      <div className="field">
                        <label>Options</label>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 4, paddingTop: 2 }}>
                          <label style={{ display: 'flex', alignItems: 'center', gap: 6, margin: 0, color: '#e5e7eb' }}>
                            <input
                              type="checkbox"
                              checked={useTriggerFilter}
                              onChange={(e) => setUseTriggerFilter(e.target.checked)}
                            />
                            Hop-0 Trigger Filter ($0)
                          </label>
                          <label style={{ display: 'flex', alignItems: 'center', gap: 6, margin: 0, color: '#e5e7eb' }}>
                            <input type="checkbox" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} />
                            Dry-Run ($0 simulation)
                          </label>
                        </div>
                      </div>
                    </div>

                    <div className="btn-row">
                      <select
                        value={taskQueue}
                        onChange={(e) => setTaskQueue(e.target.value)}
                        style={{
                          padding: '6px 8px',
                          background: '#0b0f17',
                          border: '1px solid #24304a',
                          borderRadius: 6,
                          color: '#e5e7eb',
                          fontSize: 12,
                        }}
                        title="Target Temporal Task Queue"
                      >
                        <option value="dealroom-triage">Queue: dealroom-triage (API / shared)</option>
                        <option value="llm-colab-a100">Queue: llm-colab-a100 (Colab A100 vLLM)</option>
                        <option value="llm-colab-highram">Queue: llm-colab-highram (Colab High-RAM llama.cpp)</option>
                      </select>
                      <button className="btn" disabled={estimating} onClick={runEstimate}>
                        {estimating ? 'Scanning Hop-0...' : 'Estimate Cost ($0 Hop-0 Scan)'}
                      </button>
                      <button className="btn primary" onClick={startWorkflow}>
                        Start Triage Workflow
                      </button>
                      {activeRun && activeRun.status === 'running' && (
                        <button className="btn warn" onClick={() => sendSignal('pause')}>
                          Signal: Pause
                        </button>
                      )}
                      {activeRun && activeRun.status === 'paused' && (
                        <button className="btn primary" onClick={() => sendSignal('resume')}>
                          Signal: Resume
                        </button>
                      )}
                      {activeRun && ['running', 'paused', 'scanning'].includes(activeRun.status) && (
                        <button className="btn danger" onClick={() => sendSignal('cancel')}>
                          Signal: Cancel
                        </button>
                      )}
                    </div>
                  </div>

                  {activeRun && (
                    <>
                      <div className="card">
                        <div className="section-title">
                          <span>
                            Run <code>{activeRun.run_id}</code> · {activeRun.batches_completed}/{activeRun.batches_total} batches completed
                          </span>
                          <span
                            className={`badge ${
                              activeRun.status === 'completed'
                                ? 'small'
                                : activeRun.status === 'budget_cap_reached'
                                ? 'warn'
                                : activeRun.status === 'failed' || activeRun.status === 'cancelled'
                                ? 'err'
                                : 'accent'
                            }`}
                          >
                            {activeRun.status}
                          </span>
                        </div>
                        <div className="meter-wrap">
                          <div
                            className={`meter-fill ${
                              activeRun.status === 'budget_cap_reached' || budgetPct >= 95
                                ? 'cap'
                                : budgetPct >= 75
                                ? 'warn'
                                : ''
                            }`}
                            style={{ width: `${budgetPct}%` }}
                          />
                        </div>
                        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, color: '#94a3b8' }}>
                          <span>
                            Spent: <strong>${activeRun.spent_usd.toFixed(4)}</strong> / Cap: <strong>${activeRun.config.max_budget_usd.toFixed(4)}</strong>
                          </span>
                          <span>
                            Candidates: {activeRun.candidate_docs}/{activeRun.total_docs} (skipped {activeRun.skipped_routine_docs} routine) · Red Flags: {activeRun.red_flags} · Cross-Checks: {activeRun.cross_checks} · Cleared: {activeRun.cleared}
                          </span>
                        </div>
                      </div>

                      <div className="card">
                        <div className="section-title">
                          <span>Fan-Out Batch Grid (concurrency={activeRun.config.max_concurrency}, skipped_budget={activeRun.batches_skipped_budget})</span>
                        </div>
                        <div className="batch-grid">
                          {activeRun.batches.map((b) => (
                            <div key={b.batch_id} className={`batch-card ${b.status}`}>
                              <div style={{ display: 'flex', justifyContent: 'space-between', fontWeight: 700 }}>
                                <span>Batch #{b.batch_id}</span>
                                <span>{b.status}</span>
                              </div>
                              <div style={{ color: '#94a3b8', marginTop: 4 }}>
                                {b.doc_count} docs · {b.windows} win
                              </div>
                              <div style={{ marginTop: 3 }}>
                                ${b.actual_usd > 0 ? b.actual_usd.toFixed(4) : b.est_usd.toFixed(4)} · {b.cards_found} cards
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>

                      <div className="card">
                        <div className="section-title">Temporal Workflow Event History</div>
                        <div className="events-log">
                          {activeRun.events.map((ev, i) => (
                            <div key={i}>
                              <span style={{ color: '#64748b' }}>{ev.ts}</span>{' '}
                              <span style={{ color: '#38bdf8' }}>{ev.type}</span>{' '}
                              <span>{ev.detail}</span>
                            </div>
                          ))}
                        </div>
                      </div>
                    </>
                  )}
                </>
              )}

              {tab === 'manifest' && (
                <div className="card">
                  <div className="section-title">
                    <span>
                      Turn-0 Data Room Manifest {manifestData ? `(${manifestData.estimated_tokens} tokens, cache=${String(manifestData.from_cache)})` : ''}
                    </span>
                    <button className="btn" disabled={manifestLoading} onClick={() => loadManifest(true)}>
                      {manifestLoading ? 'Building...' : 'Refresh Manifest'}
                    </button>
                  </div>
                  {manifestData ? (
                    <pre className="manifest-pre">{manifestData.compact_markdown}</pre>
                  ) : (
                    <div style={{ color: '#94a3b8' }}>
                      {manifestLoading ? 'Generating manifest...' : 'Click Refresh Manifest to generate.'}
                    </div>
                  )}
                </div>
              )}

              {tab === 'rubric' && detail && (
                <>
                  <div className="card">
                    <div className="section-title">
                      <span>Run Live Solve + Rubric Evaluation (uses `.env` Colab A100 / Fireworks / DeepSeek)</span>
                      <div className="btn-row">
                        <select
                          value={evalSlice}
                          onChange={(e) => setEvalSlice(Number(e.target.value))}
                          style={{ padding: '6px 8px', background: '#0b0f17', border: '1px solid #24304a', borderRadius: 6, color: '#e5e7eb', fontSize: 12 }}
                        >
                          <option value={5}>Slice: 5 criteria</option>
                          <option value={10}>Slice: 10 criteria</option>
                          <option value={25}>Slice: 25 criteria</option>
                          <option value={50}>Slice: 50 criteria</option>
                          <option value={0}>All criteria ({selectedTask.criteria_count})</option>
                        </select>
                        <label style={{ display: 'flex', alignItems: 'center', gap: 5, fontSize: 12, color: '#cbd5e1' }}>
                          <input
                            type="checkbox"
                            checked={evalUseAgent}
                            onChange={(e) => setEvalUseAgent(e.target.checked)}
                          />
                          Part 2 Agent
                        </label>
                        {activeEval && (
                          <button
                            className="btn"
                            disabled={evalStarting || activeEval.status === 'running'}
                            onClick={rescoreSavedRun}
                            title="Re-grade this saved run's existing deliverables without re-running the solver"
                          >
                            Rescore (No Solve)
                          </button>
                        )}
                        <button className="btn primary" disabled={evalStarting} onClick={startLiveEval}>
                          {evalStarting ? 'Starting...' : 'Run Live Solve + Eval'}
                        </button>
                      </div>
                    </div>

                    {evalRuns.length > 0 && (
                      <div className="field" style={{ marginBottom: 10 }}>
                        <label>Saved / Active Eval Runs ({evalRuns.length})</label>
                        <select
                          value={activeEval?.run_id || ''}
                          onChange={(e) => {
                            const rid = e.target.value
                            if (!rid) return
                            // Show the picked run's summary at once; its verdicts follow when loaded.
                            setActiveEval(evalRuns.find((er) => er.run_id === rid) || null)
                            loadEvalRuns(selectedSlug, rid)
                          }}
                        >
                          {evalRuns.map((er) => (
                            <option key={er.run_id} value={er.run_id}>
                              {er.run_id} · {er.status}
                              {er.summary?.total ? ` · ${er.summary.passed}/${er.summary.total} passed` : ''}
                              {er.checks_total ? ` · checks ${er.checks_passed}/${er.checks_total}` : ''}
                            </option>
                          ))}
                        </select>
                      </div>
                    )}

                    {activeEval && (
                      <>
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, fontSize: 12, color: '#cbd5e1', alignItems: 'center' }}>
                          <span className={`badge ${activeEval.status === 'completed' ? 'small' : activeEval.status === 'failed' ? 'err' : 'accent'}`}>
                            {activeEval.status}
                          </span>
                          <span>Checks: <strong>{activeEval.checks_passed}/{activeEval.checks_total}</strong></span>
                          {activeEval.summary?.total ? (
                            <span>
                              Rubric Score: <strong style={{ color: '#34d399' }}>{activeEval.summary.passed}/{activeEval.summary.total}</strong>
                              {activeEval.summary.issue_recall ? ` (Issues ${activeEval.summary.issue_recall.passed}/${activeEval.summary.issue_recall.total})` : ''}
                              {activeEval.summary.distractor_precision ? ` (Distractors ${activeEval.summary.distractor_precision.passed}/${activeEval.summary.distractor_precision.total})` : ''}
                            </span>
                          ) : null}
                          {activeEval.elapsed_seconds ? <span>Time: <strong>{activeEval.elapsed_seconds}s</strong></span> : null}
                          {activeEval.error ? <span style={{ color: '#f87171' }}>{activeEval.error}</span> : null}
                        </div>
                        {activeEval.stages && activeEval.stages.length > 0 && (
                          <div style={{ marginTop: 10, padding: '8px 10px', background: '#0b0f17', border: '1px solid #1e293b', borderRadius: 6 }}>
                            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
                              {activeEval.stages.map((st, idx) => (
                                <span
                                  key={`${st.stage}-${idx}`}
                                  title={st.detail}
                                  style={{
                                    fontSize: 11,
                                    padding: '2px 8px',
                                    borderRadius: 999,
                                    border: `1px solid ${st.status === 'done' ? '#14532d' : '#1d4ed8'}`,
                                    background: st.status === 'done' ? '#052e16' : '#172554',
                                    color: st.status === 'done' ? '#86efac' : '#93c5fd',
                                  }}
                                >
                                  {st.status === 'done' ? '✓' : '⟳'} {st.stage}
                                </span>
                              ))}
                            </div>
                            {activeEval.current_stage && activeEval.status === 'running' && (
                              <div style={{ marginTop: 6, fontSize: 11, color: '#94a3b8' }}>
                                {activeEval.current_stage}
                              </div>
                            )}
                          </div>
                        )}
                      </>
                    )}
                  </div>

                  {recentLedger.length > 0 && (
                    <div className="card">
                      <div className="section-title">
                        <span>Live LLM Call Stream (.lm_cache/ledger.jsonl — click any row to inspect &lt;think&gt; + reply)</span>
                      </div>
                      <div className="events-log">
                        {recentLedger.map((le, i) => {
                          const rowKey = `${le.timestamp}-${le.prompt_tokens}-${le.completion_tokens}-${i}`
                          const isOpen = expandedLedgerKey === rowKey
                          const detailObj = ledgerDetailCache[rowKey]
                          return (
                            <div key={rowKey} style={{ marginBottom: isOpen ? 8 : 2 }}>
                              <div
                                onClick={() => toggleLedgerCall(le, rowKey)}
                                style={{
                                  cursor: 'pointer',
                                  padding: '3px 4px',
                                  borderRadius: 4,
                                  background: isOpen ? '#172033' : 'transparent',
                                }}
                                title="Click to inspect <think>...</think> and final reply"
                              >
                                <span style={{ color: '#38bdf8', marginRight: 6 }}>{isOpen ? '▼' : '▶'}</span>
                                <span style={{ color: '#64748b' }}>{le.timestamp.slice(11, 19)}</span>{' '}
                                <span style={{ color: '#38bdf8' }}>{le.model}</span>{' '}
                                <span style={{ color: '#a78bfa' }}>[{le.tag}]</span>{' '}
                                <span>{le.prompt_tokens}→{le.completion_tokens} tok</span>{' '}
                                {le.reasoning_tokens && le.reasoning_tokens > 0 ? (
                                  <span style={{ color: '#c084fc', fontWeight: 600 }}>(think: {le.reasoning_tokens}) </span>
                                ) : null}
                                <span style={{ color: '#34d399' }}>{le.elapsed_sec.toFixed(1)}s</span>
                              </div>
                              {isOpen && (
                                <div
                                  style={{
                                    marginTop: 4,
                                    marginLeft: 16,
                                    padding: 10,
                                    background: '#0b0f17',
                                    border: '1px solid #24304a',
                                    borderRadius: 6,
                                  }}
                                >
                                  {!detailObj ? (
                                    <div style={{ color: '#94a3b8', fontSize: 11 }}>Loading cached response...</div>
                                  ) : 'error' in detailObj ? (
                                    <div style={{ color: '#f87171', fontSize: 11 }}>{detailObj.error}</div>
                                  ) : (
                                    <>
                                      {detailObj.thinking ? (
                                        <div style={{ marginBottom: 10 }}>
                                          <div style={{ fontSize: 11, fontWeight: 600, color: '#c084fc', marginBottom: 4 }}>
                                            Thinking (&lt;think&gt;...&lt;/think&gt; · {detailObj.reasoning_tokens} tok)
                                          </div>
                                          <pre
                                            className="manifest-pre"
                                            style={{
                                              maxHeight: 240,
                                              overflowY: 'auto',
                                              color: '#d8b4fe',
                                              borderColor: '#4c1d95',
                                              background: '#111022',
                                            }}
                                          >
                                            {detailObj.thinking}
                                          </pre>
                                        </div>
                                      ) : (
                                        <div style={{ fontSize: 11, color: '#64748b', marginBottom: 6 }}>
                                          (No &lt;think&gt; block — /no_think or direct reply)
                                        </div>
                                      )}
                                      <div style={{ fontSize: 11, fontWeight: 600, color: '#94a3b8', marginBottom: 4 }}>
                                        Final Reply
                                      </div>
                                      <pre className="manifest-pre" style={{ maxHeight: 220, overflowY: 'auto' }}>
                                        {detailObj.visible}
                                      </pre>
                                    </>
                                  )}
                                </div>
                              )}
                            </div>
                          )
                        })}
                      </div>
                    </div>
                  )}

                  {activeEval?.verdicts && activeEval.verdicts.length > 0 && (
                    <div className="card">
                      <div className="section-title">
                        <span>Criterion Verdicts ({activeEval.verdicts.filter((v) => v.passed).length}/{activeEval.verdicts.length} PASS)</span>
                        <code style={{ color: '#94a3b8', fontSize: 11 }}>{activeEval.task_id} · {activeEval.run_id}</code>
                      </div>
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>ID</th>
                            <th>Result</th>
                            <th>Criterion</th>
                            <th>Reason</th>
                          </tr>
                        </thead>
                        <tbody>
                          {activeEval.verdicts.map((v) => (
                            <tr key={v.id}>
                              <td><code>{v.id}</code></td>
                              <td><span className={`badge ${v.passed ? 'small' : 'err'}`}>{v.passed ? 'PASS' : 'FAIL'}</span></td>
                              <td>{v.title}</td>
                              <td style={{ color: '#94a3b8' }}>{v.reason}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                  <div className="card">
                    <div className="section-title">
                      <span>Task Instructions &amp; Criteria Preview (first {detail.criteria_preview.length} of {detail.criteria_count})</span>
                    </div>
                    <p style={{ color: '#cbd5e1', marginTop: 0 }}>{detail.instructions}</p>
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>ID</th>
                          <th>Type</th>
                          <th>Criterion Title</th>
                          <th>Deliverable</th>
                        </tr>
                      </thead>
                      <tbody>
                        {detail.criteria_preview.map((c) => (
                          <tr key={c.id}>
                            <td><code>{c.id}</code></td>
                            <td>
                              <span className={`badge ${c.kind === 'distractor' ? 'warn' : c.kind === 'issue' ? 'accent' : 'small'}`}>
                                {c.kind}
                              </span>
                            </td>
                            <td>{c.title}</td>
                            <td style={{ color: '#94a3b8' }}>{c.deliverables.join(', ')}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}

              {tab === 'trajectory' && (
                <>
                  <div className="card">
                    <div className="section-title">
                      <span>Unified Reasoning + MCP Trajectories (runs/trajectories &amp; runs/mcp)</span>
                      <div className="btn-row">
                        <label style={{ display: 'flex', alignItems: 'center', gap: 5, fontSize: 11, color: '#94a3b8' }}>
                          <input
                            type="checkbox"
                            checked={livePoll}
                            onChange={(e) => setLivePoll(e.target.checked)}
                          />
                          Live Poll (1.5s)
                        </label>
                        <button className="btn" onClick={() => loadTrajectories()}>
                          Refresh
                        </button>
                        <button className="btn" disabled={demoRunning} onClick={() => runDemoMcp('/api/mcp/demo-run')}>
                          Run MCP Wire Demo
                        </button>
                        <button className="btn primary" disabled={demoRunning} onClick={() => runDemoMcp('/api/mcp/demo-reasoning-run')}>
                          {demoRunning ? 'Running...' : 'Run Full Reasoning + MCP Demo'}
                        </button>
                      </div>
                    </div>

                    <div className="field" style={{ marginBottom: 10 }}>
                      <label>Select Trajectory Run to Review ({trajectories.length} saved)</label>
                      <select
                        value={selectedRunId}
                        onChange={(e) => {
                          setSelectedRunId(e.target.value)
                          setExpandedSteps({})
                        }}
                      >
                        {trajectories.length === 0 ? (
                          <option value="">No saved trajectories yet — click &quot;Run Full Reasoning + MCP Demo&quot;</option>
                        ) : (
                          trajectories.map((tr) => (
                            <option key={tr.run_id} value={tr.run_id}>
                              [{tr.trajectory_type === 'full_reasoning' ? 'FULL REASONING' : 'MCP WIRE'}] {tr.run_id}
                              {tr.label ? ` · ${tr.label}` : ''}
                              {` · ${tr.step_count} steps`}
                              {typeof tr.tool_calls === 'number' ? ` (${tr.tool_calls} tools)` : ''}
                              {` · ${tr.total_duration_ms.toFixed(0)}ms`}
                              {tr.error_count > 0 ? ` · ${tr.error_count} err` : ''}
                            </option>
                          ))
                        )}
                      </select>
                    </div>

                    {trajectoryDetail && (
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, fontSize: 11, color: '#94a3b8', alignItems: 'center' }}>
                        <span className={`badge ${trajectoryDetail.trajectory_type === 'full_reasoning' ? 'vdr' : 'accent'}`}>
                          {trajectoryDetail.trajectory_type === 'full_reasoning' ? 'FULL REASONING + MCP' : 'MCP WIRE ONLY'}
                        </span>
                        <span>Run: <code>{trajectoryDetail.run_id}</code></span>
                        {trajectoryDetail.client_name && <span>Client: <strong>{trajectoryDetail.client_name}</strong></span>}
                        <span>Steps: <strong>{trajectoryDetail.step_count}</strong></span>
                        {typeof trajectoryDetail.reasoning_steps === 'number' && (
                          <span>Reasoning/Stages: <strong>{trajectoryDetail.reasoning_steps}</strong></span>
                        )}
                        {typeof trajectoryDetail.thinking_tokens === 'number' && trajectoryDetail.thinking_tokens > 0 && (
                          <span style={{ color: '#c084fc' }}>
                            Thinking Tokens: <strong>{trajectoryDetail.thinking_tokens.toLocaleString()}</strong>
                          </span>
                        )}
                        {typeof trajectoryDetail.tool_calls === 'number' && (
                          <span>Tool Calls: <strong>{trajectoryDetail.tool_calls}</strong></span>
                        )}
                        <span>Total Tool Latency: <strong>{trajectoryDetail.total_duration_ms.toFixed(1)} ms</strong></span>
                        <span>Errors: <strong style={{ color: trajectoryDetail.error_count > 0 ? '#f87171' : '#34d399' }}>{trajectoryDetail.error_count}</strong></span>
                      </div>
                    )}
                  </div>

                  {trajectoryDetail && (
                    <div className="card">
                      <div className="section-title">
                        <span>Reasoning &amp; Tool Call Timeline ({trajectoryDetail.events.length} events)</span>
                        <span className="path">{trajectoryDetail.trajectory_file}</span>
                      </div>
                      <div className="traj-list">
                        {trajectoryDetail.events.map((ev) => {
                          const kind = ev.kind || 'tool_result'
                          const isOpen = !!expandedSteps[ev.step]
                          const rawBody = ev.content || ev.result_text || ev.preview || ev.result_preview || ''
                          let thinkingText = ev.thinking || ''
                          let bodyText = rawBody
                          if (!thinkingText && kind === 'assistant' && /<think>/i.test(rawBody)) {
                            const matches = Array.from(rawBody.matchAll(/<think>([\s\S]*?)<\/think>/gi))
                            if (matches.length > 0) {
                              thinkingText = matches.map((m) => m[1].trim()).filter(Boolean).join('\n\n')
                              bodyText = rawBody.replace(/<think>[\s\S]*?<\/think>/gi, '').trim()
                            }
                          }
                          const thinkToks =
                            ev.thinking_tokens && ev.thinking_tokens > 0
                              ? ev.thinking_tokens
                              : thinkingText
                              ? Math.max(1, Math.ceil(thinkingText.length / 4))
                              : 0
                          const previewText =
                            kind === 'tool_result'
                              ? JSON.stringify(ev.args || {}).slice(0, 110)
                              : kind === 'compaction'
                              ? (ev.preview || bodyText).replace(/\s+/g, ' ').slice(0, 130)
                              : (bodyText || thinkingText).replace(/\s+/g, ' ').slice(0, 130)
                          const kindBadgeClass =
                            kind === 'stage'
                              ? 'vdr'
                              : kind === 'assistant'
                              ? 'accent'
                              : kind === 'error'
                              ? 'err'
                              : kind === 'user' || kind === 'compaction'
                              ? 'warn'
                              : 'small'
                          const kindLabel =
                            kind === 'tool_result'
                              ? `${ev.source === 'mcp' ? 'MCP' : 'TOOL'}: ${ev.tool}`
                              : kind === 'stage'
                              ? `STAGE: ${ev.tool}`
                              : kind === 'compaction'
                              ? 'COMPACTION'
                              : kind.toUpperCase()
                          return (
                            <div key={ev.step} className={`traj-step kind-${kind} ${ev.is_error ? 'err' : ''}`}>
                              <button className="traj-step-head" onClick={() => toggleStep(ev.step)}>
                                <span className="traj-step-left">
                                  <span className="badge accent">#{ev.step}</span>
                                  <span className={`badge ${kindBadgeClass}`}>{kindLabel}</span>
                                  <span className="traj-args-preview">{previewText}</span>
                                </span>
                                <span className="traj-step-right">
                                  {thinkToks > 0 && (
                                    <span className="badge vdr" title="Chain-of-thought thinking tokens">
                                      think {thinkToks} tok
                                    </span>
                                  )}
                                  {ev.prompt_tokens ? (
                                    <span style={{ color: '#94a3b8', fontSize: 11 }}>
                                      {ev.prompt_tokens}→{ev.completion_tokens ?? 0} tok
                                    </span>
                                  ) : null}
                                  {kind === 'tool_result' && (
                                    <span className={`badge ${ev.is_error ? 'err' : 'small'}`}>
                                      {ev.is_error ? 'ERROR' : ev.status || 'OK'}
                                    </span>
                                  )}
                                  {ev.duration_ms > 0 && (
                                    <span style={{ color: '#94a3b8', fontSize: 11 }}>{ev.duration_ms.toFixed(1)}ms</span>
                                  )}
                                  <span style={{ color: '#64748b', fontSize: 11 }}>{ev.ts}</span>
                                  <span style={{ color: '#38bdf8', fontSize: 11 }}>{isOpen ? '▲' : '▼'}</span>
                                </span>
                              </button>
                              {isOpen && (
                                <div className="traj-step-body">
                                  {thinkingText && (
                                    <details
                                      style={{
                                        marginBottom: 10,
                                        background: '#111022',
                                        border: '1px solid #4c1d95',
                                        borderRadius: 6,
                                        padding: '8px 10px',
                                      }}
                                    >
                                      <summary
                                        style={{
                                          cursor: 'pointer',
                                          fontSize: 11,
                                          fontWeight: 600,
                                          color: '#c084fc',
                                          userSelect: 'none',
                                        }}
                                      >
                                        Thinking Process ({thinkToks.toLocaleString()} tokens) — click to expand
                                      </summary>
                                      <pre
                                        className="manifest-pre"
                                        style={{
                                          marginTop: 8,
                                          maxHeight: 280,
                                          overflowY: 'auto',
                                          color: '#d8b4fe',
                                          borderColor: '#3b0764',
                                        }}
                                      >
                                        {thinkingText}
                                      </pre>
                                    </details>
                                  )}
                                  {kind === 'tool_result' && (
                                    <>
                                      <div className="traj-sub-label">
                                        Arguments ({ev.source || 'tool'}{ev.req_id ? ` · req_id=${String(ev.req_id)}` : ''})
                                      </div>
                                      <pre className="manifest-pre" style={{ marginBottom: 10 }}>
                                        {JSON.stringify(ev.args || {}, null, 2)}
                                      </pre>
                                    </>
                                  )}
                                  <div className="traj-sub-label">
                                    {kind === 'assistant'
                                      ? 'Agent Reasoning / Reply'
                                      : kind === 'compaction'
                                      ? 'Post-Compaction Context Window (What Survived)'
                                      : kind === 'stage'
                                      ? 'Pipeline Stage Output'
                                      : kind === 'user'
                                      ? 'User / Task Prompt'
                                      : `Tool Result (${(ev.result_bytes || bodyText.length).toLocaleString()} bytes)`}
                                  </div>
                                  <pre className="manifest-pre" style={{ maxHeight: 320, overflowY: 'auto' }}>
                                    {bodyText}
                                  </pre>
                                </div>
                              )}
                            </div>
                          )
                        })}
                      </div>
                    </div>
                  )}
                </>
              )}

              {tab === 'workers' && (
                <>
                  <div className="card">
                    <div className="section-title">
                      <span>Temporal Triage Worker Pool — Colab A100 (vLLM + High-RAM llama.cpp) &amp; API Workers</span>
                      <button className="btn" onClick={loadWorkers}>Refresh Pool</button>
                    </div>
                    <p style={{ color: '#94a3b8', marginTop: 0, fontSize: 12 }}>
                      Colab workers connect <strong>outbound</strong> to Temporal Server / Temporal Cloud (no inbound firewall or tunnel needed).
                      Switch models per worker, enable/drain workers, or click <strong>Show Colab Cell</strong> to launch a live worker in Google Colab.
                    </p>

                    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                      {workers.map((w) => (
                        <div
                          key={w.worker_id}
                          style={{
                            background: '#0b0f17',
                            border: '1px solid #24304a',
                            borderLeft: `3px solid ${
                              w.status === 'online'
                                ? '#34d399'
                                : w.status === 'drained'
                                ? '#f87171'
                                : '#38bdf8'
                            }`,
                            borderRadius: 8,
                            padding: 12,
                          }}
                        >
                          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, marginBottom: 8 }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                              <strong>{w.name}</strong>
                              <span className="badge accent">{w.runtime}</span>
                              <span className="badge vdr">queue: {w.task_queue}</span>
                              <span
                                className={`badge ${
                                  w.status === 'online'
                                    ? 'small'
                                    : w.status === 'drained'
                                    ? 'err'
                                    : 'warn'
                                }`}
                              >
                                {w.status}
                              </span>
                            </div>
                            <div className="btn-row">
                              <button className="btn" onClick={() => fetchBootstrapScript(w.worker_id)}>
                                Show Colab Cell
                              </button>
                              <button className="btn" onClick={() => pingWorkerHeartbeat(w)}>
                                Test Heartbeat
                              </button>
                              <button
                                className={`btn ${w.enabled ? 'warn' : 'primary'}`}
                                onClick={() => toggleWorker(w.worker_id)}
                              >
                                {w.enabled ? 'Drain' : 'Enable'}
                              </button>
                            </div>
                          </div>

                          <div className="controls-grid" style={{ gridTemplateColumns: '2fr 1.2fr 1fr 0.7fr', marginBottom: 6 }}>
                            <div className="field">
                              <label>Active Model</label>
                              {w.alt_models && w.alt_models.length > 0 ? (
                                <select
                                  value={w.model}
                                  onChange={(e) => updateWorkerField(w, { model: e.target.value })}
                                >
                                  {w.alt_models.map((m) => (
                                    <option key={m} value={m}>{m}</option>
                                  ))}
                                </select>
                              ) : (
                                <input
                                  type="text"
                                  value={w.model}
                                  onChange={(e) => updateWorkerField(w, { model: e.target.value })}
                                  style={{ width: '100%', padding: '6px 8px', background: '#111827', border: '1px solid #24304a', borderRadius: 6, color: '#e5e7eb', fontSize: 12 }}
                                />
                              )}
                            </div>
                            <div className="field">
                              <label>Temporal Address</label>
                              <input
                                type="text"
                                value={w.temporal_address}
                                onChange={(e) => updateWorkerField(w, { temporal_address: e.target.value })}
                                style={{ width: '100%', padding: '6px 8px', background: '#111827', border: '1px solid #24304a', borderRadius: 6, color: '#e5e7eb', fontSize: 12 }}
                              />
                            </div>
                            <div className="field">
                              <label>Task Queue</label>
                              <input
                                type="text"
                                value={w.task_queue}
                                onChange={(e) => updateWorkerField(w, { task_queue: e.target.value })}
                                style={{ width: '100%', padding: '6px 8px', background: '#111827', border: '1px solid #24304a', borderRadius: 6, color: '#e5e7eb', fontSize: 12 }}
                              />
                            </div>
                            <div className="field">
                              <label>Concurrency</label>
                              <input
                                type="number"
                                min={1}
                                max={32}
                                value={w.max_concurrency}
                                onChange={(e) => updateWorkerField(w, { max_concurrency: Math.max(1, Number(e.target.value) || 1) })}
                              />
                            </div>
                          </div>

                          <div style={{ fontSize: 11, color: '#94a3b8', display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                            <span>{w.hardware} · {w.notes}</span>
                            <span>
                              {w.last_heartbeat ? `Last HB: ${w.last_heartbeat}` : 'No heartbeat yet'}
                              {w.vram_gb ? ` · ${w.vram_gb}GB VRAM` : ''}
                              {w.ram_gb ? ` · ${w.ram_gb}GB RAM` : ''}
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>

                  {bootstrapScript && (
                    <div className="card">
                      <div className="section-title">
                        <span>Google Colab Bootstrap Cell — <code>{bootstrapScript.worker_id}</code></span>
                        <div className="btn-row">
                          <button
                            className="btn primary"
                            onClick={() => {
                              navigator.clipboard?.writeText(bootstrapScript.script).catch(() => {})
                              setCopiedId(bootstrapScript.worker_id)
                              setTimeout(() => setCopiedId(''), 2000)
                            }}
                          >
                            {copiedId === bootstrapScript.worker_id ? 'Copied!' : 'Copy Colab Cell'}
                          </button>
                          <button className="btn" onClick={() => setBootstrapScript(null)}>Close</button>
                        </div>
                      </div>
                      <pre className="manifest-pre" style={{ maxHeight: 380, overflowY: 'auto' }}>
                        {bootstrapScript.script}
                      </pre>
                    </div>
                  )}

                  <div className="card">
                    <div className="section-title">Register Additional Colab / Azure Worker</div>
                    <div className="controls-grid" style={{ gridTemplateColumns: '1fr 0.9fr 1.6fr 1fr 1.2fr' }}>
                      <div className="field">
                        <label>Worker ID</label>
                        <input
                          type="text"
                          placeholder="colab-a100-2"
                          value={newWorkerId}
                          onChange={(e) => setNewWorkerId(e.target.value)}
                          style={{ width: '100%', padding: '6px 8px', background: '#0b0f17', border: '1px solid #24304a', borderRadius: 6, color: '#e5e7eb', fontSize: 12 }}
                        />
                      </div>
                      <div className="field">
                        <label>Runtime</label>
                        <select
                          value={newWorkerRuntime}
                          onChange={(e) => setNewWorkerRuntime(e.target.value as 'vllm' | 'llama.cpp' | 'api')}
                        >
                          <option value="vllm">vLLM (A100 GPU)</option>
                          <option value="llama.cpp">llama.cpp (High-RAM)</option>
                          <option value="api">CPU API</option>
                        </select>
                      </div>
                      <div className="field">
                        <label>Model</label>
                        <input
                          type="text"
                          value={newWorkerModel}
                          onChange={(e) => setNewWorkerModel(e.target.value)}
                          style={{ width: '100%', padding: '6px 8px', background: '#0b0f17', border: '1px solid #24304a', borderRadius: 6, color: '#e5e7eb', fontSize: 12 }}
                        />
                      </div>
                      <div className="field">
                        <label>Task Queue</label>
                        <input
                          type="text"
                          value={newWorkerQueue}
                          onChange={(e) => setNewWorkerQueue(e.target.value)}
                          style={{ width: '100%', padding: '6px 8px', background: '#0b0f17', border: '1px solid #24304a', borderRadius: 6, color: '#e5e7eb', fontSize: 12 }}
                        />
                      </div>
                      <div className="field">
                        <label>Temporal Address</label>
                        <input
                          type="text"
                          value={newTemporalAddr}
                          onChange={(e) => setNewTemporalAddr(e.target.value)}
                          style={{ width: '100%', padding: '6px 8px', background: '#0b0f17', border: '1px solid #24304a', borderRadius: 6, color: '#e5e7eb', fontSize: 12 }}
                        />
                      </div>
                    </div>
                    <button className="btn primary" disabled={!newWorkerId.trim()} onClick={addCustomWorker}>
                      Add Worker to Pool
                    </button>
                  </div>
                </>
              )}
            </div>
          </>
        ) : (
          <div className="content" style={{ color: '#94a3b8' }}>Loading tasks...</div>
        )}
      </main>
    </div>
  )
}
