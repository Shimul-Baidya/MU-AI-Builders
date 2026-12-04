import { FlaskConical } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { useReplay } from '@/api/hooks'
import type { Reading, ReplayRequest } from '@/api/types'
import { Page } from '@/components/layout/Page'
import { Panel } from '@/components/ops/Panel'
import { toastError, toastOk } from '@/components/ops/toast'
import { Button } from '@/components/ui/button'
import { Input, Label, Textarea } from '@/components/ui/input'
import { cn } from '@/lib/utils'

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
  const replay = useReplay()
  const navigate = useNavigate()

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
            <Button variant="primary" onClick={inject} loading={replay.isPending} className="w-full">
              <FlaskConical /> Inject scenario {scenario}
            </Button>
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
