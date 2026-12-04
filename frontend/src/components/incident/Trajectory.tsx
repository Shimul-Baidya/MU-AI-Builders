import { Check, Pause, Play, SkipBack, SkipForward, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { ApiError } from '@/api/client'
import { useHistory, useTrajectory } from '@/api/hooks'
import type { Incident, TrajectoryStep } from '@/api/types'
import { EvidenceChip } from '@/components/ops/EvidenceDrawer'
import { Panel } from '@/components/ops/Panel'
import { EmptyState, SkeletonRows } from '@/components/ops/states'
import { StatusChip } from '@/components/ops/StatusChip'
import { Button } from '@/components/ui/button'
import { bstTime } from '@/lib/format'
import { fromHistory } from '@/lib/trajectory'
import { cn } from '@/lib/utils'


const rejected = (s: TrajectoryStep) => s.rejected || s.guardrails.some((g) => g.decision === 'REJECT')

/** Agent trajectory with a step scrubber and ▶ replay (MASTER_PLAN §3 item 8). */
export function TrajectoryPanel({ inc, className }: { inc: Incident; className?: string }) {
  const q = useTrajectory(inc.id)
  const notOnBackend = q.error instanceof ApiError && (q.error.code === 'NOT_IMPLEMENTED' || q.error.status === 404)
  // Until GET /trajectory exists, rebuild the steps from the append-only audit history (nothing invented).
  const hist = useHistory(notOnBackend ? inc.id : undefined)
  const steps = (notOnBackend ? fromHistory(hist.data ?? []) : (q.data ?? [])).map((s, i) => ({ ...s, step: s.step ?? i + 1, guardrails: s.guardrails ?? [] }))
  const [cursor, setCursor] = useState<number | null>(null)
  const [playing, setPlaying] = useState(false)
  const last = steps.length - 1
  const at = cursor == null ? last : Math.min(cursor, last)

  useEffect(() => {
    if (!playing) return
    if (at >= last) {
      setPlaying(false)
      return
    }
    const t = setTimeout(() => setCursor(at + 1), 900)
    return () => clearTimeout(t)
  }, [playing, at, last])

  const play = () => {
    if (at >= last) setCursor(0)
    setPlaying((p) => !p)
  }

  const tokens = steps.reduce((n, s) => n + (s.tokens ?? 0), 0)

  return (
    <Panel
      className={className}
      title={`Agent trajectory${steps.length ? ` · ${steps.length} steps` : ''}`}
      actions={steps.length > 0 && <span className="type-sm text-muted font-mono">{tokens.toLocaleString()} tokens · autonomy {inc.agent?.autonomy ?? '—'}</span>}
      footer={notOnBackend ? 'Rebuilt from the append-only audit history: one step per recorded event (GET /trajectory is not on the backend yet).' : undefined}
    >
      {q.isLoading || (notOnBackend && hist.isLoading) ? (
        <SkeletonRows rows={3} />
      ) : steps.length === 0 ? (
        <EmptyState>No agent steps recorded.</EmptyState>
      ) : (
        <div className="space-y-3">
          <div className="flex items-center gap-2">
            <Button size="sm" variant="ghost" onClick={() => (setPlaying(false), setCursor(0))} aria-label="First step">
              <SkipBack />
            </Button>
            <Button size="sm" variant="secondary" onClick={play} aria-label={playing ? 'Pause replay' : 'Replay'}>
              {playing ? <Pause /> : <Play />} {playing ? 'Pause' : 'Replay'}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => (setPlaying(false), setCursor(last))} aria-label="Last step">
              <SkipForward />
            </Button>
            <input
              type="range"
              min={0}
              max={last}
              value={at}
              onChange={(e) => (setPlaying(false), setCursor(Number(e.target.value)))}
              className="flex-1 accent-[var(--accent)]"
              aria-label="Trajectory step"
            />
            <span className="type-sm font-mono text-muted w-14 text-right">
              {at + 1}/{steps.length}
            </span>
          </div>

          <ol className="flex gap-1" aria-label="Steps">
            {steps.map((s, i) => (
              <li key={i} className="flex-1">
                <button
                  type="button"
                  onClick={() => (setPlaying(false), setCursor(i))}
                  title={`${s.step}. ${s.tool}`}
                  className={cn(
                    'h-1.5 w-full rounded-full',
                    i > at ? 'bg-line' : rejected(s) ? 'bg-crit' : s.kind === 'human' ? 'bg-human' : s.kind === 'model' ? 'bg-agent' : 'bg-ok',
                    i === at && 'ring-2 ring-fg/40',
                  )}
                />
              </li>
            ))}
          </ol>

          <ul className="space-y-1">
            {steps.slice(0, at + 1).map((s, i) => (
              <StepRow key={i} step={s} active={i === at} />
            ))}
          </ul>
        </div>
      )}
    </Panel>
  )
}

