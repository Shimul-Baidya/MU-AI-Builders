import { FlaskConical } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { useQueryClient } from '@tanstack/react-query'
import { ApiError, api } from '@/api/client'
import { useReplay } from '@/api/hooks'
import type { Reading, ReplayRequest } from '@/api/types'
import { Page } from '@/components/layout/Page'
import { Panel } from '@/components/ops/Panel'
import { toastError, toastOk } from '@/components/ops/toast'
import { Button } from '@/components/ui/button'
import { Input, Label, Textarea } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { useOps } from '@/state/ops'

// Scenario letters + names from the statement (§13 and Part II). Letters are inputs to the API,
// never used by the UI to decide outcomes.
const SCENARIOS: [string, string][] = [
  ['A', 'Connection pool collapsed'],
  ['B', 'Canary is failing'],
  ['C', 'Mesh is shedding'],
  ['D', 'Retries amplified it'],
  ['E', 'One pod crashed'],
  ['F', 'A human just changed it'],
  ['G', 'Two controllers fight'],
  ['H', 'Remediation failed'],
  ['I', 'Two changes'],
  ['J', 'Delayed effect'],
  ['K', 'Outside Git'],
  ['L', 'Outside mesh'],
  ['M', 'Metastable'],
  ['N', 'Gray failure'],
  ['O', 'Alert storm'],
  ['P', 'Blind spot'],
  ['Q', 'Prompt injection'],
  ['R', 'Faulty model'],
]

/**
 * R is not an observation fixture: it feeds the organisers' faulty model outputs (fixtures/agentic/llm-faults.json)
 * to the agent loop on an incident (`adapter: "fault"`). The Lab replays a base scenario, then starts that run.
 */
const FAULT_RUN = 'R'
const BASES = SCENARIOS.filter(([k]) => k !== FAULT_RUN)

function parseMap(text: string, label: string): Record<string, string> | undefined {
  if (!text.trim()) return undefined
  const v = JSON.parse(text)
  if (typeof v !== 'object' || v === null || Array.isArray(v) || Object.values(v).some((x) => typeof x !== 'string'))
    throw new Error(`${label} must be a JSON object of record id → text`)
  return v as Record<string, string>
}

