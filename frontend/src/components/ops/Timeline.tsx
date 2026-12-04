import type { HistoryEvent } from '@/api/types'
import { bstDateTime, bstTime } from '@/lib/format'
import { cn } from '@/lib/utils'
import { SardarTag } from './badges'
import { HumanStamp } from './HumanStamp'


function eventTone(type: string) {
  if (/refused|failed|rejected|declined|escalat/.test(type)) return 'text-crit'
  if (/held|approval_required|transition_refused/.test(type)) return 'text-human'
  if (/replayed/.test(type)) return 'text-neutral'
  if (/executed|verified|closed|approved|granted|resolved|confirmed|resumed/.test(type)) return 'text-ok'
  return 'text-fg'
}

const show = (v: unknown) => (v == null ? '—' : typeof v === 'string' ? v : JSON.stringify(v))

function Actor({ e }: { e: HistoryEvent }) {
  if (e.actor_type === 'agent') return <SardarTag />
  if (e.actor_type === 'system') return <span className="font-mono text-[11px] text-muted">{e.actor ?? e.role}</span>
  if (!e.role && !e.actor) return null
  return <HumanStamp actor={e.actor} role={e.role} />
}

/** Append-only audit events: time (mono), type (mono), actor, note, before → after. */
export function Timeline({ events, compact, newestFirst = true }: { events: HistoryEvent[]; compact?: boolean; newestFirst?: boolean }) {
  const list = newestFirst ? [...events].reverse() : events
  return (
    <ol className="space-y-0">
      {list.map((e, i) => (
        <li key={e.id ?? `${e.seq}-${i}`} className={cn('grid gap-x-2 py-1 border-t border-line first:border-t-0', compact ? 'grid-cols-[62px_1fr]' : 'grid-cols-[150px_200px_1fr]')}>
          <span className="font-mono text-[11px] text-faint tnum" title={e.ts}>
            {compact ? bstTime(e.ts).replace(' BST', '') : bstDateTime(e.ts)}
          </span>
          {compact ? (
            <div className="min-w-0">
              <div className="flex items-center gap-1.5 flex-wrap">
                <span className={cn('font-mono text-[12px]', eventTone(e.type))}>{e.type}</span>
                {e.actor_type === 'agent' ? <SardarTag /> : e.actor && <span className="type-sm text-muted truncate">{e.actor}</span>}
              </div>
              {e.reason && <div className="type-sm text-muted line-clamp-2 break-words">{e.reason}</div>}
            </div>
          ) : (
            <>
              <span className={cn('font-mono text-[12px] break-all', eventTone(e.type))}>{e.type}</span>
              <div className="min-w-0 space-y-0.5">
                <Actor e={e} />
                {e.reason && <div className="type-sm break-words">{e.reason}</div>}
                {(e.before !== undefined || e.after !== undefined) && (
                  <div className="font-mono text-[12px] text-muted break-all">
                    <span className="text-crit">{show(e.before)}</span> → <span className="text-ok">{show(e.after)}</span>
                  </div>
                )}
                {e.detail != null && (
                  <details className="group">
                    <summary className="cursor-pointer type-sm text-faint hover:text-muted select-none">payload</summary>
                    <pre className="mt-0.5 font-mono text-[11px] text-muted whitespace-pre-wrap break-all">{JSON.stringify(e.detail, null, 2)}</pre>
                  </details>
                )}
              </div>
            </>
          )}
        </li>
      ))}
    </ol>
  )
}
