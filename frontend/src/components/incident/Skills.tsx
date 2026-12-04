import { useQuery } from '@tanstack/react-query'
import { BookMarked } from 'lucide-react'
import { ApiError, api } from '@/api/client'
import { Panel } from '@/components/ops/Panel'
import { EmptyState, SkeletonRows } from '@/components/ops/states'

interface Skill {
  name: string
  description?: string
  applies_to?: unknown
  tools?: string[]
  approvers?: string[]
  verify?: unknown
  path?: string
}

const txt = (v: unknown) => (v == null ? '' : Array.isArray(v) ? v.join(', ') : typeof v === 'object' ? JSON.stringify(v) : String(v))

/** GET /skills: the runbooks (skills/<name>/SKILL.md) the agent works under, with least-privilege tools and approvers. */
export function SkillsPanel() {
  const q = useQuery({ queryKey: ['skills'], retry: false, queryFn: () => api.get<{ dir?: string; skills: Skill[]; problems?: string[] }>('/skills') })
  if (q.error instanceof ApiError && (q.error.code === 'NOT_IMPLEMENTED' || q.error.status === 404)) return null
  const skills = q.data?.skills ?? []
  const problems = q.data?.problems ?? []
  return (
    <Panel
      title={`Runbooks the agent works under${skills.length ? ` · ${skills.length}` : ''}`}
      footer="Each step the agent takes must be listed by one of these runbooks; any other tool is rejected by the TOOL guardrail. Writes still need the named approvers."
      bodyClassName="p-0"
    >
      {q.isLoading ? (
        <div className="p-3"><SkeletonRows rows={3} /></div>
      ) : skills.length === 0 ? (
        <EmptyState icon={BookMarked}>No runbooks loaded.</EmptyState>
      ) : (
        <table className="w-full type-sm" data-testid="skills">
          <thead className="text-muted">
            <tr className="border-b border-line">
              <th className="text-left font-medium px-3 py-1.5">Skill</th>
              <th className="text-left font-medium px-3 py-1.5">Covers</th>
              <th className="text-left font-medium px-3 py-1.5">Tools</th>
              <th className="text-left font-medium px-3 py-1.5">Approvers</th>
            </tr>
          </thead>
          <tbody>
            {skills.map((s) => (
              <tr key={s.name} className="border-b border-line last:border-0 align-top">
                <td className="px-3 py-1.5 font-mono text-agent whitespace-nowrap" title={s.path}>{s.name}</td>
                <td className="px-3 py-1.5">{s.description}{s.applies_to ? <div className="text-faint font-mono text-[11px]">{txt(s.applies_to)}</div> : null}</td>
                <td className="px-3 py-1.5 font-mono text-[12px] text-muted">{txt(s.tools)}</td>
                <td className="px-3 py-1.5 font-mono text-[12px] text-human">{txt(s.approvers)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {problems.length > 0 && <div className="px-3 py-2 border-t border-line type-sm text-crit">{problems.join(' · ')}</div>}
    </Panel>
  )
}
