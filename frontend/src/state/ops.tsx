import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'

export const ROLES = [
  { id: 'sre', label: 'SRE on-call' },
  { id: 'platform', label: 'Platform engineer' },
  { id: 'owner', label: 'Service owner' },
  { id: 'manager', label: 'Eng manager' },
] as const
export type RoleId = (typeof ROLES)[number]['id']
export const AUTONOMY_LEVELS = ['L0', 'L1', 'L2', 'L3'] as const

interface OpsState {
  role: RoleId
  setRole: (r: RoleId) => void
  roleLabel: string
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
  const value = useMemo<OpsState>(
    () => ({
      role,
      setRole,
      roleLabel: ROLES.find((r) => r.id === role)?.label ?? role,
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
