import { setRequestIdentity } from '@/api/client'
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'

/** `api` is the role name sent to the backend (core/safety.py names approvers `sre-oncall`). */
export const ROLES = [
  { id: 'sre', label: 'SRE on-call', api: 'sre-oncall' },
  { id: 'platform', label: 'Platform engineer', api: 'platform-engineer' },
  { id: 'owner', label: 'Service owner', api: 'service-owner' },
  { id: 'manager', label: 'Eng manager', api: 'eng-manager' },
] as const
export type RoleId = (typeof ROLES)[number]['id']
export const apiRole = (r: RoleId) => ROLES.find((x) => x.id === r)?.api ?? r
/** Label for a role as stored by the API or the UI. */
export const roleLabel = (r: string | undefined) => ROLES.find((x) => x.api === r || x.id === r)?.label ?? r
export const AUTONOMY_LEVELS = ['L0', 'L1', 'L2', 'L3'] as const

interface OpsState {
  role: RoleId
  setRole: (r: RoleId) => void
  roleLabel: string
  /** Role name as the API expects it in command bodies. */
  apiRole: string
  /** Operator display name used in human stamps. */
  actor: string
  setActor: (a: string) => void
  autonomy: string
  setAutonomy: (l: string) => void
  killSwitch: boolean
  setKillSwitch: (on: boolean) => void
}

const Ctx = createContext<OpsState | null>(null)

function useStored<T extends string>(key: string, initial: T): [T, (v: T) => void] {
  const [v, setV] = useState<T>(() => (localStorage.getItem(key) as T | null) ?? initial)
  useEffect(() => localStorage.setItem(key, v), [key, v])
  return [v, setV]
}

export function OpsProvider({ children }: { children: ReactNode }) {
  const [role, setRole] = useStored<RoleId>('ops.role', 'sre')
  const [actor, setActor] = useStored<string>('ops.actor', 'operator')
  const [autonomy, setAutonomy] = useState('L1')
  const [killSwitch, setKillSwitch] = useState(false)
  useEffect(() => setRequestIdentity(actor, apiRole(role)), [actor, role])
  const value = useMemo<OpsState>(
    () => ({
      role,
      setRole,
      roleLabel: ROLES.find((r) => r.id === role)?.label ?? role,
      apiRole: apiRole(role),
      actor,
      setActor,
      autonomy: killSwitch ? 'L0' : autonomy,
      setAutonomy,
      killSwitch,
      setKillSwitch,
    }),
    [role, setRole, actor, setActor, autonomy, killSwitch],
  )
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useOps() {
  const v = useContext(Ctx)
  if (!v) throw new Error('useOps outside OpsProvider')
  return v
}
