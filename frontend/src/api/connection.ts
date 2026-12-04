import { useSyncExternalStore } from 'react'

/** Where the last response came from. `mock` = API unreachable, in-browser mock backend used. */
export type DataSource = 'api' | 'mock' | 'unknown'

let source: DataSource = 'unknown'
let lastOk: number | null = null
const listeners = new Set<() => void>()

export function setSource(next: DataSource) {
  if (next === 'api') lastOk = Date.now()
  if (next !== source) {
    source = next
    listeners.forEach((l) => l())
  }
}

export function useDataSource() {
  const s = useSyncExternalStore(
    (cb) => {
      listeners.add(cb)
      return () => listeners.delete(cb)
    },
    () => source,
  )
  return { source: s, lastOk }
}
