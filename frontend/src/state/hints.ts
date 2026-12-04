import { useSyncExternalStore } from 'react'

/** "What judges should see" hints (T4-Z1): hidden by default, toggled with H or from the shortcuts dialog. */
const KEY = 'chabagan.hints'
const listeners = new Set<() => void>()
let on = typeof localStorage !== 'undefined' && localStorage.getItem(KEY) === '1'

export function setHints(v: boolean) {
  on = v
  try {
    localStorage.setItem(KEY, v ? '1' : '0')
  } catch {
    /* private mode: keep it in memory */
  }
  listeners.forEach((l) => l())
}

export function useHints() {
  return useSyncExternalStore(
    (cb) => {
      listeners.add(cb)
      return () => listeners.delete(cb)
    },
    () => on,
  )
}