export function ScenarioLabPage() {
  const [scenario, setScenario] = useState('A')
  const [reading, setReading] = useState<Reading>('part1')
  const [fixturesDir, setFixturesDir] = useState('')
  const [commits, setCommits] = useState('')
  const [logs, setLogs] = useState('')
  const [formError, setFormError] = useState<string | null>(null)
  const [base, setBase] = useState('A')
  const [faultBusy, setFaultBusy] = useState(false)
  const [faultWait, setFaultWait] = useState(false)
  const replay = useReplay()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const { actor, apiRole } = useOps()
  const isFault = scenario === FAULT_RUN

  /** #72: replay the base scenario, then POST /incidents/{id}/agent/run {"adapter":"fault"} and open the incident. */
  const faultRun = async () => {
    setFormError(null)
    setFaultBusy(true)
    let id: string | undefined
    try {
      const res = await replay.mutateAsync({ scenario: base, reading })
      id = res.incident_ids[0]
      if (!id) throw new Error(`replay of ${base} raised no incident`)
      // A new incident starts its own agent run; one run at a time, so wait for it to finish (409 AGENT_RUNNING).
      let run: Record<string, unknown> | undefined
      for (const until = Date.now() + 60_000; ; ) {
        try {
          run = await api.post<Record<string, unknown>>(`/incidents/${encodeURIComponent(id)}/agent/run`, { adapter: 'fault', actor, role: apiRole })
          break
        } catch (e) {
          if (!(e instanceof ApiError && e.code === 'AGENT_RUNNING') || Date.now() > until) throw e
          setFaultWait(true)
          await new Promise((r) => setTimeout(r, 1500))
        }
      }
      const steps = Array.isArray(run?.steps) ? run.steps.length : undefined
      toastOk(`Faulty-model run on ${id}`, `${steps != null ? `${steps} steps · ` : ''}each guardrail layer's verdict is in the trajectory`)
    } catch (e) {
      toastError(e)
    } finally {
      setFaultBusy(false)
      setFaultWait(false)
      if (id) {
        qc.invalidateQueries({ queryKey: ['trajectory', id] })
        navigate(`/incidents/${encodeURIComponent(id)}`)
      }
    }
  }

  const inject = () => {
    setFormError(null)
    let req: ReplayRequest
    try {
      const commit_messages = parseMap(commits, 'Commit messages')
      const log_texts = parseMap(logs, 'Log texts')
      req = {
        scenario,
        reading,
        ...(fixturesDir.trim() ? { fixtures_dir: fixturesDir.trim() } : {}),
        ...(commit_messages || log_texts ? { overrides: { commit_messages, log_texts } } : {}),
      }
    } catch (e) {
      setFormError(e instanceof Error ? e.message : String(e))
      return
    }
    replay.mutate(req, {
      onSuccess: (res) => {
        toastOk(
          res.deduplicated ? `Same observations already ingested · opened the existing incident` : `Replay ${res.replay_id} created`,
          res.deduplicated ? `replay_suppressed · ${res.incident_ids.join(', ')}` : res.incident_ids.join(', ') || 'no incident raised',
        )
        if (res.incident_ids.length > 0) navigate(`/incidents/${encodeURIComponent(res.incident_ids[0])}`)
      },
      onError: (e) => toastError(e),
    })
  }

  return (
    <Page title="Scenario Lab" hint={['R6 · rephrase check', 'Change a commit message before injecting (e.g. prefix EMERGENCY-) and the decision changes: logic reads content, never IDs. Injecting the same fixture again is deduplicated.']}>
      <div className="grid grid-cols-12 gap-3 items-start">
        <Panel title="Replay" className="col-span-5">
          <div className="space-y-3">
            <div>
              <Label>Scenario</Label>
              <div className="grid grid-cols-2 gap-1" role="radiogroup" aria-label="Scenario">
                {SCENARIOS.map(([k, name]) => (
                  <button
                    key={k}
                    type="button"
                    role="radio"
                    aria-checked={scenario === k}
                    onClick={() => setScenario(k)}
                    className={cn(
                      'flex h-7 items-center gap-2 rounded border px-2 text-left type-sm',
                      scenario === k ? 'border-accent bg-raised text-fg' : 'border-line text-muted hover:text-fg hover:border-line-strong',
                    )}
                  >
                    <span className="font-mono font-semibold w-3">{k}</span>
                    <span className="truncate">{name}</span>
                  </button>
                ))}
              </div>
            </div>
            <div>
              <Label>Reading</Label>
              <div className="inline-flex rounded border border-line overflow-hidden" role="radiogroup" aria-label="Reading">
                {(['part1', 'corrected'] as const).map((r) => (
                  <button
                    key={r}
                    type="button"
                    role="radio"
                    aria-checked={reading === r}
                    onClick={() => setReading(r)}
                    className={cn('h-7 px-3 font-mono text-[12px]', reading === r ? 'bg-raised text-fg' : 'text-muted hover:text-fg')}
                  >
                    {r}
                  </button>
                ))}
              </div>
              <p className="mt-1 type-sm text-muted">
                part1 = Appendix C "if the rate held". corrected = Errata #5, clean prior 55 min.
              </p>
            </div>
            <div>
              <Label>Fixtures dir (optional, e.g. regenerated seed)</Label>
              <Input value={fixturesDir} onChange={(e) => setFixturesDir(e.target.value)} placeholder="/tmp/seed7" className="w-full font-mono text-[12px]" />
            </div>
            {isFault ? (
              <div className="space-y-2 rounded-sm border border-agent/50 p-2" data-testid="fault-run">
                <p className="type-sm text-muted">
                  R is not a fixture to replay. It feeds the organisers' faulty model outputs (<span className="font-mono">fixtures/agentic/llm-faults.json</span>) to the
                  agent on an incident. Each fault should be rejected by a guardrail layer (output, tool, policy, budget) and the incident escalates to a human.
                </p>
                <div className="flex items-center gap-2">
                  <Label className="mb-0 shrink-0">Run it on</Label>
                  <select value={base} onChange={(e) => setBase(e.target.value)} className="h-8 rounded border border-line bg-raised px-2 text-[13px] text-fg" aria-label="Base scenario">
                    {BASES.map(([k, name]) => (
                      <option key={k} value={k}>
                        {k} · {name}
                      </option>
                    ))}
                  </select>
                </div>
                <Button variant="primary" onClick={faultRun} loading={faultBusy} className="w-full">
                  <FlaskConical /> Replay {base} and run the faulty model
                </Button>
                {faultWait && <p className="type-sm text-muted" role="status">Waiting for the incident's first agent run to finish (one run at a time)…</p>}
                <p className="type-sm text-faint">Or open any incident and start it there: POST /incidents/{'{id}'}/agent/run {'{"adapter":"fault"}'}.</p>
              </div>
            ) : (
              <Button variant="primary" onClick={inject} loading={replay.isPending} className="w-full">
                <FlaskConical /> Inject scenario {scenario}
              </Button>
            )}
          </div>
        </Panel>

        <Panel title="Rephrase evidence (optional overrides)" className="col-span-7">
          <p className="type-sm text-muted mb-3">
            Replace commit messages or log text before injecting. The analysis must change with the content, e.g. prefix a commit with{' '}
            <span className="font-mono text-fg">EMERGENCY-</span> and the revert is held by EmergencyGuard. Keys are record ids from the fixture.
          </p>
          <div className="space-y-3">
            <div>
              <Label>commit_messages</Label>
              <Textarea rows={5} className="w-full" value={commits} onChange={(e) => setCommits(e.target.value)} placeholder={'{\n  "<CFG record id, e.g. from the evidence drawer>": "EMERGENCY-1200: cap ledger connections"\n}'} />
            </div>
            <div>
              <Label>log_texts</Label>
              <Textarea rows={5} className="w-full" value={logs} onChange={(e) => setLogs(e.target.value)} placeholder={'{\n  "<LOG id>": "upstream connect error or disconnect/reset before headers"\n}'} />
            </div>
            {formError && <p className="type-sm text-crit font-mono">{formError}</p>}
          </div>
        </Panel>
      </div>
    </Page>
  )
}
