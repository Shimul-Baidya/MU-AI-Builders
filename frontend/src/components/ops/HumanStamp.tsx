import { ROLES } from '@/state/ops'
import { bstTime } from '@/lib/format'

/** `OWNER · actor · role · 02:09:14 BST · "rationale"` (FRONTEND_DESIGN §5). */
export function HumanStamp({ actor, role, ts, rationale }: { actor?: string; role?: string; ts?: string; rationale?: string }) {
  const roleLabel = ROLES.find((r) => r.id === role)?.label ?? role
  return (
    <span className="type-sm text-human">
      <span className="font-mono font-semibold">OWNER</span> · {actor ?? 'unknown'}
      {roleLabel && <> · {roleLabel}</>}
      {ts && <> · <span className="font-mono">{bstTime(ts)}</span></>}
      {rationale && <span className="text-muted"> · "{rationale}"</span>}
    </span>
  )
}
