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

/**
 * Simulated backend: an explicit, labelled switch that sends every request to the in-browser
 * lifecycle simulator (src/mocks/server.ts) instead of the real API. Off by default; persisted
 * in localStorage so a reload keeps the choice. `?sim=1` / `?sim=0` in the URL sets it too.
 */
const SIM_KEY = 'chabagan.simulate'
const simListeners = new Set<() => void>()
let sim = (() => {
  try {
    const q = new URLSearchParams(window.location.search).get('sim')
    if (q === '1' || q === '0') localStorage.setItem(SIM_KEY, q)
    return localStorage.getItem(SIM_KEY) === '1'
  } catch {
    return false
  }
})()

export const simulated = () => sim

export function setSimulated(on: boolean) {
  sim = on
  try {
    localStorage.setItem(SIM_KEY, on ? '1' : '0')
  } catch {
    /* private mode: keep it in memory */
  }
  source = 'unknown'
  simListeners.forEach((l) => l())
  listeners.forEach((l) => l())
}

export function useSimulated() {
  return useSyncExternalStore(
    (cb) => {
      simListeners.add(cb)
      return () => simListeners.delete(cb)
    },
    () => sim,
  )
}