function StepRow({ step: s, active }: { step: TrajectoryStep; active: boolean }) {
  return (
    <li className={cn('rounded-sm border px-2 py-1.5 type-sm', rejected(s) ? 'border-crit/50 bg-crit/5' : 'border-line', active && 'bg-raised')}>
      <div className="flex items-center gap-2">
        <span className="font-mono text-faint w-5">{s.step}</span>
        <StatusChip tone={s.kind === 'human' ? 'human' : 'neutral'} icon={null} dashed={s.kind === 'model'}>
          {s.kind}
        </StatusChip>
        {s.role && <StatusChip tone="neutral" icon={null}>{String(s.role)}</StatusChip>}
        <span className="font-mono text-fg whitespace-nowrap">{s.tool}</span>
        {s.skill && <span className="font-mono text-[11px] text-agent whitespace-nowrap" title="runbook (skills/*/SKILL.md)">skill:{typeof s.skill === 'object' ? String((s.skill as { name?: unknown }).name) : s.skill}</span>}
        {(s.adapter || s.model) && <span className="font-mono text-[11px] text-faint truncate max-w-[180px] shrink-0" title={[s.adapter, s.model].filter(Boolean).map(String).join(' · ')}>{[s.adapter, s.model].filter(Boolean).map(String).join(' · ')}</span>}
        {s.args && Object.keys(s.args).length > 0 && <span className="font-mono text-faint truncate">{JSON.stringify(s.args)}</span>}
        <span className="ml-auto font-mono text-faint shrink-0">
          {bstTime(s.ts)}
          {s.duration_ms != null && ` · ${s.duration_ms} ms`}
          {s.tokens != null && ` · ${s.tokens} tok`}
        </span>
      </div>
      {!active && s.summary && <div className="pl-7 text-muted truncate">{String(s.summary)}</div>}
      {active && (
        <div className="mt-1 pl-7 space-y-1">
          {(s.summary || s.result) && (
            <div>
              <span className="text-muted">{s.summary ? 'summary ' : 'result '}</span>
              <span className="font-mono text-fg">{String(s.summary ?? s.result)}</span>
            </div>
          )}
          {s.evidence && s.evidence.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {s.evidence.map((e) => (
                <EvidenceChip key={e} id={e} />
              ))}
            </div>
          )}
          <div className="flex flex-wrap gap-1">
            {s.guardrails.map((g, i) => (
              <span
                key={i}
                title={g.reason}
                className={cn(
                  'inline-flex items-center gap-1 rounded-sm border px-1.5 font-mono text-[11px]',
                  g.decision === 'REJECT' ? 'border-crit text-crit' : g.decision === 'HOLD' ? 'border-human text-human' : 'border-ok/60 text-ok',
                )}
              >
                {g.decision === 'REJECT' ? <X className="size-3" /> : g.decision === 'HOLD' ? <Pause className="size-3" /> : <Check className="size-3" />} {g.layer}
                {g.reason && <span className="text-muted"> · {g.reason}</span>}
              </span>
            ))}
          </div>
        </div>
      )}
    </li>
  )
}
